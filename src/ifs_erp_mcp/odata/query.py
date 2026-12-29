"""Tiny OData v4 query builder.

Values never get pasted into ``$filter`` as raw text: every literal goes through
:func:`literal`, which quotes strings (doubling single quotes) and rejects types it
does not know. Field names are checked against an identifier pattern.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(/[A-Za-z_][A-Za-z0-9_]*)*$")
_OPS = {"eq", "ne", "lt", "le", "gt", "ge"}


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"invalid OData field name: {name!r}")
    return name


def literal(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    raise TypeError(f"unsupported OData literal type: {type(value).__name__}")


@dataclass
class Query:
    select: list[str] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)
    orderby: list[str] = field(default_factory=list)
    top: int | None = None
    skip: int | None = None

    def where(self, name: str, op: str, value: Any) -> Query:
        if op not in _OPS:
            raise ValueError(f"unsupported operator: {op!r}")
        self.filters.append(f"{_ident(name)} {op} {literal(value)}")
        return self

    def contains(self, name: str, text: str) -> Query:
        self.filters.append(f"contains({_ident(name)},{literal(text)})")
        return self

    def any_of(self, name: str, values: list[Any]) -> Query:
        if not values:
            raise ValueError("any_of needs at least one value")
        parts = " or ".join(f"{_ident(name)} eq {literal(v)}" for v in values)
        self.filters.append(f"({parts})")
        return self

    def either(self, *clauses: str) -> Query:
        """OR together clauses built with :func:`eq` / :func:`contains_clause`."""
        self.filters.append("(" + " or ".join(clauses) + ")")
        return self

    def params(self) -> dict[str, str]:
        p: dict[str, str] = {}
        if self.select:
            p["$select"] = ",".join(_ident(s) for s in self.select)
        if self.filters:
            p["$filter"] = " and ".join(self.filters)
        if self.orderby:
            p["$orderby"] = ",".join(self.orderby)
        if self.top is not None:
            p["$top"] = str(int(self.top))
        if self.skip:
            p["$skip"] = str(int(self.skip))
        return p


def eq(name: str, value: Any) -> str:
    return f"{_ident(name)} eq {literal(value)}"


def contains_clause(name: str, text: str) -> str:
    return f"contains({_ident(name)},{literal(text)})"


def order(name: str, desc: bool = False) -> str:
    return f"{_ident(name)} {'desc' if desc else 'asc'}"
