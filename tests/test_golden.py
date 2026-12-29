"""Golden-value tests: the seed is deterministic, so known answers must not drift.

These are the numbers an agent should reproduce in the v0.3 evaluation scenarios.
If a seed or query change moves them, update the scenarios together with these tests.
"""

import pytest

from ifs_erp_mcp import tools
from ifs_erp_mcp.db import ReadOnlyDatabase

AS_OF = "2026-11-15"


@pytest.fixture(scope="module")
def db(demo_db):
    with ReadOnlyDatabase(demo_db) as d:
        yield d


def test_invoiced_orders(db):
    res = tools.search_customer_orders(db, status="Invoiced", limit=200)
    assert res["count"] == 9
    assert res["orders"][0]["order_no"] == "CO-00057"


def test_orders_for_aurora_energy(db):
    assert tools.search_customer_orders(db, customer="C1003", limit=200)["count"] == 5


def test_gearbox_stock(db):
    res = tools.get_inventory_level(db, part_no="P-104")
    assert res["total_available"] == 29
    assert {s["site"]: s["qty_available"] for s in res["sites"]} == {
        "HEL1": 7,
        "STO1": 13,
        "TMP1": 9,
    }


def test_open_and_overdue_purchase_orders(db):
    assert tools.list_open_purchase_orders(db, as_of=AS_OF, limit=200)["count"] == 7
    overdue = tools.list_open_purchase_orders(db, as_of=AS_OF, overdue_only=True, limit=200)
    assert overdue["count"] == 5
    assert overdue["lines"][0]["order_no"] == "PO-00025"


def test_supplier_ranking(db):
    ranking = [s["supplier_id"] for s in tools.supplier_performance(db)["suppliers"]]
    assert ranking == ["S2002", "S2004", "S2001", "S2005", "S2003"]


def test_open_orders_that_can_ship_complete(db):
    open_orders = [
        o
        for status in ("Planned", "Released", "Reserved", "PartiallyDelivered")
        for o in tools.search_customer_orders(db, status=status, limit=200)["orders"]
    ]
    verdicts = [
        tools.get_customer_order(db, order_no=o["order_no"])["can_ship_complete"]
        for o in open_orders
    ]
    assert len(verdicts) == 46 and sum(verdicts) == 25


def test_shortages(db):
    res = tools.inventory_shortages(db, as_of=AS_OF, limit=200)
    assert (res["count"], res["uncovered"]) == (9, 8)
    covered = [r for r in res["shortages"] if r["covered"]]
    assert [(r["part_no"], r["site"], r["receipt_overdue"]) for r in covered] == [
        ("P-103", "STO1", True)
    ]


def test_overdue_purchase_order_detail(db):
    po = tools.get_purchase_order(db, order_no="PO-00025", as_of=AS_OF)
    (line,) = po["lines"]
    assert (line["part_no"], line["received"], line["days_late"]) == ("P-103", False, 127)


def test_received_purchase_order_detail(db):
    (line,) = tools.get_purchase_order(db, order_no="PO-00005")["lines"]
    assert (line["arrival_date"], line["days_late"]) == ("2026-10-08", 7)


def test_paging_through_all_orders(db):
    orders, cursor = [], None
    while True:
        res = tools.search_customer_orders(db, limit=10, cursor=cursor)
        orders += res["orders"]
        if not (cursor := res["next_cursor"]):
            break
    assert len(orders) == 60 and orders[-1]["order_no"] == "CO-00020"
