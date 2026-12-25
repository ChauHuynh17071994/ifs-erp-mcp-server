import httpx
import pytest
from odata_fakes import make_client
from pydantic import ValidationError

from ifs_erp_mcp.odata import mapping


def router(routes):
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        entity_set = req.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"value": routes[entity_set]})

    return handler, seen


HEADER = {
    "OrderNo": "CO-77", "CustomerNo": "C100", "CustomerName": "Nordic Machines Oy",
    "Contract": "HEL1", "Objstate": "Released", "DateEntered": "2026-03-04T08:12:00Z",
    "WantedDeliveryDate": "2026-03-20", "CurrencyCode": "EUR",
}  # fmt: skip
ORDER_LINES = [
    {"LineNo": "2", "PartNo": "P-1", "CatalogDesc": "Shaft", "BuyQtyDue": 5, "SaleUnitPrice": 10},
    {"LineNo": "1", "PartNo": "P-1", "CatalogDesc": "Shaft", "BuyQtyDue": 4, "SaleUnitPrice": 10},
    {"LineNo": "3", "PartNo": "P-2", "CatalogDesc": "Seal", "BuyQtyDue": 1, "SaleUnitPrice": 2.5},
]
STOCK = [
    {"PartNo": "P-1", "QtyOnhand": 6, "QtyReserved": 0},
    {"PartNo": "P-1", "QtyOnhand": 3, "QtyReserved": 2},
    {"PartNo": "P-2", "QtyOnhand": 1, "QtyReserved": 0},
]


def test_customer_order_lines_share_stock_in_line_order():
    handler, seen = router(
        {
            "CustomerOrderSet": [HEADER],
            "CustomerOrderLineSet": ORDER_LINES,
            "InventoryPartInStockSet": STOCK,
        }
    )
    client, _ = make_client(handler)
    out = mapping.get_customer_order(client, order_no="co-77")
    assert out["found"] and out["date_entered"] == "2026-03-04" and out["open"]
    assert [line["line_no"] for line in out["lines"]] == [1, 2, 3]
    # 7 available for P-1: line 1 (4) fits, line 2 (4 + 5) does not
    assert [line["can_ship"] for line in out["lines"]] == [True, False, True]
    assert out["can_ship_complete"] is False and out["order_value"] == 92.5
    assert seen[0].url.params["$filter"] == "OrderNo eq 'CO-77'"
    stock_filter = seen[2].url.params["$filter"]
    assert "Contract eq 'HEL1'" in stock_filter
    assert "(PartNo eq 'P-1' or PartNo eq 'P-2')" in stock_filter


def test_unknown_customer_order_stops_after_header():
    handler, seen = router({"CustomerOrderSet": []})
    client, _ = make_client(handler)
    assert mapping.get_customer_order(client, order_no="CO-1")["found"] is False
    assert len(seen) == 1


PARTS = [
    {"PartNo": "P-1", "Contract": "HEL1", "Description": "Shaft", "UnitMeas": "pcs",
     "SafetyStock": 10},
    {"PartNo": "P-2", "Contract": "HEL1", "Description": "Seal", "UnitMeas": "set",
     "SafetyStock": 50},
    {"PartNo": "P-3", "Contract": "HEL1", "Description": "Belt", "UnitMeas": "pcs",
     "SafetyStock": 1},
]  # fmt: skip
PART_STOCK = [
    {"PartNo": "P-1", "Contract": "HEL1", "QtyOnhand": 8, "QtyReserved": 2},
    {"PartNo": "P-2", "Contract": "HEL1", "QtyOnhand": 20, "QtyReserved": 0},
    {"PartNo": "P-3", "Contract": "HEL1", "QtyOnhand": 5, "QtyReserved": 0},
]
OPEN_LINES = [
    {"PartNo": "P-1", "Contract": "HEL1", "BuyQtyDue": 3, "PlannedReceiptDate": "2026-11-30"},
    {"PartNo": "P-1", "Contract": "HEL1", "BuyQtyDue": 2, "PlannedReceiptDate": "2026-11-01"},
]


def test_inventory_shortages_from_parts_stock_and_open_lines():
    handler, seen = router(
        {
            "InventoryPartSet": PARTS,
            "InventoryPartInStockSet": PART_STOCK,
            "PurchaseOrderLineSet": OPEN_LINES,
        }
    )
    client, _ = make_client(handler)
    out = mapping.inventory_shortages(client, site="hel1", as_of="2026-11-15")
    assert [r["part_no"] for r in out["shortages"]] == ["P-2", "P-1"]
    seal, shaft = out["shortages"]
    assert seal["shortfall"] == 30 and seal["qty_on_order"] == 0 and not seal["covered"]
    assert shaft["qty_available"] == 6 and shaft["qty_on_order"] == 5 and shaft["covered"]
    assert shaft["earliest_planned_receipt"] == "2026-11-01" and shaft["receipt_overdue"]
    assert out["uncovered"] == 1 and out["as_of"] == "2026-11-15"
    assert all("Contract eq 'HEL1'" in r.url.params["$filter"] for r in seen)
    assert "ArrivalDate eq null" in seen[2].url.params["$filter"]


def test_shortage_rule_matches_demo_validation():
    client, _ = make_client(lambda req: httpx.Response(500))
    with pytest.raises(ValidationError):
        mapping.inventory_shortages(client, site="not a site")
