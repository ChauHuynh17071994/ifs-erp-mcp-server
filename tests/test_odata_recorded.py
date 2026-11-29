"""Replay recorded OData exchanges through the full client + mapping stack."""

import json
from pathlib import Path

import httpx
import pytest

from ifs_erp_mcp.connectors import IfsODataConnector
from ifs_erp_mcp.odata.auth import TokenProvider
from ifs_erp_mcp.odata.cassette import RecordingTransport, ReplayTransport, UnmatchedRequestError
from ifs_erp_mcp.odata.client import ODataClient
from ifs_erp_mcp.odata.settings import IfsSettings

CASSETTES = Path(__file__).parent / "fixtures" / "odata"
SETTINGS = IfsSettings(
    base_url="https://ifs.example.com", client_id="mcp-reader", client_secret="s3cr3t"
)


def connector(transport: httpx.BaseTransport) -> IfsODataConnector:
    http = httpx.Client(transport=transport)
    return IfsODataConnector(ODataClient(SETTINGS, http=http, tokens=TokenProvider(SETTINGS, http)))


def test_inventory_replay_follows_paging():
    replay = ReplayTransport(CASSETTES / "inventory_p104.json")
    out = connector(replay).get_inventory_level(part_no="P-104")
    assert len(replay.served) == 3  # parts + two stock pages
    hel, sto = out["sites"]
    assert (hel["site"], hel["qty_onhand"], hel["qty_available"]) == ("HEL1", 17, 13)
    assert hel["below_safety_stock"] is True
    assert (sto["site"], sto["qty_available"]) == ("STO1", 9)
    assert out["total_available"] == 22


def test_open_po_replay():
    replay = ReplayTransport(CASSETTES / "open_po_overdue_s2003.json")
    out = connector(replay).list_open_purchase_orders(
        supplier="S2003", overdue_only=True, as_of="2026-03-10"
    )
    assert [(r["order_no"], r["days_overdue"]) for r in out["lines"]] == [
        ("PO-2031", 11),
        ("PO-2035", 4),
    ]


def test_replay_is_strict():
    replay = ReplayTransport(CASSETTES / "inventory_p104.json")
    with pytest.raises(UnmatchedRequestError, match="no recorded response"):
        connector(replay).get_inventory_level(part_no="P-999")


def test_recorder_never_writes_credentials(tmp_path):
    def handler(req):
        if req.url.path.endswith("token"):
            return httpx.Response(200, json={"access_token": "live-token", "expires_in": 60})
        return httpx.Response(200, json={"value": []})

    rec = RecordingTransport(httpx.MockTransport(handler), tmp_path / "c.json")
    connector(rec).get_inventory_level(part_no="P-1")
    rec.save()
    text = (tmp_path / "c.json").read_text()
    assert "live-token" not in text and "s3cr3t" not in text and "Bearer" not in text
    assert len(json.loads(text)["interactions"]) == 2
