"""Параметризованный поиск, транзакция оплаты и агрегированная CSV-выгрузка."""
import argparse
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pandas as pd
from psycopg import Error

from config import ROOT, connect

EXPORT_SQL = """
SELECT return_risk, count(*) AS customers, sum(order_count) AS orders,
       round(sum(gross_gbp), 2) AS gross_gbp,
       round(sum(return_gbp), 2) AS return_gbp,
       round(sum(net_gbp), 2) AS net_gbp
FROM shop.customer_activity
GROUP BY return_risk HAVING count(*) >= 10
ORDER BY return_risk
"""


def find_customer(connection, source_customer_id):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT c.customer_id, a.order_count, a.gross_gbp, a.return_gbp, a.net_gbp, a.return_risk
            FROM shop.customer c
            LEFT JOIN shop.customer_activity a USING (customer_id)
            WHERE c.source_customer_id = %s
            """, (source_customer_id,))
        return cursor.fetchone()


def save_payment(connection, document_id, reference, amount, *, verify_rollback=False):
    try:
        with connection.transaction(), connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO shop.payment (document_id, reference, amount, status)
                VALUES (%s, %s, %s, 'pending') RETURNING payment_id
                """, (document_id, reference, amount))
            payment_id = cursor.fetchone()[0]
            if verify_rollback:
                cursor.execute("UPDATE shop.payment SET status = 'invalid_demo' WHERE payment_id = %s",
                               (payment_id,))
            return payment_id
    except Error as exc:
        print(f"Транзакция оплаты отменена, SQLSTATE {exc.sqlstate}.")
        raise


def export_dashboard(connection, destination):
    with connection.cursor() as cursor:
        cursor.execute(EXPORT_SQL)
        frame = pd.DataFrame.from_records(cursor.fetchall(),
                                          columns=[column.name for column in cursor.description])
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(destination, index=False, encoding="utf-8-sig")
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    customer = commands.add_parser("customer")
    customer.add_argument("source_customer_id", type=int)
    export = commands.add_parser("export")
    export.add_argument("--out", type=Path, default=ROOT / "exports" / "sales_dashboard.csv")
    payment = commands.add_parser("demo-payment")
    payment.add_argument("document_id", type=int)
    payment.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    with connect(autocommit=True) as connection:
        if args.command == "customer":
            print(find_customer(connection, args.source_customer_id))
        elif args.command == "export":
            frame = export_dashboard(connection, args.out)
            print(f"Выгружено групп: {len(frame)}. Файл: {args.out}")
        else:
            payment_id = save_payment(connection, args.document_id, f"demo-{uuid4()}",
                                      Decimal("1.00"), verify_rollback=args.rollback)
            print(f"Записана учебная оплата {payment_id}")


if __name__ == "__main__":
    main()
