"""Data source connectors.

The MCP tools talk to a :class:`Connector`, not to a database. ``DemoConnector`` serves
the bundled SQLite demo data; an IFS Cloud OData connector implements the same interface
(v0.2). Select one with ``IFS_MCP_CONNECTOR`` (``demo`` by default).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from . import tools
from .db import ReadOnlyDatabase

CONNECTOR_ENV = "IFS_MCP_CONNECTOR"


@runtime_checkable
class Connector(Protocol):
    name: str

    def search_customer_orders(self, **kwargs: Any) -> dict[str, Any]: ...

    def get_inventory_level(self, **kwargs: Any) -> dict[str, Any]: ...

    def list_open_purchase_orders(self, **kwargs: Any) -> dict[str, Any]: ...

    def supplier_performance(self, **kwargs: Any) -> dict[str, Any]: ...

    def close(self) -> None: ...


class DemoConnector:
    """Read-only SQLite demo database."""

    name = "demo"

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db = ReadOnlyDatabase(db_path)

    def search_customer_orders(self, **kwargs: Any) -> dict[str, Any]:
        return tools.search_customer_orders(self.db, **kwargs)

    def get_inventory_level(self, **kwargs: Any) -> dict[str, Any]:
        return tools.get_inventory_level(self.db, **kwargs)

    def list_open_purchase_orders(self, **kwargs: Any) -> dict[str, Any]:
        return tools.list_open_purchase_orders(self.db, **kwargs)

    def supplier_performance(self, **kwargs: Any) -> dict[str, Any]:
        return tools.supplier_performance(self.db, **kwargs)

    def close(self) -> None:
        self.db.close()


def create_connector(kind: str | None = None, *, db_path: str | Path | None = None) -> Connector:
    kind = (kind or os.environ.get(CONNECTOR_ENV, "demo")).lower()
    if kind == "demo":
        return DemoConnector(db_path)
    raise ValueError(f"unknown connector {kind!r}; available: demo")
