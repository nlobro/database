BEGIN;
CREATE OR REPLACE FUNCTION shop.customer_risk(p_customer_id integer)
RETURNS text LANGUAGE plpgsql STABLE SET search_path = pg_catalog
AS $body$
DECLARE
    band text;
BEGIN
    SELECT return_risk INTO band
    FROM shop.customer_activity WHERE customer_id = p_customer_id;
    RETURN coalesce(band, 'NO_ACTIVITY');
END
$body$;

CREATE OR REPLACE FUNCTION shop.check_sale_line()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog
AS $body$
DECLARE
    invoice_code text;
    merchandise boolean;
BEGIN
    IF NEW.kind = 'adjustment' THEN
        RETURN NEW;
    END IF;
    SELECT invoice_no INTO invoice_code FROM shop.sale_document
    WHERE batch_id = NEW.batch_id AND document_id = NEW.document_id;
    SELECT is_merchandise INTO merchandise FROM shop.product WHERE product_id = NEW.product_id;

    IF NOT coalesce(merchandise, false) OR NEW.unit_price <= 0
       OR (NEW.kind = 'sale' AND (NEW.quantity <= 0 OR invoice_code IS NULL OR invoice_code !~ '^[0-9]+$'))
       OR (NEW.kind = 'return' AND (NEW.quantity >= 0 OR invoice_code IS NULL OR invoice_code !~ '^C[0-9]+$'))
    THEN
        RAISE EXCEPTION 'Invalid retail line: check invoice type, merchandise, quantity sign and positive price'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$body$;

DROP TRIGGER IF EXISTS sale_line_business_rule ON shop.sale_line;
CREATE TRIGGER sale_line_business_rule BEFORE INSERT OR UPDATE ON shop.sale_line
FOR EACH ROW EXECUTE FUNCTION shop.check_sale_line();

-- Снимок содержит только поля, явно указанные в аргументах триггера.
CREATE OR REPLACE FUNCTION shop.write_audit()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $body$
DECLARE
    before_row jsonb;
    after_row jsonb;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        SELECT jsonb_object_agg(key, value) INTO before_row
        FROM jsonb_each(to_jsonb(OLD)) WHERE key = ANY(TG_ARGV);
    END IF;
    IF TG_OP <> 'DELETE' THEN
        SELECT jsonb_object_agg(key, value) INTO after_row
        FROM jsonb_each(to_jsonb(NEW)) WHERE key = ANY(TG_ARGV);
    END IF;
    INSERT INTO shop.audit_log (actor_login, active_role, table_name, operation, old_data, new_data)
    VALUES (session_user, coalesce(nullif(current_setting('role', true), 'none'), session_user::text),
            TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME, TG_OP, before_row, after_row);
    RETURN NULL;
END
$body$;

REVOKE ALL ON FUNCTION shop.write_audit() FROM PUBLIC;

DROP TRIGGER IF EXISTS payment_audit ON shop.payment;
CREATE TRIGGER payment_audit AFTER INSERT OR UPDATE OR DELETE ON shop.payment
FOR EACH ROW EXECUTE FUNCTION shop.write_audit(
    'payment_id', 'document_id', 'amount', 'status', 'recorded_at'
);

DROP TRIGGER IF EXISTS customer_audit ON shop.customer;
CREATE TRIGGER customer_audit AFTER INSERT OR UPDATE OR DELETE ON shop.customer
FOR EACH ROW EXECUTE FUNCTION shop.write_audit('customer_id');

COMMIT;
