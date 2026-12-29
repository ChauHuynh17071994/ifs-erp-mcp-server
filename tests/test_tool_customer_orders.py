import pytest

from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.tools import search_customer_orders


@pytest.fixture
def db(demo_db):
    with ReadOnlyDatabase(demo_db) as d:
        yield d


def test_no_filters_returns_limited_page(db):
    res = search_customer_orders(db, limit=10)
    assert res["count"] == 10 and res["truncated"] is True


def test_filter_by_customer_id_and_name_agree(db):
    by_id = search_customer_orders(db, customer="C1001", limit=100)
    by_name = search_customer_orders(db, customer="Nordic Machinery", limit=100)
    assert by_id["orders"] and by_id == by_name
    assert {o["customer_id"] for o in by_id["orders"]} == {"C1001"}


def test_filter_by_status(db):
    res = search_customer_orders(db, status="Released", limit=100)
    assert res["orders"] and all(o["status"] == "Released" for o in res["orders"])


def test_date_range_is_inclusive_and_sorted(db):
    res = search_customer_orders(db, date_from="2026-10-01", date_to="2026-10-31", limit=100)
    dates = [o["date_entered"] for o in res["orders"]]
    assert dates and all("2026-10-01" <= d <= "2026-10-31" for d in dates)
    assert dates == sorted(dates, reverse=True)


def test_order_value_is_sum_of_lines(db):
    order = search_customer_orders(db, limit=1)["orders"][0]
    lines = db.query(
        "SELECT SUM(buy_qty_due * sale_unit_price) AS v FROM customer_order_line "
        "WHERE order_no = ?",
        [order["order_no"]],
    )
    assert order["order_value"] == pytest.approx(lines[0]["v"], abs=0.01)


def test_unknown_customer_returns_empty(db):
    assert search_customer_orders(db, customer="Nobody Ltd") == {
        "orders": [],
        "count": 0,
        "truncated": False,
        "next_cursor": None,
    }
