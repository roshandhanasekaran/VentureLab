"""In-memory judgment results. These objects never carry source text."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

Status = Literal["ok", "error", "skipped_disabled", "skipped_permission", "skipped_budget"]


@dataclass(frozen=True)
class NoulView:
    probability: float


@dataclass(frozen=True)
class ChoiceView:
    choice: str
    probabilities: Mapping[str, float]
    confidence: float | None = None

    @property
    def top_probability(self) -> float:
        return float(self.probabilities.get(self.choice, 0.0))


@dataclass(frozen=True)
class ScoreView:
    score: float
    probabilities: Mapping[int, float]
    confidence: float | None = None


AnswerView = NoulView | ChoiceView | ScoreView


@dataclass(frozen=True)
class JudgmentResult:
    """One batched request. ``answers`` is empty unless ``status`` is ``ok``."""

    status: Status
    reason: str
    demo: bool
    fixture: bool
    model: str | None
    request_id: str | None
    input_hash: str
    latency_ms: int | None
    input_tokens: int | None
    cost_usd: str | None
    question_set_pin: str
    entity_ref: str
    answers: Mapping[str, AnswerView]

    @property
    def ok(self) -> bool:
        return self.status == "ok"
