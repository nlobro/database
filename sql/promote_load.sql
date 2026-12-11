CREATE TEMP TABLE accepted_line ON COMMIT DROP AS
SELECT raw_id, invoice_no, sku, title, country_name, quantity, invoice_at, unit_price,
       customer_no, kind
FROM candidate_line
WHERE NOT duplicate_row AND kind IS NOT NULL;
ANALYZE accepted_line;

INSERT INTO shop.country (name)
SELECT DISTINCT country_name FROM accepted_line ORDER BY country_name
ON CONFLICT (name) DO NOTHING;

INSERT INTO shop.customer (source_customer_id)
SELECT DISTINCT customer_no FROM accepted_line WHERE customer_no IS NOT NULL ORDER BY customer_no
ON CONFLICT (source_customer_id) DO NOTHING;

INSERT INTO shop.product (stock_code, title)
SELECT DISTINCT ON (sku) sku, title FROM accepted_line
ORDER BY sku, (title IS NULL), invoice_at DESC, raw_id DESC
ON CONFLICT (stock_code) DO UPDATE SET title = coalesce(EXCLUDED.title, shop.product.title);

CREATE TEMP TABLE resolved_line ON COMMIT DROP AS
SELECT a.*, co.country_id, coalesce(cu.customer_id, 0) AS customer_key,
       p.product_id
FROM accepted_line a
JOIN shop.country co ON co.name = a.country_name
JOIN shop.product p ON p.stock_code = a.sku
LEFT JOIN shop.customer cu ON cu.source_customer_id = a.customer_no;
ANALYZE resolved_line;

INSERT INTO shop.sale_document (batch_id, invoice_no, invoice_at, country_id, customer_id)
SELECT DISTINCT current_setting('retail.load_batch')::bigint, invoice_no, invoice_at,
       country_id, nullif(customer_key, 0)
FROM resolved_line
ORDER BY invoice_no, invoice_at, country_id, nullif(customer_key, 0);

INSERT INTO shop.sale_line (batch_id, raw_id, document_id, product_id, kind, quantity, unit_price)
SELECT d.batch_id, l.raw_id, d.document_id, l.product_id, l.kind, l.quantity, l.unit_price
FROM resolved_line l
JOIN shop.sale_document d
  ON d.batch_id = current_setting('retail.load_batch')::bigint
 AND d.invoice_no = l.invoice_no AND d.invoice_at = l.invoice_at
 AND d.country_id = l.country_id AND coalesce(d.customer_id, 0) = l.customer_key
ORDER BY l.raw_id;
