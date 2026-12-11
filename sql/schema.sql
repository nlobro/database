BEGIN;
CREATE SCHEMA IF NOT EXISTS etl;
CREATE SCHEMA IF NOT EXISTS shop;

CREATE TABLE IF NOT EXISTS etl.load_batch (
    batch_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_name text NOT NULL,
    content_sha256 text NOT NULL UNIQUE CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    completed_at timestamptz,
    sheet_counts jsonb NOT NULL DEFAULT '{}'::jsonb,
    quality_counts jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS etl.raw_line (
    raw_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL REFERENCES etl.load_batch,
    sheet_no smallint NOT NULL CHECK (sheet_no > 0),
    excel_row integer NOT NULL CHECK (excel_row >= 2),
    invoice text,
    stock_code text,
    description text,
    quantity_text text,
    invoice_date_text text,
    price_text text,
    customer_id_text text,
    country text,
    UNIQUE (batch_id, sheet_no, excel_row),
    UNIQUE (batch_id, raw_id)
);

CREATE TABLE IF NOT EXISTS shop.country (
    country_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (btrim(name) <> '')
);

CREATE TABLE IF NOT EXISTS shop.customer (
    customer_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_customer_id integer NOT NULL UNIQUE CHECK (source_customer_id > 0)
);

CREATE TABLE IF NOT EXISTS shop.product (
    product_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    stock_code text NOT NULL UNIQUE CHECK (btrim(stock_code) <> ''),
    title text,
    is_merchandise boolean GENERATED ALWAYS AS (stock_code ~ '^[0-9]{5}[A-Z]*$') STORED NOT NULL
);

CREATE TABLE IF NOT EXISTS shop.line_kind (
    code text PRIMARY KEY CHECK (code IN ('sale', 'return', 'adjustment')),
    description text NOT NULL
);

CREATE TABLE IF NOT EXISTS shop.sale_document (
    document_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL REFERENCES etl.load_batch,
    invoice_no text NOT NULL CHECK (btrim(invoice_no) <> ''),
    invoice_at timestamp NOT NULL,
    country_id integer NOT NULL REFERENCES shop.country,
    customer_id integer REFERENCES shop.customer,
    UNIQUE NULLS NOT DISTINCT (batch_id, invoice_no, invoice_at, country_id, customer_id),
    UNIQUE (batch_id, document_id)
);

CREATE TABLE IF NOT EXISTS shop.sale_line (
    line_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL,
    raw_id bigint UNIQUE,
    document_id bigint NOT NULL,
    product_id integer NOT NULL REFERENCES shop.product,
    kind text NOT NULL REFERENCES shop.line_kind,
    quantity integer NOT NULL CHECK (quantity <> 0),
    unit_price numeric NOT NULL CHECK (
        unit_price BETWEEN 0 AND 99999999.999999 AND scale(unit_price) <= 6
    ),
    FOREIGN KEY (batch_id, raw_id) REFERENCES etl.raw_line (batch_id, raw_id),
    FOREIGN KEY (batch_id, document_id) REFERENCES shop.sale_document (batch_id, document_id)
);

CREATE TABLE IF NOT EXISTS shop.payment (
    payment_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES shop.sale_document,
    reference text NOT NULL UNIQUE CHECK (btrim(reference) <> ''),
    amount numeric(14,2) NOT NULL CHECK (amount > 0 AND amount <> 'NaN'::numeric),
    status text NOT NULL CHECK (status IN ('pending', 'captured', 'voided')),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS shop.audit_log (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_login name NOT NULL,
    active_role text NOT NULL,
    happened_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    table_name text NOT NULL,
    operation text NOT NULL CHECK (operation IN ('INSERT', 'UPDATE', 'DELETE')),
    old_data jsonb,
    new_data jsonb,
    CHECK ((old_data IS NOT NULL) = (operation <> 'INSERT')),
    CHECK ((new_data IS NOT NULL) = (operation <> 'DELETE'))
);

INSERT INTO shop.line_kind (code, description) VALUES
    ('sale', 'Продажа товара с положительной ценой и количеством'),
    ('return', 'Возврат или сторно товара по отменённому счёту UCI'),
    ('adjustment', 'Корректировка, услуга или операция без положительной цены')
ON CONFLICT (code) DO NOTHING;
COMMIT;
