"""Opaque cursors for paged tool results.

A cursor carries the offset of the next page and a fingerprint of the filters it was
issued for. Reusing it with different filters is rejected, so an agent cannot silently
mix pages of two different queries. Changing ``limit`` between pages is allowed.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

MAX_OFFSET = 100_000


def fingerprint(filters: dict[str, Any]) -> str:
    canonical = json.dumps(filters, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def encode_cursor(offset: int, filters: dict[str, Any]) -> str:
    raw = json.dumps({"o": offset, "f": fingerprint(filters)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None, filters: dict[str, Any]) -> int:
    """Offset encoded in ``cursor`` (0 when there is none); ``ValueError`` if it is invalid."""
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        offset, fp = int(data["o"]), str(data["f"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("invalid cursor") from exc
    if not 0 < offset <= MAX_OFFSET:
        raise ValueError("invalid cursor")
    if fp != fingerprint(filters):
        raise ValueError("cursor was issued for different filters; start again without it")
    return offset


def page(rows: list[dict[str, Any]], offset: int, limit: int, filters: dict[str, Any]):
    """Split ``rows`` fetched with ``limit + 1`` into the page and its ``next_cursor``."""
    more = len(rows) > limit
    next_cursor = encode_cursor(offset + limit, filters) if more else None
    return rows[:limit], more, next_cursor
