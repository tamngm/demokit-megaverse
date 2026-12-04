"""Task results: Claude outputs -> checked records -> one Parquet file, locally (ai/_runs/) and in S3.

Every results file has the same columns: key columns, output fields (output_schema.json), then META_COLUMNS.
"""
import json
import logging
from datetime import datetime, timezone

import pandas as pd

from ai.core.task import RUNS_DIR, Task

SCHEMA_DTYPES = {'number': 'float64', 'integer': 'Int64', 'boolean': 'boolean', 'string': 'string'}
META_COLUMNS = ['input_hash', 'task_name', 'prompt_version', 'model', 'run_id', 'run_date', 'processed_at']


def result_columns(task: Task) -> list[str]:
    """Column order of a results file: key columns, output fields, then run metadata."""
    return list(task.key_columns) + list(task.output_schema['properties']) + META_COLUMNS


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
        record.update(input_hash=item.get('input_hash'), task_name=task.name, prompt_version=task.prompt_version,
                      model=task.model, run_id=run_id, run_date=now.strftime('%Y-%m-%d'),
                      processed_at=now.strftime('%Y-%m-%d %H:%M:%S'))
        records.append(record)
    return records, rejects


def to_frame(task: Task, records: list[dict]) -> pd.DataFrame:
    """Records as a DataFrame with the column order and types from output_schema.json (Athena needs one schema)."""
    df = pd.DataFrame(records, columns=result_columns(task))
    for field, spec in task.output_schema['properties'].items():
        df[field] = df[field].astype(SCHEMA_DTYPES.get(spec.get('type'), 'string'))
    for col in list(task.key_columns) + META_COLUMNS:
        df[col] = df[col].astype('string')
    return df


def save(task: Task, run_id: str, records: list[dict], rejects: list[dict], target: str | None,
         merge: bool = False) -> int:
    """Writes ai/_runs/<task>/<run_id>/ (results.parquet, rejects.jsonl), then replaces the S3 folder.

    target: None = local only, 'sample' = the sample folder, 'batch' = the batch folder.
    merge: batch only; the new records are added to the results already in S3 (a new answer replaces the old
    one for the same key). Without merge, the folder holds only this run's records.
    Returns the number of result rows written.
    """
    from ai.core import athena_io
    run_dir = RUNS_DIR / task.name / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    if rejects:
        with open(run_dir / 'rejects.jsonl', 'w', encoding='utf-8') as f:
            f.writelines(json.dumps(r, ensure_ascii=False, default=str) + '\n' for r in rejects)
        logging.warning(f'{len(rejects)} rejected rows -> {run_dir / "rejects.jsonl"}')
    df = to_frame(task, records)
    if df.empty:
        logging.warning('No valid results: nothing written.')
        return 0
    if merge and (old := athena_io.read_parquet_s3(task.output_prefix(False))) is not None:
        old = old.reindex(columns=result_columns(task)).astype(df.dtypes.to_dict())
        df = pd.concat([old, df], ignore_index=True).drop_duplicates(task.key_columns, keep='last')
    df.to_parquet(run_dir / 'results.parquet', index=False)
    logging.info(f'{len(df)} results ({len(records)} from this run) -> {run_dir / "results.parquet"}')
    if target:
        sample = target == 'sample'
        uri = athena_io.replace_parquet_s3(df, task.output_prefix(sample), f'{run_id}.parquet')
        logging.info(f'Written to {uri} (table {task.output_table(sample)}); older files in that folder removed')
    return len(df)
