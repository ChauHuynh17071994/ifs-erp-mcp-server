import httpx
import pytest
from odata_fakes import SETTINGS, StaticTokens

from ifs_erp_mcp.odata.client import ODataClient
from ifs_erp_mcp.odata.query import Query
from ifs_erp_mcp.odata.ratelimit import TokenBucket
from ifs_erp_mcp.odata.settings import IfsSettings


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s


def bucket(rate=2.0, burst=3):
    t = FakeTime()
    return TokenBucket(rate, burst, clock=t.clock, sleep=t.sleep), t


def test_burst_passes_then_throttles_to_rate():
    b, t = bucket(rate=2.0, burst=3)
    assert [b.acquire() for _ in range(3)] == [0.0, 0.0, 0.0]
    assert b.acquire() == pytest.approx(0.5)
    assert b.acquire() == pytest.approx(0.5)
    assert t.now == pytest.approx(1.0)


def test_idle_time_refills_up_to_capacity():
    b, t = bucket(rate=1.0, burst=2)
    b.acquire()
    b.acquire()
    t.now += 100
    assert b.acquire() == 0.0 and b.acquire() == 0.0
    assert b.acquire() == pytest.approx(1.0)


@pytest.mark.parametrize("rate,burst", [(0, 1), (1, 0)])
def test_rejects_bad_config(rate, burst):
    with pytest.raises(ValueError):
        TokenBucket(rate, burst)


def test_client_goes_through_limiter_for_every_request():
    b, t = bucket(rate=1.0, burst=1)

    def handler(req):
        if "page2" in str(req.url):
            return httpx.Response(200, json={"value": [{"i": 2}]})
        return httpx.Response(
            200, json={"value": [{"i": 1}], "@odata.nextLink": "https://ifs.example.com/x?page2"}
        )

    client = ODataClient(
        SETTINGS,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        tokens=StaticTokens(),
        limiter=b,
    )
    client.get("Svc", "Set", Query())
    assert t.sleeps == [pytest.approx(1.0)]


def test_settings_from_env():
    s = IfsSettings.from_env(
        {
            "IFS_BASE_URL": "https://ifs.example.com",
            "IFS_CLIENT_ID": "a",
            "IFS_CLIENT_SECRET": "b",
            "IFS_RATE_PER_S": "0.5",
            "IFS_BURST": "2",
        }
    )
    assert (s.rate_per_s, s.burst) == (0.5, 2)
