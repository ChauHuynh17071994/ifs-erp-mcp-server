import httpx
import pytest
from odata_fakes import make_client
from pydantic import ValidationError

from ifs_erp_mcp import guardrails
from ifs_erp_mcp.odata import mapping


def router(routes):
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        entity_set = req.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"value": routes[entity_set]})

    return handler, seen


HEADER = {
    "OrderNo": "PO-00025", "VendorNo": "S2003", "VendorName": "Baltic Fasteners AB",
    "Contract": "TMP1", "Objstate": "Released", "OrderDate": "2026-06-20T09:00:00Z",
    "CurrencyCode": "EUR",
}  # fmt: skip
LINES = [
    {
        "LineNo": "2", "PartNo": "P-103", "Description": "Bearing", "BuyQtyDue": 10,
        "BuyUnitPrice": 2.5, "PlannedReceiptDate": "2026-07-01",
        "ArrivalDate": "2026-07-04T10:00:00Z",
    },
    {
        "LineNo": "1", "PartNo": "P-101", "Description": "Bolt", "BuyQtyDue": 4,
        "BuyUnitPrice": 10, "PlannedReceiptDate": "2026-07-11", "ArrivalDate": None,
    },
]  # fmt: skip


def test_maps_header_and_lines_with_lateness():
    handler, seen = router({"PurchaseOrderSet": [HEADER], "PurchaseOrderLineSet": LINES})
    client, _ = make_client(handler)
    po = mapping.get_purchase_order(client, order_no="po-00025", as_of="2026-07-15")
    assert po["found"] and po["supplier_id"] == "S2003" and po["order_date"] == "2026-06-20"
    first, second = po["lines"]
    assert first["line_no"] == 1 and not first["received"]
    assert first["days_late"] == 4 and first["overdue"]
    assert second["received"] and second["arrival_date"] == "2026-07-04"
    assert second["days_late"] == 3 and not second["overdue"]
    assert po["order_value"] == 65.0 and po["open_lines"] == 1 and po["overdue_lines"] == 1
    assert "OrderNo eq 'PO-00025'" in seen[0].url.params["$filter"]
    assert seen[1].url.params["$orderby"] == "LineNo asc"


def test_unknown_order_skips_the_line_query():
    handler, seen = router({"PurchaseOrderSet": []})
    client, _ = make_client(handler)
    assert mapping.get_purchase_order(client, order_no="PO-1")["found"] is False
    assert len(seen) == 1


def test_output_passes_the_same_guardrail_policy():
    handler, _ = router({"PurchaseOrderSet": [HEADER], "PurchaseOrderLineSet": LINES})
    client, _ = make_client(handler)
    po = mapping.get_purchase_order(client, order_no="PO-00025", as_of="2026-07-15")
    assert guardrails.apply("get_purchase_order", po)["lines"] == po["lines"]


def test_rejects_invalid_order_number_before_any_request():
    handler, seen = router({})
    client, _ = make_client(handler)
    with pytest.raises(ValidationError):
        mapping.get_purchase_order(client, order_no="PO-1' or 1 eq 1")
    assert seen == []
