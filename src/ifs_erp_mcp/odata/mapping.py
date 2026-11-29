"""Map IFS Cloud OData projections to the same tool outputs the demo connector returns.

Entity sets and field names follow IFS Cloud projection naming (PascalCase, ``Contract``
for site, ``Objstate`` for status, ``VendorNo`` for supplier on purchase orders). They
live in :data:`PROJECTIONS` so they can be adjusted to an instance's ``$metadata``
without touching the mapping logic. Inputs are validated with the same pydantic models
as the demo tools, so both connectors reject exactly the same arguments.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..models import InventoryLevelInput, SearchCustomerOrdersInput
from .client import ODataClient
from .query import Query, contains_clause, eq, order

PROJECTIONS: dict[str, tuple[str, str]] = {
    "customer_order": ("CustomerOrderHandling", "CustomerOrderSet"),
    "customer_order_line": ("CustomerOrderHandling", "CustomerOrderLineSet"),
    "inventory_part": ("InventoryPartHandling", "InventoryPartSet"),
    "inventory_part_in_stock": ("InventoryPartInStockHandling", "InventoryPartInStockSet"),
    "purchase_order_line": ("PurchaseOrderHandling", "PurchaseOrderLineSet"),
}


def iso_date(value: str | None) -> str | None:
    """IFS returns ``Edm.Date`` as ``2026-03-01`` and timestamps as ``2026-03-01T...``."""
    return value[:10] if value else None


def _get(client: ODataClient, entity: str, query: Query, max_rows: int | None = None):
    service, entity_set = PROJECTIONS[entity]
    return client.get(service, entity_set, query, max_rows=max_rows)


def search_customer_orders(client: ODataClient, **kwargs: Any) -> dict[str, Any]:
    args = SearchCustomerOrdersInput(**kwargs)
    q = Query(
        select=[
            "OrderNo", "CustomerNo", "CustomerName", "Contract", "Objstate", "DateEntered",
            "WantedDeliveryDate", "CurrencyCode",
        ],
        orderby=[order("DateEntered", desc=True), order("OrderNo")],
        top=args.limit + 1,
    )  # fmt: skip
    if args.customer:
        q.either(eq("CustomerNo", args.customer), contains_clause("CustomerName", args.customer))
    if args.status:
        q.where("Objstate", "eq", args.status)
    if args.date_from:
        q.where("DateEntered", "ge", args.date_from)
    if args.date_to:
        q.where("DateEntered", "le", args.date_to)
    page = _get(client, "customer_order", q, max_rows=args.limit + 1)
    headers = page.rows[: args.limit]
    truncated = page.truncated or len(page.rows) > args.limit

    values: dict[str, float] = defaultdict(float)
    if headers:
        lq = Query(select=["OrderNo", "BuyQtyDue", "SaleUnitPrice"])
        lq.any_of("OrderNo", [h["OrderNo"] for h in headers])
        for line in _get(client, "customer_order_line", lq).rows:
            values[line["OrderNo"]] += line["BuyQtyDue"] * line["SaleUnitPrice"]

    orders = [
        {
            "order_no": h["OrderNo"],
            "customer_id": h["CustomerNo"],
            "customer_name": h.get("CustomerName"),
            "site": h["Contract"],
            "status": h["Objstate"],
            "date_entered": iso_date(h["DateEntered"]),
            "wanted_delivery_date": iso_date(h.get("WantedDeliveryDate")),
            "order_value": round(values[h["OrderNo"]], 2) if h["OrderNo"] in values else None,
            "currency_code": h.get("CurrencyCode"),
        }
        for h in headers
    ]
    return {"orders": orders, "count": len(orders), "truncated": truncated}


def get_inventory_level(client: ODataClient, **kwargs: Any) -> dict[str, Any]:
    args = InventoryLevelInput(**kwargs)
    pq = Query(select=["PartNo", "Contract", "Description", "UnitMeas", "SafetyStock"])
    pq.where("PartNo", "eq", args.part_no)
    sq = Query(select=["PartNo", "Contract", "QtyOnhand", "QtyReserved"])
    sq.where("PartNo", "eq", args.part_no)
    if args.site:
        pq.where("Contract", "eq", args.site)
        sq.where("Contract", "eq", args.site)
    parts = _get(client, "inventory_part", pq).rows
    stock: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for s in _get(client, "inventory_part_in_stock", sq).rows:
        stock[s["Contract"]][0] += s["QtyOnhand"]
        stock[s["Contract"]][1] += s["QtyReserved"]

    sites = []
    for p in sorted(parts, key=lambda p: p["Contract"]):
        onhand, reserved = stock[p["Contract"]]
        available = onhand - reserved
        sites.append(
            {
                "part_no": p["PartNo"],
                "description": p["Description"],
                "site": p["Contract"],
                "unit_meas": p["UnitMeas"],
                "qty_onhand": onhand,
                "qty_reserved": reserved,
                "qty_available": available,
                "safety_stock": p["SafetyStock"],
                "below_safety_stock": available < p["SafetyStock"],
            }
        )
    return {
        "part_no": args.part_no,
        "found": bool(sites),
        "sites": sites,
        "total_available": sum(s["qty_available"] for s in sites),
    }
