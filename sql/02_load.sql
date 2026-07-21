INSERT INTO dim_customer
SELECT
    CAST(ROW_NUMBER() OVER (ORDER BY customer_id) AS INTEGER) AS customer_key,
    customer_id AS source_customer_id,
    first_name,
    last_name,
    NULLIF(phone, 'NULL') AS phone,
    NULLIF(email, 'NULL') AS email,
    street,
    city,
    state,
    zip_code
FROM stg_customers;

INSERT INTO dim_product
SELECT
    CAST(ROW_NUMBER() OVER (ORDER BY p.product_id) AS INTEGER) AS product_key,
    p.product_id AS source_product_id,
    p.product_name,
    b.brand_name,
    c.category_name,
    p.model_year,
    CAST(p.list_price AS DECIMAL(12, 2)) AS current_list_price
FROM stg_products p
JOIN stg_brands b USING (brand_id)
JOIN stg_categories c USING (category_id);

INSERT INTO dim_store
SELECT
    CAST(ROW_NUMBER() OVER (ORDER BY store_id) AS INTEGER) AS store_key,
    store_id AS source_store_id,
    store_name,
    NULLIF(phone, 'NULL') AS phone,
    NULLIF(email, 'NULL') AS email,
    street,
    city,
    state,
    zip_code
FROM stg_stores;

INSERT INTO dim_staff
SELECT
    CAST(ROW_NUMBER() OVER (ORDER BY staff_id) AS INTEGER) AS staff_key,
    staff_id AS source_staff_id,
    first_name,
    last_name,
    NULLIF(email, 'NULL') AS email,
    NULLIF(phone, 'NULL') AS phone,
    CAST(active AS BOOLEAN) AS is_active,
    CAST(NULLIF(CAST(manager_id AS VARCHAR), 'NULL') AS INTEGER) AS manager_source_staff_id
FROM stg_staffs;

INSERT INTO dim_date
WITH date_bounds AS (
    SELECT
        LEAST(
            MIN(CAST(order_date AS DATE)),
            MIN(CAST(required_date AS DATE)),
            MIN(CAST(NULLIF(CAST(shipped_date AS VARCHAR), 'NULL') AS DATE)),
            (SELECT snapshot_date FROM etl_parameters)
        ) AS min_date,
        GREATEST(
            MAX(CAST(order_date AS DATE)),
            MAX(CAST(required_date AS DATE)),
            MAX(CAST(NULLIF(CAST(shipped_date AS VARCHAR), 'NULL') AS DATE)),
            (SELECT snapshot_date FROM etl_parameters)
        ) AS max_date
    FROM stg_orders
), calendar AS (
    SELECT CAST(date_value AS DATE) AS full_date
    FROM date_bounds,
         RANGE(min_date, max_date + INTERVAL 1 DAY, INTERVAL 1 DAY) AS dates(date_value)
)
SELECT
    CAST(STRFTIME(full_date, '%Y%m%d') AS INTEGER) AS date_key,
    full_date,
    CAST(EXTRACT(DAY FROM full_date) AS TINYINT) AS day_of_month,
    CAST(EXTRACT(MONTH FROM full_date) AS TINYINT) AS month_number,
    STRFTIME(full_date, '%B') AS month_name,
    CAST(EXTRACT(QUARTER FROM full_date) AS TINYINT) AS quarter_number,
    CAST(EXTRACT(YEAR FROM full_date) AS SMALLINT) AS year_number,
    CAST(EXTRACT(ISODOW FROM full_date) AS TINYINT) AS day_of_week_number,
    STRFTIME(full_date, '%A') AS day_of_week_name,
    EXTRACT(ISODOW FROM full_date) IN (6, 7) AS is_weekend
FROM calendar;

INSERT INTO fact_sales
SELECT
    o.order_id,
    oi.item_id,
    o.order_status,
    CAST(STRFTIME(CAST(o.order_date AS DATE), '%Y%m%d') AS INTEGER) AS order_date_key,
    CAST(STRFTIME(CAST(o.required_date AS DATE), '%Y%m%d') AS INTEGER) AS required_date_key,
    CASE
        WHEN NULLIF(CAST(o.shipped_date AS VARCHAR), 'NULL') IS NULL THEN NULL
        ELSE CAST(STRFTIME(CAST(o.shipped_date AS DATE), '%Y%m%d') AS INTEGER)
    END AS shipped_date_key,
    dc.customer_key,
    dp.product_key,
    ds.store_key,
    dst.staff_key,
    CAST(oi.quantity AS SMALLINT) AS quantity,
    CAST(oi.list_price AS DECIMAL(12, 2)) AS unit_list_price,
    CAST(oi.discount AS DECIMAL(7, 6)) AS discount_rate,
    CAST(oi.quantity * oi.list_price AS DECIMAL(18, 4)) AS gross_sales,
    CAST(oi.quantity * oi.list_price * oi.discount AS DECIMAL(18, 4)) AS discount_amount,
    CAST(oi.quantity * oi.list_price * (1 - oi.discount) AS DECIMAL(18, 4)) AS net_sales
FROM stg_order_items oi
JOIN stg_orders o USING (order_id)
JOIN dim_customer dc ON dc.source_customer_id = o.customer_id
JOIN dim_product dp ON dp.source_product_id = oi.product_id
JOIN dim_store ds ON ds.source_store_id = o.store_id
JOIN dim_staff dst ON dst.source_staff_id = o.staff_id;

INSERT INTO fact_inventory_snapshot
SELECT
    CAST(STRFTIME(p.snapshot_date, '%Y%m%d') AS INTEGER) AS snapshot_date_key,
    dp.product_key,
    ds.store_key,
    CAST(s.quantity AS INTEGER) AS quantity_on_hand
FROM stg_stocks s
CROSS JOIN etl_parameters p
JOIN dim_product dp ON dp.source_product_id = s.product_id
JOIN dim_store ds ON ds.source_store_id = s.store_id;

