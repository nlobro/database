"""Сравнивает планы с аналитическими индексами и без них в учебной базе."""
import argparse
import json
import re
from statistics import median
from time import perf_counter

from config import ROOT, connect, read_sql
from run_analytics import analytics_queries

QUERIES = ("Q04", "Q05", "Q06", "Q07", "Q08")
INDEXES = ("sale_line_product_idx", "sale_line_document_idx",
           "sale_document_customer_idx", "sale_document_date_idx")
DROP_INDEXES = """
DROP INDEX IF EXISTS shop.sale_line_product_idx, shop.sale_line_document_idx,
                     shop.sale_document_customer_idx, shop.sale_document_date_idx
"""
SCAN = re.compile(r"((?:Index Only|Index|Bitmap Heap|Bitmap Index|Seq) Scan) (?:using|on) (\w+)")


def measure(cursor, query):
    cursor.execute("EXPLAIN (ANALYZE, BUFFERS, SUMMARY) " + query, prepare=False)
    return "\n".join(row[0] for row in cursor) + "\n"


def describe(plan):
    root_buffers = next((line.strip() for line in plan.splitlines()
                         if line.strip().startswith("Buffers:")), "Buffers: нет")
    used = [name for name in INDEXES if re.search(r"\b" + name + r"\b", plan)]
    scans = list(dict.fromkeys(f"{scan} {relation}" for scan, relation in SCAN.findall(plan)
                               if relation not in ("load_batch", "sale_document_batch_id_invoice_no_invoice_at_country_id_cus_key")))
    return {"ms": float(re.search(r"Execution Time: ([\d.]+) ms", plan)[1]),
            "buffers": root_buffers, "used_indexes": used, "scans": scans}


def run():
    queries = analytics_queries()
    out = ROOT / "results" / "explain"
    out.mkdir(parents=True, exist_ok=True)
    results = {name: {} for name in QUERIES}
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT version()")
        version = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM shop.sale_line")
        fact_count = cursor.fetchone()[0]
        if fact_count < 1_000_000:
            raise RuntimeError("Для сопоставления нужен полный импорт")
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", (28502, 1))
        cursor.execute("SET LOCAL jit = off; SET LOCAL max_parallel_workers_per_gather = 0")
        cursor.execute(DROP_INDEXES)
        cursor.execute("ANALYZE shop.sale_line; ANALYZE shop.sale_document; ANALYZE shop.product; ANALYZE shop.customer")
        for phase in ("before", "after"):
            if phase == "after":
                started = perf_counter()
                cursor.execute(read_sql("indexes.sql"), prepare=False)
                index_seconds = perf_counter() - started
            # Один прогон каждого запроса прогревает текущую фазу.
            for name in QUERIES:
                measure(cursor, queries[name][1])
            for name in QUERIES:
                plans = [measure(cursor, queries[name][1]) for _ in range(3)]
                observations = [describe(plan) for plan in plans]
                midpoint = median(row["ms"] for row in observations)
                chosen = next(i for i, row in enumerate(observations) if row["ms"] == midpoint)
                results[name][phase] = observations[chosen] | {
                    "repetitions_ms": [row["ms"] for row in observations],
                    "median_run": chosen + 1
                }
                for i, plan in enumerate(plans, start=1):
                    (out / f"{name}_{phase}_{i}.txt").write_text(plan, encoding="utf-8")
                print(f"{name} {phase}: {midpoint:.3f} ms", flush=True)
    (out / "summary.json").write_text(json.dumps({
        "postgresql": version, "line_count": fact_count, "index_build_s": index_seconds,
        "queries": results
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-index-rebuild", action="store_true", required=True,
                        help="подтвердить перестроение четырёх индексов учебной базы")
    parser.parse_args()
    run()


if __name__ == "__main__":
    main()
