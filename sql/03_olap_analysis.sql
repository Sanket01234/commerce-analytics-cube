-- DuckDB OLAP analysis over the cleaned sales star schema.
-- Every monetary calculation uses the stored net_sales measure.

-- Query 1: Year-to-quarter-to-month drill-down with ROLLUP.
SELECT
    CASE
        WHEN GROUPING(d.year_number) = 1 THEN 'ALL YEARS'
        ELSE CAST(d.year_number AS VARCHAR)
    END AS year,
    CASE
        WHEN GROUPING(d.quarter_number) = 1 THEN 'ALL QUARTERS'
        ELSE 'Q' || CAST(d.quarter_number AS VARCHAR)
    END AS quarter,
    CASE
        WHEN GROUPING(d.month_number) = 1 THEN 'ALL MONTHS'
        ELSE LPAD(CAST(d.month_number AS VARCHAR), 2, '0') || ' - ' ||
             STRFTIME(MAKE_DATE(2000, d.month_number, 1), '%B')
    END AS month,
    CASE
        WHEN GROUPING(d.year_number) = 1 THEN 'Grand total'
        WHEN GROUPING(d.quarter_number) = 1 THEN 'Year total'
        WHEN GROUPING(d.month_number) = 1 THEN 'Quarter total'
        ELSE 'Month detail'
    END AS aggregation_level,
    COUNT(DISTINCT s.order_id) AS order_count,
    SUM(s.quantity) AS units_sold,
    ROUND(SUM(s.net_sales), 2) AS net_sales
FROM fact_sales s
JOIN dim_date d ON d.date_key = s.order_date_key
GROUP BY ROLLUP (d.year_number, d.quarter_number, d.month_number)
ORDER BY
    d.year_number NULLS LAST,
    d.quarter_number NULLS LAST,
    d.month_number NULLS LAST;

-- Query 2: CUBE across product category, store and year.
SELECT
    CASE
        WHEN GROUPING(p.category_name) = 1 THEN 'ALL CATEGORIES'
        ELSE p.category_name
    END AS category,
    CASE
        WHEN GROUPING(st.store_name) = 1 THEN 'ALL STORES'
        ELSE st.store_name
    END AS store,
    CASE
        WHEN GROUPING(d.year_number) = 1 THEN 'ALL YEARS'
        ELSE CAST(d.year_number AS VARCHAR)
    END AS year,
    GROUPING_ID(p.category_name, st.store_name, d.year_number) AS grouping_id,
    SUM(s.quantity) AS units_sold,
    ROUND(SUM(s.net_sales), 2) AS net_sales
FROM fact_sales s
JOIN dim_product p ON p.product_key = s.product_key
JOIN dim_store st ON st.store_key = s.store_key
JOIN dim_date d ON d.date_key = s.order_date_key
GROUP BY CUBE (p.category_name, st.store_name, d.year_number)
ORDER BY grouping_id, category, store, year;

-- Query 3: GROUPING SETS for management views in one scan.
SELECT
    CASE
        WHEN GROUPING(st.store_name) = 0 THEN st.store_name
        ELSE 'ALL STORES'
    END AS store,
    CASE
        WHEN GROUPING(p.brand_name) = 0 THEN p.brand_name
        ELSE 'ALL BRANDS'
    END AS brand,
    CASE
        WHEN GROUPING(p.category_name) = 0 THEN p.category_name
        ELSE 'ALL CATEGORIES'
    END AS category,
    CASE
        WHEN GROUPING(d.year_number) = 0 THEN CAST(d.year_number AS VARCHAR)
        ELSE 'ALL YEARS'
    END AS year,
    GROUPING_ID(st.store_name, p.brand_name, p.category_name, d.year_number) AS grouping_id,
    ROUND(SUM(s.net_sales), 2) AS net_sales
FROM fact_sales s
JOIN dim_store st ON st.store_key = s.store_key
JOIN dim_product p ON p.product_key = s.product_key
JOIN dim_date d ON d.date_key = s.order_date_key
GROUP BY GROUPING SETS (
    (st.store_name, d.year_number),
    (p.category_name, d.year_number),
    (p.brand_name, p.category_name),
    ()
)
ORDER BY grouping_id, store, brand, category, year;

