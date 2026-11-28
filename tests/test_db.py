import sqlite3

import pytest

from ifs_erp_mcp.db import DB_PATH_ENV, ReadOnlyDatabase, ReadOnlyViolation, resolve_db_path


def test_query_returns_dicts(demo_db):
    with ReadOnlyDatabase(demo_db) as db:
        rows = db.query("SELECT contract FROM site WHERE country_code = ?", ["FI"])
    assert rows == [{"contract": "HEL1"}, {"contract": "TMP1"}]


@pytest.mark.parametrize(
    "sql",
    ["DELETE FROM site", "UPDATE site SET description = 'x'", "DROP TABLE site"],
)
def test_rejects_writes(demo_db, sql):
    with ReadOnlyDatabase(demo_db) as db, pytest.raises(ReadOnlyViolation):
        db.query(sql)


def test_rejects_stacked_statements(demo_db):
    with ReadOnlyDatabase(demo_db) as db, pytest.raises(ReadOnlyViolation):
        db.query("SELECT 1; DELETE FROM site")


def test_connection_itself_is_read_only(demo_db):
    with ReadOnlyDatabase(demo_db) as db, pytest.raises(sqlite3.OperationalError):
        db._conn.execute("DELETE FROM site")


def test_missing_database_has_helpful_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="ifs_erp_mcp.seed"):
        ReadOnlyDatabase(tmp_path / "nope.db")


def test_path_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv(DB_PATH_ENV, str(tmp_path / "x.db"))
    assert resolve_db_path() == tmp_path / "x.db"
