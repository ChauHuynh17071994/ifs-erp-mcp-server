"""Role-based access to tools.

Each role sees only the tools its users need: a buyer works with purchase orders and
suppliers, a sales rep with customer orders, a planner with stock and supply. The role
comes from ``IFS_MCP_ROLE`` (default ``admin``, which keeps every tool, so existing
setups behave as before).

The policy is enforced twice: :func:`ifs_erp_mcp.server.build_server` registers only the
allowed tools, so the model never sees the others, and :class:`~ifs_erp_mcp.server.ToolRunner`
refuses a call to any other tool and audits it as ``denied``.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass

ROLE_ENV = "IFS_MCP_ROLE"
DEFAULT_ROLE = "admin"

ALL_TOOLS: tuple[str, ...] = (
    "search_customer_orders",
    "get_inventory_level",
    "list_open_purchase_orders",
    "supplier_performance",
    "get_customer_order",
    "inventory_shortages",
    "get_purchase_order",
)

ROLE_TOOLS: dict[str, frozenset[str]] = {
    "admin": frozenset(ALL_TOOLS),
    "planner": frozenset(
        {
            "get_inventory_level", "list_open_purchase_orders", "get_customer_order",
            "inventory_shortages", "get_purchase_order",
        }
    ),
    "buyer": frozenset(
        {
            "get_inventory_level", "list_open_purchase_orders", "supplier_performance",
            "inventory_shortages", "get_purchase_order",
        }
    ),
    "sales": frozenset({"search_customer_orders", "get_customer_order", "get_inventory_level"}),
}  # fmt: skip


class AccessDenied(PermissionError):
    """A tool outside the role's policy was called. Safe to show to the model."""


@dataclass(frozen=True)
class AccessPolicy:
    role: str
    tools: frozenset[str]

    @classmethod
    def for_role(cls, role: str | None = None) -> AccessPolicy:
        name = (role or os.environ.get(ROLE_ENV) or DEFAULT_ROLE).strip().lower()
        if name not in ROLE_TOOLS:
            raise ValueError(f"unknown role {name!r}; available: {', '.join(sorted(ROLE_TOOLS))}")
        return cls(name, ROLE_TOOLS[name])

    def allows(self, tool: str) -> bool:
        return tool in self.tools

    def allows_all(self, tools: Iterable[str]) -> bool:
        return all(self.allows(t) for t in tools)

    def check(self, tool: str) -> None:
        if not self.allows(tool):
            raise AccessDenied(f"Tool {tool!r} is not available for role {self.role!r}")
