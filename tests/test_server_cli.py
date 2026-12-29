"""Server command line: role, transport and a real streamable-HTTP round trip."""

import os
import socket
import subprocess
import sys
import time

import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.server.fastmcp import FastMCP

from ifs_erp_mcp import server


@pytest.fixture
def captured_run(monkeypatch):
    calls = []

    def fake_run(self, transport="stdio", mount_path=None):
        calls.append((self, transport))

    monkeypatch.setattr(FastMCP, "run", fake_run)
    return calls


def test_defaults_to_stdio(demo_db, captured_run, monkeypatch, tmp_path):
    monkeypatch.setenv("IFS_MCP_AUDIT_LOG", str(tmp_path / "a.jsonl"))
    server.main(["--db", str(demo_db)])
    ((mcp, transport),) = captured_run
    assert transport == "stdio"


def test_http_transport_sets_host_and_port(demo_db, captured_run, monkeypatch, tmp_path):
    monkeypatch.setenv("IFS_MCP_AUDIT_LOG", str(tmp_path / "a.jsonl"))
    server.main(["--db", str(demo_db), "--transport", "streamable-http", "--port", "9123"])
    ((mcp, transport),) = captured_run
    assert transport == "streamable-http"
    assert (mcp.settings.host, mcp.settings.port) == ("127.0.0.1", 9123)


def test_unknown_role_exits_with_a_message(demo_db, captured_run):
    with pytest.raises(SystemExit, match="unknown role 'cfo'"):
        server.main(["--db", str(demo_db), "--role", "cfo"])
    assert captured_run == []


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for(port: int, proc: subprocess.Popen, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(proc.stderr.read().decode())
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise TimeoutError(f"server did not listen on {port}")


@pytest.mark.filterwarnings("ignore:Use `streamable_http_client`:DeprecationWarning")
async def test_streamable_http_round_trip_with_role(demo_db, tmp_path):
    port = _free_port()
    env = {**os.environ, "IFS_MCP_AUDIT_LOG": str(tmp_path / "audit.jsonl")}
    cmd = [sys.executable, "-m", "ifs_erp_mcp.server", "--db", str(demo_db),
           "--transport", "streamable-http", "--port", str(port), "--role", "buyer"]  # fmt: skip
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _wait_for(port, proc)
        url = f"http://127.0.0.1:{port}/mcp"
        async with (
            streamablehttp_client(url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            result = await session.call_tool(
                "get_purchase_order", {"order_no": "PO-00025", "as_of": "2026-11-15"}
            )
        assert "search_customer_orders" not in names and "get_purchase_order" in names
        assert not result.isError
        assert result.structuredContent["overdue_lines"] == 1
    finally:
        proc.terminate()
        proc.wait(timeout=10)
