"""Score one agent run against a scenario.

* **tool_recall** - share of expected tools the agent called at least once.
* **tool_precision** - share of the agent's calls that used an expected tool.
* **args_match** - share of expected calls matched by an actual call with the same tool
  whose arguments contain the expected ones (strings compared case-insensitively;
  ``customer``/``supplier`` also match when the expected text is contained in the actual
  value or vice versa, because an id and a name are both valid).
* **fact_recall** - share of answer facts found in the final answer (case-insensitive).
* **passed** - every expected call matched and every fact present.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .scenarios import ExpectedCall, Scenario

_FUZZY = {"customer", "supplier"}


@dataclass
class ToolCall:
    tool: str
    args: dict[str, Any]


@dataclass
class Score:
    scenario_id: str
    tool_recall: float
    tool_precision: float
    args_match: float
    fact_recall: float
    passed: bool
    missing_facts: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _value_matches(key: str, expected: Any, actual: Any) -> bool:
    if isinstance(expected, str) and isinstance(actual, str):
        e, a = expected.lower().strip(), actual.lower().strip()
        return e == a or (key in _FUZZY and (e in a or a in e))
    return expected == actual


def call_matches(expected: ExpectedCall, actual: ToolCall) -> bool:
    if expected.tool != actual.tool:
        return False
    return all(
        k in actual.args and _value_matches(k, v, actual.args[k]) for k, v in expected.args.items()
    )


def score(scenario: Scenario, calls: list[ToolCall], answer: str) -> Score:
    expected_tools = {c.tool for c in scenario.expected_calls}
    called_tools = {c.tool for c in calls}
    tool_recall = len(expected_tools & called_tools) / len(expected_tools)
    tool_precision = sum(c.tool in expected_tools for c in calls) / len(calls) if calls else 0.0
    matched = sum(any(call_matches(e, a) for a in calls) for e in scenario.expected_calls)
    args_match = matched / len(scenario.expected_calls)
    text = answer.lower()
    missing = [f for f in scenario.answer_facts if f.lower() not in text]
    fact_recall = 1 - len(missing) / len(scenario.answer_facts)
    return Score(
        scenario_id=scenario.id,
        tool_recall=round(tool_recall, 3),
        tool_precision=round(tool_precision, 3),
        args_match=round(args_match, 3),
        fact_recall=round(fact_recall, 3),
        passed=args_match == 1.0 and not missing,
        missing_facts=missing,
    )


def aggregate(scores: list[Score]) -> dict[str, float]:
    if not scores:
        return {}
    n = len(scores)
    keys = ("tool_recall", "tool_precision", "args_match", "fact_recall")
    out = {k: round(sum(getattr(s, k) for s in scores) / n, 3) for k in keys}
    out["pass_rate"] = round(sum(s.passed for s in scores) / n, 3)
    out["scenarios"] = n
    return out
