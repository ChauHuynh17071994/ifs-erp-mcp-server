"""Business logic for each MCP tool.

Tools are plain functions over a :class:`ReadOnlyDatabase` so they can be unit-tested
without an MCP session. ``server.py`` registers them with FastMCP.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .db import ReadOnlyDatabase
from .models import (
    OPEN_CUSTOMER_ORDER_STATES,
    CustomerOrderInput,
    InventoryLevelInput,
    InventoryShortagesInput,
    OpenPurchaseOrdersInput,
    PurchaseOrderInput,
    SearchCustomerOrdersInput,
    SupplierPerformanceInput,
)
from .paging import page

DEFAULT_LIMIT = 50


def search_customer_orders(
    db: ReadOnlyDatabase,
    *,
    customer: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Find customer orders filtered by customer (id or name), status and entry-date range.

    When more orders match than ``limit``, ``next_cursor`` fetches the next page.
    """
    args = SearchCustomerOrdersInput(
        customer=customer,
        status=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        cursor=cursor,
    )
    customer, status, limit = args.customer, args.status, args.limit
    date_from, date_to = args.date_from, args.date_to
    where: list[str] = []
    params: list[Any] = []
    if customer:
        where.append("(co.customer_id = ? OR ci.name LIKE ?)")
        params += [customer, f"%{customer}%"]
    if status:
        where.append("co.objstate = ?")
        params.append(status)
    if date_from:
        where.append("co.date_entered >= ?")
        params.append(date_from)
    if date_to:
        where.append("co.date_entered <= ?")
        params.append(date_to)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    sql = f"""
        SELECT co.order_no, co.customer_id, ci.name AS customer_name, co.contract AS site,
               co.objstate AS status, co.date_entered, co.wanted_delivery_date,
               ROUND(SUM(l.buy_qty_due * l.sale_unit_price), 2) AS order_value,
               co.currency_code
        FROM customer_order co
        JOIN customer_info ci ON ci.customer_id = co.customer_id
        LEFT JOIN customer_order_line l ON l.order_no = co.order_no
        {clause}
        GROUP BY co.order_no
        ORDER BY co.date_entered DESC, co.order_no
        LIMIT ? OFFSET ?
    """
    rows = db.query(sql, [*params, limit + 1, args.offset])
    rows, truncated, next_cursor = page(rows, args.offset, limit, args.filters())
    return {
        "orders": rows,
        "count": len(rows),
        "truncated": truncated,
        "next_cursor": next_cursor,
    }


def get_inventory_level(
    db: ReadOnlyDatabase,
    *,
    part_no: str,
    site: str | None = None,
) -> dict[str, Any]:
    """Stock for one part per site: on hand, reserved, available and safety-stock status."""
    args = InventoryLevelInput(part_no=part_no, site=site)
    part_no, site = args.part_no, args.site
    params: list[Any] = [part_no]
    site_clause = ""
    if site:
        site_clause = "AND ip.contract = ?"
        params.append(site)
    rows = db.query(
        f"""
        SELECT ip.part_no, ip.description, ip.contract AS site, ip.unit_meas,
               COALESCE(SUM(s.qty_onhand), 0) AS qty_onhand,
               COALESCE(SUM(s.qty_reserved), 0) AS qty_reserved,
               COALESCE(SUM(s.qty_onhand - s.qty_reserved), 0) AS qty_available,
               ip.safety_stock
        FROM inventory_part ip
        LEFT JOIN inventory_part_in_stock s
               ON s.part_no = ip.part_no AND s.contract = ip.contract
        WHERE ip.part_no = ? {site_clause}
        GROUP BY ip.part_no, ip.contract
        ORDER BY ip.contract
        """,
        params,
    )
    for r in rows:
        r["below_safety_stock"] = r["qty_available"] < r["safety_stock"]
    total = sum(r["qty_available"] for r in rows)
    return {"part_no": part_no, "found": bool(rows), "sites": rows, "total_available": total}


def _as_of(as_of: str | None) -> str:
    return as_of or date.today().isoformat()


