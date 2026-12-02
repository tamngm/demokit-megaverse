"""Runs one AI enrichment task (guide: docs/ai-tasks.md).

Usage (from the repo root):
  .venv\\Scripts\\python.exe -m ai.core.runner --list
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --mode eval   [--dry-run]
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --mode sample [--limit 5] [--dry-run]
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --mode batch  [--limit N] (--dry-run | --yes)
  .venv\\Scripts\\python.exe -m ai.core.runner <uc>/<task> --resume <run_id>

Modes:
  eval     runs evals/cases.json (no Athena) and checks outputs against the expected values. Small Claude cost.
  sample   reads N rows from Athena, calls Claude one by one, writes results to ai/_runs/ only. Small cost.
  batch    reads all rows, sends them as one Message Batch (50% cheaper, up to 24 h), writes Parquet to S3.
           Needs --yes: costs real money.
  --dry-run  prints the row count, a token estimate and the first prompt; no Claude call, no write.
  --resume   finishes a batch run whose process stopped (uses ai/_runs/<task>/<run_id>/state.json).

Flow: input rows -> prompt per row -> Claude -> check against output_schema.json -> results / rejects.
"""
import argparse
import json
import logging
import sys
from datetime import datetime, timezone

import pandas as pd

from ai.core.task import RUNS_DIR, Task, list_tasks, load_task

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

SCHEMA_DTYPES = {'number': 'float64', 'integer': 'Int64', 'boolean': 'boolean', 'string': 'string'}


# ---------- input ----------

def load_rows(task: Task, limit: int | None) -> list[dict]:
    """Runs the task's input_sql on Athena (with LIMIT when given) and returns the rows as dicts."""
    from ai.core import athena_io
    sql = task.input_sql if not limit else f'SELECT * FROM (\n{task.input_sql}\n) LIMIT {int(limit)}'
    rows = athena_io.read_sql(sql).to_dict('records')
    logging.info(f'Read {len(rows)} input rows')
    return rows


def prepare(task: Task, rows: list[dict]) -> list[dict]:
    """Makes one item per row: a request id, the key column values and the rendered user message."""
    missing = [k for k in task.key_columns if rows and k not in rows[0]]
    if missing:
        raise KeyError(f'input_sql must return the key columns {missing}')
    return [{'custom_id': f'r{i:06d}', 'keys': {k: row[k] for k in task.key_columns},
             'user_message': task.render(row)} for i, row in enumerate(rows)]


def print_estimate(task: Task, items: list[dict]) -> None:
    """Prints the number of calls and a rough input token count (~4 characters per token)."""
    chars = sum(len(task.system_prompt) + len(it['user_message']) for it in items)
    print(f'{len(items)} calls, ~{chars // 4:,} input tokens before caching; '
          f'output + thinking come on top (max_tokens={task.max_tokens} per call)')


# ---------- output ----------

def split_results(task: Task, items: list[dict], outputs: dict, run_id: str) -> tuple[list[dict], list[dict]]:
    """Matches outputs {custom_id: (output, error)} to items. Returns (valid records, rejects with their error)."""
    records, rejects = [], []
    now = datetime.now(timezone.utc)
    for item in items:
        output, error = outputs.get(item['custom_id'], (None, 'no result returned'))
        error = error or task.schema_error(output)
        if error:
            rejects.append({'keys': item['keys'], 'error': error, 'output': output})
            continue
        record = {k: None if v is None else str(v) for k, v in item['keys'].items()}
        for field, value in output.items():    # lists / objects are stored as JSON text
            record[field] = json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
        record.update(task_name=task.name, prompt_version=task.prompt_version, model=task.model, run_id=run_id,
                      run_date=now.strftime('%Y-%m-%d'), processed_at=now.strftime('%Y-%m-%d %H:%M:%S'))
        records.append(record)
    return records, rejects


def save(task: Task, run_id: str, records: list[dict], rejects: list[dict], to_s3: bool) -> None:
    """Writes results.parquet and rejects.jsonl to ai/_runs/<task>/<run_id>/, and the Parquet to S3 when to_s3.

    Column types come from output_schema.json, so every file in the S3 folder has the same schema (Athena needs it).
    """
    run_dir = RUNS_DIR / task.name / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    if rejects:
        with open(run_dir / 'rejects.jsonl', 'w', encoding='utf-8') as f:
            f.writelines(json.dumps(r, ensure_ascii=False, default=str) + '\n' for r in rejects)
        logging.warning(f'{len(rejects)} rejected rows -> {run_dir / "rejects.jsonl"}')
    if not records:
        logging.warning('No valid results.')
        return
    df = pd.DataFrame(records)
    for field, spec in task.output_schema['properties'].items():
        df[field] = df[field].astype(SCHEMA_DTYPES.get(spec.get('type'), 'string'))
    df.to_parquet(run_dir / 'results.parquet', index=False)
    logging.info(f'{len(df)} results -> {run_dir / "results.parquet"}')
    if to_s3:
        from ai.core import athena_io
        logging.info('Written to ' + athena_io.write_parquet_s3(df, f'{task.s3_prefix}/{run_id}.parquet'))


