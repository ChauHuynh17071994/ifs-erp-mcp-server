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


ORDERS = [
    {
        "OrderNo": "CO-1002", "CustomerNo": "C100", "CustomerName": "Nordic Machines Oy",
        "Contract": "HEL1", "Objstate": "Released", "DateEntered": "2026-03-04T08:12:00Z",
        "WantedDeliveryDate": "2026-03-20", "CurrencyCode": "EUR",
    },
    {
        "OrderNo": "CO-1001", "CustomerNo": "C100", "CustomerName": "Nordic Machines Oy",
        "Contract": "HEL1", "Objstate": "Released", "DateEntered": "2026-03-01",
        "WantedDeliveryDate": None, "CurrencyCode": "EUR",
    },
]  # fmt: skip
LINES = [
    {"OrderNo": "CO-1002", "BuyQtyDue": 2, "SaleUnitPrice": 100.5},
    {"OrderNo": "CO-1002", "BuyQtyDue": 1, "SaleUnitPrice": 10},
]


def test_customer_orders_maps_fields_and_sums_lines():
    handler, seen = router({"CustomerOrderSet": ORDERS, "CustomerOrderLineSet": LINES})
    client, _ = make_client(handler)
    out = mapping.search_customer_orders(
        client, customer="Nordic", status="Released", date_from="2026-03-01"
    )
    assert out["count"] == 2 and not out["truncated"]
    first, second = out["orders"]
    assert first == {
        "order_no": "CO-1002",
        "customer_id": "C100",
        "customer_name": "Nordic Machines Oy",
        "site": "HEL1",
        "status": "Released",
        "date_entered": "2026-03-04",
        "wanted_delivery_date": "2026-03-20",
        "order_value": 211.0,
        "currency_code": "EUR",
    }
    assert second["order_value"] is None and second["wanted_delivery_date"] is None
    f = seen[0].url.params["$filter"]
    assert "(CustomerNo eq 'Nordic' or contains(CustomerName,'Nordic'))" in f
    assert "Objstate eq 'Released'" in f
    assert "DateEntered ge 2026-03-01" in f
    assert seen[1].url.params["$filter"] == "(OrderNo eq 'CO-1002' or OrderNo eq 'CO-1001')"


def test_customer_orders_limit_truncates():
    handler, _ = router({"CustomerOrderSet": ORDERS, "CustomerOrderLineSet": []})
    client, _ = make_client(handler)
    out = mapping.search_customer_orders(client, limit=1)
    assert out["count"] == 1 and out["truncated"]


def test_customer_orders_no_results_skips_line_query():
    handler, seen = router({"CustomerOrderSet": []})
    client, _ = make_client(handler)
    assert mapping.search_customer_orders(client)["orders"] == []
    assert len(seen) == 1


def test_same_validation_as_demo_connector():
    client, _ = make_client(lambda req: httpx.Response(500))
    with pytest.raises(ValidationError):
        mapping.search_customer_orders(client, status="Shipped")
    with pytest.raises(ValidationError):
        mapping.get_inventory_level(client, part_no="not a part")


def test_inventory_aggregates_locations_per_site():
    parts = [
        {"PartNo": "P-101", "Contract": "TMP1", "Description": "Gearbox", "UnitMeas": "pcs",
         "SafetyStock": 5},
        {"PartNo": "P-101", "Contract": "HEL1", "Description": "Gearbox", "UnitMeas": "pcs",
         "SafetyStock": 10},
    ]  # fmt: skip
    stock = [
        {"PartNo": "P-101", "Contract": "HEL1", "QtyOnhand": 8, "QtyReserved": 2},
        {"PartNo": "P-101", "Contract": "HEL1", "QtyOnhand": 4, "QtyReserved": 0},
    ]
    handler, seen = router({"InventoryPartSet": parts, "InventoryPartInStockSet": stock})
    client, _ = make_client(handler)
    out = mapping.get_inventory_level(client, part_no="p-101")
    hel, tmp = out["sites"]
    assert (hel["site"], hel["qty_onhand"], hel["qty_available"]) == ("HEL1", 12, 10)
    assert hel["below_safety_stock"] is False
    assert (tmp["site"], tmp["qty_available"], tmp["below_safety_stock"]) == ("TMP1", 0, True)
    assert out["total_available"] == 10 and out["found"]
    assert seen[0].url.params["$filter"] == "PartNo eq 'P-101'"


def test_inventory_unknown_part():
    handler, _ = router({"InventoryPartSet": [], "InventoryPartInStockSet": []})
    client, _ = make_client(handler)
    out = mapping.get_inventory_level(client, part_no="P-999", site="HEL1")
    assert out == {"part_no": "P-999", "found": False, "sites": [], "total_available": 0}
