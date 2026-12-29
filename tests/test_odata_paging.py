"""Cursor paging on the IFS OData connector maps to $top/$skip."""

import httpx
from odata_fakes import make_client

from ifs_erp_mcp.odata import mapping
from ifs_erp_mcp.odata.query import Query
from ifs_erp_mcp.odata.settings import IfsSettings

SETTINGS = IfsSettings(
    base_url="https://ifs.example.com", client_id="mcp-reader", client_secret="s3cr3t"
)

PO_LINES = [
    {
        "OrderNo": f"PO-{i:03d}", "LineNo": "1", "VendorNo": "S2001", "VendorName": "Baltic",
        "Contract": "HEL1", "Objstate": "Released", "PartNo": "P-101", "BuyQtyDue": 5,
        "PlannedReceiptDate": f"2026-03-{i + 1:02d}", "ArrivalDate": None,
    }
    for i in range(7)
]  # fmt: skip


def skipping_server(rows):
    """Serve ``rows`` honouring $top and $skip, like IFS does."""
    seen = []

    def handler(req: httpx.Request):
        seen.append(dict(req.url.params))
        skip = int(req.url.params.get("$skip", 0))
        top = int(req.url.params.get("$top", len(rows)))
        return httpx.Response(200, json={"value": rows[skip : skip + top]})

    return handler, seen


def test_query_emits_skip_only_when_set():
    assert "$skip" not in Query(top=5).params()
    assert Query(top=5, skip=10).params()["$skip"] == "10"


def test_open_po_pages_walk_the_whole_set():
    handler, seen = skipping_server(PO_LINES)
    client, _ = make_client(handler, SETTINGS)
    cursor, got = None, []
    while True:
        res = mapping.list_open_purchase_orders(client, as_of="2026-03-31", limit=3, cursor=cursor)
        got += [r["order_no"] for r in res["lines"]]
        cursor = res["next_cursor"]
        if cursor is None:
            break
    assert got == [r["OrderNo"] for r in PO_LINES]
    assert [p.get("$skip") for p in seen] == [None, "3", "6"]
    assert all(p["$top"] == "4" for p in seen)
    assert seen[0]["$orderby"].endswith("LineNo asc")


def test_customer_order_cursor_sends_skip():
    orders = [
        {
            "OrderNo": f"CO-{i:04d}", "CustomerNo": "C100", "CustomerName": "Nordic",
            "Contract": "HEL1", "Objstate": "Released", "DateEntered": "2026-03-01",
            "WantedDeliveryDate": None, "CurrencyCode": "EUR",
        }
        for i in range(5)
    ]  # fmt: skip

    def handler(req: httpx.Request):
        if req.url.path.endswith("CustomerOrderLineSet"):
            return httpx.Response(200, json={"value": []})
        return skipping_server(orders)[0](req)

    client, _ = make_client(handler, SETTINGS)
    first = mapping.search_customer_orders(client, limit=2)
    assert first["truncated"] and first["next_cursor"]
    second = mapping.search_customer_orders(client, limit=2, cursor=first["next_cursor"])
    assert [o["order_no"] for o in second["orders"]] == ["CO-0002", "CO-0003"]
