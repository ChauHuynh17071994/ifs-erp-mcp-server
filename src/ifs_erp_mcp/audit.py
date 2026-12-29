"""Append-only JSONL audit log of every tool call.

Each line records when a tool was called, with which (validated) arguments, whether it
succeeded, how many rows were returned and how long it took. Results themselves are not
logged, so the audit file never contains business data or PII.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

AUDIT_LOG_ENV = "IFS_MCP_AUDIT_LOG"
DEFAULT_AUDIT_LOG = Path("logs/audit.jsonl")


def count_rows(result: dict[str, Any]) -> int:
    return sum(len(v) for v in result.values() if isinstance(v, list))


class AuditLog:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or os.environ.get(AUDIT_LOG_ENV, DEFAULT_AUDIT_LOG))
        self._lock = threading.Lock()

    def record(
        self,
        tool: str,
        arguments: dict[str, Any],
        *,
        status: str,
        duration_ms: float,
        rows: int | None = None,
        error: str | None = None,
        cached: bool = False,
    ) -> dict[str, Any]:
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "call_id": uuid.uuid4().hex[:12],
            "tool": tool,
            "arguments": {k: v for k, v in arguments.items() if v is not None},
            "status": status,
            "rows": rows,
            "duration_ms": round(duration_ms, 2),
        }
        if error:
            entry["error"] = error
        if cached:
            entry["cached"] = True
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        return entry

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
