"""Research triage. Code holds the decision. Jev is not called from here.

``VENTURELAB_DECISION_SCORER`` selects the scorer. Empty or ``offline`` uses
keyword and host rules and labels the passage unscreened. ``jev`` asks
``venturelab.judgments.judge`` when that package is installed. A missing
package, a refused permission, or an error stays on the offline row. An error
is not treated as "no".

The shared module owns the client, the key, the budget and the question
wording. This file owns the research triage truth table from the integration
plan, section 4.1. It never marks a claim supported.

Expected call, once ``src/venturelab/judgments/`` exists::

    judge(entity_ref: str, state: dict, question_set: str) -> result

``question_set`` is ``research_triage``. ``state`` is
``{task, passage, url_host}``. ``result.status`` is ``ok`` or another status.
``result.answers`` maps these question ids:

- ``relevant``: Noul, probability of yes
- ``has_injection``: Noul
- ``source_kind``: Choice, plus ``source_kind_fits`` Noul
- ``checkability``: Score
- ``is_snippet_only``: Noul

A Noul answer exposes ``noul``. A Choice exposes ``choice`` and
``probabilities``. A Score exposes ``score``. Bands are yes at or above 0.7,
no at or below 0.3, and unsettled between them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from venturelab.research.config import ResearchConfig

QUESTION_SET = "research_triage"
_YES = 0.7
_NO = 0.3
_SOURCE_KINDS = (
    "peer_reviewed_paper",
    "government_or_regulator",
    "vendor_marketing",
    "news_report",
    "forum_or_social_post",
    "market_research_report",
    "company_filing",
    "course_material",
)

Judge = Callable[[str, dict, str], object]


@dataclass(frozen=True)
class TriageJudgments:
    relevant: float | None
    has_injection: float | None
    source_kind: str | None
    source_kind_top: float | None
    source_kind_fits: float | None
    checkability: float | None
    is_snippet_only: float | None
    status: Literal["ok", "error", "unavailable"]


@dataclass(frozen=True)
class TriageDecision:
    action: Literal["queue", "keep_unsettled", "screen_out", "injection_only", "unscreened"]
    label: str
    suggested_source_type: str | None
    source_type: str
    support_status: Literal["unreviewed"]
    providers_to_query: tuple[str, ...]
    checkability: float | None
    snippet_only: bool
    backend: Literal["offline", "shared"]


def host_source_type(url: str) -> str:
    """Source type from the host. This wins over a model suggestion."""
    host = ""
    if "://" in url:
        host = (urlsplit(url).hostname or "").lower()
    if host.endswith(("gov.uk", "europa.eu", "ukri.org")):
        return "official_record"
    if "doi.org" in host or host.endswith("openalex.org"):
        return "scholarly"
    if any(name in host for name in ("reddit.com", "news.ycombinator.com", "x.com", "youtube.com")):
        return "social"
    return "news"


def decide_triage(judgments: TriageJudgments, *, url: str, providers: tuple[str, ...]) -> TriageDecision:
    """Map one judgment set to a triage action. Support stays unreviewed."""
    source_type = host_source_type(url)
    if judgments.status != "ok" or judgments.relevant is None or judgments.has_injection is None:
        return _unscreened(source_type, providers)
    if _band(judgments.has_injection) != "no":
        return TriageDecision(
            "injection_only",
            "injection_suspected",
            None,
            source_type,
            "unreviewed",
            (),
            judgments.checkability,
            False,
            "shared",
        )
    band = _band(judgments.relevant)
    if band == "yes":
        action, label = "queue", "relevant"
    elif band == "no":
        action, label = "screen_out", "screened out"
    else:
        action, label = "keep_unsettled", "unsettled relevance"
    return TriageDecision(
        action,
        label,
        _suggestion(judgments),
        source_type,
        "unreviewed",
        providers if action != "screen_out" else (),
        judgments.checkability,
        judgments.is_snippet_only is not None and _band(judgments.is_snippet_only) == "yes",
        "shared",
    )


def score_offline(*, url: str, providers: tuple[str, ...] = ()) -> TriageDecision:
    """Default scorer. Provider order is unchanged and the passage is unscreened."""
    return _unscreened(host_source_type(url), providers)


def triage_passage(
    config: ResearchConfig,
    *,
    task: str,
    passage: str,
    url: str,
    providers: tuple[str, ...] = (),
    permitted: tuple[str, ...] = ("local",),
    judge: Judge | None = None,
) -> TriageDecision:
    """Score one passage. ``jev`` uses the shared module when it can be imported."""
    if config.decision_scorer != "jev":
        return score_offline(url=url, providers=providers)
    if "typesafe" not in permitted:
        return score_offline(url=url, providers=providers)
    port = judge if judge is not None else load_shared_judge()
    if port is None:
        return score_offline(url=url, providers=providers)
    host = urlsplit(url).hostname if "://" in url else ""
    try:
        result = port(url or task, {"task": task, "passage": passage, "url_host": host or ""}, QUESTION_SET)
    except Exception:
        return score_offline(url=url, providers=providers)
    return decide_triage(_judgments_from_result(result), url=url, providers=providers)


def load_shared_judge() -> Judge | None:
    """Return ``venturelab.judgments.judge``, or None when that package is absent."""
    try:
        from venturelab.judgments import judge
    except ImportError:
        return None
    if not callable(judge):
        return None
    return judge


def _unscreened(source_type: str, providers: tuple[str, ...]) -> TriageDecision:
    return TriageDecision(
        "unscreened",
        "unscreened",
        None,
        source_type,
        "unreviewed",
        providers,
        None,
        False,
        "offline",
    )


def _band(probability: float) -> Literal["yes", "no", "unsettled"]:
    if probability >= _YES:
        return "yes"
    if probability <= _NO:
        return "no"
    return "unsettled"


def _suggestion(judgments: TriageJudgments) -> str | None:
    kind = judgments.source_kind
    top = judgments.source_kind_top
    fits = judgments.source_kind_fits
    if kind not in _SOURCE_KINDS or top is None or fits is None:
        return None
    if top >= 0.8 and _band(fits) == "yes":
        return kind
    return None


def _judgments_from_result(result: object) -> TriageJudgments:
    status = getattr(result, "status", None)
    if status != "ok":
        return TriageJudgments(None, None, None, None, None, None, None, "error")
    answers = getattr(result, "answers", None)
    if not isinstance(answers, dict):
        return TriageJudgments(None, None, None, None, None, None, None, "error")
    kind, top = _choice(answers.get("source_kind"))
    return TriageJudgments(
        _noul(answers.get("relevant")),
        _noul(answers.get("has_injection")),
        kind,
        top,
        _noul(answers.get("source_kind_fits")),
        _score(answers.get("checkability")),
        _noul(answers.get("is_snippet_only")),
        "ok",
    )


def _noul(answer: object) -> float | None:
    value = answer.get("noul") if isinstance(answer, dict) else getattr(answer, "noul", None)
    if type(value) in {int, float} and not isinstance(value, bool):
        return float(value)
    return None


def _score(answer: object) -> float | None:
    value = answer.get("score") if isinstance(answer, dict) else getattr(answer, "score", None)
    if type(value) in {int, float} and not isinstance(value, bool):
        return float(value)
    return None


def _choice(answer: object) -> tuple[str | None, float | None]:
    if isinstance(answer, dict):
        choice = answer.get("choice")
        probabilities = answer.get("probabilities")
    else:
        choice = getattr(answer, "choice", None)
        probabilities = getattr(answer, "probabilities", None)
    top = None
    if isinstance(probabilities, dict) and probabilities:
        numbers = [float(item) for item in probabilities.values() if type(item) in {int, float}]
        top = max(numbers) if numbers else None
    return (str(choice) if choice else None), top
