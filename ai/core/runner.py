"""Runs one AI enrichment task (guide: docs/ai-tasks.md).

Usage (from the repo root):
  .venv\\Scripts\\python.exe -m ai.core.runner --list
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --mode eval   [--dry-run]
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --mode sample [--limit 5] [--dry-run]
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --mode batch  [--limit N] [--full] (--dry-run | --yes)
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --resume <run_id>

Modes:
  eval     runs evals/cases.json (no Athena) and checks outputs against the expected values. Small Claude cost.
  sample   reads N rows (max 100) from Athena and calls Claude one by one. Saves ai/_runs/ (history) and
           replaces the sample folder in S3 (<s3_prefix>_sample/ = table <athena_table>_sample). Small cost.
  batch    sends the rows that are new, or whose input / prompt_version / model changed, as one Message Batch
           (50% cheaper, up to 24 h), and merges the answers into the batch folder in S3 (<s3_prefix>/ = table
           <athena_table>). --full re-sends every row and keeps only this run's answers. Needs --yes.
           Then cleans the sample: deletes the sample files and drops the sample table.
  sample and batch write ai/<uc>/tasks/ddl/<task>.sql and re-create their own table from output_schema.json.
  --dry-run  prints the row counts, a token estimate and the first prompt, writes the DDL file; no Claude call,
             no Athena / S3 write.
  --resume   finishes a batch run whose process stopped (uses ai/_runs/<task>/<run_id>/state.json).

Flow: input rows -> prompt per row -> Claude -> check against output_schema.json -> results / rejects.
"""
import argparse
import hashlib
import json
import logging
import sys
from datetime import datetime

import pandas as pd

from ai.core.ddl import apply_ddl, drop_sql
from ai.core.results import save, split_results
from ai.core.task import RUNS_DIR, SAMPLE_MAX_ROWS, Task, list_tasks, load_task

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
for _name in ('httpx', 'httpx2'):   # the Anthropic SDK logs one "HTTP Request: POST ..." line per call
    logging.getLogger(_name).setLevel(logging.WARNING)


# ---------- input ----------

def load_rows(task: Task, limit: int | None) -> list[dict]:
    """Runs the task's input_sql on Athena (with LIMIT when given) and returns the rows as dicts."""
    from ai.core import athena_io
    sql = task.input_sql if not limit else f'SELECT * FROM (\n{task.input_sql}\n) LIMIT {int(limit)}'
    return athena_io.read_sql(sql).to_dict('records')


def prepare(task: Task, rows: list[dict]) -> list[dict]:
    """Makes one item per row: a request id, the key column values, the rendered user message and its hash."""
    missing = [k for k in task.key_columns if rows and k not in rows[0]]
    if missing:
        raise KeyError(f'input_sql must return the key columns {missing}')
    items = []
    for i, row in enumerate(rows):
        message = task.render(row)
        items.append({'custom_id': f'r{i:06d}', 'keys': {k: row[k] for k in task.key_columns},
                      'user_message': message,
                      'input_hash': hashlib.sha256(message.encode('utf-8')).hexdigest()[:16]})
    return items


def rows_to_send(task: Task, items: list[dict], existing: pd.DataFrame | None) -> list[dict]:
    """Drops the items already answered in S3 with the same key, input, prompt_version and model."""
    if existing is None or 'input_hash' not in existing:
        return items
    cols = [*task.key_columns, 'input_hash', 'prompt_version', 'model']
    done = set(existing[cols].astype(str).itertuples(index=False, name=None))
    return [it for it in items
            if (*map(str, it['keys'].values()), it['input_hash'], task.prompt_version, task.model) not in done]


def print_estimate(task: Task, items: list[dict]) -> None:
    """Prints the number of calls and a rough input token count (~4 characters per token)."""
    chars = sum(len(task.system_prompt) + len(it['user_message']) for it in items)
    print(f'{len(items)} calls, ~{chars // 4:,} input tokens before caching; '
          f'output + thinking come on top (max_tokens={task.max_tokens} per call)')


# ---------- eval ----------

