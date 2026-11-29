"""Shared Jev judgments. The model returns probabilities; code applies the truth tables.

Live calls stay off unless ``VENTURELAB_JUDGMENTS=jev``. A missing key, a refused
permission, a timeout, or an HTTP error is an error or a skip. It is never a no.
"""

from .client import JudgmentService
from .compare import claim_numbers_in_passage, host_source_rule, scope_conflict
from .config import (
    CHOICE_MIN_TOP,
    NO_AT,
    PINNED_MODEL,
    PRICE_USD_PER_MILLION_INPUT_TOKENS,
    YES_AT,
    JudgmentSettings,
)
from .models import ChoiceView, JudgmentResult, NoulView, ScoreView
from .questions import question_manifest
from .tables import (
    CoverageDecision,
    DiscoveryDecision,
    LearningAdvice,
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

__all__ = [
    "CHOICE_MIN_TOP",
    "NO_AT",
    "PINNED_MODEL",
    "PRICE_USD_PER_MILLION_INPUT_TOKENS",
    "YES_AT",
    "ChoiceView",
    "CoverageDecision",
    "DiscoveryDecision",
    "JudgmentResult",
    "JudgmentService",
    "JudgmentSettings",
    "LearningAdvice",
    "NoulView",
    "OriginDecision",
    "PublishDecision",
    "QueueHint",
    "ScoreView",
    "TriageDecision",
    "TypingDecision",
    "claim_numbers_in_passage",
    "decide_claim_prescreen",
    "decide_discovery",
    "decide_document_kind",
    "decide_learning",
    "decide_publish",
    "decide_requirement_coverage",
    "decide_requirement_kind",
    "decide_research_triage",
    "decide_signal_origin",
    "host_source_rule",
    "question_manifest",
    "scope_conflict",
]
