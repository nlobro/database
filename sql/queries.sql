-- Q01 | Какие пять покупателей больше всего потратили за последний год наблюдений?
WITH period AS (
    SELECT date_trunc('year', max(invoice_at)) AS year_start FROM shop.active_document
), totals AS (
    SELECT d.customer_id,
           coalesce(sum(l.quantity * l.unit_price) FILTER (WHERE l.kind = 'sale'), 0) AS gross_gbp,
           coalesce(sum(-(l.quantity * l.unit_price)) FILTER (WHERE l.kind = 'return'), 0) AS return_gbp
    FROM shop.active_document d
    JOIN shop.sale_line l USING (document_id)
    CROSS JOIN period p
    WHERE d.invoice_at >= p.year_start AND d.invoice_at < p.year_start + interval '1 year'
      AND d.customer_id IS NOT NULL AND l.kind IN ('sale', 'return')
    GROUP BY d.customer_id
)
SELECT t.customer_id, t.gross_gbp, t.return_gbp, t.gross_gbp - t.return_gbp AS net_gbp
FROM totals t WHERE t.gross_gbp > 0
ORDER BY t.gross_gbp DESC, t.customer_id LIMIT 5;

-- Q02 | У каких товаров доля возвратов превышает 20% от стоимости продаж?
WITH totals AS (
    SELECT l.product_id,
           coalesce(sum(l.quantity * l.unit_price) FILTER (WHERE l.kind = 'sale'), 0) AS gross_gbp,
           coalesce(sum(-(l.quantity * l.unit_price)) FILTER (WHERE l.kind = 'return'), 0) AS return_gbp
    FROM shop.active_document d
    JOIN shop.sale_line l USING (document_id)
    WHERE l.kind IN ('sale', 'return')
    GROUP BY l.product_id
), rates AS (
    SELECT p.stock_code, p.title, t.gross_gbp, t.return_gbp,
           round(100 * t.return_gbp / nullif(t.gross_gbp, 0), 2) AS return_pct
    FROM totals t JOIN shop.product p USING (product_id)
    WHERE t.gross_gbp >= 100 AND t.return_gbp > t.gross_gbp * 0.20
), ranked AS (
    SELECT *, row_number() OVER (ORDER BY return_pct DESC, stock_code) AS priority
    FROM rates
)
SELECT stock_code, title, gross_gbp, return_gbp, return_pct
FROM ranked WHERE priority <= 20 ORDER BY priority;

-- Q03 | Как менялись продажи и возвраты по месяцам?
SELECT date_trunc('month', d.invoice_at)::date AS month,
       coalesce(sum(l.quantity * l.unit_price) FILTER (WHERE l.kind = 'sale'), 0) AS gross_gbp,
       coalesce(sum(-(l.quantity * l.unit_price)) FILTER (WHERE l.kind = 'return'), 0) AS return_gbp,
       sum(l.quantity * l.unit_price) AS net_gbp
FROM shop.active_document d JOIN shop.sale_line l USING (document_id)
WHERE l.kind IN ('sale', 'return')
GROUP BY 1 ORDER BY 1;

-- Q04 | Как менялись продажи и возвраты по трём артикулам из каталога?
SELECT p.stock_code, date_trunc('month', d.invoice_at)::date AS month,
       coalesce(sum(l.quantity) FILTER (WHERE l.kind = 'sale'), 0) AS units_sold,
       coalesce(-sum(l.quantity) FILTER (WHERE l.kind = 'return'), 0) AS units_returned,
       sum(l.quantity * l.unit_price) AS net_gbp
FROM shop.product p
JOIN shop.sale_line l USING (product_id)
JOIN shop.active_document d USING (document_id)
WHERE p.stock_code IN ('85123A', '22423', '47566') AND l.kind IN ('sale', 'return')
GROUP BY 1, 2 ORDER BY 1, 2;

-- Q05 | Как менялась частота покупок и средний чек выбранных покупателей?
WITH orders AS (
    SELECT c.source_customer_id, d.document_id, date_trunc('month', d.invoice_at)::date AS month,
           sum(l.quantity * l.unit_price) AS gross_gbp
    FROM shop.customer c
    JOIN shop.active_document d USING (customer_id)
    JOIN shop.sale_line l USING (document_id)
    WHERE c.source_customer_id IN (17850, 13047, 12583) AND l.kind = 'sale'
    GROUP BY 1, 2, 3
)
SELECT source_customer_id, month, count(*) AS orders,
       round(avg(gross_gbp), 2) AS average_order_gbp
FROM orders GROUP BY 1, 2 ORDER BY 1, 2;

-- Q06 | Какие рынки лидировали по продажам в коротком окне высокого сезона?
SELECT c.name AS country, count(DISTINCT d.document_id) AS orders,
       sum(l.quantity * l.unit_price) AS gross_gbp
FROM shop.active_document d
JOIN shop.country c USING (country_id)
JOIN shop.sale_line l USING (document_id)
WHERE d.invoice_at >= timestamp '2011-11-17' AND d.invoice_at < timestamp '2011-11-19'
  AND l.kind = 'sale'
GROUP BY 1 ORDER BY gross_gbp DESC, country;

-- Q07 | Какие страны лидируют по продажам, возвратам и среднему чеку за весь период?
-- Сначала одна строка на счёт, затем один итог на страну.
WITH document_totals AS (
    SELECT d.document_id, d.country_id,
           sum(l.quantity * l.unit_price) FILTER (WHERE l.kind = 'sale') AS gross_gbp,
           sum(-(l.quantity * l.unit_price)) FILTER (WHERE l.kind = 'return') AS return_gbp
    FROM shop.active_document d JOIN shop.sale_line l USING (document_id)
    WHERE l.kind IN ('sale', 'return')
    GROUP BY d.document_id, d.country_id
)
SELECT c.name AS country, count(t.gross_gbp) AS orders,
       sum(t.gross_gbp) AS gross_gbp, coalesce(sum(t.return_gbp), 0) AS return_gbp,
       round(avg(t.gross_gbp), 2) AS average_order_gbp
FROM document_totals t JOIN shop.country c USING (country_id)
GROUP BY c.name HAVING count(t.gross_gbp) > 0
ORDER BY gross_gbp DESC, country;

-- Q08 | Какие товары чаще возвращались в последние семь дней наблюдений?
WITH latest AS (
    SELECT date_trunc('day', max(invoice_at)) + interval '1 day' AS until_at FROM shop.active_document
)
SELECT p.stock_code, p.title, -sum(l.quantity) AS units_returned,
       sum(-(l.quantity * l.unit_price)) AS return_gbp
FROM shop.active_document d
JOIN shop.sale_line l USING (document_id)
JOIN shop.product p USING (product_id)
CROSS JOIN latest t
WHERE d.invoice_at >= t.until_at - interval '7 days' AND d.invoice_at < t.until_at
  AND l.kind = 'return'
GROUP BY 1, 2 ORDER BY units_returned DESC, stock_code LIMIT 15;
