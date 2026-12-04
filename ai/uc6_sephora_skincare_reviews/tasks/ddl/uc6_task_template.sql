-- AI task uc6_task_template: written by every --mode sample / batch run from output_schema.json (do not edit).
-- offybi_mart.uc6_sph_ai_template: batch results (all input rows).
-- offybi_mart.uc6_sph_ai_template_sample: latest --mode sample run only (max 100 rows),
--   dropped by every successful batch and re-created by the next sample.

DROP TABLE IF EXISTS `offybi_mart`.`uc6_sph_ai_template`;
DROP TABLE IF EXISTS `offybi_mart`.`uc6_sph_ai_template_sample`;

CREATE EXTERNAL TABLE IF NOT EXISTS `offybi_mart`.`uc6_sph_ai_template` (
`product_id` string COMMENT 'key column',
`benefit_claims` string COMMENT 'JSON text. Skin concerns the product claims to treat. From the Good for tags when there are any, otherwise inferred from name and ingredients (see claim_source).',
`claim_source` string COMMENT 'highlights = from Good for tags, inferred = no Good for tag, guessed from name and ingredients, none = nothing could be inferred (benefit_claims is empty).',
`best_for_skin_types` string COMMENT 'JSON text. Skin types from highlights tags starting with Best for (e.g. Best for Oily, Combo, Normal Skin). Same values as uc6_fact_sph_reviews.skin_type. Empty list when there is no such tag.',
`best_for_other` string COMMENT 'JSON text. Other Best for characteristics that are not a skin type (e.g. sensitive skin, mature skin), lower case. Empty list when none.',
`input_hash` string COMMENT 'hash of the message sent for this row (a changed input is re-sent)',
`task_name` string COMMENT 'AI task folder name',
`prompt_version` string COMMENT 'task.yaml prompt_version of the answer',
`model` string COMMENT 'Claude model of the answer',
`run_id` string COMMENT 'runner run that produced the answer',
`run_date` string COMMENT 'yyyy-MM-dd (UTC) of the answer',
`processed_at` string COMMENT 'yyyy-MM-dd HH:mm:ss (UTC) of the answer'
)
STORED AS PARQUET
LOCATION 's3://offy-bi-demo/data/offybi/sephora_skincare_reviews/ai/uc6_task_template/';

CREATE EXTERNAL TABLE IF NOT EXISTS `offybi_mart`.`uc6_sph_ai_template_sample` (
`product_id` string COMMENT 'key column',
`benefit_claims` string COMMENT 'JSON text. Skin concerns the product claims to treat. From the Good for tags when there are any, otherwise inferred from name and ingredients (see claim_source).',
`claim_source` string COMMENT 'highlights = from Good for tags, inferred = no Good for tag, guessed from name and ingredients, none = nothing could be inferred (benefit_claims is empty).',
`best_for_skin_types` string COMMENT 'JSON text. Skin types from highlights tags starting with Best for (e.g. Best for Oily, Combo, Normal Skin). Same values as uc6_fact_sph_reviews.skin_type. Empty list when there is no such tag.',
`best_for_other` string COMMENT 'JSON text. Other Best for characteristics that are not a skin type (e.g. sensitive skin, mature skin), lower case. Empty list when none.',
`input_hash` string COMMENT 'hash of the message sent for this row (a changed input is re-sent)',
`task_name` string COMMENT 'AI task folder name',
`prompt_version` string COMMENT 'task.yaml prompt_version of the answer',
`model` string COMMENT 'Claude model of the answer',
`run_id` string COMMENT 'runner run that produced the answer',
`run_date` string COMMENT 'yyyy-MM-dd (UTC) of the answer',
`processed_at` string COMMENT 'yyyy-MM-dd HH:mm:ss (UTC) of the answer'
)
STORED AS PARQUET
LOCATION 's3://offy-bi-demo/data/offybi/sephora_skincare_reviews/ai/uc6_task_template_sample/';
