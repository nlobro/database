BEGIN;
DO $body$
DECLARE
    role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['retail_project_admin', 'retail_order_manager',
                                     'retail_support', 'retail_sales_analyst']
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', role_name);
        END IF;
    END LOOP;
END
$body$;

REVOKE ALL ON SCHEMA shop, etl FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA shop, etl FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA shop, etl FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA shop FROM PUBLIC;
GRANT USAGE ON SCHEMA shop, etl TO retail_project_admin;
GRANT USAGE ON SCHEMA shop TO retail_order_manager, retail_support, retail_sales_analyst;
GRANT SELECT ON ALL TABLES IN SCHEMA shop, etl TO retail_project_admin;
GRANT MAINTAIN ON shop.customer_activity TO retail_project_admin;
GRANT EXECUTE ON FUNCTION shop.customer_risk(integer), shop.risk_band(numeric, numeric) TO retail_project_admin;

GRANT SELECT ON shop.sale_document, shop.sale_line, shop.country, shop.product, shop.line_kind, shop.payment
TO retail_order_manager;
GRANT INSERT (document_id, reference, amount, status), UPDATE (status), DELETE ON shop.payment
TO retail_order_manager;
GRANT USAGE ON SEQUENCE shop.payment_payment_id_seq TO retail_order_manager;

GRANT SELECT ON shop.support_invoices TO retail_support;
GRANT SELECT ON shop.sales_dashboard TO retail_sales_analyst;
COMMIT;
