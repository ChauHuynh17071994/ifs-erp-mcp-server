import json

import pytest

from ifs_erp_mcp.access import AccessPolicy
from ifs_erp_mcp.audit import AuditLog
from ifs_erp_mcp.audit_report import main, percentile, summarise, to_markdown
from ifs_erp_mcp.cache import ResultCache
from ifs_erp_mcp.connectors import DemoConnector
from ifs_erp_mcp.server import ToolError, ToolRunner


def test_percentile_nearest_rank():
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50 and percentile(values, 95) == 95
    assert percentile([7.0], 95) == 7.0 and percentile([3.0, 1.0], 0) == 1.0


def _entry(tool, status, ms, rows=None, ts="2026-11-15T10:00:00.000+00:00"):
    return {"ts": ts, "tool": tool, "status": status, "duration_ms": ms, "rows": rows}


def test_summarise_counts_statuses_and_latency():
    entries = [
        _entry("get_inventory_level", "ok", 2.0, rows=3),
        _entry("get_inventory_level", "ok", 4.0, rows=1),
        _entry("get_inventory_level", "invalid_input", 1.0),
        _entry("search_customer_orders", "upstream_error", 30.0),
    ]
    report = summarise(entries)
    assert report["calls"] == 4 and report["failure_rate"] == 0.5
    inv, orders = report["tools"]
    assert inv["tool"] == "get_inventory_level" and inv["calls"] == 3
    assert (inv["ok"], inv["invalid_input"], inv["failure_rate"]) == (2, 1, 0.333)
    assert (inv["p50_ms"], inv["p95_ms"], inv["avg_rows"]) == (2.0, 4.0, 2.0)
    assert orders["upstream_error"] == 1 and orders["avg_rows"] is None


def test_since_filters_by_date():
    entries = [
        _entry("supplier_performance", "ok", 1.0, ts="2026-11-14T23:59:59.000+00:00"),
        _entry("supplier_performance", "ok", 1.0, ts="2026-11-15T00:00:00.000+00:00"),
    ]
    assert summarise(entries, since="2026-11-15")["calls"] == 1


def test_empty_log():
    report = summarise([])
    assert report["calls"] == 0 and report["failure_rate"] == 0.0 and report["tools"] == []
    assert to_markdown(report).startswith("Audit log: 0 calls\n")


@pytest.fixture
def real_log(demo_db, tmp_path):
    """An audit log written by the real ToolRunner, including a rejected call."""
    log = AuditLog(tmp_path / "audit.jsonl")
    runner = ToolRunner(DemoConnector(demo_db), log)
    runner.run("get_inventory_level", part_no="P-104")
    runner.run("inventory_shortages", as_of="2026-11-15")
    with pytest.raises(ToolError):
        runner.run("get_customer_order", order_no="not-an-order")
    return log.path


def test_cli_markdown_from_a_real_log(real_log, capsys):
    assert main([str(real_log)]) == 0
    out = capsys.readouterr().out
    assert "Audit log: 3 calls" in out and "failure rate 33.3%" in out
    assert "| `get_customer_order` | 1 | 0 | 1 | 0 | 0 |" in out


def test_cli_json_and_failure_gate(real_log, capsys):
    assert main([str(real_log), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["calls"] == 3
    assert main([str(real_log), "--max-failure-rate", "0.5"]) == 0
    assert main([str(real_log), "--max-failure-rate", "0.1"]) == 1


def test_cli_missing_log(tmp_path):
    assert main([str(tmp_path / "missing.jsonl")]) == 2


def test_denied_and_cached_calls_are_reported():
    entries = [
        _entry("get_inventory_level", "ok", 2.0, rows=1),
        {**_entry("get_inventory_level", "ok", 0.1, rows=1), "cached": True},
        {**_entry("get_inventory_level", "ok", 0.1, rows=1), "cached": True},
        _entry("supplier_performance", "denied", 0.1),
    ]
    report = summarise(entries)
    assert report["denied"] == 1 and report["failure_rate"] == 0.25
    assert report["cache_hit_rate"] == 0.667
    inv, sup = report["tools"]
    assert (inv["cached"], inv["cache_hit_rate"]) == (2, 0.667)
    assert (sup["denied"], sup["cache_hit_rate"]) == (1, 0.0)
    md = to_markdown(report)
    assert "1 denied, cache hit rate 66.7%" in md
    assert "| `supplier_performance` | 1 | 0 | 0 | 0 | 1 | 0 | 0 |" in md


def test_report_from_a_real_runner_with_role_and_cache(demo_db, tmp_path):
    audit = AuditLog(tmp_path / "audit.jsonl")
    runner = ToolRunner(
        DemoConnector(demo_db), audit, AccessPolicy.for_role("buyer"), ResultCache(60)
    )
    for _ in range(3):
        runner.run("get_purchase_order", order_no="PO-00025", as_of="2026-11-15")
    with pytest.raises(ToolError):
        runner.run("search_customer_orders")
    report = summarise(audit.entries())
    assert report["calls"] == 4 and report["denied"] == 1
    assert report["cache_hit_rate"] == 0.667
