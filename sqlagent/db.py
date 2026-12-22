"""Read-only access to the DuckDB file, with guards for model-written SQL."""

from __future__ import annotations

import re
from pathlib import Path

import duckdb

MAX_ROWS = 100
_ALLOWED_START = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
# Statements and functions that could read or write outside the database.
_BLOCKED = re.compile(
    r"\b(attach|copy|export|import|install|load|pragma|set|call|"
    r"read_csv\w*|read_parquet|read_json\w*|read_text|read_blob|glob|httpfs)\b",
    re.IGNORECASE,
)


class QueryError(Exception):
    """An error the model should see and can fix."""


def connect(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(db_path), read_only=True)
    # No files, no network, no extensions: only the tables already in the database.
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def check_sql(sql: str) -> str:
    stripped = sql.strip().rstrip(";").strip()
    if not stripped:
        raise QueryError("Empty query.")
    if ";" in stripped:
        raise QueryError("Only one statement is allowed.")
    if not _ALLOWED_START.match(stripped):
        raise QueryError("Only SELECT queries are allowed.")
    if _BLOCKED.search(stripped):
        raise QueryError("This query uses a statement or function that is not allowed.")
    return stripped


def run(con: duckdb.DuckDBPyConnection, sql: str, max_rows: int = MAX_ROWS) -> dict:
    sql = check_sql(sql)
    try:
        cur = con.execute(sql)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows + 1)
    except duckdb.Error as exc:
        raise QueryError(f"SQL error: {exc}") from exc
    return {"columns": columns, "rows": [list(r) for r in rows[:max_rows]],
            "truncated": len(rows) > max_rows}


def schema(con: duckdb.DuckDBPyConnection) -> str:
    """Compact text description of every table and view, for the prompt."""
    lines = []
    tables = con.execute(
        "SELECT table_name FROM information_schema.tables ORDER BY table_name").fetchall()
    for (name,) in tables:
        cols = con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = ? ORDER BY ordinal_position", [name]).fetchall()
        lines.append(f"{name}(" + ", ".join(f"{c} {t}" for c, t in cols) + ")")
    return "\n".join(lines)
