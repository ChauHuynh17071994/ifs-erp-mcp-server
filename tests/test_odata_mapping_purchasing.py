import httpx
from odata_fakes import make_client

from ifs_erp_mcp.odata import mapping


def line(order_no, vendor, planned, arrival=None, line_no=1, state="Released"):
    return {
        "OrderNo": order_no, "LineNo": str(line_no), "VendorNo": vendor,
        "VendorName": f"Vendor {vendor}", "Contract": "HEL1", "Objstate": state,
        "PartNo": "P-101", "BuyQtyDue": 10, "PlannedReceiptDate": planned,
        "ArrivalDate": arrival,
    }  # fmt: skip


def capture(rows):
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"value": rows})

    client, _ = make_client(handler)
    return client, seen


def test_open_purchase_orders_overdue_days_and_filter():
    client, seen = capture(
        [line("PO-1", "S1", "2026-03-01"), line("PO-2", "S1", "2026-03-20T00:00:00Z")]
    )
    out = mapping.list_open_purchase_orders(client, supplier="S1", as_of="2026-03-10")
    a, b = out["lines"]
    assert (a["days_overdue"], a["overdue"], a["line_no"]) == (9, True, 1)
    assert (b["days_overdue"], b["overdue"]) == (0, False)
    assert b["planned_receipt_date"] == "2026-03-20"
    assert out["as_of"] == "2026-03-10" and out["count"] == 2
    f = seen[0].url.params["$filter"]
    assert f.startswith("ArrivalDate eq null and Objstate ne 'Closed' and Objstate ne 'Cancelled'")
    assert "(VendorNo eq 'S1' or contains(VendorName,'S1'))" in f
    assert "PlannedReceiptDate lt" not in f


def test_open_purchase_orders_overdue_only_pushes_filter_down():
    client, seen = capture([])
    mapping.list_open_purchase_orders(client, overdue_only=True, as_of="2026-03-10")
    assert "PlannedReceiptDate lt 2026-03-10" in seen[0].url.params["$filter"]


def test_supplier_performance_matches_demo_rule():
    rows = [
        line("PO-1", "S1", "2026-03-01", "2026-03-01"),
        line("PO-2", "S1", "2026-03-01", "2026-03-04"),
        line("PO-3", "S2", "2026-03-01", "2026-02-27"),
    ]
    client, seen = capture(rows)
    out = mapping.supplier_performance(client, date_from="2026-01-01")
    s2, s1 = out["suppliers"]
    assert (s2["supplier_id"], s2["on_time_rate"], s2["avg_days_late"]) == ("S2", 1.0, 0.0)
    assert (s1["received_lines"], s1["on_time_lines"], s1["on_time_rate"]) == (2, 1, 0.5)
    assert s1["avg_days_late"] == 1.5
    assert "truncated" not in out
    f = seen[0].url.params["$filter"]
    assert f == "ArrivalDate ne null and PlannedReceiptDate ge 2026-01-01"
