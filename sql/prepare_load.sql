-- Параметр текущего пакета задаётся транзакционно загрузчиком.
CREATE TEMP TABLE candidate_line ON COMMIT DROP AS
WITH normalized AS (
    SELECT raw_id, sheet_no, excel_row, invoice, stock_code, description,
           quantity_text, invoice_date_text, price_text, customer_id_text, country,
           nullif(upper(btrim(invoice)), '') AS invoice_no,
           nullif(upper(btrim(stock_code)), '') AS sku,
           nullif(btrim(description), '') AS title,
           nullif(btrim(country), '') AS country_name,
           CASE WHEN pg_input_is_valid(quantity_text, 'integer')
                THEN quantity_text::integer END AS quantity,
           CASE WHEN invoice_date_text ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T'
                     AND pg_input_is_valid(invoice_date_text, 'timestamp')
                THEN invoice_date_text::timestamp END AS invoice_at,
           CASE WHEN pg_input_is_valid(price_text, 'numeric')
                THEN price_text::numeric END AS unit_price,
           CASE WHEN pg_input_is_valid(customer_id_text, 'integer')
                THEN customer_id_text::integer END AS customer_no
    FROM etl.raw_line
    WHERE batch_id = current_setting('retail.load_batch')::bigint
), ranked AS (
    SELECT *,
           row_number() OVER (
               PARTITION BY invoice, stock_code, description, quantity_text,
                            invoice_date_text, price_text, customer_id_text, country
               ORDER BY sheet_no, excel_row
           ) AS duplicate_rank
    FROM normalized
)
SELECT raw_id, invoice_no, sku, title, country_name, quantity, invoice_at, unit_price,
       CASE WHEN customer_no > 0 THEN customer_no END AS customer_no,
       customer_id_text IS NOT NULL AND btrim(customer_id_text) <> ''
           AND (customer_no IS NULL OR customer_no <= 0) AS invalid_customer,
       duplicate_rank > 1 AS duplicate_row,
       invoice_no LIKE 'C%' AS cancelled,
       CASE WHEN invoice_no IS NULL OR sku IS NULL OR country_name IS NULL
                    OR invoice_at IS NULL OR quantity IS NULL OR quantity = 0
                    OR unit_price IS NULL OR unit_price NOT BETWEEN 0 AND 99999999.999999
                    OR scale(unit_price) > 6
                THEN NULL
            WHEN sku ~ '^[0-9]{5}[A-Z]*$' AND unit_price > 0 AND quantity > 0
                    AND invoice_no ~ '^[0-9]+$' THEN 'sale'
            WHEN sku ~ '^[0-9]{5}[A-Z]*$' AND unit_price > 0 AND quantity < 0
                    AND invoice_no ~ '^C[0-9]+$' THEN 'return'
            ELSE 'adjustment' END AS kind
FROM ranked;
ANALYZE candidate_line;
