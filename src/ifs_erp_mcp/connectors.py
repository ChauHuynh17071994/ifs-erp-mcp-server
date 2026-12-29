"""Data source connectors.

The MCP tools talk to a :class:`Connector`, not to a database. ``DemoConnector`` serves
the bundled SQLite demo data; :class:`IfsODataConnector` talks to IFS Cloud projections
over OData with credentials from ``IFS_*`` environment variables. Select one with
``IFS_MCP_CONNECTOR`` (``demo`` by default, or ``ifs``).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from . import tools
from .db import ReadOnlyDatabase
from .odata import mapping
from .odata.client import ODataClient
from .odata.settings import IfsSettings

CONNECTOR_ENV = "IFS_MCP_CONNECTOR"


@runtime_checkable
class Connector(Protocol):
    name: str

    def search_customer_orders(self, **kwargs: Any) -> dict[str, Any]: ...

    def get_inventory_level(self, **kwargs: Any) -> dict[str, Any]: ...

    def list_open_purchase_orders(self, **kwargs: Any) -> dict[str, Any]: ...

    def supplier_performance(self, **kwargs: Any) -> dict[str, Any]: ...

    def get_customer_order(self, **kwargs: Any) -> dict[str, Any]: ...

    def inventory_shortages(self, **kwargs: Any) -> dict[str, Any]: ...

    def get_purchase_order(self, **kwargs: Any) -> dict[str, Any]: ...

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

    def get_customer_order(self, **kwargs: Any) -> dict[str, Any]:
        return tools.get_customer_order(self.db, **kwargs)

    def inventory_shortages(self, **kwargs: Any) -> dict[str, Any]:
        return tools.inventory_shortages(self.db, **kwargs)

    def get_purchase_order(self, **kwargs: Any) -> dict[str, Any]:
        return tools.get_purchase_order(self.db, **kwargs)

    def close(self) -> None:
        self.db.close()


class IfsODataConnector:
    """IFS Cloud over OData REST; read-only GETs, same outputs as the demo connector."""

    name = "ifs"

    def __init__(self, client: ODataClient) -> None:
        self.client = client

    @classmethod
    def from_env(cls) -> IfsODataConnector:
        return cls(ODataClient(IfsSettings.from_env()))

    def search_customer_orders(self, **kwargs: Any) -> dict[str, Any]:
        return mapping.search_customer_orders(self.client, **kwargs)

    def get_inventory_level(self, **kwargs: Any) -> dict[str, Any]:
        return mapping.get_inventory_level(self.client, **kwargs)

    def list_open_purchase_orders(self, **kwargs: Any) -> dict[str, Any]:
        return mapping.list_open_purchase_orders(self.client, **kwargs)

    def supplier_performance(self, **kwargs: Any) -> dict[str, Any]:
        return mapping.supplier_performance(self.client, **kwargs)

    def get_customer_order(self, **kwargs: Any) -> dict[str, Any]:
        return mapping.get_customer_order(self.client, **kwargs)

    def inventory_shortages(self, **kwargs: Any) -> dict[str, Any]:
        return mapping.inventory_shortages(self.client, **kwargs)

    def get_purchase_order(self, **kwargs: Any) -> dict[str, Any]:
        return mapping.get_purchase_order(self.client, **kwargs)

    def close(self) -> None:
        self.client.close()


def create_connector(kind: str | None = None, *, db_path: str | Path | None = None) -> Connector:
    kind = (kind or os.environ.get(CONNECTOR_ENV, "demo")).lower()
    if kind == "demo":
        return DemoConnector(db_path)
    if kind == "ifs":
        return IfsODataConnector.from_env()
    raise ValueError(f"unknown connector {kind!r}; available: demo, ifs")
