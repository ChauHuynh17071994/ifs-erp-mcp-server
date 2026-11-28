import sqlite3
from pathlib import Path

import pytest

from ifs_erp_mcp.seed import build_database, seed


@pytest.fixture
def seeded_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    seed(conn)
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def demo_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("db") / "demo.db"
    build_database(path)
    return path
