import json

import httpx
import pytest
from odata_fakes import make_client

from ifs_erp_mcp.audit import AuditLog
from ifs_erp_mcp.connectors import (
    CONNECTOR_ENV,
    Connector,
    IfsODataConnector,
    create_connector,
)
from ifs_erp_mcp.odata.settings import MissingSettingsError
from ifs_erp_mcp.server import ToolError, ToolRunner


def test_factory_builds_ifs_connector_from_env(monkeypatch):
    monkeypatch.setenv(CONNECTOR_ENV, "ifs")
    monkeypatch.setenv("IFS_BASE_URL", "https://ifs.example.com")
    monkeypatch.setenv("IFS_CLIENT_ID", "mcp-reader")
    monkeypatch.setenv("IFS_CLIENT_SECRET", "s3cr3t")
    conn = create_connector()
    assert isinstance(conn, IfsODataConnector) and isinstance(conn, Connector)
    assert conn.name == "ifs"
    conn.close()


def test_factory_ifs_without_credentials_fails_fast(monkeypatch):
    for var in ("IFS_BASE_URL", "IFS_CLIENT_ID", "IFS_CLIENT_SECRET"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(MissingSettingsError):
        create_connector("ifs")


def test_guardrails_apply_to_ifs_results(tmp_path):
    rows = [{"VendorNo": "S1", "VendorName": "Contact anna@example.com",
             "PlannedReceiptDate": "2026-03-01", "ArrivalDate": "2026-03-01"}]  # fmt: skip
    client, _ = make_client(lambda req: httpx.Response(200, json={"value": rows}))
    runner = ToolRunner(IfsODataConnector(client), AuditLog(tmp_path / "a.jsonl"))
    out = runner.run("supplier_performance")
    assert out["suppliers"][0]["supplier_name"] == "Contact a***@example.com"


def test_upstream_error_becomes_tool_error_and_is_audited(tmp_path):
    client, _ = make_client(lambda req: httpx.Response(503))
    log = tmp_path / "a.jsonl"
    runner = ToolRunner(IfsODataConnector(client), AuditLog(log))
    with pytest.raises(ToolError, match="HTTP 503"):
        runner.run("get_inventory_level", part_no="P-101")
    entry = json.loads(log.read_text().splitlines()[-1])
    assert entry["status"] == "upstream_error"