def run_eval(task: Task, run_id: str, dry_run: bool) -> int:
    """Runs every eval case and prints which checks fail. Returns 0 when all cases pass.

    A case is {"id", "input": {...}, "expected": {field: value}, "expected_contains": {field: [values]}}.
    expected compares a top-level field exactly; expected_contains checks that each value appears in a list field
    (for a list of objects, in any of the objects' values, e.g. "concerns": ["breakouts", "oily"]).
    """
    cases = json.loads(task.cases_path.read_text(encoding='utf-8'))
    if dry_run:
        print(f'{len(cases)} cases\n--- first user message ---\n{task.render(cases[0]["input"])}')
        return 0
    from ai.core import llm
    results = []
    for case in cases:
        output, error = llm.call_sync(task, task.render(case['input']))
        error = error or task.schema_error(output)
        fails = [] if error else check_case(case, output)
        if error or fails:   # only failing cases; the summary line gives the total
            print(f'[{case["id"]}] ' + ('ERROR ' + error if error else 'FAIL ' + '; '.join(fails)))
        results.append({'id': case['id'], 'passed': not (error or fails), 'fails': fails, 'error': error,
                        'input': case['input'], 'expected': case.get('expected', {}),
                        'expected_contains': case.get('expected_contains', {}), 'output': output})
    passed = sum(r['passed'] for r in results)
    report = {'task': task.name, 'prompt_version': task.prompt_version, 'model': task.model, 'run_id': run_id,
              'passed': f'{passed}/{len(results)}', 'cases': results}
    save_eval(task, run_id, report)
    print(f'Eval done: {task.name} {task.prompt_version}, {passed}/{len(results)} ({passed/len(results):.1f}) cases passed. '
          f'-> {task.cases_path.parent / "cases_output.json"}')
    return 0 if passed == len(results) else 1


def save_eval(task: Task, run_id: str, report: dict) -> None:
    """Writes an eval report to three places:
    - ai/_runs/<task>/<run_id>/eval.json        full report of this run (history)
    - <task folder>/evals/cases_output.json     same report, latest run only (git-ignored), to compare
                                                expected vs output next to cases.json
    - ai/_runs/<task>/eval_history.csv          one line per eval run, to compare prompt versions
    """
    text = json.dumps(report, ensure_ascii=False, indent=2)
    run_dir = RUNS_DIR / task.name / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / 'eval.json').write_text(text, encoding='utf-8')
    task.cases_path.with_name('cases_output.json').write_text(text, encoding='utf-8')
    cases = report['cases']
    line = pd.DataFrame([{'run_id': run_id, 'prompt_version': task.prompt_version, 'model': task.model,
                          'passed': sum(c['passed'] for c in cases), 'total': len(cases),
                          'failed_cases': ' '.join(c['id'] for c in cases if not c['passed'])}])
    history = RUNS_DIR / task.name / 'eval_history.csv'
    line.to_csv(history, mode='a', header=not history.exists(), index=False)


def check_case(case: dict, output: dict) -> list[str]:
    """Returns the failed checks of one eval case (empty list = case passed)."""
    fails = [f'{f} = {output.get(f)!r}, expected {want!r}'
             for f, want in case.get('expected', {}).items() if output.get(f) != want]
    for field, wanted in case.get('expected_contains', {}).items():
        values = set()
        for item in output.get(field, []):
            for v in (item.values() if isinstance(item, dict) else [item]):
                values.update(v if isinstance(v, list) else [v])
        fails += [f'{field} has no {w!r}' for w in wanted if w not in values]
    return fails


# ---------- sample / batch ----------

def run_sample(task: Task, run_id: str, limit: int, dry_run: bool) -> int:
    """Calls Claude one row at a time on up to 100 Athena rows.

    Re-creates the sample table, saves the results in ai/_runs/ and replaces the sample folder in S3
    (never the batch folder).
    """
    if not 1 <= limit <= SAMPLE_MAX_ROWS:
        print(f'--limit must be between 1 and {SAMPLE_MAX_ROWS} in sample mode (got {limit}).')
        return 2
    items = prepare(task, load_rows(task, limit))
    print_estimate(task, items)
    apply_ddl(task, sample=True, dry_run=dry_run)
    if dry_run:
        print('--- first user message ---\n' + (items[0]['user_message'] if items else '(no rows)'))
        return 0
    from ai.core import llm
    outputs = {it['custom_id']: llm.call_sync(task, it['user_message']) for it in items}
    records, rejects = split_results(task, items, outputs, run_id)
    save(task, run_id, records, rejects, 'sample')
    print(f'Sample done: {len(records)} rows, {len(rejects)} rejected')
    return 0 if not rejects else 1


