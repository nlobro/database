"""Пограничные случаи, живые LOGIN-роли и повторный COPY на отдельной БД."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
import sys
from time import monotonic, sleep
from uuid import uuid4
from zipfile import ZipFile

from openpyxl import Workbook
import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from config import ROOT, connect, read_sql
from db_access import save_payment
from load_dataset import EXPECTED_SHEETS, HEADERS, import_archive

RESULTS = []


def check(label, expected, actual):
    RESULTS.append((label, expected, actual, "PASS" if expected == actual else "FAIL"))
    if expected != actual:
        raise AssertionError(f"{label}: ожидалось {expected!r}, получено {actual!r}")


def value(conn, statement, params=None):
    return conn.execute(statement, params).fetchone()[0]


def rejected(conn, label, statement, state="42501", params=None):
    try:
        with conn.transaction():
            conn.execute(statement, params)
    except psycopg.Error as exc:
        check(label, state, exc.sqlstate)
    else:
        check(label, state, "операция разрешена")


def card_matches_catalog(conn):
    actual = {}
    for rel, field, pg_type, required, unique in conn.execute("""
        SELECT n.nspname || '.' || c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
               a.attnotnull,
               EXISTS (
                   SELECT 1 FROM pg_constraint k WHERE k.conrelid=c.oid AND k.contype IN ('p','u')
                   AND k.conkey=ARRAY[a.attnum]
               )
        FROM pg_attribute a
        JOIN pg_class c ON c.oid=a.attrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname IN ('shop','etl') AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
    """):
        actual[rel, field] = (pg_type.replace("timestamp without time zone", "timestamp")
                             .replace("timestamp with time zone", "timestamptz"), required, unique)
    expected = {}
    source = (ROOT / "docs" / "analysis" / "data_map.md").read_text(encoding="utf-8")
    for line in source.splitlines():
        parts = [piece.strip().strip("`") for piece in line.strip("|").split("|")]
        if len(parts) == 8 and parts[1].startswith(("etl.", "shop.")):
            _, rel, field, pg_type, _, required, unique, _ = parts
            expected[rel, field] = (pg_type, required == "Да", unique == "Да")
    delta = {k: (expected.get(k), actual.get(k))
             for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k)}
    check(f"Карта данных: {len(actual)} полей, типы, NOT NULL и отдельные UNIQUE", {}, delta)


def test_boundaries(conn):
    cases = ((0, 12, "NO_SALES"), (100, Decimal("4.99"), "LOW"),
             (100, 5, "MEDIUM"), (100, Decimal("14.99"), "MEDIUM"),
             (100, 15, "HIGH"), (100, 200, "HIGH"), (None, 4, None), (100, None, None))
    for gross, returned, expected in cases:
        check(f"risk_band({gross}, {returned})", expected,
              value(conn, "SELECT shop.risk_band(%s,%s)", (gross, returned)))
    check("customer_risk(NULL)", "NO_ACTIVITY", value(conn, "SELECT shop.customer_risk(NULL)"))
    line_id, quantity = conn.execute("""
        SELECT line_id, quantity FROM shop.sale_line WHERE kind='sale' ORDER BY line_id LIMIT 1
    """).fetchone()
    try:
        with conn.transaction():
            check("корректный UPDATE количества товарной продажи", quantity + 1,
                  value(conn, "UPDATE shop.sale_line SET quantity=quantity+1 WHERE line_id=%s RETURNING quantity",
                        (line_id,)))
            rejected(conn, "возврат с положительным количеством", "UPDATE shop.sale_line SET quantity=1 WHERE line_id="
                     "(SELECT line_id FROM shop.sale_line WHERE kind='return' ORDER BY line_id LIMIT 1)",
                     "23514")
            raise UndoTest
    except UndoTest:
        pass
    check("после отката UPDATE количество сохранено", quantity,
          value(conn, "SELECT quantity FROM shop.sale_line WHERE line_id=%s", (line_id,)))


def normal_login(owner, login, password):
    info = owner.info
    return psycopg.connect(host=info.host, port=info.port, dbname=info.dbname,
                           user=login, password=password, connect_timeout=7, autocommit=True)


def test_roles(owner):
    groups = {
        "analyst": "retail_sales_analyst", "manager": "retail_order_manager",
        "support": "retail_support", "admin": "retail_project_admin", "outsider": None,
    }
    suffix = uuid4().hex[:10]
    logins = {name: f"retail_review_{name}_{suffix}" for name in groups}
    password = token_urlsafe(24)
    owner.execute("SET pg_stat_statements.track = 'none'")
    try:
        with owner.transaction():
            for role, group in groups.items():
                login = sql.Identifier(logins[role])
                owner.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(login, sql.Literal(password)))
                if group:
                    owner.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(group), login))
        for key, login in logins.items():
            with normal_login(owner, login, password) as conn:
                check(f"{key}: фактический LOGIN без SUPERUSER", False,
                      value(conn, "SELECT rolsuper FROM pg_roles WHERE rolname=session_user"))
                if key == "analyst":
                    check("аналитик: агрегаты shop.sales_dashboard доступны", True,
                          value(conn, "SELECT count(*)>0 FROM shop.sales_dashboard"))
                    rejected(conn, "аналитик: исходный идентификатор закрыт",
                             "SELECT source_customer_id FROM shop.customer LIMIT 1")
                    rejected(conn, "аналитик: клиентская витрина закрыта", "SELECT * FROM shop.customer_activity")
                elif key == "support":
                    check("поддержка: представление счёта доступно", True,
                          value(conn, "SELECT count(*)>0 FROM shop.support_invoices"))
                    rejected(conn, "поддержка: платёжная ссылка закрыта", "SELECT reference FROM shop.payment")
                elif key == "admin":
                    conn.execute(read_sql("refresh.sql"))
                    check("администратор: REFRESH и чтение витрины", True,
                          value(conn, "SELECT count(*)>0 FROM shop.customer_activity"))
                    rejected(conn, "администратор: UPDATE оплаты закрыт",
                             "UPDATE shop.payment SET status='voided'")
                elif key == "outsider":
                    rejected(conn, "PUBLIC: нет доступа даже к витрине", "SELECT * FROM shop.sales_dashboard")
                    audit_oid = value(owner, "SELECT 'shop.write_audit()'::regprocedure::oid")
                    check("PUBLIC: нет EXECUTE на SECURITY DEFINER", False,
                          value(conn, "SELECT has_function_privilege(%s::oid, 'EXECUTE')", (audit_oid,)))
                else:
                    test_manager(owner, conn, login)
    finally:
        with owner.transaction():
            for login in logins.values():
                owner.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(login)))


def test_manager(owner, conn, login):
    document_id = value(conn, "SELECT min(document_id) FROM shop.sale_document")
    conn.execute("CREATE TEMP TABLE audit_log (marker integer)")
    payment_id = save_payment(conn, document_id, f"review-{uuid4()}", Decimal("2.35"))
    try:
        check("запись менеджера видна из другого подключения после COMMIT", "pending",
              value(owner, "SELECT status FROM shop.payment WHERE payment_id=%s", (payment_id,)))
        with conn.transaction():
            conn.execute("SET LOCAL ROLE retail_order_manager")
            conn.execute("UPDATE shop.payment SET status='captured' WHERE payment_id=%s", (payment_id,))
        rejected(conn, "менеджер: изменение суммы закрыто",
                 "UPDATE shop.payment SET amount=10 WHERE payment_id=%s", params=(payment_id,))
        rejected(conn, "менеджер: чтение постоянного аудита закрыто", "SELECT * FROM shop.audit_log")
        check("временная таблица с тем же именем не перехватила запись", 0,
              value(conn, "SELECT count(*) FROM pg_temp.audit_log"))
    finally:
        conn.execute("DELETE FROM shop.payment WHERE payment_id=%s", (payment_id,))
    audit = owner.execute("""
        SELECT operation, actor_login, active_role, old_data, new_data
        FROM shop.audit_log WHERE table_name='shop.payment'
        AND coalesce(new_data, old_data)->>'payment_id'=%s ORDER BY event_id
    """, (str(payment_id),)).fetchall()
    check("аудит: последовательность операций", ["INSERT", "UPDATE", "DELETE"], [r[0] for r in audit])
    check("аудит: исходный автор после SET ROLE", [login] * 3, [r[1] for r in audit])
    check("аудит: активная роль после SET LOCAL ROLE", [login, "retail_order_manager", login],
          [r[2] for r in audit])
    expected_keys = {"payment_id", "document_id", "amount", "status", "recorded_at"}
    check("аудит: в JSONB только разрешённые поля",
          True, all(set(row) == expected_keys for record in audit for row in record[3:] if row is not None))
    check("аудит UPDATE: два состояния", ("pending", "captured"), (audit[1][3]["status"], audit[1][4]["status"]))
    failed = f"rollback-{uuid4()}"
    try:
        save_payment(conn, document_id, failed, Decimal("1.00"), verify_rollback=True)
    except psycopg.Error as exc:
        check("ошибка статуса в транзакции настоящего менеджера", "23514", exc.sqlstate)
    else:
        check("ошибка статуса", "23514", "нет ошибки")
    check("после отката отсутствует частичная оплата", 0,
          value(owner, "SELECT count(*) FROM shop.payment WHERE reference=%s", (failed,)))


def counts(conn):
    return conn.execute("""
        SELECT (SELECT count(*) FROM etl.load_batch), (SELECT count(*) FROM etl.raw_line),
               (SELECT count(*) FROM shop.sale_document), (SELECT count(*) FROM shop.sale_line)
    """).fetchone()


def test_loading(conn, archive):
    initial = counts(conn)
    fixture = ROOT / "tests" / f"rollback-input-{uuid4()}.zip"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = EXPECTED_SHEETS[0]
    sheet.append(HEADERS)
    sheet.append((500001, "12345", "TEST", 1, "2011-01-01T09:00:00", 1, None, "Test"))
    workbook.create_sheet(EXPECTED_SHEETS[1]).append(HEADERS)
    with BytesIO() as data:
        workbook.save(data)
        with ZipFile(fixture, "w") as test_zip:
            test_zip.writestr("fixture.xlsx", data.getvalue())
    try:
        try:
            import_archive(fixture)
        except ValueError as error:
            check("нарушение полноты XLSX после COPY", True, "Неверное число строк UCI" in str(error))
        else:
            check("неполная книга", "отказ", "загружена")
        check("после отказа не добавлена версия и исчезли строки COPY", initial, counts(conn))
    finally:
        fixture.unlink(missing_ok=True)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with connect() as blocker:
            blocker.execute("SELECT pg_advisory_xact_lock(%s,%s)", (28502, 1))
            loading = pool.submit(import_archive, archive)
            waiting = False
            until = monotonic() + 12
            while monotonic() < until and not waiting and not loading.done():
                waiting = value(blocker, """
                    SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory'
                                    AND classid=28502 AND objid=1 AND NOT granted)
                """)
                if not waiting:
                    sleep(.2)
            check("конкурирующая загрузка ждёт advisory lock", True, waiting)
        check("после освобождения блокировки возвращается существующая версия",
              value(conn, "SELECT max(batch_id) FROM etl.load_batch"), loading.result(timeout=20))
    check("повторный импорт: версия и четыре количества неизменны", initial, counts(conn))


class UndoTest(Exception):
    pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-database", required=True)
    parser.add_argument("--archive", required=True, type=Path)
    args = parser.parse_args()
    with connect(autocommit=True) as conn:
        target = value(conn, "SELECT current_database()")
        if target != args.test_database or target == "retail_course":
            parser.error("нужна отдельная тестовая БД, отличная от retail_course")
        try:
            card_matches_catalog(conn)
            test_boundaries(conn)
            test_roles(conn)
            test_loading(conn, args.archive)
        finally:
            lines = ["Проверка\tОжидание\tФакт\tСтатус"]
            lines.extend("\t".join(str(field) for field in row) for row in RESULTS)
            (ROOT / "results" / "review_security_etl.tsv").write_text(
                "\n".join(lines) + "\n", encoding="utf-8-sig")
    print(f"PASS: {len(RESULTS)}")


if __name__ == "__main__":
    main()
