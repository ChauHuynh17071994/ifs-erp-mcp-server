"""Evaluation scenarios: business questions with the tool calls and facts we expect."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .guardrails import ALLOWED_COLUMNS

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "evals" / "scenarios.json"


class ExpectedCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)

    @field_validator("tool")
    @classmethod
    def _known_tool(cls, v: str) -> str:
        if v not in ALLOWED_COLUMNS:
            raise ValueError(f"unknown tool {v!r}")
        return v


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    question: str = Field(min_length=10)
    expected_calls: list[ExpectedCall] = Field(min_length=1)
    answer_facts: list[str] = Field(min_length=1)


class ScenarioSet(BaseModel):
    as_of: str
    notes: str = ""
    scenarios: list[Scenario]

    @field_validator("scenarios")
    @classmethod
    def _unique_ids(cls, v: list[Scenario]) -> list[Scenario]:
        ids = [s.id for s in v]
        if len(ids) != len(set(ids)):
            raise ValueError("scenario ids must be unique")
        return v


def load_scenarios(path: str | Path = DEFAULT_PATH) -> ScenarioSet:
    return ScenarioSet.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
