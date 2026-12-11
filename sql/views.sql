BEGIN;
CREATE OR REPLACE VIEW shop.active_document AS
SELECT *
FROM shop.sale_document
WHERE batch_id = (
    SELECT batch_id FROM etl.load_batch
    WHERE completed_at IS NOT NULL ORDER BY completed_at DESC, batch_id DESC LIMIT 1
);

CREATE OR REPLACE VIEW shop.sales_dashboard AS
SELECT date_trunc('month', d.invoice_at)::date AS month,
       co.name AS country,
       count(DISTINCT d.document_id) FILTER (WHERE l.kind = 'sale') AS order_count,
       coalesce(sum(l.quantity * l.unit_price) FILTER (WHERE l.kind = 'sale'), 0) AS gross_gbp,
       coalesce(sum(-(l.quantity * l.unit_price)) FILTER (WHERE l.kind = 'return'), 0) AS return_gbp
FROM shop.active_document d
JOIN shop.country co USING (country_id)
JOIN shop.sale_line l USING (document_id)
WHERE l.kind IN ('sale', 'return')
GROUP BY 1, 2
HAVING count(DISTINCT d.document_id) FILTER (WHERE l.kind = 'sale') >= 10;

CREATE OR REPLACE VIEW shop.support_invoices AS
SELECT d.document_id, d.invoice_no, d.invoice_at, c.name AS country,
       count(p.payment_id) FILTER (WHERE p.status = 'captured') AS captured_payments
FROM shop.active_document d
JOIN shop.country c USING (country_id)
LEFT JOIN shop.payment p USING (document_id)
GROUP BY d.document_id, d.invoice_no, d.invoice_at, c.name;

CREATE OR REPLACE FUNCTION shop.risk_band(gross numeric, returned numeric)
RETURNS text LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog
AS $body$
    SELECT CASE WHEN gross <= 0 THEN 'NO_SALES'
                WHEN returned >= gross * 0.15 THEN 'HIGH'
                WHEN returned >= gross * 0.05 THEN 'MEDIUM'
                ELSE 'LOW' END
$body$;

CREATE MATERIALIZED VIEW IF NOT EXISTS shop.customer_activity AS
WITH activity AS (
    SELECT d.customer_id,
           count(DISTINCT d.document_id) FILTER (WHERE l.kind = 'sale') AS order_count,
           coalesce(sum(l.quantity * l.unit_price) FILTER (WHERE l.kind = 'sale'), 0) AS gross_gbp,
           coalesce(sum(-(l.quantity * l.unit_price)) FILTER (WHERE l.kind = 'return'), 0) AS return_gbp
    FROM shop.active_document d
    JOIN shop.sale_line l USING (document_id)
    WHERE d.customer_id IS NOT NULL AND l.kind IN ('sale', 'return')
    GROUP BY d.customer_id
)
SELECT *, gross_gbp - return_gbp AS net_gbp, shop.risk_band(gross_gbp, return_gbp) AS return_risk
FROM activity
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS customer_activity_customer_uidx
    ON shop.customer_activity (customer_id);
COMMIT;
