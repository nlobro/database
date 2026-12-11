"""Выполняет все восемь аналитических запросов и записывает результаты без усечения."""
import csv
import re

from config import ROOT, connect, read_sql


def analytics_queries():
    content = read_sql("queries.sql")
    headers = list(re.finditer(r"(?m)^-- (Q\d{2}) \| (.+)$", content))
    return {
        match.group(1): (match.group(2), content[match.end():headers[i + 1].start()
                                                     if i + 1 < len(headers) else len(content)].strip())
        for i, match in enumerate(headers)
    }


def main():
    out = ROOT / "results" / "analytics"
    out.mkdir(parents=True, exist_ok=True)
    summaries = []
    with connect() as connection, connection.cursor() as cursor:
        for name, (purpose, query) in analytics_queries().items():
            cursor.execute(query)
            rows = cursor.fetchall()
            if not rows:
                raise AssertionError(f"{name} вернул пустой результат")
            with (out / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow([column.name for column in cursor.description])
                writer.writerows(rows)
            summaries.append(f"{name} — {purpose} (строк: {len(rows)})")
            print(summaries[-1])
    (out / "summary.txt").write_text("\n".join(summaries) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
