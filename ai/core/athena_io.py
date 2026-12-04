"""Reads task input from Athena (SELECT only) and writes task results to S3 as Parquet."""
import io
import re

import boto3
import pandas as pd
from pyathena import connect
from pyathena.pandas.cursor import PandasCursor

from src import config   # reads .env (AWS keys, ATHENA_*, S3_BUCKET_NAME); never print the values

READ_ONLY = re.compile(r'^\s*(SELECT|WITH)\b', re.IGNORECASE)
# the only DDL ai/ may run: drop / create of an AI result table in offybi_mart
AI_DDL = re.compile(r'^(DROP TABLE IF EXISTS|CREATE EXTERNAL TABLE IF NOT EXISTS) `offybi_mart`\.`\w+_ai_\w+`(\s|$)')


def _connect():
    """Athena connection from .env (or the environment, e.g. GitHub Actions secrets)."""
    return connect(
        aws_access_key_id=config.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=config.AWS_SECRET_ACCESS_KEY,
        region_name=config.AWS_REGION,
        s3_staging_dir=config.ATHENA_OUTPUT_LOCATION,
        work_group=config.ATHENA_WORKGROUP,
        cursor_class=PandasCursor,
    )


def read_sql(sql: str) -> pd.DataFrame:
    """Runs one read-only query (SELECT / WITH) on Athena and returns the rows. Refuses anything else."""
    if not READ_ONLY.match(sql):
        raise ValueError('ai/ may only run SELECT / WITH queries on Athena.')
    conn = _connect()
    try:
        return conn.cursor().execute(sql).as_pandas()
    finally:
        conn.close()


def run_ai_ddl(statements: list[str]) -> None:
    """Runs DROP / CREATE statements of AI result tables (offybi_mart.*_ai_*), in order. Refuses anything else.

    DROP TABLE removes the table definition only: the S3 files are kept.
    """
    bad = [s[:60] for s in statements if not AI_DDL.match(s.strip()) or ';' in s]   # one statement each
    if bad:
        raise ValueError(f'ai/ may only drop / create offybi_mart.*_ai_* tables, not: {bad}')
    conn = _connect()
    try:
        for sql in statements:
            conn.cursor().execute(sql.strip())
    finally:
        conn.close()


def _s3():
    """S3 client and bucket name from .env (or the environment, e.g. GitHub Actions secrets)."""
    if not config.S3_BUCKET_NAME:
        raise RuntimeError('S3_BUCKET_NAME is not set in .env')
    client = boto3.client('s3', aws_access_key_id=config.AWS_ACCESS_KEY_ID,
                          aws_secret_access_key=config.AWS_SECRET_ACCESS_KEY, region_name=config.AWS_REGION)
    return client, config.S3_BUCKET_NAME


def _check_ai_prefix(prefix: str) -> str:
    """Returns '<prefix>/'. Refuses any folder that is not an AI task folder, so nothing else can be deleted."""
    prefix = prefix.strip('/')
    if '/ai/' not in f'/{prefix}' or prefix.endswith('/ai'):
        raise ValueError(f'Not an AI task folder: {prefix!r} (expected data/offybi/<dataset>/ai/<task>)')
    return prefix + '/'


def _list_keys(s3, bucket: str, folder: str) -> list[str]:
    """Every object key directly or deeper under folder (which ends with '/')."""
    keys = []
    for page in s3.get_paginator('list_objects_v2').paginate(Bucket=bucket, Prefix=folder):
        keys += [obj['Key'] for obj in page.get('Contents', [])]
    return keys


def read_parquet_s3(prefix: str) -> pd.DataFrame | None:
    """Reads every Parquet file in an AI task folder into one DataFrame. None when the folder is empty."""
    s3, bucket = _s3()
    folder = _check_ai_prefix(prefix)
    frames = [pd.read_parquet(io.BytesIO(s3.get_object(Bucket=bucket, Key=key)['Body'].read()))
              for key in _list_keys(s3, bucket, folder) if key.endswith('.parquet')]
    return pd.concat(frames, ignore_index=True) if frames else None


def replace_parquet_s3(df: pd.DataFrame, prefix: str, file_name: str) -> str:
    """Writes df as <prefix>/<file_name> and then deletes every other file in that folder (replace mode).

    The new file is uploaded first, so a failed upload leaves the previous results in place. Only AI task
    folders (.../ai/<task>[_sample]) are accepted. Returns the new file's URI.
    """
    s3, bucket = _s3()
    folder = _check_ai_prefix(prefix)
    key = folder + file_name
    buffer = io.BytesIO()
    df.to_parquet(buffer, engine='pyarrow', index=False)
    s3.put_object(Bucket=bucket, Key=key, Body=buffer.getvalue())
    _delete_keys(s3, bucket, [k for k in _list_keys(s3, bucket, folder) if k != key])
    return f's3://{bucket}/{key}'


def delete_folder_s3(prefix: str) -> int:
    """Deletes every file in an AI task folder. Returns the number of files deleted."""
    s3, bucket = _s3()
    keys = _list_keys(s3, bucket, _check_ai_prefix(prefix))
    _delete_keys(s3, bucket, keys)
    return len(keys)


def _delete_keys(s3, bucket: str, keys: list[str]) -> None:
    """Deletes the given keys (delete_objects takes at most 1000 keys per call)."""
    for i in range(0, len(keys), 1000):
        s3.delete_objects(Bucket=bucket, Delete={'Objects': [{'Key': k} for k in keys[i:i + 1000]], 'Quiet': True})
