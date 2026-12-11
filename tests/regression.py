"""Регрессии аналитики и аудита. Изменения каждого сценария откатываются."""
import argparse
from decimal import Decimal
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from config import ROOT, connect, read_sql
from run_analytics import analytics_queries


def check_audit(conn, queries):
    conn.execute("ALTER TABLE shop.payment ADD COLUMN review_private_note text")
    payment = conn.execute("""
        INSERT INTO shop.payment(document_id, reference, amount, status, review_private_note)
        VALUES ((SELECT min(document_id) FROM shop.sale_document),
                %s, 1, 'pending', 'test marker') RETURNING payment_id
    """, (str(uuid4()),)).fetchone()[0]
    row = conn.execute("""
        SELECT new_data ? 'review_private_note' FROM shop.audit_log
        WHERE table_name='shop.payment' AND new_data->>'payment_id'=%s
    """, (str(payment),)).fetchone()
    assert row == (False,), row


def check_quantity(conn, queries):
    row = conn.execute("""
        UPDATE shop.sale_line SET quantity = -2147483648 WHERE line_id = (
            SELECT l.line_id FROM shop.sale_line l JOIN shop.active_document d USING (document_id)
            WHERE l.kind = 'return' AND d.invoice_at >= timestamp '2011-12-04'
            ORDER BY l.line_id LIMIT 1
        ) RETURNING line_id
    """).fetchone()
    assert row is not None
    returns = conn.execute(queries["Q08"][1]).fetchall()
    assert returns[0][2] >= 2147483648, returns[0]
    conn.execute(read_sql("refresh.sql"))


def check_month(conn, queries):
    batch, country, product = conn.execute("""
        SELECT d.batch_id, d.country_id, l.product_id
        FROM shop.active_document d JOIN shop.sale_line l USING (document_id)
        WHERE l.kind='return' ORDER BY l.line_id LIMIT 1
    """).fetchone()
    doc = conn.execute("""
        INSERT INTO shop.sale_document(batch_id, invoice_no, invoice_at, country_id)
        VALUES (%s,'C9990080',timestamp '2012-01-03',%s) RETURNING document_id
    """, (batch, country)).fetchone()[0]
    conn.execute("""
        INSERT INTO shop.sale_line(batch_id, document_id, product_id, kind, quantity, unit_price)
        VALUES (%s,%s,%s,'return',-1,10)
    """, (batch, doc, product))
    result = conn.execute(queries["Q03"][1]).fetchall()[-1][1:]
    assert result == (Decimal("0"), Decimal("10"), Decimal("-10")), result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-database", required=True, help="имя выделенной тестовой базы")
    args = parser.parse_args()
    queries = analytics_queries()
    cases = [
        ("аудит исключает неизвестный столбец", check_audit),
        ("Q08 и REFRESH работают при минимальном integer", check_quantity),
        ("Q03 показывает нулевые продажи в месяце одних возвратов", check_month),
    ]
    results = []
    with connect(autocommit=True) as conn:
        if conn.info.dbname != args.test_database:
            parser.error("соединение открыто с другой базой")
        for label, case in cases:
            with conn.transaction(force_rollback=True):
                case(conn, queries)
            results.append(f"PASS | {label}")
    result = "\n".join(results) + "\n"
    (ROOT / "results" / "regression.txt").write_text(result, encoding="utf-8")
    print(result, end="")


if __name__ == "__main__":
    main()
