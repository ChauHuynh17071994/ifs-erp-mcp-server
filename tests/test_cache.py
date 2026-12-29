"""TTL result cache in the tool runner."""

import pytest

from ifs_erp_mcp.audit import AuditLog
from ifs_erp_mcp.cache import CACHE_TTL_ENV, ResultCache
from ifs_erp_mcp.connectors import DemoConnector
from ifs_erp_mcp.server import ToolRunner


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(CACHE_TTL_ENV, raising=False)
    cache = ResultCache.from_env()
    cache.put("t", {}, {"x": 1})
    assert not cache.enabled and cache.get("t", {}) is None and len(cache) == 0


def test_ttl_from_env(monkeypatch):
    monkeypatch.setenv(CACHE_TTL_ENV, "30")
    assert ResultCache.from_env().ttl_s == 30.0
    monkeypatch.setenv(CACHE_TTL_ENV, "soon")
    with pytest.raises(ValueError, match=CACHE_TTL_ENV):
        ResultCache.from_env()


def test_entries_expire_after_ttl():
    clock = Clock()
    cache = ResultCache(10, clock=clock)
    cache.put("t", {"a": 1}, {"rows": [1]})
    clock.now = 9.9
    assert cache.get("t", {"a": 1}) == {"rows": [1]}
    clock.now = 10.0
    assert cache.get("t", {"a": 1}) is None
    assert (cache.hits, cache.misses) == (1, 1)


def test_key_ignores_none_and_argument_order():
    assert ResultCache.key("t", {"a": 1, "b": None, "c": 2}) == ResultCache.key(
        "t", {"c": 2, "a": 1}
    )


def test_returned_results_are_copies():
    cache = ResultCache(10)
    cache.put("t", {}, {"rows": [{"q": 1}]})
    cache.get("t", {})["rows"][0]["q"] = 99
    assert cache.get("t", {}) == {"rows": [{"q": 1}]}


def test_oldest_entry_evicted_past_capacity():
    cache = ResultCache(10, max_entries=2)
    for i in range(3):
        cache.put("t", {"i": i}, {"i": i})
    assert cache.get("t", {"i": 0}) is None and cache.get("t", {"i": 2}) == {"i": 2}


def test_runner_serves_repeat_calls_from_cache_and_audits_them(demo_db, tmp_path):
    audit = AuditLog(tmp_path / "audit.jsonl")
    connector = DemoConnector(demo_db)
    calls = []
    original = connector.get_inventory_level

    def counting(**kw):
        calls.append(kw)
        return original(**kw)

    connector.get_inventory_level = counting
    runner = ToolRunner(connector, audit, cache=ResultCache(60))
    first = runner.run("get_inventory_level", part_no="P-104")
    second = runner.run("get_inventory_level", part_no="P-104")
    runner.run("get_inventory_level", part_no="P-104", site="HEL1")
    assert first == second and len(calls) == 2
    entries = audit.entries()
    assert [e.get("cached", False) for e in entries] == [False, True, False]
    assert entries[1]["rows"] == entries[0]["rows"]


def test_errors_are_not_cached(demo_db, tmp_path):
    runner = ToolRunner(
        DemoConnector(demo_db), AuditLog(tmp_path / "a.jsonl"), cache=ResultCache(60)
    )
    for _ in range(2):
        with pytest.raises(ValueError):
            runner.run("get_inventory_level", part_no="nope")
    assert len(runner.cache) == 0
