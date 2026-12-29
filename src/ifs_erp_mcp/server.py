"""FastMCP server exposing read-only IFS ERP tools over stdio or streamable HTTP.

Every tool call goes through :meth:`ToolRunner.run`, which validates input (inside the
tool), applies output guardrails and writes an audit log entry.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import ValidationError

from . import guardrails, tools
from .access import ROLE_TOOLS, AccessDenied, AccessPolicy
from .audit import AuditLog, count_rows
from .cache import ResultCache
from .connectors import Connector, create_connector
from .odata.client import ODataError
from .schema import schema_description, schema_sql

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


class ToolError(ValueError):
    """Error message safe to return to the model."""


class ToolRunner:
    def __init__(
        self,
        connector: Connector,
        audit: AuditLog,
        policy: AccessPolicy | None = None,
        cache: ResultCache | None = None,
    ) -> None:
        self.connector = connector
        self.audit = audit
        self.policy = policy or AccessPolicy.for_role("admin")
        self.cache = cache if cache is not None else ResultCache()

    def run(self, name: str, **kwargs: Any) -> dict[str, Any]:
        start = time.perf_counter()
        try:
            self.policy.check(name)
        except AccessDenied as exc:
            self._log(name, kwargs, start, status="denied", error=self.policy.role)
            raise ToolError(str(exc)) from exc
        if (cached := self.cache.get(name, kwargs)) is not None:
            self._log(name, kwargs, start, status="ok", rows=count_rows(cached), cached=True)
            return cached
        try:
            result = guardrails.apply(name, getattr(self.connector, name)(**kwargs))
        except ValidationError as exc:
            msg = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in exc.errors()
            )
            self._log(name, kwargs, start, status="invalid_input", error=msg)
            raise ToolError(f"Invalid input: {msg}") from exc
        except ODataError as exc:
            self._log(name, kwargs, start, status="upstream_error", error=str(exc))
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            self._log(name, kwargs, start, status="error", error=type(exc).__name__)
            raise
        self.cache.put(name, kwargs, result)
        self._log(name, kwargs, start, status="ok", rows=count_rows(result))
        return result

    def _log(self, name: str, kwargs: dict[str, Any], start: float, **fields: Any) -> None:
        self.audit.record(name, kwargs, duration_ms=(time.perf_counter() - start) * 1000, **fields)


def build_server(
    db_path: str | Path | None = None,
    audit_path: str | Path | None = None,
    connector: Connector | None = None,
    runner: ToolRunner | None = None,
    role: str | None = None,
) -> FastMCP:
    """Build the FastMCP server.

    Pass ``runner`` to reuse an existing :class:`ToolRunner` (and its audit log), e.g. when
    the eval harness drives an LLM agent through a real MCP session. ``role`` (or
    ``IFS_MCP_ROLE``) selects which tools and prompts are registered; see :mod:`.access`.
    """
    if runner is None:
        runner = ToolRunner(
            connector or create_connector(db_path=db_path),
            AuditLog(audit_path),
            AccessPolicy.for_role(role),
            ResultCache.from_env(),
        )
    policy = runner.policy
    mcp = FastMCP("ifs-erp")

    def tool(fn):
        """Register ``fn`` as a read-only tool if the role allows it."""
        if policy.allows(fn.__name__):
            mcp.tool(annotations=READ_ONLY)(fn)
        return fn

    def prompt(title: str, uses: tuple[str, ...]):
        """Register a prompt only when the role can call every tool it relies on."""

        def register(fn):
            if policy.allows_all(uses):
                mcp.prompt(title=title)(fn)
            return fn

        return register

    @tool
    def search_customer_orders(
        customer: str | None = None,
        status: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = tools.DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """Search IFS customer orders.

        Filter by customer id or (partial) name, status (Planned, Released, Reserved,
        PartiallyDelivered, Delivered, Invoiced, Cancelled) and entry date range
        (ISO dates, inclusive). Returns order header data with total order value.
        If next_cursor is set, call again with the same filters and cursor=next_cursor
        for the next page.
        """
        return runner.run(
            "search_customer_orders",
            customer=customer,
            status=status,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            cursor=cursor,
        )

    @tool
    def get_inventory_level(part_no: str, site: str | None = None) -> dict[str, Any]:
        """Get the inventory level of a part (e.g. P-101), per site or for one site
        (HEL1, TMP1, STO1). Returns on-hand, reserved and available quantity and whether
        available stock is below the safety stock.
        """
        return runner.run("get_inventory_level", part_no=part_no, site=site)

    @tool
    def list_open_purchase_orders(
        supplier: str | None = None,
        overdue_only: bool = False,
        as_of: str | None = None,
        limit: int = tools.DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """List purchase order lines that have not been received yet.

        Filter by supplier id or (partial) name. With overdue_only=true only lines whose
        planned receipt date is before as_of (ISO date, default today) are returned.
        If next_cursor is set, call again with the same filters and cursor=next_cursor
        for the next page.
        """
        return runner.run(
            "list_open_purchase_orders",
            supplier=supplier,
            overdue_only=overdue_only,
            as_of=as_of,
            limit=limit,
            cursor=cursor,
        )

    @tool
    def supplier_performance(
        supplier: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        """Rank suppliers by on-time delivery rate over received purchase order lines.

        Optionally filter by supplier id or (partial) name and by planned receipt date
        range (ISO dates). Also returns the average days late and a masked contact e-mail.
        """
        return runner.run(
            "supplier_performance",
            supplier=supplier,
            date_from=date_from,
            date_to=date_to,
        )

    @tool
    def get_customer_order(order_no: str) -> dict[str, Any]:
        """Get one customer order (e.g. CO-00049) with its lines.

        Each line shows the stock available at the order's site and whether it can ship;
        lines for the same part share that stock in line order. can_ship_complete is true
        when every line can ship, and null for orders that are no longer open.
        """
        return runner.run("get_customer_order", order_no=order_no)

    @tool
    def inventory_shortages(
        site: str | None = None,
        as_of: str | None = None,
        limit: int = tools.DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        """List parts whose available stock is below safety stock, optionally for one site
        (HEL1, TMP1, STO1), largest shortfall first.

        Each row adds the quantity on open purchase orders for that part and site, the
        earliest planned receipt date, and covered=true when the incoming quantity brings
        stock back to safety stock. receipt_overdue=true means that cover relies on a PO
        line already late at as_of (ISO date, default today). uncovered counts the
        shortages no open PO will fix.
        """
        return runner.run("inventory_shortages", site=site, as_of=as_of, limit=limit)

    @tool
    def get_purchase_order(order_no: str, as_of: str | None = None) -> dict[str, Any]:
        """Get one purchase order (e.g. PO-00025) with its lines.

        Each line shows planned receipt and arrival date, received=true once it has
        arrived, and days_late: arrival minus planned date for received lines, as_of
        (ISO date, default today) minus planned date for open ones. overdue_lines counts
        open lines already past their planned receipt date.
        """
        return runner.run("get_purchase_order", order_no=order_no, as_of=as_of)

    @prompt(
        "Overdue purchase order review",
        uses=("list_open_purchase_orders", "supplier_performance", "inventory_shortages"),
    )
    def overdue_po_review(as_of: str | None = None) -> str:
        """Review overdue purchase order lines and the reliability of their suppliers."""
        day = f"as of {as_of}" if as_of else "as of today"
        return (
            f"List the overdue purchase order lines {day} with list_open_purchase_orders "
            "(overdue_only=true). Group them by supplier, and for each supplier call "
            "supplier_performance to get its on-time rate. Then check inventory_shortages for "
            "parts whose only cover is one of these late lines (receipt_overdue=true). "
            "Answer with: the number of overdue lines, the most overdue line, the suppliers "
            "to chase first and why. Use only numbers returned by the tools."
        )

    @prompt("Shortage check", uses=("inventory_shortages",))
    def shortage_check(site: str | None = None) -> str:
        """Find parts below safety stock and say which ones no purchase order will fix."""
        where = f"at site {site}" if site else "across all sites"
        return (
            f"Call inventory_shortages {where}. Report the shortages that are not covered by "
            "an open purchase order first, largest shortfall first, then the covered ones "
            "whose cover is overdue. For each part give site, available, safety stock and "
            "shortfall. Use only numbers returned by the tools."
        )

    @prompt("Can this order ship?", uses=("get_customer_order", "list_open_purchase_orders"))
    def order_fulfilment(order_no: str) -> str:
        """Check whether a customer order can ship complete from stock at its site."""
        return (
            f"Call get_customer_order for {order_no}. If it is open, say whether it can ship "
            "complete; for every line that cannot, give the part, ordered and available "
            "quantity, and call list_open_purchase_orders to see if a purchase order for "
            "that part is on the way. Use only numbers returned by the tools."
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


TRANSPORTS = ("stdio", "streamable-http")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ifs-erp-mcp", description="Read-only IFS ERP tools over MCP"
    )
    parser.add_argument(
        "--role", default=None,
        help=f"tool access role ({', '.join(sorted(ROLE_TOOLS))}); default $IFS_MCP_ROLE or admin",
    )  # fmt: skip
    parser.add_argument("--transport", choices=TRANSPORTS, default="stdio")
    parser.add_argument("--host", default="127.0.0.1", help="bind address for streamable-http")
    parser.add_argument("--port", type=int, default=8000, help="port for streamable-http")
    parser.add_argument("--db", type=Path, default=None, help="demo SQLite database path")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    try:
        mcp = build_server(db_path=args.db, role=args.role)
    except ValueError as exc:  # unknown role, bad cache TTL or connector
        raise SystemExit(f"ifs-erp-mcp: {exc}") from exc
    if args.transport == "streamable-http":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
