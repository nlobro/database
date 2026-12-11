"""COPY исходных строк, очистка и атомарная публикация версии UCI Online Retail II."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlopen
from zipfile import ZipFile

from openpyxl import load_workbook
from psycopg.types.json import Jsonb

from config import ROOT, connect, read_sql

SOURCE_NAME = "UCI Online Retail II — Daqing Chen (2012)"
SOURCE_URL = "https://archive.ics.uci.edu/static/public/502/online%2Bretail%2Bii.zip"
DEFAULT_ARCHIVE = ROOT / "data" / "raw" / "online-retail-ii.zip"
EXPECTED_ROWS = 1_067_371
HEADERS = ("Invoice", "StockCode", "Description", "Quantity", "InvoiceDate",
           "Price", "Customer ID", "Country")
EXPECTED_SHEETS = ("Year 2009-2010", "Year 2010-2011")
QUALITY_SQL = """
SELECT count(*) AS source_rows,
       count(*) FILTER (WHERE duplicate_row) AS exact_duplicates,
       count(*) FILTER (WHERE NOT duplicate_row AND kind IS NULL) AS invalid_unique_rows,
       count(*) FILTER (WHERE NOT duplicate_row AND kind IS NOT NULL) AS accepted_rows,
       count(*) FILTER (WHERE customer_no IS NULL) AS missing_customer,
       count(*) FILTER (WHERE invalid_customer) AS invalid_nonblank_customer,
       count(*) FILTER (WHERE title IS NULL) AS missing_description,
       count(*) FILTER (WHERE invoice_no IS NULL) AS missing_invoice,
       count(*) FILTER (WHERE sku IS NULL) AS missing_stock_code,
       count(*) FILTER (WHERE country_name IS NULL) AS missing_country,
       count(*) FILTER (WHERE invoice_at IS NULL) AS invalid_date,
       count(*) FILTER (WHERE quantity IS NULL OR quantity = 0) AS invalid_quantity,
       count(*) FILTER (WHERE quantity < 0) AS negative_quantity,
       count(*) FILTER (WHERE unit_price IS NULL OR unit_price NOT BETWEEN 0 AND 99999999.999999
                        OR scale(unit_price) > 6) AS invalid_price,
       count(*) FILTER (WHERE unit_price < 0) AS negative_price,
       count(*) FILTER (WHERE unit_price = 0) AS zero_price,
       count(*) FILTER (WHERE cancelled) AS cancelled,
       count(*) FILTER (WHERE NOT duplicate_row AND kind = 'sale') AS merchandise_sales,
       count(*) FILTER (WHERE NOT duplicate_row AND kind = 'return') AS merchandise_returns,
       count(*) FILTER (WHERE NOT duplicate_row AND kind = 'adjustment') AS adjustments
FROM candidate_line
"""


def download(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    with urlopen(SOURCE_URL, timeout=60) as response, partial.open("wb") as output:
        copyfileobj(response, output)
    with ZipFile(partial) as archive:
        workbook_member(archive)
    partial.replace(path)


def workbook_member(archive):
    workbooks = [name for name in archive.namelist() if Path(name).suffix.lower() == ".xlsx"]
    if len(workbooks) != 1:
        raise ValueError("В архиве должен быть один файл XLSX")
    return workbooks[0]


def cell_text(value, stats):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    value = str(value)
    stats["replacement_character_occurrences"] += value.count("\ufffd")
    stats["nul_escaped_occurrences"] += value.count("\x00")
    return value.replace("\x00", r"\u0000")


def copy_workbook(cursor, path, batch_id):
    counts = {}
    text_stats = Counter({"replacement_character_occurrences": 0, "nul_escaped_occurrences": 0})
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        if tuple(workbook.sheetnames) != EXPECTED_SHEETS:
            raise ValueError(f"Неожиданные листы книги: {workbook.sheetnames}")
        with cursor.copy("""
            COPY etl.raw_line (batch_id, sheet_no, excel_row, invoice, stock_code,
                               description, quantity_text, invoice_date_text,
                               price_text, customer_id_text, country) FROM STDIN
            """) as bulk:
            for sheet_no, sheet in enumerate(workbook.worksheets, start=1):
                sheet.reset_dimensions()
                rows = sheet.iter_rows(max_col=8, values_only=True)
                if tuple(next(rows, ())) != HEADERS:
                    raise ValueError(f"Неожиданные столбцы листа {sheet.title}")
                count = 0
                for excel_row, row in enumerate(rows, start=2):
                    if not any(value is not None for value in row):
                        continue
                    fields = tuple(cell_text(value, text_stats) for value in row)
                    bulk.write_row((batch_id, sheet_no, excel_row, *fields))
                    count += 1
                counts[sheet.title] = count
                print(f"COPY {sheet.title}: {count:,}", flush=True)
    finally:
        workbook.close()
    if sum(counts.values()) != EXPECTED_ROWS:
        raise ValueError(f"Неверное число строк UCI: {counts}, ожидалось {EXPECTED_ROWS:,}")
    return counts, text_stats


def import_archive(path):
    with ZipFile(path) as archive, BytesIO(archive.read(workbook_member(archive))) as unpacked:
        sha = sha256(unpacked.getbuffer()).hexdigest()

        with connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", (28502, 1))
            cursor.execute("SELECT batch_id FROM etl.load_batch WHERE content_sha256 = %s", (sha,))
            previous = cursor.fetchone()
            if previous is not None:
                print(f"Версия {previous[0]} уже опубликована (SHA-256 {sha}). Строки не добавлены.")
                return previous[0]
            cursor.execute("""
                INSERT INTO etl.load_batch (source_name, content_sha256)
                VALUES (%s, %s) RETURNING batch_id
                """, (SOURCE_NAME, sha))
            batch_id = cursor.fetchone()[0]
            counts, text_stats = copy_workbook(cursor, unpacked, batch_id)
            cursor.execute("SELECT set_config('retail.load_batch', %s, true)", (str(batch_id),))
            cursor.execute(read_sql("prepare_load.sql"), prepare=False)
            cursor.execute(QUALITY_SQL)
            quality = dict(zip((column.name for column in cursor.description), cursor.fetchone()))
            quality.update(text_stats)
            print("Staging проверен. Перенос в справочники, документы и позиции.", flush=True)
            cursor.execute(read_sql("promote_load.sql"), prepare=False)
            cursor.execute("""
                SELECT count(*) FROM shop.sale_line WHERE batch_id = %s
                """, (batch_id,))
            if cursor.fetchone()[0] != quality["accepted_rows"]:
                raise RuntimeError("Число перенесённых позиций отличается от принятого в staging")
            cursor.execute("""
                UPDATE etl.load_batch SET completed_at = clock_timestamp(),
                    sheet_counts = %s, quality_counts = %s WHERE batch_id = %s
                """, (Jsonb(counts), Jsonb(quality), batch_id))
            cursor.execute("ANALYZE etl.load_batch; ANALYZE shop.sale_document; ANALYZE shop.sale_line")
            cursor.execute(read_sql("refresh.sql"))
        print(f"Опубликована версия {batch_id}: {quality['accepted_rows']:,} позиций. SHA-256 XLSX {sha}")
        return batch_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--download", action="store_true", help="скачать архив, если он отсутствует")
    args = parser.parse_args()
    if args.download and not args.archive.exists():
        download(args.archive)
    if not args.archive.is_file():
        parser.error(f"Архив не найден: {args.archive}. Используйте --download.")
    import_archive(args.archive)


if __name__ == "__main__":
    main()