def run_batch(task: Task, run_id: str, limit: int | None, full: bool, dry_run: bool, yes: bool) -> int:
    """Sends the new / changed rows (all rows with full) as one Message Batch, waits, then saves the results.

    Before submitting, it saves the batch id and the row keys to state.json: batch results only carry the
    request id, so this file is what links each result back to its row (and what --resume uses).
    """
    items = prepare(task, load_rows(task, limit))
    if not full:
        from ai.core import athena_io
        items = rows_to_send(task, items, athena_io.read_parquet_s3(task.output_prefix(False)))
    print(('Full run: ' if full else 'New or changed rows: ') + f'{len(items)} -> table {task.output_table(False)}')
    print_estimate(task, items)
    if dry_run:
        apply_ddl(task, sample=False, dry_run=True)
        return 0
    if not items:
        print('Nothing changed since the last batch: nothing to do.')
        return 0
    if not yes:
        print('Batch mode calls Claude for every row above and writes to S3. Re-run with --yes to start.')
        return 2
    apply_ddl(task, sample=False, dry_run=False)
    from ai.core import llm
    batch_id = llm.submit_batch(task, [(it['custom_id'], it['user_message']) for it in items])
    state = {'batch_id': batch_id, 'full': full,
             'items': [{k: it[k] for k in ('custom_id', 'keys', 'input_hash')} for it in items]}
    run_dir = RUNS_DIR / task.name / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / 'state.json').write_text(json.dumps(state, default=str), encoding='utf-8')
    logging.info(f'If this process stops, finish later with: --resume {run_id}')
    return finish_batch(task, run_id, state)


def finish_batch(task: Task, run_id: str, state: dict) -> int:
    """Waits for the batch in state, collects its results and saves them (merged into S3 unless full).

    When results were written, the task's sample is cleaned from the mart (see clean_sample).
    """
    from ai.core import llm
    llm.wait_batch(state['batch_id'])
    outputs = {cid: (out, err) for cid, out, err in llm.batch_results(state['batch_id'])}
    records, rejects = split_results(task, state['items'], outputs, run_id)
    if not save(task, run_id, records, rejects, 'batch', merge=not state.get('full')):
        return 1
    clean_sample(task)
    return 0


def clean_sample(task: Task) -> None:
    """Deletes the task's sample files in S3 and drops its sample table (the batch table replaces it)."""
    from ai.core import athena_io
    n = athena_io.delete_folder_s3(task.output_prefix(True))
    athena_io.run_ai_ddl([drop_sql(task, sample=True)])
    print(f'Batch done: sample cleaned ({n} files deleted, table {task.output_table(True)} dropped)')


def main() -> int:
    """Parses the command line and runs the chosen mode. Returns the process exit code."""
    p = argparse.ArgumentParser(description='Run an AI enrichment task (ai/<uc>/tasks/<task>).')
    p.add_argument('task', nargs='?', help='<uc>/<task_name>, e.g. uc6_sephora_skincare_reviews/uc6_task_template')
    p.add_argument('--list', action='store_true', help='list available tasks')
    p.add_argument('--mode', choices=['eval', 'sample', 'batch'], default='eval')
    p.add_argument('--limit', type=int, help=f'max input rows (sample: default 5, max {SAMPLE_MAX_ROWS})')
    p.add_argument('--full', action='store_true', help='batch: re-send every row and replace all results')
    p.add_argument('--dry-run', action='store_true', help='no Claude call, no write')
    p.add_argument('--yes', action='store_true', help='confirm a batch run (costs money, writes to S3)')
    p.add_argument('--resume', metavar='RUN_ID', help='finish an interrupted batch run')
    args = p.parse_args()

    if args.list or not args.task:
        print('\n'.join(list_tasks()) or 'No tasks found.')
        return 0
    task = load_task(args.task)
    if args.resume:
        state = json.loads((RUNS_DIR / task.name / args.resume / 'state.json').read_text(encoding='utf-8'))
        return finish_batch(task, args.resume, state)

    run_id = f'{datetime.now():%Y%m%d_%H%M%S}_{args.mode}'
    if args.mode == 'eval':
        return run_eval(task, run_id, args.dry_run)
    if args.mode == 'sample':
        return run_sample(task, run_id, args.limit or 5, args.dry_run)
    return run_batch(task, run_id, args.limit, args.full, args.dry_run, args.yes)


if __name__ == '__main__':
    sys.exit(main())
