-- Артикул для Q04, связь со счётом для Q05, Q06 и Q08.
CREATE INDEX IF NOT EXISTS sale_line_product_idx ON shop.sale_line (product_id);
CREATE INDEX IF NOT EXISTS sale_line_document_idx ON shop.sale_line (document_id);
-- Покупатель для Q05 и узкий диапазон дат для Q06 и Q08.
CREATE INDEX IF NOT EXISTS sale_document_customer_idx ON shop.sale_document (customer_id);
CREATE INDEX IF NOT EXISTS sale_document_date_idx ON shop.sale_document (invoice_at);
