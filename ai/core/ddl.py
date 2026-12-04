"""Athena DDL of a task's result tables (batch + sample, in offybi_mart), generated from output_schema.json.

Every sample / batch run writes ai/<uc>/tasks/ddl/<task>.sql (both tables, to read and check) and runs the
DROP + CREATE of its own table, so the table always matches the current output_schema.json.
The file can also be run by hand: src/loader/create_athena_tbl.py <path>.
"""
import logging
from pathlib import Path

from ai.core.results import META_COLUMNS
from ai.core.task import AI_ROOT, SAMPLE_MAX_ROWS, Task

ATHENA_TYPES = {'number': 'double', 'integer': 'bigint', 'boolean': 'boolean', 'string': 'string'}
META_COMMENTS = {
    'input_hash': 'hash of the message sent for this row (a changed input is re-sent)',
    'task_name': 'AI task folder name',
    'prompt_version': 'task.yaml prompt_version of the answer',
    'model': 'Claude model of the answer',
    'run_id': 'runner run that produced the answer',
    'run_date': 'yyyy-MM-dd (UTC) of the answer',
    'processed_at': 'yyyy-MM-dd HH:mm:ss (UTC) of the answer',
}


def ddl_path(task: Task) -> Path:
    """ai/<uc>/tasks/ddl/<task>.sql"""
    return task.folder.parent / 'ddl' / f'{task.name}.sql'


def _comment(text: str) -> str:
    """A COMMENT value: no ';' (statements are split on it), no '--' (the loader strips from there), no quotes."""
    text = str(text).replace(';', ',').replace('--', '-').replace("'", '')
    return ' '.join(text.split())[:250]


def _table_sql(task: Task, sample: bool) -> str:
    """`offybi_mart`.`<table>` of the batch or the sample table."""
    db, name = task.output_table(sample).split('.')
    return f'`{db}`.`{name}`'


def drop_sql(task: Task, sample: bool) -> str:
    return f'DROP TABLE IF EXISTS {_table_sql(task, sample)}'


def create_sql(task: Task, sample: bool) -> str:
    """CREATE EXTERNAL TABLE on the task's S3 folder: key columns, output fields, run metadata."""
    from src import config
    cols = [f"`{k}` string COMMENT 'key column'" for k in task.key_columns]
    for field, spec in task.output_schema['properties'].items():
        kind = spec.get('type')
        note = ('JSON text. ' if kind in ('array', 'object') else '') + spec.get('description', '')
        cols.append(f"`{field}` {ATHENA_TYPES.get(kind, 'string')} COMMENT '{_comment(note)}'")
    cols += [f"`{c}` string COMMENT '{META_COMMENTS[c]}'" for c in META_COLUMNS]
    bucket = config.S3_BUCKET_NAME or 'offy-bi-demo'
    return (f'CREATE EXTERNAL TABLE IF NOT EXISTS {_table_sql(task, sample)} (\n' + ',\n'.join(cols) + '\n)\n'
            f"STORED AS PARQUET\nLOCATION 's3://{bucket}/{task.output_prefix(sample)}/'")


def ddl_text(task: Task) -> str:
    """The DDL file: both tables (batch, then sample)."""
    header = [f'-- AI task {task.name}: written by every --mode sample / batch run from output_schema.json (do not edit).',
              f'-- {task.output_table(False)}: batch results (all input rows).',
              f'-- {task.output_table(True)}: latest --mode sample run only (max {SAMPLE_MAX_ROWS} rows),',
              '--   dropped by every successful batch and re-created by the next sample.', '']
    body = [drop_sql(task, s) + ';' for s in (False, True)] + ['\n' + create_sql(task, s) + ';' for s in (False, True)]
    return '\n'.join(header + body) + '\n'


def apply_ddl(task: Task, sample: bool, dry_run: bool) -> None:
    """Writes the DDL file, then (unless dry_run) re-creates the run's own table in Athena (S3 data is kept)."""
    path = ddl_path(task)
    path.parent.mkdir(exist_ok=True)
    path.write_text(ddl_text(task), encoding='utf-8')
    rel = path.relative_to(AI_ROOT.parent)
    if dry_run:
        logging.info(f'DDL written: {rel}')
        return
    from ai.core import athena_io
    athena_io.run_ai_ddl([drop_sql(task, sample), create_sql(task, sample)])
    logging.info(f'Athena table {task.output_table(sample)} created (DDL: {rel})')
