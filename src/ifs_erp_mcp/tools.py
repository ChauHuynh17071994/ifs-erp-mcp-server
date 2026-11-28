"""Business logic for each MCP tool.

Tools are plain functions over a :class:`ReadOnlyDatabase` so they can be unit-tested
without an MCP session. ``server.py`` registers them with FastMCP.
"""

from __future__ import annotations

from typing import Any

from .db import ReadOnlyDatabase

DEFAULT_LIMIT = 50


def search_customer_orders(
    db: ReadOnlyDatabase,
    *,
    customer: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Find customer orders filtered by customer (id or name), status and entry-date range."""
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
        LIMIT ?
    """
    rows = db.query(sql, [*params, limit + 1])
    truncated = len(rows) > limit
    return {"orders": rows[:limit], "count": min(len(rows), limit), "truncated": truncated}
