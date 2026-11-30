"""Compare eval reports from several agents side by side.

python -m ifs_erp_mcp.compare reports/eval_scripted.json reports/eval_claude.json

Prints (or writes with ``--out``) a markdown table with the headline metrics per agent
and the pass rate per scenario category. The category is the scenario id prefix
(``inv``, ``co``, ``po``, ``sup``, ``multi``).
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

METRICS = ("pass_rate", "tool_recall", "tool_precision", "args_match", "fact_recall")


def category_pass_rates(report: dict[str, Any]) -> dict[str, float]:
    groups: dict[str, list[bool]] = defaultdict(list)
    for r in report["results"]:
        groups[r["scenario_id"].split("-", 1)[0]].append(bool(r["passed"]))
    return {cat: sum(v) / len(v) for cat, v in sorted(groups.items())}


def compare(reports: list[dict[str, Any]]) -> str:
    lines = [
        "| agent | scenarios | " + " | ".join(m.replace("_", " ") for m in METRICS) + " | tokens |",
        "|---" * (len(METRICS) + 3) + "|",
    ]
    for rep in reports:
        s = rep["summary"]
        usage = rep.get("usage")
        tokens = f"{usage['input_tokens']}/{usage['output_tokens']}" if usage else "-"
        cells = " | ".join(f"{s[m]:.3f}" for m in METRICS)
        lines.append(f"| {rep['agent']} | {s['scenarios']} | {cells} | {tokens} |")

    cats = sorted({c for rep in reports for c in category_pass_rates(rep)})
    lines += ["", "| agent | " + " | ".join(cats) + " |", "|---" * (len(cats) + 1) + "|"]
    for rep in reports:
        rates = category_pass_rates(rep)
        cells = " | ".join(f"{rates[c]:.2f}" if c in rates else "-" for c in cats)
        lines.append(f"| {rep['agent']} | {cells} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reports", nargs="+", type=Path)
    p.add_argument("--out", type=Path, default=None)
    a = p.parse_args(argv)
    md = compare([json.loads(path.read_text()) for path in a.reports])
    if a.out:
        a.out.write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
