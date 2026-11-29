import json

from ifs_erp_mcp.agents import ScriptedAgent
from ifs_erp_mcp.audit import AuditLog
from ifs_erp_mcp.connectors import DemoConnector
from ifs_erp_mcp.evaluate import evaluate, main, to_markdown
from ifs_erp_mcp.server import ToolRunner


def test_scripted_agent_prefers_part_number_after_the_word_part(demo_db, tmp_path):
    runner = ToolRunner(DemoConnector(demo_db), AuditLog(tmp_path / "a.jsonl"))
    calls, answer = ScriptedAgent().run("How many Gearbox GB-12 (part P-104) units?", runner)
    assert calls[0].args == {"part_no": "P-104"}
    assert answer.startswith("29 available")


def test_evaluate_runs_every_scenario_through_the_tool_runner(demo_db, tmp_path):
    report = evaluate(ScriptedAgent(), demo_db, audit_path=tmp_path / "audit.jsonl")
    summary = report["summary"]
    assert summary["scenarios"] == len(report["results"]) >= 12
    assert summary["tool_recall"] == 1.0
    calls = sum(len(r["calls"]) for r in report["results"])
    assert len((tmp_path / "audit.jsonl").read_text().splitlines()) == calls
    assert "| scenario | passed |" in to_markdown(report)


def test_cli_writes_reports_and_gates_on_pass_rate(demo_db, tmp_path):
    assert main(["--db", str(demo_db), "--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "eval_scripted.json").read_text())
    assert data["agent"] == "scripted-baseline"
    assert (tmp_path / "eval_scripted.md").exists()
    assert main(["--db", str(demo_db), "--out", str(tmp_path), "--min-pass-rate", "1.01"]) == 1
