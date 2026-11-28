"""FastMCP server exposing read-only IFS ERP tools over stdio."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import guardrails, tools
from .db import ReadOnlyDatabase
from .schema import schema_description, schema_sql

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def build_server(db_path: str | Path | None = None) -> FastMCP:
    db = ReadOnlyDatabase(db_path)
    mcp = FastMCP("ifs-erp")

    @mcp.tool(annotations=READ_ONLY)
    def search_customer_orders(
        customer: str | None = None,
        status: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = tools.DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        """Search IFS customer orders.

        Filter by customer id or (partial) name, status (Planned, Released, Reserved,
        PartiallyDelivered, Delivered, Invoiced, Cancelled) and entry date range
        (ISO dates, inclusive). Returns order header data with total order value.
        """
        return guardrails.apply(
            "search_customer_orders",
            tools.search_customer_orders(
                db,
                customer=customer,
                status=status,
                date_from=date_from,
                date_to=date_to,
                limit=limit,
            ),
        )

    @mcp.tool(annotations=READ_ONLY)
    def get_inventory_level(part_no: str, site: str | None = None) -> dict[str, Any]:
        """Get the inventory level of a part (e.g. P-101), per site or for one site
        (HEL1, TMP1, STO1). Returns on-hand, reserved and available quantity and whether
        available stock is below the safety stock.
        """
        return guardrails.apply(
            "get_inventory_level", tools.get_inventory_level(db, part_no=part_no, site=site)
        )

    @mcp.tool(annotations=READ_ONLY)
    def list_open_purchase_orders(
        supplier: str | None = None,
        overdue_only: bool = False,
        as_of: str | None = None,
        limit: int = tools.DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        """List purchase order lines that have not been received yet.

        Filter by supplier id or (partial) name. With overdue_only=true only lines whose
        planned receipt date is before as_of (ISO date, default today) are returned.
        """
        return guardrails.apply(
            "list_open_purchase_orders",
            tools.list_open_purchase_orders(
                db, supplier=supplier, overdue_only=overdue_only, as_of=as_of, limit=limit
            ),
        )

    @mcp.tool(annotations=READ_ONLY)
    def supplier_performance(
        supplier: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        """Rank suppliers by on-time delivery rate over received purchase order lines.

        Optionally filter by supplier id or (partial) name and by planned receipt date
        range (ISO dates). Also returns the average days late and a masked contact e-mail.
        """
        return guardrails.apply(
            "supplier_performance",
            tools.supplier_performance(db, supplier=supplier, date_from=date_from, date_to=date_to),
        )

    @mcp.resource("ifs://schema", mime_type="text/markdown")
    def schema_overview() -> str:
        """Data model overview: entities, status values and which tool answers what."""
        return schema_description()

    @mcp.resource("ifs://schema/ddl", mime_type="text/plain")
    def schema_ddl() -> str:
        """SQL DDL of the demo database."""
        return schema_sql()

    return mcp


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()
