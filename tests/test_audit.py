import pytest

from ifs_erp_mcp import tools
from ifs_erp_mcp.audit import AuditLog
from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.server import ToolError, ToolRunner


@pytest.fixture
def runner(demo_db, tmp_path):
    db = ReadOnlyDatabase(demo_db)
    yield ToolRunner(db, AuditLog(tmp_path / "audit.jsonl"))
    db.close()


def test_successful_call_is_logged(runner):
    result = runner.run("get_inventory_level", tools.get_inventory_level, part_no="P-101")
    [entry] = runner.audit.entries()
    assert entry["tool"] == "get_inventory_level"
    assert entry["status"] == "ok"
    assert entry["arguments"] == {"part_no": "P-101"}
    assert entry["rows"] == len(result["sites"]) == 3
    assert entry["duration_ms"] >= 0 and len(entry["call_id"]) == 12


def test_invalid_input_is_logged_and_reported(runner):
    with pytest.raises(ToolError, match="status"):
        runner.run("search_customer_orders", tools.search_customer_orders, status="Bogus")
    [entry] = runner.audit.entries()
    assert entry["status"] == "invalid_input" and "status" in entry["error"]


def test_log_has_no_result_data(runner):
    runner.run("supplier_performance", tools.supplier_performance)
    text = runner.audit.path.read_text()
    assert "@" not in text and "Precision Bearings" not in text


def test_appends_one_line_per_call(runner):
    for _ in range(3):
        runner.run("supplier_performance", tools.supplier_performance)
    assert len(runner.audit.path.read_text().splitlines()) == 3
