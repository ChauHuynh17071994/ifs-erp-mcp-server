import pytest

from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.tools import get_inventory_level


@pytest.fixture
def db(demo_db):
    with ReadOnlyDatabase(demo_db) as d:
        yield d


def test_all_sites(db):
    res = get_inventory_level(db, part_no="P-101")
    assert res["found"] and [s["site"] for s in res["sites"]] == ["HEL1", "STO1", "TMP1"]
    assert res["total_available"] == sum(s["qty_available"] for s in res["sites"])


def test_single_site(db):
    res = get_inventory_level(db, part_no="P-101", site="HEL1")
    assert len(res["sites"]) == 1 and res["sites"][0]["site"] == "HEL1"


def test_available_is_onhand_minus_reserved(db):
    for s in get_inventory_level(db, part_no="P-104")["sites"]:
        assert s["qty_available"] == s["qty_onhand"] - s["qty_reserved"]
        assert s["below_safety_stock"] == (s["qty_available"] < s["safety_stock"])


def test_unknown_part(db):
    res = get_inventory_level(db, part_no="X-999")
    assert res == {"part_no": "X-999", "found": False, "sites": [], "total_available": 0}
