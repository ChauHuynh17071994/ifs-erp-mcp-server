"""Short-lived cache of tool results.

Agents often repeat the same lookup within one conversation (check stock, check a PO,
check stock again). With ``IFS_MCP_CACHE_TTL`` set to a number of seconds, the runner
answers a repeated call with identical arguments from memory instead of hitting IFS
again. The cache is off by default (TTL 0), keyed by tool name and arguments, holds
results after guardrails were applied, and returns copies so callers cannot change it.
"""

from __future__ import annotations

import copy
import json
import os
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

CACHE_TTL_ENV = "IFS_MCP_CACHE_TTL"
DEFAULT_MAX_ENTRIES = 256


class ResultCache:
    def __init__(
        self,
        ttl_s: float = 0.0,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_s < 0:
            raise ValueError("cache TTL must be >= 0")
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self._clock = clock
        self._items: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    @classmethod
    def from_env(cls) -> ResultCache:
        raw = os.environ.get(CACHE_TTL_ENV, "").strip()
        try:
            ttl = float(raw) if raw else 0.0
        except ValueError as exc:
            raise ValueError(f"{CACHE_TTL_ENV} must be a number of seconds, got {raw!r}") from exc
        return cls(ttl)

    @property
    def enabled(self) -> bool:
        return self.ttl_s > 0

    @staticmethod
    def key(tool: str, arguments: dict[str, Any]) -> str:
        args = {k: v for k, v in arguments.items() if v is not None}
        return tool + ":" + json.dumps(args, sort_keys=True, default=str)

    def get(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        k = self.key(tool, arguments)
        item = self._items.get(k)
        if item is None or self._clock() >= item[0]:
            self._items.pop(k, None)
            self.misses += 1
            return None
        self._items.move_to_end(k)
        self.hits += 1
        return copy.deepcopy(item[1])

    def put(self, tool: str, arguments: dict[str, Any], result: dict[str, Any]) -> None:
        if not self.enabled:
            return
        k = self.key(tool, arguments)
        self._items[k] = (self._clock() + self.ttl_s, copy.deepcopy(result))
        self._items.move_to_end(k)
        while len(self._items) > self.max_entries:
            self._items.popitem(last=False)

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
