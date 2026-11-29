"""Truth tables. Each function reads probabilities and returns a code decision.

An error, a timeout, a disabled client, a missing permission, or an exhausted
budget takes the same row as Jev being off. It is never read as a no.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from .compare import (
    FigureScope,
    bare_figures,
    explicit_guarantee,
    number_tokens,
    profit_keyword,
    scope_conflict,
)
from .config import CHOICE_MIN_TOP, NO_AT, YES_AT
from .models import ChoiceView, JudgmentResult, NoulView, ScoreView
from .questions import fits_id, question_key

Band = Literal["Y", "U", "N"]
JevState = Literal["ok", "off", "error", "not_called"]


def noul_band(result: JudgmentResult, question_id: str) -> Band | None:
    """Return Y, U, or N only for a completed call. Any other status returns None."""
    if result.status != "ok":
        return None
    answer = result.answers.get(question_id)
    if not isinstance(answer, NoulView):
        return None
    if answer.probability >= YES_AT:
        return "Y"
    if answer.probability <= NO_AT:
        return "N"
    return "U"


def _jev(result: JudgmentResult) -> Literal["ok", "off", "error"]:
    if result.status == "ok":
        return "ok"
    if result.status == "error":
        return "error"
    return "off"


def accepted_choice(result: JudgmentResult, choice_id: str) -> str | None:
    """The top option when it is confident and the companion Noul says something fits."""
    if noul_band(result, fits_id(choice_id)) != "Y":
        return None
    answer = result.answers.get(choice_id)
    if not isinstance(answer, ChoiceView):
        return None
    if answer.top_probability < CHOICE_MIN_TOP:
        return None
    return answer.choice


def _score(result: JudgmentResult, question_id: str) -> ScoreView | None:
    if result.status != "ok":
        return None
    answer = result.answers.get(question_id)
    return answer if isinstance(answer, ScoreView) else None


@dataclass(frozen=True)
class TriageDecision:
    action: Literal["queue", "keep_unsettled", "screen_out", "injection_only", "unscreened"]
    rank: tuple[int, float]
    jev_source_type: str | None
    code_source_type: str | None
    injection_suspected: bool
    snippet_only: bool
    jev: Literal["ok", "off", "error"]

    @property
    def suggested_source_type(self) -> str | None:
        """Code host rules win. Callers store this as a suggestion, not as Source.source_type."""
        return self.code_source_type or self.jev_source_type


def decide_research_triage(result: JudgmentResult, *, code_source_type: str | None = None) -> TriageDecision:
    jev = _jev(result)
    check = _score(result, "checkability")
    rank_score = -(check.score if check is not None else 0.0)
    suggestion = accepted_choice(result, "source_kind")
    snippet = noul_band(result, "is_snippet_only") == "Y"
    if jev != "ok":
        return TriageDecision("unscreened", (1, 0.0), None, code_source_type, False, False, jev)
    injection = noul_band(result, "has_injection")
    if injection in {"Y", "U"}:
        return TriageDecision(
            "injection_only", (0, rank_score), suggestion, code_source_type, True, snippet, jev
        )
    relevant = noul_band(result, "relevant")
    if relevant == "Y":
        action: Literal["queue", "keep_unsettled", "screen_out"] = "queue"
        rank = (0, rank_score)
    elif relevant == "U":
        action = "keep_unsettled"
        rank = (1, rank_score)
    else:
        action = "screen_out"
        rank = (2, 0.0)
    return TriageDecision(action, rank, suggestion, code_source_type, False, snippet, jev)


@dataclass(frozen=True)
class QueueHint:
    """An ordering hint for a human reviewer. This object cannot record support."""

    priority: Literal["normal", "high", "top"]
    hint: str
    chip: str | None
    jev: JevState

    @property
    def writes_support(self) -> bool:
        return False


def decide_claim_prescreen(result: JudgmentResult | None, *, numbers_match: bool) -> QueueHint:
    """Order the review queue. A supports hint still leaves the claim unreviewed."""
    if not numbers_match:
        return QueueHint(
            "high",
            "A figure in the claim is not written in the passage.",
            "figure_mismatch",
            "not_called" if result is None else _jev(result),
        )
    if result is None or result.status != "ok":
        return QueueHint("normal", "", None, "off" if result is None else _jev(result))
    if (
        noul_band(result, fits_id("relation")) != "Y"
        or noul_band(result, fits_id("relation_reversed")) != "Y"
    ):
        return QueueHint("normal", "Unsettled", None, "ok")
    forward = result.answers.get("relation")
    reverse = result.answers.get("relation_reversed")
    if not isinstance(forward, ChoiceView) or not isinstance(reverse, ChoiceView):
        return QueueHint("normal", "Unsettled", None, "ok")
    if (
        forward.choice != reverse.choice
        or forward.top_probability < CHOICE_MIN_TOP
        or reverse.top_probability < CHOICE_MIN_TOP
    ):
        return QueueHint("normal", "Unsettled", None, "ok")
    complete = noul_band(result, "passage_is_complete_text")
    relation = forward.choice
    if relation == "contradicts":
        return QueueHint("top", "Possible counterevidence", "counterevidence", "ok")
    if complete != "Y":
        return QueueHint("high", "The passage may be incomplete.", "incomplete_passage", "ok")
    if relation == "supports":
        return QueueHint("normal", "Passage appears to state this", None, "ok")
    if relation == "goes_beyond":
        return QueueHint("high", "Claim may overreach scope", "overreach", "ok")
    if relation == "says_nothing":
        return QueueHint("high", "Citation may not address claim", "unrelated_citation", "ok")
    return QueueHint("normal", "Unsettled", None, "ok")


@dataclass(frozen=True)
class PublishFinding:
    code: str
    severity: Literal["block", "warning"]
    detail: str


@dataclass(frozen=True)
class MetricCandidate:
    metric_id: str
    value: Decimal
    unit: str
    scope: FigureScope
    description: str


@dataclass(frozen=True)
class PublishDecision:
    findings: tuple[PublishFinding, ...]
    paired_metric_id: str | None
    jev: JevState

    @property
    def blocked(self) -> bool:
        return any(item.severity == "block" for item in self.findings)


def _mentioned(sentence: str, candidates: Sequence[MetricCandidate]) -> tuple[MetricCandidate, ...]:
    written = {value for value, _percent in number_tokens(sentence)}
    return tuple(candidate for candidate in candidates if candidate.value in written)


def decide_publish(
    result: JudgmentResult | None,
    *,
    sentence_id: str,
    sentence: str,
    candidates: Sequence[MetricCandidate],
    sentence_scope: FigureScope,
) -> PublishDecision:
    """Publish wording and figure checks. Scope and site counts are compared in code."""
    findings: list[PublishFinding] = []
    jev: JevState = "not_called" if result is None else _jev(result)
    profit_q = question_key(sentence_id, "promises_profit")
    guarantee_q = question_key(sentence_id, "states_guaranteed_outcome")
    unit_q = question_key(sentence_id, "figure_without_unit")
    assumption_q = question_key(sentence_id, "presents_assumption_as_fact")
    pair_q = question_key(sentence_id, "metric_pair")
    keyword = profit_keyword(sentence)
    if result is not None and result.status == "ok":
        profit = noul_band(result, profit_q)
        guarantee = noul_band(result, guarantee_q)
        if profit == "Y" or guarantee == "Y":
            findings.append(PublishFinding("profit_or_guarantee", "block", "Profit or guarantee wording."))
        elif profit == "U" or guarantee == "U" or keyword:
            findings.append(
                PublishFinding("profit_or_guarantee", "warning", "Profit or guarantee wording is unsettled.")
            )
        unit = noul_band(result, unit_q)
        bare = bare_figures(sentence)
        if bare and unit == "Y":
            findings.append(PublishFinding("figure_without_unit", "block", "A figure has no unit."))
        elif bare or unit in {"Y", "U"}:
            findings.append(PublishFinding("figure_without_unit", "warning", "A figure may have no unit."))
        if noul_band(result, assumption_q) == "Y":
            findings.append(
                PublishFinding("assumption_as_fact", "warning", "An assumption may be stated as a fact.")
            )
    else:
        if keyword:
            severity: Literal["block", "warning"] = "block" if explicit_guarantee(sentence) else "warning"
            findings.append(
                PublishFinding(
                    "profit_or_guarantee", severity, "Keyword screen only; wording screen not run."
                )
            )
        if bare_figures(sentence):
            findings.append(
                PublishFinding(
                    "figure_without_unit", "warning", "Keyword screen only; wording screen not run."
                )
            )
    paired: str | None = None
    mentioned = _mentioned(sentence, candidates)
    if len(mentioned) == 1:
        paired = mentioned[0].metric_id
        conflict = scope_conflict(sentence, sentence_scope, mentioned[0].scope)
        if conflict:
            findings.append(PublishFinding("scope_mismatch", "block", conflict))
    elif len(mentioned) > 1:
        picked = accepted_choice(result, pair_q) if result is not None else None
        chosen = next((item for item in mentioned if item.metric_id == picked), None)
        if chosen is not None:
            paired = chosen.metric_id
            conflict = scope_conflict(sentence, sentence_scope, chosen.scope)
            if conflict:
                findings.append(PublishFinding("scope_mismatch", "block", conflict))
        elif all(scope_conflict(sentence, sentence_scope, item.scope) for item in mentioned):
            findings.append(
                PublishFinding(
                    "scope_mismatch", "block", "Every candidate metric conflicts with the sentence scope."
                )
            )
        else:
            findings.append(PublishFinding("metric_pair", "warning", "The metric pair is unsettled."))
    return PublishDecision(tuple(findings), paired, jev)


@dataclass(frozen=True)
class DiscoveryDecision:
    disposition: Literal["reject", "warn", "keep", "not_run"]
    reasons: tuple[str, ...]
    jev: JevState


def decide_discovery(result: JudgmentResult) -> DiscoveryDecision:
    jev = _jev(result)
    if result.status != "ok":
        return DiscoveryDecision("not_run", (), jev)
    rejects: list[str] = []
    warnings: list[str] = []
    for question_id, reason in (
        ("suggests_answer", "leading"),
        ("asks_hypothetical_purchase", "hypothetical"),
        ("pitches_product", "pitching"),
    ):
        band = noul_band(result, question_id)
        if band == "Y":
            rejects.append(reason)
        elif band == "U":
            warnings.append(reason)
    past = noul_band(result, "asks_past_behaviour")
    if rejects:
        return DiscoveryDecision("reject", tuple(rejects), jev)
    if past == "N" and not warnings:
        warnings.append("not_past_behaviour")
    elif past == "U":
        warnings.append("past_behaviour_unsettled")
    if warnings:
        return DiscoveryDecision("warn", tuple(warnings), jev)
    return DiscoveryDecision("keep", (), jev)


@dataclass(frozen=True)
class OriginDecision:
    same_origin: bool
    pending_review: bool
    basis: Literal["code_duplicate", "repost", "possible_repost", "distinct", "code_only", "not_shortlisted"]
    jev: JevState


def decide_signal_origin(
    result: JudgmentResult | None,
    *,
    shortlisted: bool,
    code_duplicate: bool,
    shingle_at_least_0_6: bool,
) -> OriginDecision:
    """Count an unsure repost as one origin until a person reviews it.

    A Jev answer is refused unless code already shortlisted the pair.
    """
    if code_duplicate:
        return OriginDecision(True, False, "code_duplicate", "not_called")
    if not shortlisted:
        if result is not None and result.status == "ok":
            raise ValueError("Jev repost judgments are only defined for code-shortlisted pairs")
        return OriginDecision(False, shingle_at_least_0_6, "not_shortlisted", "not_called")
    if result is None or result.status != "ok":
        state: JevState = "off" if result is None else _jev(result)
        return OriginDecision(False, shingle_at_least_0_6, "code_only", state)
    band = noul_band(result, "is_repost")
    if band == "Y":
        return OriginDecision(True, False, "repost", "ok")
    if band == "U":
        return OriginDecision(True, True, "possible_repost", "ok")
    return OriginDecision(False, False, "distinct", "ok")


@dataclass(frozen=True)
class TypingDecision:
    suggested: str | None
    usable_as_rubric: bool
    jev: JevState

    @property
    def may_confirm_alignment(self) -> bool:
        return False


def decide_document_kind(result: JudgmentResult) -> TypingDecision:
    jev = _jev(result)
    suggested = accepted_choice(result, "document_kind")
    return TypingDecision(suggested, suggested == "marking_rubric", jev)


def decide_requirement_kind(result: JudgmentResult) -> TypingDecision:
    jev = _jev(result)
    if noul_band(result, "states_hard_requirement") != "Y":
        return TypingDecision(None, False, jev)
    return TypingDecision(accepted_choice(result, "requirement_kind"), False, jev)


@dataclass(frozen=True)
class CoverageDecision:
    checklist: Literal["appears_covered", "missing", "check", "not_run"]
    jev: JevState

    @property
    def may_confirm_alignment(self) -> bool:
        return False


def decide_requirement_coverage(result: JudgmentResult) -> CoverageDecision:
    jev = _jev(result)
    band = noul_band(result, "meets_requirement")
    if band == "Y":
        return CoverageDecision("appears_covered", jev)
    if band == "N":
        return CoverageDecision("missing", jev)
    if band == "U":
        return CoverageDecision("check", jev)
    return CoverageDecision("not_run", jev)


@dataclass(frozen=True)
class LearningAdvice:
    """Feedback for an assessor. Nothing here records mastery."""

    hints: tuple[str, ...]
    suggest_assessor_review: bool
    jev: JevState

    @property
    def may_mark_mastery(self) -> bool:
        return False


def decide_learning(result: JudgmentResult) -> LearningAdvice:
    jev = _jev(result)
    if result.status != "ok":
        return LearningAdvice((), False, jev)
    hints: list[str] = []
    understanding = _score(result, "understanding")
    level_two = 0.0 if understanding is None else float(understanding.probabilities.get(2, 0.0))
    if understanding is not None and float(understanding.probabilities.get(0, 0.0)) >= 0.6:
        hints.append("The explanation appears to miss the concept.")
    for question_id, hint in (
        ("confuses_som_with_tam", "The explanation may describe a served market as the whole market."),
        ("uses_revenue_as_cash", "The explanation may treat revenue as cash."),
        ("wrong_roi_denominator", "The explanation may use the wrong denominator in a return ratio."),
    ):
        if noul_band(result, question_id) == "Y":
            hints.append(hint)
    uncertainty = noul_band(result, "identifies_key_uncertainty")
    effect = noul_band(result, "explains_effect_on_decision")
    suggest = (
        understanding is not None
        and understanding.score >= 1.5
        and level_two >= 0.6
        and uncertainty == "Y"
        and effect == "Y"
    )
    if suggest:
        hints.append("An assessor should read this explanation.")
    return LearningAdvice(tuple(hints), suggest, jev)


def choice_pairs(questions: Mapping[str, Mapping[str, object]]) -> tuple[tuple[str, str], ...]:
    """Every Choice in a wire payload and the companion Noul that must travel with it."""
    pairs: list[tuple[str, str]] = []
    for question_id, body in questions.items():
        if body.get("type") == "choice":
            companion = fits_id(question_id)
            pairs.append((question_id, companion))
    return tuple(pairs)
