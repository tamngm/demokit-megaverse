-- AI task uc6_sph_product_claims: written by every --mode sample / batch run from output_schema.json (do not edit).
-- offybi_mart.uc6_sph_ai_product_claims: batch results (all input rows).
-- offybi_mart.uc6_sph_ai_product_claims_sample: latest --mode sample run only (max 100 rows),
--   dropped by every successful batch and re-created by the next sample.

DROP TABLE IF EXISTS `offybi_mart`.`uc6_sph_ai_product_claims`;
DROP TABLE IF EXISTS `offybi_mart`.`uc6_sph_ai_product_claims_sample`;

CREATE EXTERNAL TABLE IF NOT EXISTS `offybi_mart`.`uc6_sph_ai_product_claims` (
`product_id` string COMMENT 'key column',
`concern_code` string COMMENT 'JSON text. Every claimed concern code, in alphabetical order. Empty list when there is no claim. No duplicates.',
`best_for` string COMMENT 'JSON text. Skin types the product is made for, in the order dry, oily, combination, normal. Empty list when unknown. No duplicates.',
`evidence` string COMMENT 'CONCERN_CODE (claim_source): evidence per claimed code, alphabetical, separated with , . A DRYNESS claim from the moisturizer rule is written DRYNESS (product_type): .... Empty string when there is no claim. Not checked by the eval.',
`input_hash` string COMMENT 'hash of the message sent for this row (a changed input is re-sent)',
`task_name` string COMMENT 'AI task folder name',
`prompt_version` string COMMENT 'task.yaml prompt_version of the answer',
`model` string COMMENT 'Claude model of the answer',
`run_id` string COMMENT 'runner run that produced the answer',
`run_date` string COMMENT 'yyyy-MM-dd (UTC) of the answer',
`processed_at` string COMMENT 'yyyy-MM-dd HH:mm:ss (UTC) of the answer'
)
STORED AS PARQUET
LOCATION 's3://offy-bi-demo/data/offybi/sephora_skincare_reviews/ai/uc6_sph_product_claims/';

CREATE EXTERNAL TABLE IF NOT EXISTS `offybi_mart`.`uc6_sph_ai_product_claims_sample` (
`product_id` string COMMENT 'key column',
`concern_code` string COMMENT 'JSON text. Every claimed concern code, in alphabetical order. Empty list when there is no claim. No duplicates.',
`best_for` string COMMENT 'JSON text. Skin types the product is made for, in the order dry, oily, combination, normal. Empty list when unknown. No duplicates.',
`evidence` string COMMENT 'CONCERN_CODE (claim_source): evidence per claimed code, alphabetical, separated with , . A DRYNESS claim from the moisturizer rule is written DRYNESS (product_type): .... Empty string when there is no claim. Not checked by the eval.',
`input_hash` string COMMENT 'hash of the message sent for this row (a changed input is re-sent)',
`task_name` string COMMENT 'AI task folder name',
`prompt_version` string COMMENT 'task.yaml prompt_version of the answer',
`model` string COMMENT 'Claude model of the answer',
`run_id` string COMMENT 'runner run that produced the answer',
`run_date` string COMMENT 'yyyy-MM-dd (UTC) of the answer',
`processed_at` string COMMENT 'yyyy-MM-dd HH:mm:ss (UTC) of the answer'
)
STORED AS PARQUET
LOCATION 's3://offy-bi-demo/data/offybi/sephora_skincare_reviews/ai/uc6_sph_product_claims_sample/';
