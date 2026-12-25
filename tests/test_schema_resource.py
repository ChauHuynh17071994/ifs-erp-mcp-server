from ifs_erp_mcp.guardrails import ALLOWED_COLUMNS
from ifs_erp_mcp.schema import schema_description


def test_description_mentions_every_tool():
    # every tool has a guardrail policy, so this covers tools added later as well
    text = schema_description()
    for tool in ALLOWED_COLUMNS:
        assert f"`{tool}`" in text, tool


def test_description_lists_sites():
    text = schema_description()
    assert all(site in text for site in ("HEL1", "TMP1", "STO1"))
