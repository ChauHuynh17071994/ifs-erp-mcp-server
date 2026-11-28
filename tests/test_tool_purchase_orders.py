import pytest

from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.seed import ANCHOR_DATE
from ifs_erp_mcp.tools import list_open_purchase_orders

AS_OF = ANCHOR_DATE.isoformat()


@pytest.fixture
def db(demo_db):
    with ReadOnlyDatabase(demo_db) as d:
        yield d


def test_only_unreceived_lines(db):
    res = list_open_purchase_orders(db, as_of=AS_OF, limit=100)
    assert res["count"] > 0
    assert all(line["status"] in {"Released", "Confirmed"} for line in res["lines"])


def test_overdue_only(db):
    all_open = list_open_purchase_orders(db, as_of=AS_OF, limit=100)
    overdue = list_open_purchase_orders(db, as_of=AS_OF, overdue_only=True, limit=100)
    assert 0 < overdue["count"] < all_open["count"]
    assert all(line["overdue"] and line["days_overdue"] > 0 for line in overdue["lines"])
    assert all(line["planned_receipt_date"] < AS_OF for line in overdue["lines"])


def test_supplier_filter_by_name(db):
    res = list_open_purchase_orders(db, supplier="Hydraulix", as_of=AS_OF, limit=100)
    assert {line["supplier_id"] for line in res["lines"]} <= {"S2003"}


def test_not_overdue_lines_have_zero_days(db):
    res = list_open_purchase_orders(db, as_of=AS_OF, limit=100)
    for line in res["lines"]:
        if not line["overdue"]:
            assert line["days_overdue"] == 0


def test_as_of_defaults_to_today(db):
    from datetime import date

    assert list_open_purchase_orders(db)["as_of"] == date.today().isoformat()
