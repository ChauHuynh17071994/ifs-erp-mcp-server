import pytest
from pydantic import ValidationError

from ifs_erp_mcp import guardrails
from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.tools import get_inventory_level, inventory_shortages

AS_OF = "2026-11-15"


@pytest.fixture
def db(demo_db):
    with ReadOnlyDatabase(demo_db) as d:
        yield d


def test_all_shortages(db):
    res = inventory_shortages(db, as_of=AS_OF, limit=200)
    assert res["count"] == 9 and res["uncovered"] == 8 and not res["truncated"]
    top = res["shortages"][0]
    assert (top["part_no"], top["site"], top["shortfall"]) == ("P-101", "TMP1", 87)


def test_sorted_by_shortfall(db):
    shortfalls = [r["shortfall"] for r in inventory_shortages(db, limit=200)["shortages"]]
    assert shortfalls == sorted(shortfalls, reverse=True)
    assert all(s > 0 for s in shortfalls)


def test_agrees_with_inventory_level(db):
    for row in inventory_shortages(db, limit=200)["shortages"]:
        level = get_inventory_level(db, part_no=row["part_no"], site=row["site"])["sites"][0]
        assert level["below_safety_stock"]
        assert level["qty_available"] == row["qty_available"]


def test_cover_from_an_overdue_purchase_order(db):
    rows = inventory_shortages(db, site="STO1", as_of=AS_OF)["shortages"]
    board = next(r for r in rows if r["part_no"] == "P-103")
    assert board["covered"] and board["qty_on_order"] == 248
    assert board["earliest_planned_receipt"] == "2026-07-11"
    assert board["receipt_overdue"] is True


def test_site_filter_is_case_insensitive(db):
    res = inventory_shortages(db, site="hel1", as_of=AS_OF)
    assert {r["site"] for r in res["shortages"]} == {"HEL1"} and res["count"] == 2


def test_limit_truncates(db):
    res = inventory_shortages(db, limit=3)
    assert res["count"] == 3 and res["truncated"] is True


@pytest.mark.parametrize("kwargs", [{"site": "hel-1"}, {"as_of": "15.11.2026"}, {"limit": 0}])
def test_rejects_bad_input(db, kwargs):
    with pytest.raises(ValidationError):
        inventory_shortages(db, **kwargs)


def test_guardrails_keep_shortage_columns(db):
    res = guardrails.apply("inventory_shortages", inventory_shortages(db, as_of=AS_OF))
    assert set(res["shortages"][0]) == guardrails.ALLOWED_COLUMNS["inventory_shortages"]
