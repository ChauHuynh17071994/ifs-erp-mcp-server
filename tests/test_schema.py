import sqlite3

import pytest

from ifs_erp_mcp.schema import create_schema, table_names


def test_schema_creates_expected_tables():
    conn = sqlite3.connect(":memory:")
    create_schema(conn)
    assert set(table_names(conn)) == {
        "site",
        "customer_info",
        "supplier_info",
        "inventory_part",
        "inventory_part_in_stock",
        "customer_order",
        "customer_order_line",
        "purchase_order",
        "purchase_order_line",
    }


def test_schema_is_idempotent():
    conn = sqlite3.connect(":memory:")
    create_schema(conn)
    create_schema(conn)


def test_order_state_is_constrained():
    conn = sqlite3.connect(":memory:")
    create_schema(conn)
    conn.execute("INSERT INTO site VALUES ('HEL1', 'Helsinki', 'FI')")
    conn.execute("INSERT INTO customer_info VALUES ('C1', 'Acme', 'FI', NULL, NULL)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO customer_order VALUES "
            "('CO1', 'C1', 'HEL1', 'Bogus', '2026-01-01', '2026-01-10', 'EUR')"
        )
