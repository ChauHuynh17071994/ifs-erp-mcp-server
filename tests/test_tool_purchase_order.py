import pytest
from pydantic import ValidationError

from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.tools import get_purchase_order, summarise_purchase_order


@pytest.fixture
def db(demo_db):
    database = ReadOnlyDatabase(demo_db)
    yield database
    database.close()


def test_open_overdue_order(db):
    po = get_purchase_order(db, order_no="po-00025", as_of="2026-11-15")
    assert po["found"] and po["open"] and po["order_no"] == "PO-00025"
    assert po["status"] == "Released" and po["supplier_name"]
    (line,) = po["lines"]
    assert line["received"] is False and line["arrival_date"] is None
    assert line["overdue"] is True
    assert line["days_late"] == 127  # 2026-07-11 -> 2026-11-15
    assert po["open_lines"] == 1 and po["overdue_lines"] == 1
    assert po["order_value"] == pytest.approx(248 * 145.0)


def test_received_late_order(db):
    po = get_purchase_order(db, order_no="PO-00005", as_of="2026-11-15")
    (line,) = po["lines"]
    assert line["received"] and line["arrival_date"] == "2026-10-08"
    assert line["days_late"] == 7 and line["overdue"] is False
    assert po["open"] is False and po["open_lines"] == 0


def test_open_line_not_yet_due(db):
    po = get_purchase_order(db, order_no="PO-00014", as_of="2026-11-15")
    assert po["lines"][0]["days_late"] == 0 and po["overdue_lines"] == 0


def test_unknown_order(db):
    assert get_purchase_order(db, order_no="PO-99999") == {
        "order_no": "PO-99999",
        "found": False,
        "lines": [],
    }


@pytest.mark.parametrize("bad", ["CO-00001", "PO-", "PO-1; DROP TABLE x"])
def test_order_number_is_validated(db, bad):
    with pytest.raises(ValidationError):
        get_purchase_order(db, order_no=bad)


def test_cancelled_lines_are_never_overdue():
    header = {"order_no": "PO-1", "status": "Cancelled"}
    lines = [
        {
            "line_no": 1, "line_value": 10.0, "planned_receipt_date": "2026-01-01",
            "arrival_date": None,
        }
    ]  # fmt: skip
    po = summarise_purchase_order(header, lines, "2026-02-01")
    assert po["open"] is False and po["overdue_lines"] == 0
