CREATE TABLE dim_date (
    date_key INTEGER PRIMARY KEY,
    full_date DATE NOT NULL UNIQUE,
    day_of_month TINYINT NOT NULL,
    month_number TINYINT NOT NULL,
    month_name VARCHAR NOT NULL,
    quarter_number TINYINT NOT NULL,
    year_number SMALLINT NOT NULL,
    day_of_week_number TINYINT NOT NULL,
    day_of_week_name VARCHAR NOT NULL,
    is_weekend BOOLEAN NOT NULL
);

CREATE TABLE dim_customer (
    customer_key INTEGER PRIMARY KEY,
    source_customer_id INTEGER NOT NULL UNIQUE,
    first_name VARCHAR NOT NULL,
    last_name VARCHAR NOT NULL,
    phone VARCHAR,
    email VARCHAR,
    street VARCHAR,
    city VARCHAR,
    state VARCHAR,
    zip_code VARCHAR
);

CREATE TABLE dim_product (
    product_key INTEGER PRIMARY KEY,
    source_product_id INTEGER NOT NULL UNIQUE,
    product_name VARCHAR NOT NULL,
    brand_name VARCHAR NOT NULL,
    category_name VARCHAR NOT NULL,
    model_year SMALLINT NOT NULL,
    current_list_price DECIMAL(12, 2) NOT NULL
);

CREATE TABLE dim_store (
    store_key INTEGER PRIMARY KEY,
    source_store_id INTEGER NOT NULL UNIQUE,
    store_name VARCHAR NOT NULL,
    phone VARCHAR,
    email VARCHAR,
    street VARCHAR,
    city VARCHAR,
    state VARCHAR,
    zip_code VARCHAR
);

CREATE TABLE dim_staff (
    staff_key INTEGER PRIMARY KEY,
    source_staff_id INTEGER NOT NULL UNIQUE,
    first_name VARCHAR NOT NULL,
    last_name VARCHAR NOT NULL,
    email VARCHAR,
    phone VARCHAR,
    is_active BOOLEAN NOT NULL,
    manager_source_staff_id INTEGER
);

CREATE TABLE fact_sales (
    order_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    order_status TINYINT NOT NULL,
    order_date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    required_date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    shipped_date_key INTEGER REFERENCES dim_date(date_key),
    customer_key INTEGER NOT NULL REFERENCES dim_customer(customer_key),
    product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
    store_key INTEGER NOT NULL REFERENCES dim_store(store_key),
    staff_key INTEGER NOT NULL REFERENCES dim_staff(staff_key),
    quantity SMALLINT NOT NULL CHECK (quantity > 0),
    unit_list_price DECIMAL(12, 2) NOT NULL CHECK (unit_list_price >= 0),
    discount_rate DECIMAL(7, 6) NOT NULL CHECK (discount_rate BETWEEN 0 AND 1),
    gross_sales DECIMAL(18, 4) NOT NULL,
    discount_amount DECIMAL(18, 4) NOT NULL,
    net_sales DECIMAL(18, 4) NOT NULL,
    PRIMARY KEY (order_id, item_id)
);

CREATE TABLE fact_inventory_snapshot (
    snapshot_date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
    store_key INTEGER NOT NULL REFERENCES dim_store(store_key),
    quantity_on_hand INTEGER NOT NULL CHECK (quantity_on_hand >= 0),
    PRIMARY KEY (snapshot_date_key, product_key, store_key)
);