-- Query 4: Top five customers by net purchase amount.
SELECT
    c.source_customer_id AS customer_id,
    c.first_name || ' ' || c.last_name AS customer_name,
    c.city,
    c.state,
    COUNT(DISTINCT s.order_id) AS order_count,
    SUM(s.quantity) AS units_purchased,
    ROUND(SUM(s.net_sales), 2) AS net_purchase_amount
FROM fact_sales s
JOIN dim_customer c ON c.customer_key = s.customer_key
GROUP BY
    c.source_customer_id,
    c.first_name,
    c.last_name,
    c.city,
    c.state
ORDER BY net_purchase_amount DESC, customer_id
LIMIT 5;

-- Query 5: Product-category revenue and share of total sales.
SELECT
    p.category_name,
    COUNT(DISTINCT p.product_key) AS products_sold,
    SUM(s.quantity) AS units_sold,
    ROUND(SUM(s.net_sales), 2) AS net_sales,
    ROUND(
        100.0 * SUM(s.net_sales) / SUM(SUM(s.net_sales)) OVER (),
        2
    ) AS revenue_share_percent
FROM fact_sales s
JOIN dim_product p ON p.product_key = s.product_key
GROUP BY p.category_name
ORDER BY net_sales DESC;

-- Query 6: Best-selling product in each category by revenue.
WITH product_sales AS (
    SELECT
        p.category_name,
        p.source_product_id AS product_id,
        p.product_name,
        SUM(s.quantity) AS units_sold,
        ROUND(SUM(s.net_sales), 2) AS net_sales
    FROM fact_sales s
    JOIN dim_product p ON p.product_key = s.product_key
    GROUP BY p.category_name, p.source_product_id, p.product_name
), ranked_products AS (
    SELECT
        *,
        DENSE_RANK() OVER (
            PARTITION BY category_name
            ORDER BY net_sales DESC
        ) AS revenue_rank
    FROM product_sales
)
SELECT
    category_name,
    product_id,
    product_name,
    units_sold,
    net_sales,
    revenue_rank
FROM ranked_products
WHERE revenue_rank = 1
ORDER BY category_name, product_id;

-- Query 7: Store performance with contribution to company sales.
SELECT
    st.source_store_id AS store_id,
    st.store_name,
    st.city,
    st.state,
    COUNT(DISTINCT s.order_id) AS order_count,
    SUM(s.quantity) AS units_sold,
    ROUND(SUM(s.net_sales), 2) AS net_sales,
    ROUND(
        100.0 * SUM(s.net_sales) / SUM(SUM(s.net_sales)) OVER (),
        2
    ) AS company_revenue_share_percent
FROM fact_sales s
JOIN dim_store st ON st.store_key = s.store_key
GROUP BY st.source_store_id, st.store_name, st.city, st.state
ORDER BY net_sales DESC;

-- Query 8: Staff performance and rank within their sales store.
WITH staff_sales AS (
    SELECT
        st.source_store_id AS store_id,
        st.store_name,
        sf.source_staff_id AS staff_id,
        sf.first_name || ' ' || sf.last_name AS staff_name,
        COUNT(DISTINCT s.order_id) AS order_count,
        SUM(s.quantity) AS units_sold,
        ROUND(SUM(s.net_sales), 2) AS net_sales
    FROM fact_sales s
    JOIN dim_store st ON st.store_key = s.store_key
    JOIN dim_staff sf ON sf.staff_key = s.staff_key
    GROUP BY
        st.source_store_id,
        st.store_name,
        sf.source_staff_id,
        sf.first_name,
        sf.last_name
)
SELECT
    store_id,
    store_name,
    staff_id,
    staff_name,
    order_count,
    units_sold,
    net_sales,
    DENSE_RANK() OVER (
        PARTITION BY store_id
        ORDER BY net_sales DESC
    ) AS store_revenue_rank
FROM staff_sales
ORDER BY store_id, store_revenue_rank, staff_id;
