"""Create the demo database schema."""

from __future__ import annotations

import sqlite3
from importlib import resources


def schema_sql() -> str:
    return resources.files("ifs_erp_mcp").joinpath("sql/schema.sql").read_text(encoding="utf-8")


def create_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(schema_sql())


def table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
    ).fetchall()
    return [r[0] for r in rows]


def schema_description() -> str:
    """Human/LLM-readable description of the data model and which tool answers what."""
    return (
        resources.files("ifs_erp_mcp")
        .joinpath("sql/schema_description.md")
        .read_text(encoding="utf-8")
    )
