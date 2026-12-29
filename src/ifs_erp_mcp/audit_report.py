"""Summarise the JSONL audit log: calls per tool, failure rates and latency percentiles.

Calls refused by the role policy count as ``denied``; successful calls answered from the
result cache count towards the cache hit rate (hits / successful calls).

Usage: ``ifs-erp-mcp-audit logs/audit.jsonl [--since 2026-11-15] [--json]``

The audit log never holds results, so neither does the report: it is safe to paste into
a ticket or a job summary.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .audit import DEFAULT_AUDIT_LOG, AuditLog

STATUSES = ("ok", "invalid_input", "upstream_error", "denied", "error")


def _hit_rate(cached: int, ok: int) -> float:
    return round(cached / ok, 3) if ok else 0.0


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile (``q`` in 0..100) of a non-empty list."""
    ordered = sorted(values)
    rank = max(math.ceil(q / 100 * len(ordered)), 1)
    return ordered[rank - 1]


def summarise(entries: list[dict[str, Any]], since: str | None = None) -> dict[str, Any]:
    if since:
        entries = [e for e in entries if e["ts"][:10] >= since]
    by_tool: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        by_tool[e["tool"]].append(e)
    tools = []
    for name in sorted(by_tool):
        calls = by_tool[name]
        status = Counter(e["status"] for e in calls)
        latency = [e["duration_ms"] for e in calls]
        rows = [e["rows"] for e in calls if e.get("rows") is not None]
        cached = sum(1 for e in calls if e.get("cached"))
        tools.append(
            {
                "tool": name,
                "calls": len(calls),
                **{s: status.get(s, 0) for s in STATUSES},
                "failure_rate": round(1 - status.get("ok", 0) / len(calls), 3),
                "cached": cached,
                "cache_hit_rate": _hit_rate(cached, status.get("ok", 0)),
                "p50_ms": round(percentile(latency, 50), 2),
                "p95_ms": round(percentile(latency, 95), 2),
                "avg_rows": round(sum(rows) / len(rows), 1) if rows else None,
            }
        )
    total = len(entries)
    ok = sum(t["ok"] for t in tools)
    cached = sum(t["cached"] for t in tools)
    return {
        "since": since,
        "calls": total,
        "failure_rate": round(1 - ok / total, 3) if total else 0.0,
        "denied": sum(t["denied"] for t in tools),
        "cache_hit_rate": _hit_rate(cached, ok),
        "first": min((e["ts"] for e in entries), default=None),
        "last": max((e["ts"] for e in entries), default=None),
        "tools": tools,
    }


def to_markdown(report: dict[str, Any]) -> str:
    head = f"Audit log: {report['calls']} calls"
    if report["calls"]:
        head += f", {report['first']} to {report['last']}"
        head += f", failure rate {report['failure_rate']:.1%}"
        head += f", {report['denied']} denied, cache hit rate {report['cache_hit_rate']:.1%}"
    lines = [
        head,
        "",
        "| Tool | Calls | ok | invalid input | upstream error | denied | error | cached "
        "| p50 ms | p95 ms | avg rows |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for t in report["tools"]:
        rows = "-" if t["avg_rows"] is None else f"{t['avg_rows']:g}"
        lines.append(
            f"| `{t['tool']}` | {t['calls']} | {t['ok']} | {t['invalid_input']} | "
            f"{t['upstream_error']} | {t['denied']} | {t['error']} | {t['cached']} | "
            f"{t['p50_ms']:g} | {t['p95_ms']:g} | {rows} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarise the MCP tool-call audit log")
    parser.add_argument(
        "path", nargs="?", type=Path, default=None,
        help=f"audit log (default $IFS_MCP_AUDIT_LOG or {DEFAULT_AUDIT_LOG})",
    )  # fmt: skip
    parser.add_argument("--since", help="only calls on or after this ISO date (UTC)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    parser.add_argument(
        "--max-failure-rate", type=float, default=None,
        help="exit 1 when the share of non-ok calls is above this value (0..1)",
    )  # fmt: skip
    args = parser.parse_args(argv)
    log = AuditLog(args.path)
    if not log.path.exists():
        print(f"no audit log at {log.path}", file=sys.stderr)
        return 2
    report = summarise(log.entries(), since=args.since)
    print(json.dumps(report, indent=2) if args.json else to_markdown(report), end="")
    if args.max_failure_rate is not None and report["failure_rate"] > args.max_failure_rate:
        print(
            f"\nfailure rate {report['failure_rate']:.1%} is above {args.max_failure_rate:.1%}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
