"""Run a pinned Jev request and hand the probabilities to a truth table.

Spending uses the existing cost ledger in its own database file, so the xAI
policy is left untouched. The ledger is configured with the judgment caps.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from venturelab.providers.ledger import (
    TICKS_PER_USD,
    BudgetDenied,
    BudgetPolicy,
    CostLedger,
    RequestBound,
    RequestIntent,
    usd_to_ticks,
)

from .compare import FigureScope, claim_numbers_in_passage, host_source_rule
from .config import PINNED_MODEL, PUBLISH_BATCH, TICKS_PER_INPUT_TOKEN, JudgmentSettings
from .models import AnswerView, ChoiceView, JudgmentResult, NoulView, ScoreView, Status
from .questions import (
    CLAIM_PRESCREEN,
    DISCOVERY_LINT,
    DOCUMENT_KIND,
    LEARNING_FEEDBACK,
    REQUIREMENT_COVERAGE,
    REQUIREMENT_KIND,
    RESEARCH_TRIAGE,
    SIGNAL_REPOST,
    CompiledSet,
    publish_set,
)
from .redact import redact
from .store import JudgmentLog, LogRow
from .tables import (
    CoverageDecision,
    DiscoveryDecision,
    LearningAdvice,
    MetricCandidate,
    OriginDecision,
    PublishDecision,
    QueueHint,
    TriageDecision,
    TypingDecision,
    decide_claim_prescreen,
    decide_discovery,
    decide_document_kind,
    decide_learning,
    decide_publish,
    decide_requirement_coverage,
    decide_requirement_kind,
    decide_research_triage,
    decide_signal_origin,
)
from .transport import FakeJevTransport, JudgmentTransport, RawJudgment, SdkJevTransport, TransportFailure

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_SENTENCE = re.compile(r"[A-Za-z0-9_]{1,64}")
_MAX_BODY_BYTES = 120_000
KeyProvider = Callable[[], str]


def _environment_key() -> str:
    return os.environ.get("TYPESAFE_API_KEY", "").strip()


def allows_typesafe(permissions: Sequence[Sequence[str]]) -> bool:
    """Every contributing record must list ``typesafe``. An empty list is a refusal."""
    if not permissions:
        return False
    return all("typesafe" in {str(item) for item in group} for group in permissions)


def _identifier(value: str, name: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"{name} must be an identifier")
    return value


def freeze_state(value: object) -> object:
    """JSON-ready state. Floats are rejected so a binary value cannot become a figure."""
    if value is None or isinstance(value, str | bool):
        return value
    if isinstance(value, int):
        return str(value) if abs(value) > 2**53 else value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("state must contain finite numbers")
        return format(value, "f")
    if isinstance(value, float):
        raise ValueError("pass decimals as strings; state rejects binary floats")
    if isinstance(value, Mapping):
        frozen: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("state keys must be strings")
            frozen[key] = freeze_state(item)
        return frozen
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return [freeze_state(item) for item in value]
    raise TypeError("state value is not JSON data")


def _digest(model: str, state: object, questions: Mapping[str, Mapping[str, object]]) -> str:
    payload = {"model": model, "questions": questions, "state": state}
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _body_bytes(model: str, state: object, questions: Mapping[str, Mapping[str, object]]) -> bytes:
    return json.dumps(
        {"model": model, "state": state, "questions": questions},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()


def reserved_input_tokens(payload: bytes, *, retries: int) -> int:
    """Conservative input-token ceiling: UTF-8 bytes / 3, once per attempt including retries."""
    base = max(1, (len(payload) + 2) // 3)
    return base * (1 + retries)


def _dollars(ticks: int) -> str:
    units, remainder = divmod(ticks, TICKS_PER_USD)
    return f"{units}.{remainder:010d}"


def _provider_id(raw: str | None) -> str | None:
    if raw is None or raw == "":
        return None
    if _ID.fullmatch(raw):
        return raw
    return "req-" + hashlib.sha256(raw.encode()).hexdigest()[:32]


def _kinds_match(compiled: CompiledSet, answers: Mapping[str, AnswerView]) -> bool:
    for question_id, kind, _body in compiled.questions:
        answer = answers.get(question_id)
        if kind == "noul" and not isinstance(answer, NoulView):
            return False
        if kind == "choice" and not isinstance(answer, ChoiceView):
            return False
        if kind == "score" and not isinstance(answer, ScoreView):
            return False
    return True


def _metric_description(candidate: MetricCandidate) -> str:
    sites = "sites not stated" if candidate.scope.sites is None else f"{candidate.scope.sites} sites"
    return f"{candidate.description}; unit {candidate.unit}; {sites}; value {format(candidate.value, 'f')}"


@dataclass(frozen=True)
class SentenceInput:
    sentence_id: str
    sentence: str
    section: str
    candidates: tuple[MetricCandidate, ...] = ()
    scope: FigureScope = FigureScope()
    provenance_kind: str | None = None


class JudgmentService:
    """One shared client for research, review, publish, discovery, signals, curriculum, and learning."""

    def __init__(
        self,
        settings: JudgmentSettings | None = None,
        *,
        env: Mapping[str, str] | None = None,
        transport: JudgmentTransport | None = None,
        ledger: CostLedger | None = None,
        log: JudgmentLog | None = None,
        key_provider: KeyProvider | None = None,
    ) -> None:
        self.settings = settings if settings is not None else JudgmentSettings.from_env(env)
        self._transport = transport
        self._ledger = ledger
        self._log = log
        self._key_provider = key_provider or _environment_key

    def __repr__(self) -> str:
        return f"JudgmentService(mode={self.settings.mode!r}, model={self.settings.model!r})"

    def research_triage(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        task_objective: str,
        passage: str,
        permissions: Sequence[Sequence[str]],
        url_host: str = "",
        geography: str = "",
        vendor_domains: Sequence[str] = (),
        task_id: str = "judgments",
    ) -> TriageDecision:
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=RESEARCH_TRIAGE,
            state={
                "task_objective": task_objective,
                "project_geography": geography,
                "passage": passage,
                "url_host": url_host,
            },
        )
        return decide_research_triage(result, code_source_type=host_source_rule(url_host, vendor_domains))

    def claim_prescreen(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        assertion: str,
        passage: str,
        permissions: Sequence[Sequence[str]],
        scope: str = "",
        unit: str = "",
        time_basis: str = "",
        task_id: str = "judgments",
    ) -> QueueHint:
        """Queue hint only. Numbers are compared in code before any call."""
        if not claim_numbers_in_passage(assertion, passage):
            return decide_claim_prescreen(None, numbers_match=False)
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=CLAIM_PRESCREEN,
            state={
                "claim": {"assertion": assertion, "scope": scope, "unit": unit, "time_basis": time_basis},
                "passage": passage,
            },
        )
        return decide_claim_prescreen(result, numbers_match=True)

    def discovery_question(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        question: str,
        permissions: Sequence[Sequence[str]],
        task_id: str = "judgments",
    ) -> DiscoveryDecision:
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=DISCOVERY_LINT,
            state={"question": question},
        )
        return decide_discovery(result)

    def signal_origin(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        original: str,
        candidate: str,
        permissions: Sequence[Sequence[str]],
        shortlisted: bool,
        code_duplicate: bool,
        shingle_at_least_0_6: bool = False,
        task_id: str = "judgments",
    ) -> OriginDecision:
        """Ask the repost question only for a pair code has already shortlisted."""
        if code_duplicate or not shortlisted:
            return decide_signal_origin(
                None,
                shortlisted=shortlisted,
                code_duplicate=code_duplicate,
                shingle_at_least_0_6=shingle_at_least_0_6,
            )
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=SIGNAL_REPOST,
            state={"original": original, "candidate": candidate},
        )
        return decide_signal_origin(
            result,
            shortlisted=True,
            code_duplicate=False,
            shingle_at_least_0_6=shingle_at_least_0_6,
        )

    def document_kind(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        document: str,
        permissions: Sequence[Sequence[str]],
        task_id: str = "judgments",
    ) -> TypingDecision:
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=DOCUMENT_KIND,
            state={"document": document},
        )
        return decide_document_kind(result)

    def requirement_kind(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        passage: str,
        permissions: Sequence[Sequence[str]],
        task_id: str = "judgments",
    ) -> TypingDecision:
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=REQUIREMENT_KIND,
            state={"passage": passage},
        )
        return decide_requirement_kind(result)

    def requirement_coverage(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        draft: str,
        requirement: str,
        permissions: Sequence[Sequence[str]],
        task_id: str = "judgments",
    ) -> CoverageDecision:
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=REQUIREMENT_COVERAGE,
            state={"draft": draft, "requirement": requirement},
        )
        return decide_requirement_coverage(result)

    def learning_feedback(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        concept_definition: str,
        learner_explanation: str,
        permissions: Sequence[Sequence[str]],
        worked_example: str = "",
        task_id: str = "judgments",
    ) -> LearningAdvice:
        result = self.judge(
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=LEARNING_FEEDBACK,
            state={
                "concept_definition": concept_definition,
                "worked_example": worked_example,
                "learner_explanation": learner_explanation,
            },
        )
        return decide_learning(result)

    def publish_sentences(
        self,
        sentences: Sequence[SentenceInput],
        *,
        project_id: str,
        run_id: str,
        permissions: Sequence[Sequence[str]],
        task_id: str = "judgments",
    ) -> tuple[PublishDecision, ...]:
        """Batch up to 25 sentences in one request. Scope is still compared per sentence in code."""
        if not sentences:
            return ()
        for item in sentences:
            if not _SENTENCE.fullmatch(item.sentence_id):
                raise ValueError("sentence_id must be letters, digits, and underscores")
        decisions: list[PublishDecision] = []
        for batch in _chunks(sentences, PUBLISH_BATCH):
            decisions.extend(
                self._publish_batch(
                    batch, project_id=project_id, run_id=run_id, permissions=permissions, task_id=task_id
                )
            )
        return tuple(decisions)

    def judge(
        self,
        *,
        entity_ref: str,
        project_id: str,
        run_id: str,
        task_id: str,
        permissions: Sequence[Sequence[str]],
        compiled: CompiledSet,
        state: Mapping[str, object],
    ) -> JudgmentResult:
        """Ask every question in ``compiled`` in one request, or record why no request was sent."""
        _identifier(entity_ref, "entity_ref")
        _identifier(project_id, "project_id")
        _identifier(run_id, "run_id")
        _identifier(task_id, "task_id")
        secret = self._key_provider().strip() if self.settings.live else ""
        frozen = redact(freeze_state(dict(state)), secret=secret)
        questions = compiled.wire()
        digest = _digest(self.settings.model, frozen, questions)
        payload = _body_bytes(self.settings.model, frozen, questions)
        if self.settings.mode == "off":
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="skipped_disabled",
                reason="disabled",
            )
        if not allows_typesafe(permissions):
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="skipped_permission",
                reason="permission",
            )
        if len(payload) > _MAX_BODY_BYTES:
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason="state_too_large",
            )
        transport = self._transport
        if transport is None:
            transport = FakeJevTransport() if self.settings.demo else SdkJevTransport()
        if self.settings.demo:
            return self._call(
                transport,
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                state=frozen,
                questions=questions,
                api_key="",
            )
        if not secret.strip():
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason="missing_api_key",
            )
        return self._metered_call(
            transport,
            compiled=compiled,
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            digest=digest,
            payload=payload,
            state=frozen,
            questions=questions,
            api_key=secret,
        )

    def _publish_batch(
        self,
        batch: Sequence[SentenceInput],
        *,
        project_id: str,
        run_id: str,
        permissions: Sequence[Sequence[str]],
        task_id: str,
    ) -> list[PublishDecision]:
        paired: dict[str, tuple[tuple[str, str], ...]] = {}
        sentences: dict[str, dict[str, str]] = {}
        for item in batch:
            mentioned = _mentioned_for_pair(item)
            if len(mentioned) >= 2:
                paired[item.sentence_id] = tuple(
                    (candidate.metric_id, _metric_description(candidate)) for candidate in mentioned
                )
            sentences[item.sentence_id] = {
                "text": item.sentence,
                "section": item.section,
                "provenance_kind": item.provenance_kind or "",
            }
        compiled = publish_set(tuple(item.sentence_id for item in batch), paired)
        entity = "b" + hashlib.sha256("|".join(item.sentence_id for item in batch).encode()).hexdigest()[:20]
        result = self.judge(
            entity_ref=entity,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            permissions=permissions,
            compiled=compiled,
            state={"sentences": sentences},
        )
        return [
            decide_publish(
                result,
                sentence_id=item.sentence_id,
                sentence=item.sentence,
                candidates=item.candidates,
                sentence_scope=item.scope,
            )
            for item in batch
        ]

    def _metered_call(
        self,
        transport: JudgmentTransport,
        *,
        compiled: CompiledSet,
        entity_ref: str,
        project_id: str,
        run_id: str,
        task_id: str,
        digest: str,
        payload: bytes,
        state: object,
        questions: Mapping[str, Mapping[str, object]],
        api_key: str,
    ) -> JudgmentResult:
        ledger = self._open_ledger()
        tokens = reserved_input_tokens(payload, retries=self.settings.max_retries)
        intent = RequestIntent(
            intent_id="j" + uuid.uuid4().hex,
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            operation_id="op" + uuid.uuid4().hex[:20],
            model=PINNED_MODEL,
            input_hash=digest,
            bound=RequestBound(
                max_input_tokens=tokens,
                max_output_tokens=1,
                input_ticks_per_token=TICKS_PER_INPUT_TOKEN,
                output_ticks_per_token=0,
                timeout_seconds=max(1, math.ceil(self.settings.timeout_seconds)),
            ),
            provider="typesafe",
        )
        try:
            reserved = ledger.reserve(intent)
        except BudgetDenied:
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="skipped_budget",
                reason="budget",
            )
        if reserved != "reserved":
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason="ledger_state",
            )
        try:
            ledger.begin_dispatch(intent.intent_id)
        except BudgetDenied:
            ledger.release(intent.intent_id)
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="skipped_budget",
                reason="budget",
            )
        try:
            raw = transport.ask(
                model=PINNED_MODEL,
                state=state if isinstance(state, Mapping) else {},
                questions=questions,
                timeout_seconds=self.settings.timeout_seconds,
                api_key=api_key,
                max_retries=self.settings.max_retries,
            )
        except TransportFailure as exc:
            self._close_failure(ledger, intent.intent_id, exc)
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason=exc.reason,
                request_id=exc.request_id,
            )
        except Exception:
            ledger.mark_unknown(intent.intent_id)
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason="transport",
            )
        return self._accept(ledger, intent.intent_id, raw, compiled, entity_ref, project_id, run_id, digest)

    def _call(
        self,
        transport: JudgmentTransport,
        *,
        compiled: CompiledSet,
        entity_ref: str,
        project_id: str,
        run_id: str,
        digest: str,
        state: object,
        questions: Mapping[str, Mapping[str, object]],
        api_key: str,
    ) -> JudgmentResult:
        try:
            raw = transport.ask(
                model=PINNED_MODEL,
                state=state if isinstance(state, Mapping) else {},
                questions=questions,
                timeout_seconds=self.settings.timeout_seconds,
                api_key=api_key,
                max_retries=self.settings.max_retries,
            )
        except TransportFailure as exc:
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason=exc.reason,
                request_id=exc.request_id,
            )
        except Exception:
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason="transport",
            )
        return self._answered(raw, compiled, entity_ref, project_id, run_id, digest)

    def _accept(
        self,
        ledger: CostLedger,
        intent_id: str,
        raw: RawJudgment,
        compiled: CompiledSet,
        entity_ref: str,
        project_id: str,
        run_id: str,
        digest: str,
    ) -> JudgmentResult:
        provider_id = _provider_id(raw.request_id)
        cost: str | None
        if raw.input_tokens is None or raw.model != PINNED_MODEL:
            ledger.reconcile(intent_id, actual_ticks=None, provider_request_id=provider_id)
            cost = None
        else:
            ticks = raw.input_tokens * TICKS_PER_INPUT_TOKEN
            ledger.reconcile(intent_id, actual_ticks=ticks, provider_request_id=provider_id)
            cost = _dollars(ticks)
        if raw.model != PINNED_MODEL or not _kinds_match(compiled, raw.answers):
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason="model_mismatch" if raw.model != PINNED_MODEL else "incomplete_response",
                model=raw.model,
                request_id=raw.request_id,
                latency_ms=raw.latency_ms,
                input_tokens=raw.input_tokens,
                cost_usd=cost,
            )
        return self._finish(
            compiled=compiled,
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            digest=digest,
            status="ok",
            reason="ok",
            model=raw.model,
            request_id=raw.request_id,
            latency_ms=raw.latency_ms,
            input_tokens=raw.input_tokens,
            cost_usd=cost,
            answers=raw.answers,
        )

    def _answered(
        self,
        raw: RawJudgment,
        compiled: CompiledSet,
        entity_ref: str,
        project_id: str,
        run_id: str,
        digest: str,
    ) -> JudgmentResult:
        if not _kinds_match(compiled, raw.answers):
            return self._finish(
                compiled=compiled,
                entity_ref=entity_ref,
                project_id=project_id,
                run_id=run_id,
                digest=digest,
                status="error",
                reason="incomplete_response",
                model=raw.model,
                request_id=raw.request_id,
                latency_ms=raw.latency_ms,
            )
        return self._finish(
            compiled=compiled,
            entity_ref=entity_ref,
            project_id=project_id,
            run_id=run_id,
            digest=digest,
            status="ok",
            reason="ok",
            model=raw.model,
            request_id=raw.request_id,
            latency_ms=raw.latency_ms,
            input_tokens=raw.input_tokens,
            cost_usd=None,
            answers=raw.answers,
        )

    def _close_failure(self, ledger: CostLedger, intent_id: str, exc: TransportFailure) -> None:
        if exc.ambiguous:
            ledger.mark_unknown(intent_id)
        else:
            ledger.reject_unbilled(intent_id, retryable=exc.retryable)

    def _open_ledger(self) -> CostLedger:
        if self._ledger is None:
            path = Path(self.settings.ledger_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._ledger = CostLedger(path)
        self._ledger.configure(
            BudgetPolicy(
                enabled=True,
                run_limit_ticks=usd_to_ticks(self.settings.run_budget_usd),
                month_limit_ticks=usd_to_ticks(self.settings.month_budget_usd),
                max_concurrent=self.settings.max_concurrent,
                max_calls_per_task=self.settings.max_calls_per_task,
                max_attempts=2,
            )
        )
        return self._ledger

    def _finish(
        self,
        *,
        compiled: CompiledSet,
        entity_ref: str,
        project_id: str,
        run_id: str,
        digest: str,
        status: str,
        reason: str,
        model: str | None = None,
        request_id: str | None = None,
        latency_ms: int | None = None,
        input_tokens: int | None = None,
        cost_usd: str | None = None,
        answers: Mapping[str, AnswerView] | None = None,
    ) -> JudgmentResult:
        usable = answers if status == "ok" and answers is not None else {}
        rows: list[LogRow] = []
        for index, (question_id, _kind, _body) in enumerate(compiled.questions):
            one = {question_id: usable[question_id]} if question_id in usable else {}
            rows.append(
                LogRow(
                    judgment_id="jd-" + uuid.uuid4().hex,
                    project_id=project_id,
                    run_id=run_id,
                    entity_ref=entity_ref,
                    question_set_pin=compiled.pin,
                    question_id=question_id,
                    model=model,
                    request_id=request_id,
                    input_hash=digest,
                    answers=one,
                    latency_ms=latency_ms if index == 0 else None,
                    input_tokens=input_tokens if index == 0 else None,
                    cost_usd=cost_usd if index == 0 else None,
                    status=status,
                    reason=reason,
                    demo=self.settings.demo,
                )
            )
        self._logger().append(rows)
        checked = _as_status(status)
        return JudgmentResult(
            status=checked,
            reason=reason,
            demo=self.settings.demo,
            fixture=self.settings.demo or model == "FIXTURE",
            model=model,
            request_id=request_id,
            input_hash=digest,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            cost_usd=cost_usd,
            question_set_pin=compiled.pin,
            entity_ref=entity_ref,
            answers=dict(usable),
        )

    def _logger(self) -> JudgmentLog:
        if self._log is None:
            self._log = JudgmentLog(self.settings.log_path)
        return self._log


def _as_status(value: str) -> Status:
    if value == "ok":
        return "ok"
    if value == "error":
        return "error"
    if value == "skipped_disabled":
        return "skipped_disabled"
    if value == "skipped_permission":
        return "skipped_permission"
    if value == "skipped_budget":
        return "skipped_budget"
    raise ValueError("unknown judgment status")


def _mentioned_for_pair(item: SentenceInput) -> tuple[MetricCandidate, ...]:
    from .compare import number_tokens

    written = {value for value, _percent in number_tokens(item.sentence)}
    return tuple(candidate for candidate in item.candidates if candidate.value in written)


def _chunks(items: Sequence[SentenceInput], size: int) -> list[tuple[SentenceInput, ...]]:
    return [tuple(items[index : index + size]) for index in range(0, len(items), size)]
