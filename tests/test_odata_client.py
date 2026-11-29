import httpx
import pytest
from odata_fakes import SETTINGS, make_client

from ifs_erp_mcp.odata.client import ODataError
from ifs_erp_mcp.odata.query import Query

BASE = SETTINGS.projection_url("Svc", "Set")


def test_sends_bearer_and_query_params():
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        return httpx.Response(200, json={"value": [{"A": 1}]})

    client, _ = make_client(handler)
    page = client.get("Svc", "Set", Query(top=3).where("A", "eq", 1))
    assert page.rows == [{"A": 1}] and not page.truncated
    req = seen[0]
    assert req.method == "GET"
    assert req.headers["Authorization"] == "Bearer tok0"
    assert req.url.params["$filter"] == "A eq 1"
    assert req.url.params["$top"] == "3"


def test_follows_next_link():
    def handler(req):
        if "skip" in str(req.url):
            return httpx.Response(200, json={"value": [{"i": 2}]})
        return httpx.Response(200, json={"value": [{"i": 1}], "@odata.nextLink": BASE + "?skip=1"})

    client, _ = make_client(handler)
    assert [r["i"] for r in client.get("Svc", "Set", Query()).rows] == [1, 2]


def test_row_cap_truncates_and_stops_paging():
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(
            200, json={"value": [{"i": i} for i in range(4)], "@odata.nextLink": BASE + "?n"}
        )

    client, _ = make_client(handler)  # settings.max_rows == 5
    page = client.get("Svc", "Set", Query())
    assert len(page.rows) == 5 and page.truncated
    assert len(calls) == 2
    page = client.get("Svc", "Set", Query(), max_rows=2)
    assert len(page.rows) == 2 and page.truncated


def test_401_refreshes_token_once():
    def handler(req):
        if req.headers["Authorization"] == "Bearer tok0":
            return httpx.Response(401)
        return httpx.Response(200, json={"value": []})

    client, tokens = make_client(handler)
    assert client.get("Svc", "Set", Query()).rows == []
    assert tokens.invalidated == 1


@pytest.mark.parametrize("status", [400, 403, 404])
def test_http_errors_raise_odata_error(status):
    client, _ = make_client(lambda req: httpx.Response(status, text="secret body"))
    with pytest.raises(ODataError, match=f"HTTP {status}") as exc:
        client.get("Svc", "Set", Query())
    assert exc.value.status == status
    assert "secret body" not in str(exc.value)


def test_non_json_body():
    client, _ = make_client(lambda req: httpx.Response(200, text="<html>"))
    with pytest.raises(ODataError, match="not JSON"):
        client.get("Svc", "Set", Query())


def test_network_error():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    client, _ = make_client(handler)
    with pytest.raises(ODataError, match="ReadTimeout"):
        client.get("Svc", "Set", Query())
