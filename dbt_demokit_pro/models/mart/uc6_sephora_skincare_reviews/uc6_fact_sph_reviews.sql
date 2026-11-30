-- Grain: one row per review (review_key = author_id + product_id + submission_time).
-- Exact duplicate rows are removed. Reviewer profile is kept as it was at review time.
-- product_id joins to uc6_dim_sph_product_info.product_id.

-- reviews: source rows without exact duplicates
WITH reviews AS (
    SELECT DISTINCT * FROM {{ source('uc6_sephora_skincare_reviews', 'uc6_sph_skincare_reviews') }}
)
-- exr: EUR per 1 USD
, exr AS (
    SELECT max(eur_per_unit) AS eur_per_usd
    FROM {{ ref('ref_exchange_rates') }}
    WHERE upper(trim(currency_code)) = 'USD'
)
SELECT
    {{ hash_key('r.author_id', 'r.product_id', 'r.submission_time') }} AS review_key,
    NULLIF(trim(r.author_id), '')                     AS author_id,
    lower(trim(r.product_id))                         AS product_id,
    r.submission_time                                 AS review_date,
    date_trunc('month', r.submission_time)            AS review_month,
    r.rating,
    CAST(r.is_recommended AS integer)                 AS is_recommended,
    r.helpfulness,
    r.total_feedback_count,
    r.total_pos_feedback_count,
    r.total_neg_feedback_count,
    NULLIF(trim(r.review_title), '')                  AS review_title,
    NULLIF(trim(r.review_text), '')                   AS review_text,
    length(NULLIF(trim(r.review_text), ''))           AS review_length,
    NULLIF(trim(r.skin_tone), '')                     AS skin_tone,
    NULLIF(trim(r.skin_type), '')                     AS skin_type,
    NULLIF(trim(r.eye_color), '')                     AS eye_color,
    NULLIF(trim(r.hair_color), '')                    AS hair_color,
    r.price_usd,
    round(r.price_usd * exr.eur_per_usd, 2)           AS price_eur
FROM reviews r
CROSS JOIN exr