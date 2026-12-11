"""Тесты PostgreSQL на загруженной учебной базе без тестовых строк в витрине."""
from decimal import Decimal
from pathlib import Path
import sys
from uuid import uuid4

import pandas as pd
from psycopg import Error

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from config import ROOT, connect, read_sql
from db_access import export_dashboard, find_customer, save_payment
from run_analytics import analytics_queries

RESULTS = []


def checked(label, value):
    if not value:
        raise AssertionError(label)
    RESULTS.append(f"PASS | {label}")


def one(conn, sql, values=None):
    return conn.execute(sql, values).fetchone()[0]


def denied(conn, label, sqlstate, sql, values=None, role=None):
    try:
        with conn.transaction():
            if role:
                conn.execute(f"SET LOCAL ROLE {role}")
            conn.execute(sql, values)
    except Error as exc:
        checked(f"{label} | {exc.sqlstate} | {exc.diag.message_primary}", exc.sqlstate == sqlstate)
    else:
        raise AssertionError(f"Ожидалась ошибка {sqlstate}: {label}")


def main():
    with connect(autocommit=True) as conn:
        checked("PostgreSQL 17+", int(one(conn, "SHOW server_version_num")) >= 170000)
        checked("10 основных таблиц", one(conn, """
            SELECT count(*) FROM pg_tables WHERE schemaname IN ('etl', 'shop')
        """) == 10)
        checked("PK, FK, UNIQUE, CHECK и NOT NULL присутствуют", one(conn, """
            SELECT (SELECT count(DISTINCT contype) FROM pg_constraint
                    WHERE connamespace IN ('etl'::regnamespace, 'shop'::regnamespace)
                    AND contype IN ('p','f','u','c')) = 4
               AND EXISTS (SELECT FROM information_schema.columns
                           WHERE table_schema = 'shop' AND is_nullable = 'NO')
        """))
        checked("исторические позиции ≥ 1 000 000", one(conn, """
            SELECT count(*) FROM shop.sale_line WHERE raw_id IS NOT NULL
        """) >= 1_000_000)
        checked("три VIEW и одна MATERIALIZED VIEW", one(conn, """
            SELECT count(*) FILTER (WHERE relkind='v') = 3
               AND count(*) FILTER (WHERE relkind='m') = 1
            FROM pg_class WHERE relnamespace = 'shop'::regnamespace
        """))
        checked("четыре роли NOLOGIN", one(conn, """
            SELECT count(*) FROM pg_roles
            WHERE rolname IN ('retail_project_admin','retail_order_manager','retail_support','retail_sales_analyst')
            AND NOT rolcanlogin
        """) == 4)
        for name, (_, sql) in analytics_queries().items():
            checked(f"{name} выполняется и возвращает данные", conn.execute(sql).fetchone() is not None)
        with conn.transaction():
            conn.execute("SET LOCAL ROLE retail_project_admin")
            conn.execute(read_sql("refresh.sql"))
            checked("администратор выполняет REFRESH и читает витрину",
                    one(conn, "SELECT count(*) FROM shop.customer_activity") > 0)
        found = find_customer(conn, 17850)
        checked("параметризованный SELECT находит известного покупателя", found is not None)
        checked("параметризованный SELECT для отсутствующего покупателя", find_customer(conn, -1) is None)
        checked("PL/pgSQL возвращает сегмент из обновлённой витрины",
                one(conn, "SELECT shop.customer_risk(%s)", (found[0],)) == found[-1])
        checked("PL/pgSQL возвращает NO_ACTIVITY для отсутствующего id",
                one(conn, "SELECT shop.customer_risk(-1)") == "NO_ACTIVITY")

        sample_line = conn.execute("""
            SELECT line_id, batch_id, document_id, product_id FROM shop.sale_line
            WHERE kind = 'sale' ORDER BY line_id LIMIT 1
            """).fetchone()
        line_id, batch_id, document_id, product_id = sample_line
        try:
            with conn.transaction():
                insert = """
                    INSERT INTO shop.sale_line (batch_id, document_id, product_id, kind, quantity, unit_price)
                    VALUES (%s, %s, %s, 'sale', %s, 1) RETURNING line_id
                """
                checked("BEFORE INSERT принимает корректную продажу",
                        one(conn, insert, (batch_id, document_id, product_id, 1)) is not None)
                denied(conn, "BEFORE INSERT запрещает отрицательное количество продажи", "23514",
                       insert, (batch_id, document_id, product_id, -1))
                denied(conn, "BEFORE UPDATE запрещает нулевую цену продажи", "23514",
                       "UPDATE shop.sale_line SET unit_price=0 WHERE line_id=%s", (line_id,))
                raise RollbackFixture
        except RollbackFixture:
            pass

        with conn.transaction():
            conn.execute("SET LOCAL ROLE retail_sales_analyst")
            checked("аналитик читает агрегаты",
                    one(conn, "SELECT count(*) FROM shop.sales_dashboard") > 0)
        denied(conn, "аналитик не читает покупателей", "42501",
               "SELECT * FROM shop.customer", role="retail_sales_analyst")
        denied(conn, "аналитик не читает staging", "42501",
               "SELECT * FROM etl.raw_line LIMIT 1", role="retail_sales_analyst")
        denied(conn, "аналитик не читает внутреннюю материализованную витрину", "42501",
               "SELECT * FROM shop.customer_activity", role="retail_sales_analyst")
        denied(conn, "аналитик не удаляет оплаты", "42501",
               "DELETE FROM shop.payment", role="retail_sales_analyst")
        with conn.transaction():
            conn.execute("SET LOCAL ROLE retail_support")
            checked("поддержка читает ограниченное представление",
                    one(conn, "SELECT document_id FROM shop.support_invoices LIMIT 1") is not None)
        denied(conn, "поддержка не читает исходные оплаты", "42501",
               "SELECT reference FROM shop.payment", role="retail_support")

        reference = f"test-{uuid4()}"
        with conn.transaction():
            conn.execute("SET LOCAL ROLE retail_order_manager")
            payment_id = save_payment(conn, document_id, reference, Decimal("1.00"))
        try:
            checked("успешная транзакция INSERT видна после COMMIT",
                    one(conn, "SELECT status FROM shop.payment WHERE payment_id=%s", (payment_id,)) == "pending")
            with conn.transaction():
                conn.execute("SET LOCAL ROLE retail_order_manager")
                conn.execute("UPDATE shop.payment SET status='captured' WHERE payment_id=%s", (payment_id,))
                checked("менеджер может менять статус",
                        one(conn, "SELECT status FROM shop.payment WHERE payment_id=%s", (payment_id,)) == "captured")
            denied(conn, "менеджер не может менять сумму", "42501",
                   "UPDATE shop.payment SET amount=2 WHERE payment_id=%s", (payment_id,),
                   role="retail_order_manager")
            denied(conn, "менеджер не читает аудит", "42501",
                   "SELECT * FROM shop.audit_log LIMIT 1", role="retail_order_manager")
        finally:
            with conn.transaction():
                conn.execute("SET LOCAL ROLE retail_order_manager")
                conn.execute("DELETE FROM shop.payment WHERE payment_id=%s", (payment_id,))
        checked("менеджер может удалить учебную оплату",
                one(conn, "SELECT count(*) FROM shop.payment WHERE payment_id=%s", (payment_id,)) == 0)

        failed_reference = f"rollback-{uuid4()}"
        try:
            save_payment(conn, document_id, failed_reference, Decimal("1.00"), verify_rollback=True)
        except Error as exc:
            checked("ошибка второй операции приводит к ROLLBACK", exc.sqlstate == "23514")
        else:
            raise AssertionError("Ожидался отказ CHECK при неверном статусе")
        checked("откаченная запись отсутствует", one(conn, """
            SELECT count(*) FROM shop.payment WHERE reference=%s
        """, (failed_reference,)) == 0)

        audits = conn.execute("""
            SELECT operation, active_role, old_data, new_data, actor_login, happened_at
            FROM shop.audit_log
            WHERE table_name='shop.payment'
              AND coalesce(new_data,old_data)->>'payment_id'=%s
            ORDER BY event_id
            """, (str(payment_id),)).fetchall()
        checked("аудит INSERT, UPDATE и DELETE под ролью менеджера",
                [a[0] for a in audits] == ["INSERT", "UPDATE", "DELETE"]
                and all(a[1] == "retail_order_manager" for a in audits))
        checked("аудит фиксирует время и пользователя и исключает платежную ссылку",
                all("reference" not in (a[2] or {}) and "reference" not in (a[3] or {})
                    and a[4] and a[5] for a in audits))
        checked("аудит корректно сохраняет старый и новый статусы",
                audits[1][2]["status"] == "pending" and audits[1][3]["status"] == "captured")
        checked("аудит покупателей не содержит исходный идентификатор",
                one(conn, """
                    SELECT count(*) > 0 AND bool_and(NOT (new_data ? 'source_customer_id'))
                    FROM shop.audit_log WHERE table_name='shop.customer' AND operation='INSERT'
                """))
        for event in audits:
            RESULTS.append(f"EVIDENCE | audit {event[0]} | {event[1]} | {event[2]} -> {event[3]} | {event[4]} | {event[5]}")

        path = ROOT / "tests" / f"temporary-{uuid4()}.csv"
        try:
            frame = export_dashboard(conn, path)
            reloaded = pd.read_csv(path, encoding="utf-8-sig")
            checked("pandas → CSV → pandas, без идентификаторов покупателей",
                    len(frame) == len(reloaded) > 0 and "customer_id" not in reloaded.columns)
        finally:
            path.unlink(missing_ok=True)

    passing = sum(row.startswith("PASS") for row in RESULTS)
    destination = ROOT / "results" / "checks.txt"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(f"PASS: {passing}\n" + "\n".join(RESULTS) + "\n", encoding="utf-8")
    print(f"PASS: {passing}")


class RollbackFixture(Exception):
    pass


if __name__ == "__main__":
    main()
