import json

from ifs_erp_mcp.agents import ScriptedAgent
from ifs_erp_mcp.compare import category_pass_rates, compare, main
from ifs_erp_mcp.evaluate import evaluate
from ifs_erp_mcp.scenarios import load_scenarios


def _fake(agent, results, usage=None):
    rep = {
        "agent": agent,
        "summary": {
            "scenarios": len(results),
            "pass_rate": sum(p for _, p in results) / len(results),
            "tool_recall": 1.0,
            "tool_precision": 0.5,
            "args_match": 1.0,
            "fact_recall": 0.75,
        },
        "results": [{"scenario_id": sid, "passed": p} for sid, p in results],
    }
    if usage:
        rep["usage"] = usage
    return rep


def test_category_pass_rates_group_by_id_prefix():
    rep = _fake("a", [("inv-a", True), ("inv-b", False), ("po-a", True)])
    assert category_pass_rates(rep) == {"inv": 0.5, "po": 1.0}


def test_compare_renders_one_row_per_agent_and_marks_missing_categories():
    a = _fake("a", [("inv-a", True), ("po-a", False)])
    b = _fake("b", [("inv-a", True)], usage={"input_tokens": 100, "output_tokens": 20})
    md = compare([a, b]).splitlines()
    assert md[0].startswith("| agent | scenarios | pass rate |")
    assert md[2].startswith("| a | 2 | 0.500 |") and md[2].endswith("| - |")
    assert md[3].endswith("| 100/20 |")
    assert md[5] == "| agent | inv | po |"
    assert md[7] == "| a | 1.00 | 0.00 |" and md[8] == "| b | 1.00 | - |"


def test_cli_reads_real_eval_reports(demo_db, tmp_path):
    report = evaluate(ScriptedAgent(), demo_db, audit_path=tmp_path / "a.jsonl")
    path = tmp_path / "eval_scripted.json"
    path.write_text(json.dumps(report))
    out = tmp_path / "compare.md"
    assert main([str(path), "--out", str(out)]) == 0
    text = out.read_text()
    n = len(load_scenarios().scenarios)
    assert f"| scripted-baseline | {n} | 1.000 |" in text
    assert "| agent | co | inv | multi | ord | po | short | sup |" in text
