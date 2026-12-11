"""Независимая сверка восьми запросов и двух витрин по строкам активной версии."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from config import ROOT, connect
from run_analytics import analytics_queries


CENT = Decimal("0.01")
ZERO = Decimal(0)


def rounded(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Totals:
    gross: Decimal = ZERO
    returned: Decimal = ZERO
    orders: set = field(default_factory=set)

    def add(self, kind, amount, document=None):
        if kind == "sale":
            self.gross += amount
            if document is not None:
                self.orders.add(document)
        else:
            self.returned -= amount

    def risk(self):
        if not self.gross:
            return "NO_SALES"
        if self.returned >= self.gross * Decimal(".15"):
            return "HIGH"
        if self.returned >= self.gross * Decimal(".05"):
            return "MEDIUM"
        return "LOW"


def reference_results(conn):
    version = conn.execute("""
        SELECT batch_id FROM etl.load_batch WHERE completed_at IS NOT NULL
        ORDER BY completed_at DESC, batch_id DESC LIMIT 1
    """).fetchone()[0]
    last_day = conn.execute("""
        SELECT max(invoice_at)::date FROM shop.sale_document WHERE batch_id = %s
    """, (version,)).fetchone()[0]
    first_return_day = last_day - timedelta(days=6)
    last_year, products, months = (defaultdict(Totals) for _ in range(3))
    markets, peak_markets, cohorts, customers = (defaultdict(Totals) for _ in range(4))
    selected_sales = defaultdict(lambda: [0, 0, ZERO])
    selected_checks = defaultdict(Decimal)
    last_returns = defaultdict(lambda: [0, ZERO])

    with conn.cursor(name="check_retail_rows") as cursor:
        cursor.itersize = 10000
        cursor.execute("""
            SELECT l.kind, l.quantity, l.unit_price, d.document_id, d.invoice_at,
                   c.name, p.stock_code, p.title, d.customer_id, u.source_customer_id
            FROM shop.sale_line l
            JOIN shop.sale_document d ON d.document_id = l.document_id
            JOIN shop.country c ON c.country_id = d.country_id
            JOIN shop.product p ON p.product_id = l.product_id
            LEFT JOIN shop.customer u ON u.customer_id = d.customer_id
            WHERE d.batch_id = %s AND l.kind IN ('sale', 'return')
        """, (version,))
        for kind, quantity, price, document, at, country, sku, title, customer, source in cursor:
            amount = quantity * price
            month = date(at.year, at.month, 1)
            day = at.date()
            months[month].add(kind, amount)
            products[sku, title].add(kind, amount)
            markets[country].add(kind, amount, document)
            cohorts[month, country].add(kind, amount, document)
            if customer is not None:
                customers[customer].add(kind, amount, document)
                if at.year == last_day.year:
                    last_year[customer].add(kind, amount)
            if sku in ("85123A", "22423", "47566"):
                row = selected_sales[sku, month]
                row[0 if kind == "sale" else 1] += abs(quantity)
                row[2] += amount
            if kind == "sale":
                if source in (17850, 13047, 12583):
                    selected_checks[source, month, document] += amount
                if date(2011, 11, 17) <= day < date(2011, 11, 19):
                    peak_markets[country].add(kind, amount, document)
            elif day >= first_return_day:
                row = last_returns[sku, title]
                row[0] -= quantity
                row[1] -= amount

    average_parts = defaultdict(list)
    for (source, month, _), amount in selected_checks.items():
        average_parts[source, month].append(amount)
    queries = {
        "Q01": sorted(((customer, x.gross, x.returned, x.gross - x.returned)
                       for customer, x in last_year.items() if x.gross),
                      key=lambda r: (-r[1], r[0]))[:5],
        "Q02": sorted(((*key, x.gross, x.returned, rounded(100 * x.returned / x.gross))
                       for key, x in products.items()
                       if x.gross >= 100 and x.returned > x.gross * Decimal(".20")),
                      key=lambda r: (-r[4], r[0]))[:20],
        "Q03": [(month, x.gross, x.returned, x.gross - x.returned)
                for month, x in sorted(months.items())],
        "Q04": [(*key, *row) for key, row in sorted(selected_sales.items())],
        "Q05": [(*key, len(values), rounded(sum(values) / len(values)))
                for key, values in sorted(average_parts.items())],
        "Q06": sorted(((country, len(x.orders), x.gross) for country, x in peak_markets.items()),
                      key=lambda r: (-r[2], r[0])),
        "Q07": sorted(((country, len(x.orders), x.gross, x.returned, rounded(x.gross / len(x.orders)))
                       for country, x in markets.items() if x.orders), key=lambda r: (-r[2], r[0])),
        "Q08": sorted(((*key, *row) for key, row in last_returns.items()), key=lambda r: (-r[2], r[0]))[:15],
    }
    views = {
        "customer_activity": [
            (customer, len(x.orders), x.gross, x.returned, x.gross - x.returned, x.risk())
            for customer, x in sorted(customers.items())
        ],
        "sales_dashboard": [(*key, len(x.orders), x.gross, x.returned)
                            for key, x in sorted(cohorts.items()) if len(x.orders) >= 10],
    }
    return queries, views


def main():
    results = []
    with connect() as conn:
        expected, views = reference_results(conn)
        statements = [(name, sql, expected[name]) for name, (_, sql) in analytics_queries().items()]
        statements.extend([
            ("customer_activity", "SELECT * FROM shop.customer_activity ORDER BY customer_id",
             views["customer_activity"]),
            ("sales_dashboard", "SELECT * FROM shop.sales_dashboard ORDER BY month, country",
             views["sales_dashboard"]),
        ])
        for name, sql, reference in statements:
            actual = conn.execute(sql).fetchall()
            if actual != reference:
                first = next(((a, b) for a, b in zip(actual, reference) if a != b), None)
                raise AssertionError(f"{name}: SQL={len(actual)}, Python={len(reference)}, отличие={first}")
            result = f"{name}\t{len(reference)} строк, независимый расчёт Decimal\t{len(actual)} строк, все значения и порядок совпали\tPASS"
            results.append(result)
            print(result, flush=True)
    (ROOT / "results" / "review_analytics.tsv").write_text(
        "Проверка\tОжидание\tФакт\tСтатус\n" + "\n".join(results) + "\n", encoding="utf-8-sig"
    )


if __name__ == "__main__":
    main()
