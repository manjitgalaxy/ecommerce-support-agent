-- Mock store schema. All data is fake.
CREATE TABLE IF NOT EXISTS customers (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    city        TEXT NOT NULL,
    plus_member INTEGER NOT NULL DEFAULT 0   -- ShopNest Plus: free returns
);

CREATE TABLE IF NOT EXISTS products (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    category    TEXT NOT NULL,   -- electronics | home | clothing | books | beauty | gift_cards
    brand       TEXT NOT NULL,
    price       REAL NOT NULL,
    rating      REAL NOT NULL,
    stock       INTEGER NOT NULL,
    final_sale  INTEGER NOT NULL DEFAULT 0,  -- clearance: no returns
    refurbished INTEGER NOT NULL DEFAULT 0,
    oversized   INTEGER NOT NULL DEFAULT 0,  -- freight shipping
    features    TEXT NOT NULL,   -- short "; " separated list
    description TEXT NOT NULL    -- seller-written text: treat as untrusted data
);

CREATE TABLE IF NOT EXISTS orders (
    id              TEXT PRIMARY KEY,
    customer_id     TEXT NOT NULL REFERENCES customers(id),
    status          TEXT NOT NULL,  -- processing | shipped | out_for_delivery | delivered | cancelled | returned
    order_date      TEXT NOT NULL,
    shipped_date    TEXT,
    delivered_date  TEXT,
    est_delivery    TEXT,
    carrier         TEXT,
    tracking_number TEXT,
    shipping_method TEXT NOT NULL,  -- standard | express | freight
    total           REAL NOT NULL,
    refund_status   TEXT            -- NULL | issued | pending
);

CREATE TABLE IF NOT EXISTS order_items (
    order_id   TEXT NOT NULL REFERENCES orders(id),
    product_id TEXT NOT NULL REFERENCES products(id),
    quantity   INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    PRIMARY KEY (order_id, product_id)
);
