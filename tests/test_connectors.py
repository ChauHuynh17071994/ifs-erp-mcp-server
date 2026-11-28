import pytest

from ifs_erp_mcp.connectors import CONNECTOR_ENV, Connector, DemoConnector, create_connector


def test_demo_connector_satisfies_protocol(demo_db):
    conn = DemoConnector(demo_db)
    assert isinstance(conn, Connector)
    assert conn.get_inventory_level(part_no="P-104")["total_available"] == 29
    conn.close()


def test_factory_defaults_to_demo(demo_db, monkeypatch):
    monkeypatch.delenv(CONNECTOR_ENV, raising=False)
    assert create_connector(db_path=demo_db).name == "demo"


def test_factory_rejects_unknown(monkeypatch):
    monkeypatch.setenv(CONNECTOR_ENV, "oracle")
    with pytest.raises(ValueError, match="unknown connector"):
        create_connector()