def list_open_purchase_orders(
    db: ReadOnlyDatabase,
    *,
    supplier: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
    limit: int = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Purchase order lines not yet received. Overdue = planned receipt date before ``as_of``.

    When more lines match than ``limit``, ``next_cursor`` fetches the next page.
    """
    args = OpenPurchaseOrdersInput(
        supplier=supplier, overdue_only=overdue_only, as_of=as_of, limit=limit, cursor=cursor
    )
    supplier, overdue_only, as_of, limit = args.supplier, args.overdue_only, args.as_of, args.limit
    ref = _as_of(as_of)
    where = ["l.arrival_date IS NULL", "po.objstate NOT IN ('Closed', 'Cancelled')"]
    params: list[Any] = [ref]
    if supplier:
        where.append("(po.supplier_id = ? OR si.name LIKE ?)")
        params += [supplier, f"%{supplier}%"]
    if overdue_only:
        where.append("l.planned_receipt_date < ?")
        params.append(ref)
    rows = db.query(
        f"""
        SELECT po.order_no, l.line_no, po.supplier_id, si.name AS supplier_name,
               po.contract AS site, po.objstate AS status, l.part_no, l.buy_qty_due,
               l.planned_receipt_date,
               CAST(julianday(?) - julianday(l.planned_receipt_date) AS INTEGER)
                   AS days_overdue
        FROM purchase_order po
        JOIN purchase_order_line l ON l.order_no = po.order_no
        JOIN supplier_info si ON si.supplier_id = po.supplier_id
        WHERE {" AND ".join(where)}
        ORDER BY l.planned_receipt_date, po.order_no, l.line_no
        LIMIT ? OFFSET ?
        """,
        [*params, limit + 1, args.offset],
    )
    for r in rows:
        r["overdue"] = r["days_overdue"] > 0
        r["days_overdue"] = max(r["days_overdue"], 0)
    rows, truncated, next_cursor = page(rows, args.offset, limit, args.filters())
    return {
        "as_of": ref,
        "lines": rows,
        "count": len(rows),
        "truncated": truncated,
        "next_cursor": next_cursor,
    }


def supplier_performance(
    db: ReadOnlyDatabase,
    *,
    supplier: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """On-time delivery rate per supplier over received purchase order lines.

    A line is on time when ``arrival_date <= planned_receipt_date``. The date range
    filters on the planned receipt date.
    """
    args = SupplierPerformanceInput(supplier=supplier, date_from=date_from, date_to=date_to)
    supplier, date_from, date_to = args.supplier, args.date_from, args.date_to
    where = ["l.arrival_date IS NOT NULL"]
    params: list[Any] = []
    if supplier:
        where.append("(si.supplier_id = ? OR si.name LIKE ?)")
        params += [supplier, f"%{supplier}%"]
    if date_from:
        where.append("l.planned_receipt_date >= ?")
        params.append(date_from)
    if date_to:
        where.append("l.planned_receipt_date <= ?")
        params.append(date_to)
    rows = db.query(
        f"""
        SELECT si.supplier_id, si.name AS supplier_name, si.contact_email,
               COUNT(*) AS received_lines,
               SUM(l.arrival_date <= l.planned_receipt_date) AS on_time_lines,
               ROUND(AVG(MAX(julianday(l.arrival_date) - julianday(l.planned_receipt_date), 0)),
                     2) AS avg_days_late
        FROM purchase_order_line l
        JOIN purchase_order po ON po.order_no = l.order_no
        JOIN supplier_info si ON si.supplier_id = po.supplier_id
        WHERE {" AND ".join(where)}
        GROUP BY si.supplier_id
        ORDER BY si.supplier_id
        """,
        params,
    )
    for r in rows:
        r["on_time_rate"] = round(r["on_time_lines"] / r["received_lines"], 3)
    rows.sort(key=lambda r: (-r["on_time_rate"], r["supplier_id"]))
    return {"suppliers": rows, "count": len(rows)}


def get_customer_order(db: ReadOnlyDatabase, *, order_no: str) -> dict[str, Any]:
    """One customer order with its lines and whether each line can ship from site stock.

    Stock is checked at the order's site. Lines for the same part draw on the same
    available quantity in line order, so two lines cannot both claim the last units.
    ``can_ship_complete`` is only set for open orders (Planned to PartiallyDelivered).
    """
    order_no = CustomerOrderInput(order_no=order_no).order_no
    headers = db.query(
        """
        SELECT co.order_no, co.customer_id, ci.name AS customer_name, co.contract AS site,
               co.objstate AS status, co.date_entered, co.wanted_delivery_date,
               co.currency_code
        FROM customer_order co
        JOIN customer_info ci ON ci.customer_id = co.customer_id
        WHERE co.order_no = ?
        """,
        [order_no],
    )
    if not headers:
        return {"order_no": order_no, "found": False, "lines": []}
    header = headers[0]
    lines = db.query(
        """
        SELECT l.line_no, l.part_no, ip.description, l.buy_qty_due, l.sale_unit_price,
               ROUND(l.buy_qty_due * l.sale_unit_price, 2) AS line_value,
               COALESCE((SELECT SUM(s.qty_onhand - s.qty_reserved)
                         FROM inventory_part_in_stock s
                         WHERE s.part_no = l.part_no AND s.contract = ?), 0)
                   AS qty_available_at_site
        FROM customer_order_line l
        LEFT JOIN inventory_part ip ON ip.part_no = l.part_no AND ip.contract = ?
        WHERE l.order_no = ?
        ORDER BY l.line_no
        """,
        [header["site"], header["site"], order_no],
    )
    return summarise_order(header, lines)


def summarise_order(header: dict[str, Any], lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Ship check shared by both connectors: lines for one part draw on one stock pool."""
    claimed: dict[str, float] = {}
    for line in lines:
        claimed[line["part_no"]] = claimed.get(line["part_no"], 0) + line["buy_qty_due"]
        line["can_ship"] = claimed[line["part_no"]] <= line["qty_available_at_site"]
    is_open = header["status"] in OPEN_CUSTOMER_ORDER_STATES
    return {
        **header,
        "found": True,
        "open": is_open,
        "order_value": round(sum(line["line_value"] for line in lines), 2),
        "lines": lines,
        "can_ship_complete": all(line["can_ship"] for line in lines) if is_open else None,
    }


def inventory_shortages(
    db: ReadOnlyDatabase,
    *,
    site: str | None = None,
    as_of: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Parts whose available stock is below safety stock, per site.

    For each shortage the open purchase order quantity for that part and site is added:
    ``covered`` is true when available + on order reaches the safety stock again.
    ``receipt_overdue`` marks cover that depends on a PO line already past its planned
    receipt date at ``as_of`` (default today). Largest shortfall first.
    """
    args = InventoryShortagesInput(site=site, as_of=as_of, limit=limit)
    ref = _as_of(args.as_of)
    params: list[Any] = []
    site_clause = ""
    if args.site:
        site_clause = "WHERE ip.contract = ?"
        params.append(args.site)
    rows = db.query(
        f"""
        WITH stock AS (
            SELECT ip.part_no, ip.contract, ip.description, ip.unit_meas, ip.safety_stock,
                   COALESCE(SUM(s.qty_onhand - s.qty_reserved), 0) AS qty_available
            FROM inventory_part ip
            LEFT JOIN inventory_part_in_stock s
                   ON s.part_no = ip.part_no AND s.contract = ip.contract
            {site_clause}
            GROUP BY ip.part_no, ip.contract
        ), incoming AS (
            SELECT l.part_no, po.contract, SUM(l.buy_qty_due) AS qty_on_order,
                   MIN(l.planned_receipt_date) AS earliest_receipt
            FROM purchase_order_line l
            JOIN purchase_order po ON po.order_no = l.order_no
            WHERE l.arrival_date IS NULL AND po.objstate NOT IN ('Closed', 'Cancelled')
            GROUP BY l.part_no, po.contract
        )
        SELECT st.part_no, st.description, st.contract AS site, st.unit_meas,
               st.qty_available, st.safety_stock,
               st.safety_stock - st.qty_available AS shortfall,
               COALESCE(i.qty_on_order, 0) AS qty_on_order,
               i.earliest_receipt AS earliest_planned_receipt
        FROM stock st
        LEFT JOIN incoming i ON i.part_no = st.part_no AND i.contract = st.contract
        WHERE st.qty_available < st.safety_stock
        ORDER BY shortfall DESC, st.contract, st.part_no
        LIMIT ?
        """,
        [*params, args.limit + 1],
    )
    return summarise_shortages(rows, ref, args.limit)


def summarise_shortages(rows: list[dict[str, Any]], ref: str, limit: int) -> dict[str, Any]:
    """Cover flags shared by both connectors; ``rows`` are sorted shortages (limit + 1)."""
    truncated = len(rows) > limit
    rows = rows[:limit]
    for r in rows:
        r["covered"] = r["qty_available"] + r["qty_on_order"] >= r["safety_stock"]
        receipt = r["earliest_planned_receipt"]
        r["receipt_overdue"] = receipt is not None and receipt < ref
    return {
        "as_of": ref,
        "shortages": rows,
        "count": len(rows),
        "uncovered": sum(not r["covered"] for r in rows),
        "truncated": truncated,
    }


def get_purchase_order(
    db: ReadOnlyDatabase, *, order_no: str, as_of: str | None = None
) -> dict[str, Any]:
    """One purchase order with its lines, whether each line is received and how late it is.

    Received lines are late by ``arrival_date - planned_receipt_date``; open lines by
    ``as_of - planned_receipt_date`` (default today). Negative values count as 0.
    """
    args = PurchaseOrderInput(order_no=order_no, as_of=as_of)
    ref = _as_of(args.as_of)
    headers = db.query(
        """
        SELECT po.order_no, po.supplier_id, si.name AS supplier_name, po.contract AS site,
               po.objstate AS status, po.order_date, po.currency_code
        FROM purchase_order po
        JOIN supplier_info si ON si.supplier_id = po.supplier_id
        WHERE po.order_no = ?
        """,
        [args.order_no],
    )
    if not headers:
        return {"order_no": args.order_no, "found": False, "lines": []}
    lines = db.query(
        """
        SELECT l.line_no, l.part_no, ip.description, l.buy_qty_due, l.buy_unit_price,
               ROUND(l.buy_qty_due * l.buy_unit_price, 2) AS line_value,
               l.planned_receipt_date, l.arrival_date
        FROM purchase_order_line l
        JOIN purchase_order po ON po.order_no = l.order_no
        LEFT JOIN inventory_part ip ON ip.part_no = l.part_no AND ip.contract = po.contract
        WHERE l.order_no = ?
        ORDER BY l.line_no
        """,
        [args.order_no],
    )
    return summarise_purchase_order(headers[0], lines, ref)


CLOSED_PURCHASE_ORDER_STATES = ("Closed", "Cancelled")


def summarise_purchase_order(
    header: dict[str, Any], lines: list[dict[str, Any]], ref: str
) -> dict[str, Any]:
    """Receipt state and lateness per line, shared by both connectors."""
    cancelled = header["status"] == "Cancelled"
    for line in lines:
        planned = date.fromisoformat(line["planned_receipt_date"])
        arrived = line["arrival_date"]
        line["received"] = arrived is not None
        until = date.fromisoformat(arrived) if arrived else date.fromisoformat(ref)
        line["days_late"] = max((until - planned).days, 0)
        line["overdue"] = not cancelled and arrived is None and planned.isoformat() < ref
    return {
        **header,
        "found": True,
        "as_of": ref,
        "open": header["status"] not in CLOSED_PURCHASE_ORDER_STATES,
        "order_value": round(sum(line["line_value"] for line in lines), 2),
        "lines": lines,
        "open_lines": sum(not line["received"] for line in lines),
        "overdue_lines": sum(line["overdue"] for line in lines),
    }
