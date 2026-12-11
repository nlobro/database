"""Сверка книги, промежуточного слоя и нормализованных таблиц PostgreSQL."""
from pathlib import Path
import argparse

from config import ROOT, connect

METRICS = {
    "source_rows": "Исходные строки без заголовков",
    "exact_duplicates": "Повторные строки по всем 8 полям",
    "invalid_unique_rows": "Непринятые уникальные строки",
    "accepted_rows": "Нормализованные позиции",
    "missing_customer": "Нет пригодного идентификатора покупателя",
    "invalid_nonblank_customer": "Из них заполненные, но недопустимые идентификаторы",
    "missing_description": "Пустые описания",
    "missing_invoice": "Пустые номера счетов",
    "missing_stock_code": "Пустые артикулы",
    "missing_country": "Пустые страны",
    "invalid_date": "Пустые или непригодные даты",
    "invalid_quantity": "Пустые, нулевые или некорректные количества",
    "negative_quantity": "Отрицательные количества",
    "invalid_price": "Недопустимая цена (включая отрицательную)",
    "negative_price": "Отрицательные цены",
    "zero_price": "Нулевые цены",
    "cancelled": "Строки счетов с префиксом C",
    "merchandise_sales": "Товарные продажи",
    "merchandise_returns": "Товарные возвраты/сторно",
    "adjustments": "Корректировки вне товарных метрик",
    "replacement_character_occurrences": "Символы Unicode U+FFFD на входе",
    "nul_escaped_occurrences": "Экранированные символы U+0000",
}

TABLE_COUNTS = """
SELECT 'etl.load_batch', count(*) FROM etl.load_batch UNION ALL
SELECT 'etl.raw_line', count(*) FROM etl.raw_line UNION ALL
SELECT 'shop.country', count(*) FROM shop.country UNION ALL
SELECT 'shop.customer', count(*) FROM shop.customer UNION ALL
SELECT 'shop.product', count(*) FROM shop.product UNION ALL
SELECT 'shop.line_kind', count(*) FROM shop.line_kind UNION ALL
SELECT 'shop.sale_document', count(*) FROM shop.sale_document UNION ALL
SELECT 'shop.sale_line', count(*) FROM shop.sale_line UNION ALL
SELECT 'shop.payment', count(*) FROM shop.payment UNION ALL
SELECT 'shop.audit_log', count(*) FROM shop.audit_log
"""

CHECKS_SQL = """
WITH src AS (
    SELECT * FROM etl.raw_line WHERE batch_id = %(batch)s
), lines AS (
    SELECT * FROM shop.sale_line WHERE batch_id = %(batch)s AND raw_id IS NOT NULL
)
SELECT (SELECT count(*) FROM src) AS staged,
       (SELECT count(*) FROM lines) AS imported,
       (SELECT count(*) FROM lines
        LEFT JOIN src USING (raw_id)
        LEFT JOIN shop.sale_document d USING (document_id)
        LEFT JOIN shop.product p USING (product_id)
        LEFT JOIN shop.line_kind k ON k.code = lines.kind
        WHERE src.raw_id IS NULL OR d.document_id IS NULL OR p.product_id IS NULL OR k.code IS NULL
        OR d.batch_id <> lines.batch_id) AS fk_orphans,
       (SELECT count(*) - count(DISTINCT raw_id) FROM lines) AS duplicate_raw_ids,
       (SELECT count(*) FROM shop.sale_document d
        LEFT JOIN shop.country co USING (country_id)
        LEFT JOIN shop.customer cu USING (customer_id)
        WHERE d.batch_id = %(batch)s
        AND (co.country_id IS NULL OR (d.customer_id IS NOT NULL AND cu.customer_id IS NULL))) AS document_orphans,
       (SELECT min(invoice_at) FROM shop.active_document) AS first_document,
       (SELECT max(invoice_at) FROM shop.active_document) AS last_document
"""


def make_report(connection):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT batch_id, source_name, content_sha256, started_at, completed_at,
                   sheet_counts, quality_counts
            FROM etl.load_batch WHERE completed_at IS NOT NULL
            ORDER BY completed_at DESC, batch_id DESC LIMIT 1
            """)
        batch = cursor.fetchone()
        if not batch:
            raise RuntimeError("Опубликованный пакет отсутствует")
        batch_id, source, sha, started, completed, sheets, quality = batch
        cursor.execute(CHECKS_SQL, {"batch": batch_id})
        staged, imported, orphans, duplicates, document_orphans, first_doc, last_doc = cursor.fetchone()
        cursor.execute(TABLE_COUNTS)
        table_counts = cursor.fetchall()
        cursor.execute("""
            SELECT sheet_no, count(*) FROM etl.raw_line WHERE batch_id = %s GROUP BY 1 ORDER BY 1
            """, (batch_id,))
        staged_sheets = [value for _, value in cursor.fetchall()]
    assert staged == quality["source_rows"] == sum(sheets.values()) >= 1_000_000
    assert staged_sheets == [sheets["Year 2009-2010"], sheets["Year 2010-2011"]]
    assert imported == quality["accepted_rows"] >= 1_000_000
    assert staged == imported + quality["exact_duplicates"] + quality["invalid_unique_rows"]
    assert imported == sum(quality[key] for key in ("merchandise_sales", "merchandise_returns", "adjustments"))
    assert orphans == duplicates == document_orphans == 0

    lines = [
        "Качество данных Online Retail II", f"Версия: {batch_id}. Источник: {source}",
        f"SHA-256 XLSX: {sha}", f"Загрузка: {started.isoformat()} — {completed.isoformat()}",
        f"Период счетов: {first_doc} — {last_doc}",
        "", "Подсчёт XLSX (без заголовков):",
    ]
    lines.extend(f"{sheet}: {count}" for sheet, count in zip(("Year 2009-2010", "Year 2010-2011"), staged_sheets))
    lines.extend(["", "Профиль исходных строк (отдельные показатели могут пересекаться):"])
    lines.extend(f"{label}: {quality[key]}" for key, label in METRICS.items())
    lines.extend([
        "", f"Позиции без обязательной родительской строки: {orphans}",
        f"Документы без обязательной родительской строки: {document_orphans}",
        f"Дубли связей с исходной строкой: {duplicates}", "",
        "Строки таблиц (все версии и учебные операции на момент проверки):",
    ])
    lines.extend(f"{name}: {count}" for name, count in table_counts)
    lines.extend([
        "", "Все проверки сверки прошли.",
        "Дубли и исключённые строки остаются в etl.raw_line.",
        "Отмена счета определяется префиксом C. Возврат товарный и денежный",
        "при отрицательном количестве и положительной цене; остальные операции — корректировки.",
        "Пропущенный покупатель сохраняется как NULL и не участвует в персональной сегментации.",
    ])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "quality_report.txt")
    args = parser.parse_args()
    with connect() as connection:
        text = make_report(connection)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
