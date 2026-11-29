from urllib.parse import parse_qs

import httpx
import pytest

from ifs_erp_mcp.odata.auth import AuthError, TokenProvider
from ifs_erp_mcp.odata.settings import IfsSettings

SETTINGS = IfsSettings(
    base_url="https://ifs.example.com", client_id="mcp-reader", client_secret="s3cr3t"
)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(handler, clock=None):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return TokenProvider(SETTINGS, http, clock=clock or Clock())


def test_requests_client_credentials_and_caches():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        return httpx.Response(200, json={"access_token": f"tok{len(calls)}", "expires_in": 300})

    tp = make(handler)
    assert tp.token() == "tok1"
    assert tp.token() == "tok1"
    assert len(calls) == 1
    req = calls[0]
    assert str(req.url) == SETTINGS.resolved_token_url
    form = parse_qs(req.content.decode())
    assert form["grant_type"] == ["client_credentials"]
    assert form["client_id"] == ["mcp-reader"]


def test_refreshes_before_expiry():
    n = {"i": 0}

    def handler(req):
        n["i"] += 1
        return httpx.Response(200, json={"access_token": f"tok{n['i']}", "expires_in": 100})

    clock = Clock()
    tp = make(handler, clock)
    assert tp.token() == "tok1"
    clock.now += 69  # still inside ttl - 30s margin
    assert tp.token() == "tok1"
    clock.now += 2
    assert tp.token() == "tok2"


def test_invalidate_forces_new_token():
    n = {"i": 0}

    def handler(req):
        n["i"] += 1
        return httpx.Response(200, json={"access_token": f"tok{n['i']}"})

    tp = make(handler)
    tp.token()
    tp.invalidate()
    assert tp.token() == "tok2"


@pytest.mark.parametrize(
    "response,match",
    [
        (httpx.Response(401, json={"error": "invalid_client"}), "HTTP 401"),
        (httpx.Response(200, json={"token_type": "bearer"}), "no access_token"),
    ],
)
def test_errors_do_not_leak_secret(response, match):
    tp = make(lambda req: response)
    with pytest.raises(AuthError, match=match) as exc:
        tp.token()
    assert "s3cr3t" not in str(exc.value)


def test_network_error_wrapped():
    def handler(req):
        raise httpx.ConnectError("boom", request=req)

    with pytest.raises(AuthError, match="ConnectError"):
        make(handler).token()
