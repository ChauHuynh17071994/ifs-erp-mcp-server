import pytest
from pydantic import ValidationError

from ifs_erp_mcp import guardrails
from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.tools import get_customer_order, search_customer_orders


@pytest.fixture
def db(demo_db):
    with ReadOnlyDatabase(demo_db) as d:
        yield d


def test_order_with_lines(db):
    res = get_customer_order(db, order_no="co-00049")
    assert res["found"] and res["order_no"] == "CO-00049"
    assert res["customer_name"] == "Aurora Energy Oy" and res["site"] == "STO1"
    assert [line["line_no"] for line in res["lines"]] == [1, 2, 3, 4]
    assert res["order_value"] == 38464.26


def test_order_value_matches_search(db):
    found = search_customer_orders(db, customer="Aurora", limit=200)["orders"]
    for header in found:
        assert get_customer_order(db, order_no=header["order_no"])["order_value"] == pytest.approx(
            header["order_value"]
        )


def test_lines_for_the_same_part_share_site_stock(db):
    lines = get_customer_order(db, order_no="CO-00049")["lines"]
    p102 = [line for line in lines if line["part_no"] == "P-102"]
    assert [line["buy_qty_due"] for line in p102] == [9, 24]
    assert p102[0]["qty_available_at_site"] == 20
    # 9 fits in 20; 9 + 24 does not, even though 24 alone would not fit either way
    assert [line["can_ship"] for line in p102] == [True, False]


def test_can_ship_complete_for_open_orders(db):
    assert get_customer_order(db, order_no="CO-00002")["can_ship_complete"] is True
    short = get_customer_order(db, order_no="CO-00003")
    assert short["open"] and short["can_ship_complete"] is False


def test_closed_orders_have_no_ship_verdict(db):
    res = get_customer_order(db, order_no="CO-00001")
    assert res["status"] == "Delivered" and res["open"] is False
    assert res["can_ship_complete"] is None


def test_unknown_order(db):
    assert get_customer_order(db, order_no="CO-99999") == {
        "order_no": "CO-99999",
        "found": False,
        "lines": [],
    }


@pytest.mark.parametrize("bad", ["", "PO-00001", "CO-1234567", "CO-00001; DROP TABLE x"])
def test_rejects_bad_order_numbers(db, bad):
    with pytest.raises(ValidationError):
        get_customer_order(db, order_no=bad)


def test_guardrails_keep_line_columns(db):
    res = guardrails.apply("get_customer_order", get_customer_order(db, order_no="CO-00049"))
    assert set(res["lines"][0]) == guardrails.ALLOWED_COLUMNS["get_customer_order"]
