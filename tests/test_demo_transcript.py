import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "demo_transcript.py"


def _module():
    spec = importlib.util.spec_from_file_location("demo_transcript", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def test_transcript_is_reproducible_and_shows_real_tool_outputs(demo_db):
    mod = _module()
    first = await mod.record(str(demo_db))
    assert first == await mod.record(str(demo_db))
    assert first.count("**Tool call**") == 6
    assert '"total_available": 29.0' in first
    assert "**Answer:** Hydraulix GmbH (S2003): 57% on time." in first
    assert "**Answer:** No. Lines that cannot ship: P-102 (29 ordered, 19 available)." in first
    assert "**Answer:** P-103 at STO1, planned 2026-07-11" in first
    assert "***@" in first and "call_id" not in first


def test_trim_keeps_first_rows_and_counts_the_rest():
    assert _module()._trim({"rows": list(range(5))}) == {"rows": [0, 1, 2, "... 2 more"]}
