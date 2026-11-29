"""Transports for Jev. Tests and demo mode use the fake. The SDK transport is the live path."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, cast

from .config import PINNED_MODEL
from .models import AnswerView, ChoiceView, NoulView, ScoreView


class TransportFailure(Exception):
    """A call that produced no usable judgment. Ambiguous means the server may have billed it."""

    def __init__(
        self,
        reason: str,
        *,
        ambiguous: bool,
        retryable: bool = False,
        request_id: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.ambiguous = ambiguous
        self.retryable = retryable
        self.request_id = request_id


@dataclass(frozen=True)
class RawJudgment:
    model: str
    request_id: str | None
    input_tokens: int | None
    latency_ms: int
    answers: Mapping[str, AnswerView]


class JudgmentTransport(Protocol):
    def input_token_ceiling(self) -> int | None:
        """Maximum billable input tokens in one submission, including provider framing."""
        ...

    def ask(
        self,
        *,
        model: str,
        state: Mapping[str, object],
        questions: Mapping[str, Mapping[str, object]],
        timeout_seconds: float,
        api_key: str,
        max_retries: int,
    ) -> RawJudgment: ...


class FakeJevTransport:
    """Scripted answers for tests and offline demo. This object never opens a socket."""

    def __init__(
        self,
        script: Mapping[str, AnswerView] | None = None,
        *,
        fail: TransportFailure | None = None,
        input_tokens: int | None = 10,
    ) -> None:
        self.script = dict(script or {})
        self.fail = fail
        self.input_tokens = input_tokens
        self.calls: list[dict[str, object]] = []

    def input_token_ceiling(self) -> int:
        # This in-process transport generates its own usage and makes zero paid calls.
        return max(1, self.input_tokens or 1)

    def ask(
        self,
        *,
        model: str,
        state: Mapping[str, object],
        questions: Mapping[str, Mapping[str, object]],
        timeout_seconds: float,
        api_key: str,
        max_retries: int,
    ) -> RawJudgment:
        del api_key, timeout_seconds, max_retries
        self.calls.append({"model": model, "state": state, "questions": dict(questions)})
        if self.fail is not None:
            raise self.fail
        answers: dict[str, AnswerView] = {}
        for question_id, body in questions.items():
            scripted = self.script.get(question_id)
            answers[question_id] = scripted if scripted is not None else _default_answer(body)
        return RawJudgment(
            model="FIXTURE",
            request_id="fixture",
            input_tokens=self.input_tokens,
            latency_ms=1,
            answers=answers,
        )


def _default_answer(body: Mapping[str, object]) -> AnswerView:
    kind = body.get("type")
    if kind == "choice":
        criteria = body.get("criteria")
        names = list(criteria) if isinstance(criteria, Mapping) else []
        if not names:
            raise TransportFailure("empty_choice", ambiguous=False)
        share = 1.0 / len(names)
        return ChoiceView(names[0], {name: share for name in names}, confidence=share)
    if kind == "score":
        criteria = body.get("criteria")
        levels = list(criteria) if isinstance(criteria, list) else []
        if len(levels) < 2:
            raise TransportFailure("empty_score", ambiguous=False)
        share = 1.0 / len(levels)
        return ScoreView(
            (len(levels) - 1) / 2, {index: share for index in range(len(levels))}, confidence=share
        )
    return NoulView(0.5)


def _sdk_question(
    body: Mapping[str, object],
    *,
    noul: type,
    choice: type,
    score: type,
) -> object:
    kind = body.get("type")
    instructions = body.get("instructions")
    criteria = body.get("criteria")
    if not isinstance(instructions, str):
        raise TransportFailure("bad_question", ambiguous=False)
    if kind == "noul" and isinstance(criteria, Mapping):
        true, false = criteria.get("true"), criteria.get("false")
        if not isinstance(true, str) or not isinstance(false, str):
            raise TransportFailure("bad_question", ambiguous=False)
        return noul(instructions=instructions, criteria={"true": true, "false": false})
    if kind == "choice" and isinstance(criteria, Mapping):
        options: dict[str, str] = {}
        for name, description in criteria.items():
            if not isinstance(name, str) or not isinstance(description, str):
                raise TransportFailure("bad_question", ambiguous=False)
            options[name] = description
        return choice(instructions=instructions, criteria=options)
    if kind == "score" and isinstance(criteria, list) and all(isinstance(level, str) for level in criteria):
        return score(instructions=instructions, criteria=list(criteria))
    raise TransportFailure("bad_question", ambiguous=False)


class SdkJevTransport:
    """Official TypeSafe SDK. The key is an argument, never read from a file or a log."""

    def input_token_ceiling(self) -> int | None:
        # SDK 0.7.6 reports usage after completion. SystemOneRequest exposes no
        # enforced limit on total billable input or spend (including server framing).
        return None

    def ask(
        self,
        *,
        model: str,
        state: Mapping[str, object],
        questions: Mapping[str, Mapping[str, object]],
        timeout_seconds: float,
        api_key: str,
        max_retries: int,
    ) -> RawJudgment:
        if self.input_token_ceiling() is None:
            raise TransportFailure("unbounded_provider_cost", ambiguous=False)
        if max_retries != 0:
            raise TransportFailure("automatic_retries_disabled", ambiguous=False)
        if model != PINNED_MODEL:
            raise TransportFailure("model_not_pinned", ambiguous=False)
        if not api_key.strip():
            raise TransportFailure("missing_api_key", ambiguous=False)
        from typesafe_sdk import (
            Choice,
            ChoiceAnswer,
            Noul,
            NoulAnswer,
            RetryPolicy,
            Score,
            ScoreAnswer,
            TypeSafeAPIConnectionError,
            TypeSafeAPIError,
            TypeSafeAPITimeoutError,
            TypeSafeClient,
            TypeSafeRateLimitError,
        )

        sdk_questions: dict[str, Noul | Choice | Score] = {}
        for question_id, body in questions.items():
            sdk_questions[question_id] = cast(
                Noul | Choice | Score,
                _sdk_question(body, noul=Noul, choice=Choice, score=Score),
            )
        started = time.perf_counter()
        try:
            with TypeSafeClient(
                api_key=api_key,
                model=model,
                timeout=timeout_seconds,
                retry=RetryPolicy(
                    max_retries=0,
                    timeout=timeout_seconds,
                ),
            ) as client:
                response = client.system_one(
                    state=cast(Any, {key: value for key, value in state.items()}),
                    questions=sdk_questions,
                    model=model,
                )
        except TypeSafeAPITimeoutError as exc:
            raise TransportFailure("timeout", ambiguous=True) from exc
        except TypeSafeRateLimitError as exc:
            raise TransportFailure("http_429", ambiguous=True, request_id=exc.request_id) from exc
        except TypeSafeAPIConnectionError as exc:
            raise TransportFailure("connection", ambiguous=True) from exc
        except TypeSafeAPIError as exc:
            status = int(exc.status)
            raise TransportFailure(
                f"http_{status}",
                ambiguous=True,
                request_id=exc.request_id,
            ) from exc
        elapsed = int((time.perf_counter() - started) * 1000)
        answers: dict[str, AnswerView] = {}
        for question_id, answer in response.answers.items():
            if isinstance(answer, NoulAnswer):
                answers[question_id] = NoulView(float(answer.noul))
            elif isinstance(answer, ChoiceAnswer):
                answers[question_id] = ChoiceView(
                    str(answer.choice),
                    {str(name): float(probability) for name, probability in answer.probabilities.items()},
                    confidence=float(answer.confidence) if answer.confidence is not None else None,
                )
            elif isinstance(answer, ScoreAnswer):
                answers[question_id] = ScoreView(
                    float(answer.score),
                    {int(level): float(probability) for level, probability in answer.probabilities.items()},
                    confidence=float(answer.confidence) if answer.confidence is not None else None,
                )
        tokens = response.usage.input_tokens
        return RawJudgment(
            model=response.model,
            request_id=response.request_id or None,
            input_tokens=tokens if isinstance(tokens, int) else None,
            latency_ms=max(elapsed, 0),
            answers=answers,
        )
