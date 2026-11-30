-- uc6 sephora skincare review: raw tables on the masked Parquet files in
-- s3://offy-bi-demo/data/offybi/sephora_skincare_reviews/<table>/ (one folder per tab of pulse_sku_kb.xlsx).
-- Values are masked (src/tool/mask_dataset.py): codes tokenised, names fake, amounts scaled, dates shifted.
-- Column types match the Parquet files. Run: .venv\Scripts\python.exe src\loader\create_athena_tbl.py uc6_sephora_skincare_reviews.sql


DROP TABLE IF EXISTS `offybi`.`uc6_sph_skincare_reviews`;
DROP TABLE IF EXISTS `offybi`.`uc6_sph_product_info`;



-- ============ skincare_reviews: one row per review, sample of skincare reviews (~50,001 rows) ============
CREATE EXTERNAL TABLE IF NOT EXISTS `offybi`.`uc6_sph_skincare_reviews` (

`author_id` string COMMENT 'Reviewer id',
`rating` bigint COMMENT 'Rating given by reviewer on a scale of 1 to 5',
`is_recommended` double COMMENT 'Indicates if the author recommends the product or not (1-true, 0-false)',
`helpfulness` double COMMENT 'Share of positive feedback: pos / total feedback',
`total_feedback_count` bigint  COMMENT 'Number of feedback votes on the review',
`total_neg_feedback_count` bigint  COMMENT 'Number of neg votes',
`total_pos_feedback_count` bigint  COMMENT 'Number of pos votes',
`submission_time` date  COMMENT 'Review submission date',
`review_text` string COMMENT 'Review body',
`review_title` string COMMENT'Review title',
`skin_tone` string COMMENT 'Reviewer skin tone',
`eye_color` string COMMENT 'Reviewer eye color',
`skin_type` string COMMENT 'Reviewer skin type',
`hair_color` string COMMENT 'Reviewer hair color',
`product_id` string COMMENT 'Product id',
`product_name` string COMMENT 'Product name',
`brand_name` string COMMENT 'Brand name',
`price_usd` double COMMENT 'Product price in USD'

)
STORED AS PARQUET
LOCATION 's3://offy-bi-demo/data/offybi/sephora_skincare_reviews/reviews_skincare/';

-- ============ product_info: one row per product, all categories (8,494 rows) ============

CREATE EXTERNAL TABLE IF NOT EXISTS `offybi`.`uc6_sph_product_info`(

`product_id` string COMMENT 'The unique identifier for the product from the site',
`product_name` string COMMENT 'Product name',
`brand_id` bigint COMMENT 'Brand id',
`brand_name` string COMMENT 'Brand name',
`loves_count` bigint COMMENT 'The number of people who have marked this product as a favorite',
`rating` double COMMENT 'The avg rating of the product based on user reviews',
`reviews` double COMMENT 'The number of user reviews for the product',
`size` string COMMENT 'Product size as printed (e.g. 1.7 oz / 50 mL)',
`variation_type` string COMMENT 'The type of variation parameter for the product (e.g. Size, Color)',
`variation_value` string COMMENT 'The specific value of the variation parameter for the product (e.g. 100 mL, Golden Sand)',
`variation_desc` string COMMENT 'Variation description',
`ingredients` string COMMENT 'Product Ingredient list',
`price_usd` double COMMENT 'Price in USD',
`value_price_usd` double COMMENT 'Value price in USD (gift sets)',
`sale_price_usd` double COMMENT 'Sale price in USD',
`limited_edition` bigint COMMENT '1 = limited edition',
`new` bigint COMMENT '1 = new product',
`online_only` bigint COMMENT '1 = sold online only',
`out_of_stock` bigint COMMENT '1 = out of stock',
`sephora_exclusive` bigint COMMENT 'Indicates whether the product is exclusive to Sephora or not (1 = Sephora exclusive)',
`highlights` string COMMENT 'Product highlight tags',
`primary_category` string COMMENT 'Primary category (Skincare, Makeup ...)',
`secondary_category` string COMMENT 'Secondary category (Moisturizers, Cleansers ...)',
`tertiary_category` string COMMENT 'Third category in the breadcrumb section',
`child_count` bigint COMMENT 'The number of variations of the product available',
`child_max_price` double COMMENT 'The highest price among the variations of the product',
`child_min_price` double COMMENT 'The lowest price among the variations of the product'

)
STORED AS PARQUET
LOCATION 's3://offy-bi-demo/data/offybi/sephora_skincare_reviews/product_info/';