"""Map IFS Cloud OData projections to the same tool outputs the demo connector returns.

Entity sets and field names follow IFS Cloud projection naming (PascalCase, ``Contract``
for site, ``Objstate`` for status, ``VendorNo`` for supplier on purchase orders). They
live in :data:`PROJECTIONS` so they can be adjusted to an instance's ``$metadata``
without touching the mapping logic. Inputs are validated with the same pydantic models
as the demo tools, so both connectors reject exactly the same arguments.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from ..models import (
    CustomerOrderInput,
    InventoryLevelInput,
    InventoryShortagesInput,
    OpenPurchaseOrdersInput,
    PurchaseOrderInput,
    SearchCustomerOrdersInput,
    SupplierPerformanceInput,
)
from ..paging import page as paged
from ..tools import summarise_order, summarise_purchase_order, summarise_shortages
from .client import ODataClient
from .query import Query, contains_clause, eq, order

PROJECTIONS: dict[str, tuple[str, str]] = {
    "customer_order": ("CustomerOrderHandling", "CustomerOrderSet"),
    "customer_order_line": ("CustomerOrderHandling", "CustomerOrderLineSet"),
    "inventory_part": ("InventoryPartHandling", "InventoryPartSet"),
    "inventory_part_in_stock": ("InventoryPartInStockHandling", "InventoryPartInStockSet"),
    "purchase_order": ("PurchaseOrderHandling", "PurchaseOrderSet"),
    "purchase_order_line": ("PurchaseOrderHandling", "PurchaseOrderLineSet"),
}


def iso_date(value: str | None) -> str | None:
    """IFS returns ``Edm.Date`` as ``2026-03-01`` and timestamps as ``2026-03-01T...``."""
    return value[:10] if value else None


def _d(value: str) -> date:
    """Validated ISO string -> ``date`` so it is sent as an unquoted Edm.Date literal."""
    return date.fromisoformat(value)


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
        skip=args.offset,
    )  # fmt: skip
    if args.customer:
        q.either(eq("CustomerNo", args.customer), contains_clause("CustomerName", args.customer))
    if args.status:
        q.where("Objstate", "eq", args.status)
    if args.date_from:
        q.where("DateEntered", "ge", _d(args.date_from))
    if args.date_to:
        q.where("DateEntered", "le", _d(args.date_to))
    page = _get(client, "customer_order", q, max_rows=args.limit + 1)
    headers, truncated, next_cursor = paged(page.rows, args.offset, args.limit, args.filters())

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
    return {
        "orders": orders,
        "count": len(orders),
        "truncated": truncated,
        "next_cursor": next_cursor,
    }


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


_PO_LINE_FIELDS = [
    "OrderNo", "LineNo", "VendorNo", "VendorName", "Contract", "Objstate", "PartNo",
    "BuyQtyDue", "PlannedReceiptDate", "ArrivalDate",
]  # fmt: skip


def _supplier_filter(q: Query, supplier: str | None) -> None:
    if supplier:
        q.either(eq("VendorNo", supplier), contains_clause("VendorName", supplier))


def _days(later: str, earlier: str) -> int:
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


def list_open_purchase_orders(client: ODataClient, **kwargs: Any) -> dict[str, Any]:
    args = OpenPurchaseOrdersInput(**kwargs)
    ref = args.as_of or date.today().isoformat()
    q = Query(
        select=_PO_LINE_FIELDS,
        orderby=[order("PlannedReceiptDate"), order("OrderNo"), order("LineNo")],
        top=args.limit + 1,
        skip=args.offset,
    )
    q.where("ArrivalDate", "eq", None)
    q.where("Objstate", "ne", "Closed").where("Objstate", "ne", "Cancelled")
    _supplier_filter(q, args.supplier)
    if args.overdue_only:
        q.where("PlannedReceiptDate", "lt", _d(ref))
    page = _get(client, "purchase_order_line", q, max_rows=args.limit + 1)
    rows, truncated, next_cursor = paged(page.rows, args.offset, args.limit, args.filters())
    lines = []
    for r in rows:
        planned = iso_date(r["PlannedReceiptDate"])
        late = max(_days(ref, planned), 0)
        lines.append(
            {
                "order_no": r["OrderNo"],
                "line_no": int(r["LineNo"]),
                "supplier_id": r["VendorNo"],
                "supplier_name": r.get("VendorName"),
                "site": r["Contract"],
                "status": r["Objstate"],
                "part_no": r["PartNo"],
                "buy_qty_due": r["BuyQtyDue"],
                "planned_receipt_date": planned,
                "days_overdue": late,
                "overdue": late > 0,
            }
        )
    return {
        "as_of": ref,
        "lines": lines,
        "count": len(lines),
        "truncated": truncated,
        "next_cursor": next_cursor,
    }


def supplier_performance(client: ODataClient, **kwargs: Any) -> dict[str, Any]:
    """On-time rate computed client-side from received PO lines (same rule as the demo)."""
    args = SupplierPerformanceInput(**kwargs)
    q = Query(select=["VendorNo", "VendorName", "PlannedReceiptDate", "ArrivalDate"])
    q.where("ArrivalDate", "ne", None)
    _supplier_filter(q, args.supplier)
    if args.date_from:
        q.where("PlannedReceiptDate", "ge", _d(args.date_from))
    if args.date_to:
        q.where("PlannedReceiptDate", "le", _d(args.date_to))
    page = _get(client, "purchase_order_line", q)

    stats: dict[str, dict[str, Any]] = {}
    for r in page.rows:
        s = stats.setdefault(
            r["VendorNo"],
            {"name": r.get("VendorName"), "lines": 0, "on_time": 0, "late_days": 0},
        )
        late = _days(iso_date(r["ArrivalDate"]), iso_date(r["PlannedReceiptDate"]))
        s["lines"] += 1
        s["on_time"] += late <= 0
        s["late_days"] += max(late, 0)
    suppliers = [
        {
            "supplier_id": vid,
            "supplier_name": s["name"],
            "contact_email": None,  # not on PurchaseOrderLineSet
            "received_lines": s["lines"],
            "on_time_lines": s["on_time"],
            "avg_days_late": round(s["late_days"] / s["lines"], 2),
            "on_time_rate": round(s["on_time"] / s["lines"], 3),
        }
        for vid, s in stats.items()
    ]
    suppliers.sort(key=lambda r: (-r["on_time_rate"], r["supplier_id"]))
    out: dict[str, Any] = {"suppliers": suppliers, "count": len(suppliers)}
    if page.truncated:
        out["truncated"] = True  # rate is based on a capped sample
    return out


def get_customer_order(client: ODataClient, **kwargs: Any) -> dict[str, Any]:
    order_no = CustomerOrderInput(**kwargs).order_no
    hq = Query(
        select=[
            "OrderNo", "CustomerNo", "CustomerName", "Contract", "Objstate", "DateEntered",
            "WantedDeliveryDate", "CurrencyCode",
        ],
        top=1,
    )  # fmt: skip
    hq.where("OrderNo", "eq", order_no)
    found = _get(client, "customer_order", hq, max_rows=1).rows
    if not found:
        return {"order_no": order_no, "found": False, "lines": []}
    h = found[0]
    header = {
        "order_no": h["OrderNo"],
        "customer_id": h["CustomerNo"],
        "customer_name": h.get("CustomerName"),
        "site": h["Contract"],
        "status": h["Objstate"],
        "date_entered": iso_date(h["DateEntered"]),
        "wanted_delivery_date": iso_date(h.get("WantedDeliveryDate")),
        "currency_code": h.get("CurrencyCode"),
    }
    lq = Query(
        select=["LineNo", "PartNo", "CatalogDesc", "BuyQtyDue", "SaleUnitPrice"],
        orderby=[order("LineNo")],
    )
    lq.where("OrderNo", "eq", order_no)
    raw_lines = _get(client, "customer_order_line", lq).rows

    available: dict[str, float] = defaultdict(float)
    parts = sorted({r["PartNo"] for r in raw_lines})
    if parts:
        sq = Query(select=["PartNo", "QtyOnhand", "QtyReserved"])
        sq.where("Contract", "eq", header["site"]).any_of("PartNo", parts)
        for s in _get(client, "inventory_part_in_stock", sq).rows:
            available[s["PartNo"]] += s["QtyOnhand"] - s["QtyReserved"]
    lines = [
        {
            "line_no": int(r["LineNo"]),
            "part_no": r["PartNo"],
            "description": r.get("CatalogDesc"),
            "buy_qty_due": r["BuyQtyDue"],
            "sale_unit_price": r["SaleUnitPrice"],
            "line_value": round(r["BuyQtyDue"] * r["SaleUnitPrice"], 2),
            "qty_available_at_site": available[r["PartNo"]],
        }
        for r in sorted(raw_lines, key=lambda r: int(r["LineNo"]))
    ]
    return summarise_order(header, lines)


def inventory_shortages(client: ODataClient, **kwargs: Any) -> dict[str, Any]:
    """Shortages computed client-side from parts, stock and open PO lines (same rule as demo)."""
    args = InventoryShortagesInput(**kwargs)
    ref = args.as_of or date.today().isoformat()
    pq = Query(select=["PartNo", "Contract", "Description", "UnitMeas", "SafetyStock"])
    sq = Query(select=["PartNo", "Contract", "QtyOnhand", "QtyReserved"])
    oq = Query(select=["PartNo", "Contract", "BuyQtyDue", "PlannedReceiptDate"])
    oq.where("ArrivalDate", "eq", None)
    oq.where("Objstate", "ne", "Closed").where("Objstate", "ne", "Cancelled")
    if args.site:
        for q in (pq, sq, oq):
            q.where("Contract", "eq", args.site)
    pages = [_get(client, e, q) for e, q in (
        ("inventory_part", pq), ("inventory_part_in_stock", sq), ("purchase_order_line", oq)
    )]  # fmt: skip
    parts, stock_rows, po_rows = (p.rows for p in pages)

    available: dict[tuple[str, str], float] = defaultdict(float)
    for s in stock_rows:
        available[s["PartNo"], s["Contract"]] += s["QtyOnhand"] - s["QtyReserved"]
    on_order: dict[tuple[str, str], float] = defaultdict(float)
    earliest: dict[tuple[str, str], str] = {}
    for r in po_rows:
        key = (r["PartNo"], r["Contract"])
        on_order[key] += r["BuyQtyDue"]
        planned = iso_date(r["PlannedReceiptDate"])
        earliest[key] = min(earliest.get(key, planned), planned)

    rows = []
    for p in parts:
        key = (p["PartNo"], p["Contract"])
        if available[key] >= p["SafetyStock"]:
            continue
        rows.append(
            {
                "part_no": p["PartNo"],
                "description": p["Description"],
                "site": p["Contract"],
                "unit_meas": p["UnitMeas"],
                "qty_available": available[key],
                "safety_stock": p["SafetyStock"],
                "shortfall": p["SafetyStock"] - available[key],
                "qty_on_order": on_order.get(key, 0),
                "earliest_planned_receipt": earliest.get(key),
            }
        )
    rows.sort(key=lambda r: (-r["shortfall"], r["site"], r["part_no"]))
    out = summarise_shortages(rows, ref, args.limit)
    if any(p.truncated for p in pages):
        out["truncated"] = True  # computed from a capped sample
    return out


def get_purchase_order(client: ODataClient, **kwargs: Any) -> dict[str, Any]:
    """Header from PurchaseOrderSet, lines from PurchaseOrderLineSet (same rules as demo)."""
    args = PurchaseOrderInput(**kwargs)
    ref = args.as_of or date.today().isoformat()
    hq = Query(
        select=[
            "OrderNo", "VendorNo", "VendorName", "Contract", "Objstate", "OrderDate",
            "CurrencyCode",
        ],
        top=1,
    )  # fmt: skip
    hq.where("OrderNo", "eq", args.order_no)
    found = _get(client, "purchase_order", hq, max_rows=1).rows
    if not found:
        return {"order_no": args.order_no, "found": False, "lines": []}
    h = found[0]
    header = {
        "order_no": h["OrderNo"],
        "supplier_id": h["VendorNo"],
        "supplier_name": h.get("VendorName"),
        "site": h["Contract"],
        "status": h["Objstate"],
        "order_date": iso_date(h.get("OrderDate")),
        "currency_code": h.get("CurrencyCode"),
    }
    lq = Query(
        select=[
            "LineNo", "PartNo", "Description", "BuyQtyDue", "BuyUnitPrice",
            "PlannedReceiptDate", "ArrivalDate",
        ],
        orderby=[order("LineNo")],
    )  # fmt: skip
    lq.where("OrderNo", "eq", args.order_no)
    lines = [
        {
            "line_no": int(r["LineNo"]),
            "part_no": r["PartNo"],
            "description": r.get("Description"),
            "buy_qty_due": r["BuyQtyDue"],
            "buy_unit_price": r["BuyUnitPrice"],
            "line_value": round(r["BuyQtyDue"] * r["BuyUnitPrice"], 2),
            "planned_receipt_date": iso_date(r["PlannedReceiptDate"]),
            "arrival_date": iso_date(r.get("ArrivalDate")),
        }
        for r in sorted(
            _get(client, "purchase_order_line", lq).rows, key=lambda r: int(r["LineNo"])
        )
    ]
    return summarise_purchase_order(header, lines, ref)
