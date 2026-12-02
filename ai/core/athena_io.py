"""Reads task input from Athena (SELECT only) and writes task results to S3 as Parquet."""
import io
import re

import boto3
import pandas as pd
from pyathena import connect
from pyathena.pandas.cursor import PandasCursor

from src import config   # reads .env (AWS keys, ATHENA_*, S3_BUCKET_NAME); never print the values

READ_ONLY = re.compile(r'^\s*(SELECT|WITH)\b', re.IGNORECASE)


def read_sql(sql: str) -> pd.DataFrame:
    """Runs one read-only query (SELECT / WITH) on Athena and returns the rows. Refuses anything else."""
    if not READ_ONLY.match(sql):
        raise ValueError('ai/ may only run SELECT / WITH queries on Athena.')
    conn = connect(
        aws_access_key_id=config.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=config.AWS_SECRET_ACCESS_KEY,
        region_name=config.AWS_REGION,
        s3_staging_dir=config.ATHENA_OUTPUT_LOCATION,
        work_group=config.ATHENA_WORKGROUP,
        cursor_class=PandasCursor,
    )
    try:
        return conn.cursor().execute(sql).as_pandas()
    finally:
        conn.close()


def write_parquet_s3(df: pd.DataFrame, key: str) -> str:
    """Uploads df as one Parquet file to s3://<S3_BUCKET_NAME>/<key> and returns its URI."""
    if not config.S3_BUCKET_NAME:
        raise RuntimeError('S3_BUCKET_NAME is not set in .env')
    buffer = io.BytesIO()
    df.to_parquet(buffer, engine='pyarrow', index=False)
    s3 = boto3.client('s3', aws_access_key_id=config.AWS_ACCESS_KEY_ID,
                      aws_secret_access_key=config.AWS_SECRET_ACCESS_KEY, region_name=config.AWS_REGION)
    s3.put_object(Bucket=config.S3_BUCKET_NAME, Key=key, Body=buffer.getvalue())
    return f's3://{config.S3_BUCKET_NAME}/{key}'
