import pytest

from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.tools import supplier_performance


@pytest.fixture
def db(demo_db):
    with ReadOnlyDatabase(demo_db) as d:
        yield d


def test_all_suppliers_ranked(db):
    res = supplier_performance(db)
    rates = [s["on_time_rate"] for s in res["suppliers"]]
    assert res["count"] == 5 and rates == sorted(rates, reverse=True)
    assert all(0.0 <= r <= 1.0 for r in rates)


def test_rate_matches_raw_counts(db):
    s = supplier_performance(db, supplier="S2002")["suppliers"][0]
    raw = db.query(
        "SELECT COUNT(*) AS n, SUM(l.arrival_date <= l.planned_receipt_date) AS ok "
        "FROM purchase_order_line l JOIN purchase_order po USING (order_no) "
        "WHERE po.supplier_id = 'S2002' AND l.arrival_date IS NOT NULL"
    )[0]
    assert (s["received_lines"], s["on_time_lines"]) == (raw["n"], raw["ok"])


def test_on_time_supplier_has_no_lateness(db):
    for s in supplier_performance(db)["suppliers"]:
        if s["on_time_rate"] == 1.0:
            assert s["avg_days_late"] == 0


def test_empty_date_range(db):
    assert supplier_performance(db, date_from="2030-01-01") == {"suppliers": [], "count": 0}
