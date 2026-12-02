# src/config.py
import os
from dotenv import load_dotenv
from pathlib import Path

# 1. LOAD THE SECRETS (Do this once at the top)
load_dotenv(override=True) 

# 2. GET THE VARIABLES
# os.getenv looks in the memory where load_dotenv put them
# Find and load the .env file
# load_dotenv()

# Assign variables
AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID')
AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY')
AWS_REGION = os.getenv('AWS_REGION')
ATHENA_DATABASE = os.getenv('ATHENA_DATABASE')
ATHENA_OUTPUT_LOCATION = os.getenv('ATHENA_OUTPUT_LOCATION')
ATHENA_WORKGROUP = os.getenv('ATHENA_WORKGROUP')

S3_BUCKET_NAME = os.getenv('S3_BUCKET_NAME')
S3_BUCKET_PRODUCT_REVIEW_PATH = os.getenv('S3_BUCKET_PRODUCT_REVIEW_PATH')

MS_TENANT_ID = os.getenv('MS_TENANT_ID')
MS_CLIENT_ID = os.getenv('MS_CLIENT_ID')
MS_CLIENT_SECRET = os.getenv('MS_CLIENT_SECRET')     # only for --mode app
SP_SITE_URL = os.getenv('SP_SITE_URL')               # e.g. https://<tenant>.sharepoint.com/sites/<site>

ANTHROPIC_API_KEY = os.getenv('ANTHROPIC_API_KEY')   # Claude API for ai/ tasks; the anthropic SDK reads it from the environment

MASKING_KEY = os.getenv('MASKING_KEY')              # secret for src/tool/mask_dataset.py; same key = same masked values
