"""Run an agent over the scenario set and write a JSON + markdown report.

python -m ifs_erp_mcp.evaluate --agent scripted --db data/demo.db --out reports/
python -m ifs_erp_mcp.evaluate --agent claude --model claude-sonnet-4-5   # needs ANTHROPIC_API_KEY
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from .agents import Agent, ScriptedAgent
from .audit import AuditLog
from .connectors import DemoConnector
from .scenarios import DEFAULT_PATH, load_scenarios
from .scoring import aggregate, score
from .server import ToolError, ToolRunner


def evaluate(
    agent: Agent,
    db_path: str | Path,
    scenarios_path: str | Path = DEFAULT_PATH,
    audit_path: str | Path = "reports/audit.jsonl",
) -> dict[str, Any]:
    scenario_set = load_scenarios(scenarios_path)
    conn = DemoConnector(db_path)
    runner = ToolRunner(conn, AuditLog(audit_path))
    rows: list[dict[str, Any]] = []
    scores = []
    try:
        for scn in scenario_set.scenarios:
            start = time.perf_counter()
            try:
                calls, answer = agent.run(scn.question, runner)
            except ToolError as exc:
                calls, answer = [], f"tool error: {exc}"
            s = score(scn, calls, answer)
            scores.append(s)
            rows.append(
                s.to_dict()
                | {
                    "answer": answer,
                    "calls": [{"tool": c.tool, "args": c.args} for c in calls],
                    "latency_ms": round((time.perf_counter() - start) * 1000, 1),
                }
            )
    finally:
        conn.close()
    report = {"agent": agent.name, "summary": aggregate(scores), "results": rows}
    if usage := getattr(agent, "usage", None):
        report["usage"] = dict(usage)
    return report


def to_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        f"# Eval report: {report['agent']}",
        "",
        "| scenarios | pass rate | tool recall | tool precision | args match | fact recall |",
        "|---|---|---|---|---|---|",
        f"| {s['scenarios']} | {s['pass_rate']:.3f} | {s['tool_recall']:.3f} | "
        f"{s['tool_precision']:.3f} | {s['args_match']:.3f} | {s['fact_recall']:.3f} |",
        "",
        "| scenario | passed | args | facts | missing |",
        "|---|---|---|---|---|",
    ]
    if usage := report.get("usage"):
        lines[2:2] = [f"Tokens: {usage['input_tokens']} in / {usage['output_tokens']} out", ""]
    for r in report["results"]:
        lines.append(
            f"| {r['scenario_id']} | {'yes' if r['passed'] else 'no'} | {r['args_match']:.2f} "
            f"| {r['fact_recall']:.2f} | {', '.join(r['missing_facts'])} |"
        )
    return "\n".join(lines) + "\n"


def _claude_agent(model: str | None = None) -> Agent:
    from .claude_agent import ClaudeAgent

    return ClaudeAgent(model=model)


AGENTS = {"scripted": lambda model=None: ScriptedAgent(), "claude": _claude_agent}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--agent", choices=sorted(AGENTS), default="scripted")
    p.add_argument("--db", default="data/demo.db")
    p.add_argument("--scenarios", default=str(DEFAULT_PATH))
    p.add_argument("--out", default="reports")
    p.add_argument("--min-pass-rate", type=float, default=0.0)
    p.add_argument("--model", default=None, help="Claude model (default: $IFS_EVAL_MODEL)")
    a = p.parse_args(argv)
    if a.agent == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "--agent claude needs ANTHROPIC_API_KEY; use --agent scripted offline", file=sys.stderr
        )
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    # one audit log per agent and run, so ifs-erp-mcp-audit reports exactly this run
    audit_path = out / f"audit_{a.agent}.jsonl"
    audit_path.unlink(missing_ok=True)
    report = evaluate(AGENTS[a.agent](a.model), a.db, a.scenarios, audit_path)
    (out / f"eval_{a.agent}.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / f"eval_{a.agent}.md").write_text(to_markdown(report))
    print(to_markdown(report))
    return 0 if report["summary"]["pass_rate"] >= a.min_pass_rate else 1


if __name__ == "__main__":
    raise SystemExit(main())
