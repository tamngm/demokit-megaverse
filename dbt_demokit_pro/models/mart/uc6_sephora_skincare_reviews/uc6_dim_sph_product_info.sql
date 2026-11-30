-- Grain: one row per product (product_id). All categories, not only skincare.
-- Prices in USD (source) and EUR (ref_exchange_rates).

-- products: source rows without exact duplicates, one row per product_id
WITH products AS (
    SELECT *
    FROM (
        SELECT
            p.*,
            row_number() OVER (PARTITION BY lower(trim(p.product_id)) ORDER BY p.loves_count DESC) AS rn
        FROM (SELECT DISTINCT * FROM {{ source('uc6_sephora_skincare_reviews', 'uc6_sph_product_info') }}) p
        WHERE NULLIF(trim(p.product_id), '') IS NOT NULL
    )
    WHERE rn = 1
)
-- exr: EUR per 1 USD
, exr AS (
    SELECT max(eur_per_unit) AS eur_per_usd
    FROM {{ ref('ref_exchange_rates') }}
    WHERE upper(trim(currency_code)) = 'USD'
)
SELECT
    lower(trim(p.product_id))                         AS product_id,
    NULLIF(trim(p.product_name), '')                  AS product_name,
    p.brand_id,
    NULLIF(trim(p.brand_name), '')                    AS brand_name,
    NULLIF(trim(p.primary_category), '')              AS primary_category,
    NULLIF(trim(p.secondary_category), '')            AS secondary_category,
    NULLIF(trim(p.tertiary_category), '')             AS tertiary_category,
    CASE WHEN lower(trim(p.primary_category)) = 'skincare' THEN 1 ELSE 0 END AS is_skincare,
    NULLIF(trim(p.size), '')                          AS size,
    NULLIF(trim(p.variation_type), '')                AS variation_type,
    NULLIF(trim(p.variation_value), '')               AS variation_value,
    NULLIF(trim(p.variation_desc), '')                AS variation_desc,
    NULLIF(trim(p.ingredients), '')                   AS ingredients,
    NULLIF(trim(p.highlights), '')                    AS highlights,
    p.loves_count,
    p.rating                                          AS avg_rating,
    CAST(p.reviews AS bigint)                         AS review_count,
    p.limited_edition                                 AS is_limited_edition,
    p."new"                                           AS is_new,
    p.online_only                                     AS is_online_only,
    p.out_of_stock                                    AS is_out_of_stock,
    p.sephora_exclusive                               AS is_sephora_exclusive,
    p.child_count,
    p.price_usd,
    p.sale_price_usd,
    p.value_price_usd,
    p.child_min_price                                 AS child_min_price_usd,
    p.child_max_price                                 AS child_max_price_usd,
    CASE WHEN p.sale_price_usd > 0 THEN 1 ELSE 0 END  AS is_on_sale,
    CASE WHEN p.sale_price_usd > 0 AND p.price_usd > 0
         THEN round(1 - p.sale_price_usd / p.price_usd, 4) END AS discount_rate,
    CASE
        WHEN p.price_usd IS NULL THEN NULL
        WHEN p.price_usd < 25  THEN '1. < 25 USD'
        WHEN p.price_usd < 50  THEN '2. 25-50 USD'
        WHEN p.price_usd < 100 THEN '3. 50-100 USD'
        ELSE '4. >= 100 USD'
    END                                               AS price_band,
    round(p.price_usd * exr.eur_per_usd, 2)           AS price_eur,
    round(p.sale_price_usd * exr.eur_per_usd, 2)      AS sale_price_eur
FROM products p
CROSS JOIN exr