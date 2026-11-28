"""Read-only data access layer.

The database is opened with SQLite's ``mode=ro`` URI flag *and* ``PRAGMA query_only``,
so even a bug in a tool cannot write to it. Only parameterised ``SELECT`` statements
are accepted.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path("data/demo.db")
DB_PATH_ENV = "IFS_MCP_DB_PATH"


class ReadOnlyViolation(RuntimeError):
    """Raised when a non-SELECT statement is attempted."""


def resolve_db_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get(DB_PATH_ENV, DEFAULT_DB_PATH))


class ReadOnlyDatabase:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = resolve_db_path(path)
        if not self.path.exists():
            raise FileNotFoundError(
                f"Demo database not found at {self.path}. "
                "Create it with: python -m ifs_erp_mcp.seed"
            )
        uri = f"file:{self.path.resolve().as_posix()}?mode=ro"
        self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA query_only = ON")

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        statement = sql.lstrip().lower()
        if not (statement.startswith("select") or statement.startswith("with")):
            raise ReadOnlyViolation("only SELECT statements are allowed")
        if ";" in sql.strip().rstrip(";"):
            raise ReadOnlyViolation("multiple statements are not allowed")
        rows = self._conn.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> ReadOnlyDatabase:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
