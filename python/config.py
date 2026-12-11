"""Подключение через стандартные переменные PostgreSQL."""
import os
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
PG_KEYS = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLMODE")


def connect(*, autocommit=False):
    settings = {}
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() in PG_KEYS:
                settings[key.strip()] = value.strip()
    for key in PG_KEYS:
        if key in os.environ:
            settings[key] = os.environ[key]
    settings.setdefault("PGHOST", "127.0.0.1")
    settings.setdefault("PGDATABASE", "retail_course")
    fields = {key[2:].lower(): value for key, value in settings.items() if value}
    fields["dbname"] = fields.pop("database", "retail_course")
    return psycopg.connect(**fields, application_name="retail_course", connect_timeout=7,
                           autocommit=autocommit)


def read_sql(name):
    return (ROOT / "sql" / name).read_text(encoding="utf-8")
