import httpx
import pytest
from odata_fakes import SETTINGS, StaticTokens

from ifs_erp_mcp.odata.client import ODataClient, ODataError, RetryPolicy
from ifs_erp_mcp.odata.query import Query


def client_for(responses, retry=None):
    """Serve ``responses`` in order; each is an httpx.Response or an exception class."""
    queue = list(responses)
    sleeps: list[float] = []

    def handler(req):
        item = queue.pop(0)
        if isinstance(item, type):
            raise item("fail", request=req)
        return item

    client = ODataClient(
        SETTINGS,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        tokens=StaticTokens(),
        retry=retry,
        sleep=sleeps.append,
    )
    return client, sleeps, queue


OK = httpx.Response(200, json={"value": [{"A": 1}]})


def test_retries_503_with_exponential_backoff():
    client, sleeps, _ = client_for([httpx.Response(503), httpx.Response(503), OK])
    assert client.get("Svc", "Set", Query()).rows == [{"A": 1}]
    assert sleeps == [0.5, 1.0]
    assert client.retries == 2


def test_honours_retry_after_seconds_with_cap():
    client, sleeps, _ = client_for(
        [
            httpx.Response(429, headers={"Retry-After": "2"}),
            httpx.Response(429, headers={"Retry-After": "600"}),
            OK,
        ]
    )
    client.get("Svc", "Set", Query())
    assert sleeps == [2.0, 30.0]


def test_http_date_retry_after_falls_back_to_backoff():
    client, sleeps, _ = client_for(
        [httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}), OK]
    )
    client.get("Svc", "Set", Query())
    assert sleeps == [0.5]


def test_gives_up_after_max_retries():
    client, sleeps, queue = client_for(
        [httpx.Response(503)] * 3, retry=RetryPolicy(max_retries=2, backoff_s=0.1)
    )
    with pytest.raises(ODataError, match="HTTP 503"):
        client.get("Svc", "Set", Query())
    assert sleeps == [0.1, 0.2] and queue == []


def test_transport_errors_are_retried():
    client, sleeps, _ = client_for([httpx.ConnectError, httpx.ReadTimeout, OK])
    assert client.get("Svc", "Set", Query()).rows == [{"A": 1}]
    assert len(sleeps) == 2


@pytest.mark.parametrize("status", [400, 404, 500])
def test_non_retryable_status_fails_immediately(status):
    client, sleeps, _ = client_for([httpx.Response(status)])
    with pytest.raises(ODataError):
        client.get("Svc", "Set", Query())
    assert sleeps == []
