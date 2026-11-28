import sqlite3

from ifs_erp_mcp.seed import seed


def _dump(conn):
    return [
        conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
        for t in ("customer_order", "purchase_order_line", "inventory_part_in_stock")
    ]


def test_seed_counts(seeded_conn):
    count = lambda t: seeded_conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
    assert count("site") == 3
    assert count("customer_info") == 8
    assert count("supplier_info") == 5
    assert count("inventory_part") == 30
    assert count("customer_order") == 60
    assert count("purchase_order") == 40


def test_seed_is_deterministic():
    a, b = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
    seed(a)
    seed(b)
    assert _dump(a) == _dump(b)


def test_foreign_keys_hold(seeded_conn):
    seeded_conn.execute("PRAGMA foreign_keys = ON")
    assert seeded_conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_received_lines_are_closed(seeded_conn):
    rows = seeded_conn.execute(
        "SELECT po.objstate FROM purchase_order po JOIN purchase_order_line l USING (order_no) "
        "WHERE l.arrival_date IS NOT NULL"
    ).fetchall()
    assert rows and all(r[0] == "Closed" for r in rows)