# ---------- modes ----------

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
        print(f'[{case["id"]}] ' + ('ERROR ' + error if error else 'FAIL ' + '; '.join(fails) if fails else 'ok'))
        results.append({'id': case['id'], 'passed': not (error or fails), 'fails': fails, 'error': error,
                        'input': case['input'], 'expected': case.get('expected', {}),
                        'expected_contains': case.get('expected_contains', {}), 'output': output})
    passed = sum(r['passed'] for r in results)
    report = {'task': task.name, 'prompt_version': task.prompt_version, 'model': task.model, 'run_id': run_id,
              'passed': f'{passed}/{len(results)}', 'cases': results}
    save_eval(task, run_id, report)
    print(f'\n{task.name} {task.prompt_version}: {passed}/{len(results)} cases passed '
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


def run_sample(task: Task, run_id: str, limit: int, dry_run: bool) -> int:
    """Calls Claude one row at a time on a few Athena rows and saves the results locally only (never to S3)."""
    items = prepare(task, load_rows(task, limit))
    print_estimate(task, items)
    if dry_run:
        print('--- first user message ---\n' + (items[0]['user_message'] if items else '(no rows)'))
        return 0
    from ai.core import llm
    outputs = {it['custom_id']: llm.call_sync(task, it['user_message']) for it in items}
    records, rejects = split_results(task, items, outputs, run_id)
    save(task, run_id, records, rejects, to_s3=False)
    for r in records[:3]:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if not rejects else 1


def run_batch(task: Task, run_id: str, limit: int | None, dry_run: bool, yes: bool) -> int:
    """Sends all rows as one Message Batch, waits for it, then saves the results locally and to S3.

    Before submitting, it saves the batch id and the row keys to state.json: batch results only carry the
    request id, so this file is what links each result back to its row (and what --resume uses).
    """
    if task.name.endswith('_template') and not dry_run:
        print(f'{task.name} is a template: copy the folder to a new task before running a batch.')
        return 2
    items = prepare(task, load_rows(task, limit))
    print_estimate(task, items)
    if dry_run or not items:
        return 0
    if not yes:
        print('Batch mode calls Claude for every row above and writes to S3. Re-run with --yes to start.')
        return 2
    from ai.core import llm
    batch_id = llm.submit_batch(task, [(it['custom_id'], it['user_message']) for it in items])
    state = {'batch_id': batch_id, 'items': [{'custom_id': it['custom_id'], 'keys': it['keys']} for it in items]}
    run_dir = RUNS_DIR / task.name / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / 'state.json').write_text(json.dumps(state, default=str), encoding='utf-8')
    logging.info(f'If this process stops, finish later with: --resume {run_id}')
    return finish_batch(task, run_id, state)


def finish_batch(task: Task, run_id: str, state: dict) -> int:
    """Waits for the batch in state, collects its results and saves them (locally and to S3)."""
    from ai.core import llm
    llm.wait_batch(state['batch_id'])
    outputs = {cid: (out, err) for cid, out, err in llm.batch_results(state['batch_id'])}
    records, rejects = split_results(task, state['items'], outputs, run_id)
    save(task, run_id, records, rejects, to_s3=True)
    return 0 if records else 1


def main() -> int:
    """Parses the command line and runs the chosen mode. Returns the process exit code."""
    p = argparse.ArgumentParser(description='Run an AI enrichment task (ai/<uc>/tasks/<task>).')
    p.add_argument('task', nargs='?', help='<uc>/<task_name>, e.g. uc6_sephora_skincare_reviews/uc6_task_template')
    p.add_argument('--list', action='store_true', help='list available tasks')
    p.add_argument('--mode', choices=['eval', 'sample', 'batch'], default='eval')
    p.add_argument('--limit', type=int, help='max input rows (sample default: 5)')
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
    return run_batch(task, run_id, args.limit, args.dry_run, args.yes)


if __name__ == '__main__':
    sys.exit(main())
