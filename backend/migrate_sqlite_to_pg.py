"""One-shot data copy: SQLite (hr_manager.db) -> Postgres.

Run AFTER `alembic upgrade head` has created the schema in Postgres.
Reads every table from SQLite and inserts the rows into Postgres, preserving
primary-key ids, then resets each table's id sequence to MAX(id)+1 so future
inserts don't collide. The SQLite file is only read, never modified.
"""
import json
import os
import sqlite3

from psycopg2.extras import Json, execute_values
from sqlalchemy import create_engine

from app.core.config import settings

SQLITE_PATH = os.environ.get("SQLITE_PATH", "hr_manager.db")

# Copy order respects foreign keys (employees first). alembic_version is skipped.
TABLES = [
    "employees",
    "hr_policies",
    "attendance_logs",
    "audit_logs",
    "documents",
    "leave_balances",
    "leave_requests",
    "payroll_records",
]


def convert(value, is_bool, is_json):
    if value is None:
        return None
    if is_bool:                       # SQLite stores 0/1; Postgres needs true/false
        return bool(value)
    if is_json:                       # SQLite stores JSON as text
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except Exception:
                pass
        return Json(value)
    return value                      # ints/floats/strings/date-strings pass through


def main():
    src = sqlite3.connect(SQLITE_PATH)
    src.row_factory = sqlite3.Row

    engine = create_engine(settings.DATABASE_URL)
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        # hr_user is superuser in the container -> can bypass FK triggers during load
        cur.execute("SET session_replication_role = replica;")

        for table in TABLES:
            cur.execute(
                """
                SELECT column_name, data_type
                FROM information_schema.columns
                WHERE table_name = %s
                ORDER BY ordinal_position
                """,
                (table,),
            )
            coltypes = {name: dtype for name, dtype in cur.fetchall()}

            rows = src.execute(f'SELECT * FROM "{table}"').fetchall()
            if not rows:
                print(f"  {table:<18} 0 rows (empty)")
                continue

            cols = list(rows[0].keys())
            bool_cols = {c for c in cols if coltypes.get(c) == "boolean"}
            json_cols = {c for c in cols if coltypes.get(c) in ("json", "jsonb")}

            values = [
                tuple(convert(row[c], c in bool_cols, c in json_cols) for c in cols)
                for row in rows
            ]
            collist = ", ".join(f'"{c}"' for c in cols)
            template = "(" + ", ".join(["%s"] * len(cols)) + ")"
            execute_values(
                cur,
                f'INSERT INTO "{table}" ({collist}) VALUES %s',
                values,
                template=template,
            )
            print(f"  {table:<18} {len(values)} rows copied")

        # Reset id sequences so the next INSERT gets MAX(id)+1 (or 1 if empty).
        for table in TABLES:
            cur.execute(
                f"""
                SELECT setval(
                    pg_get_serial_sequence('"{table}"', 'id'),
                    COALESCE((SELECT MAX(id) FROM "{table}"), 1),
                    (SELECT MAX(id) FROM "{table}") IS NOT NULL
                )
                """
            )

        cur.execute("SET session_replication_role = DEFAULT;")
        raw.commit()
        print("Data migration committed successfully.")
    finally:
        raw.close()
        src.close()


if __name__ == "__main__":
    main()
