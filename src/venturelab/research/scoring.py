"""Decision scoring. Jev makes the judgments. Code makes the decision.

The truth table is in ``decide``. It never marks a claim supported. That
remains ``adjudicate`` and an identified reviewer. The offline backend is
deterministic and is the default. Jev is used only when
``VENTURELAB_DECISION_SCORER=jev``, ``TYPESAFE_API_KEY`` is set,
``VENTURELAB_PAID_API_ENABLED`` is true, and the source permits ``typesafe_api``.

Request shape: POST https://api.typesafe.ai/v1/systemone
(SystemOneRequest in the public OpenAPI document). The official SDK opens its
own connection, so this package posts through the research fetch guard instead.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from venturelab.research.config import ResearchConfig
from venturelab.research.http import USER_AGENT, FetchRequest, Transport
from venturelab.research.identity import fingerprint_text
from venturelab.research.safety import Resolver, validate_destination

_ENDPOINT = "https://api.typesafe.ai/v1/systemone"
_INPUT_USD_PER_MILLION = Decimal("0.042")
_YES = 0.7
_NO = 0.3

SOURCE_TYPES = ("official_record", "scholarly", "news", "social", "vendor", "other")
CREDIBILITY = (
    "The text is promotional or detached from the topic.",
    "The text is a second-hand mention with little detail.",
    "The text is a first-hand or official account of the topic.",
)


@dataclass(frozen=True)
class Judgment:
    """One model answer. Probabilities and the model id stay with the judgment."""

    question_id: str
    kind: Literal["noul", "choice", "score"]
    probabilities: dict[str, float]
    choice: str | None
    score: float | None
    noul: float | None
    confidence: float | None
    model_id: str
    backend: Literal["offline", "jev"]


@dataclass(frozen=True)
class ScoredPassage:
    relevance: Literal["relevant", "irrelevant", "unsettled"]
    source_type: str
    credibility_level: int
    repost: Literal["yes", "no", "unsettled", "not_asked"]
    prescreen: Literal["candidate", "not_enough"]
    support_status: Literal["unreviewed"]
    providers_to_query: tuple[str, ...]
    judgments: tuple[Judgment, ...]
    model_id: str
    estimated_cost_usd: str


def questions(*, compare_repost: bool) -> dict:
    """Typed questions. Wording lives here so the truth table can be audited."""
    body = {
        "about_task": {
            "type": "noul",
            "instructions": "Is `passage` about the topic named in `task`?",
            "criteria": {
                "true": "The passage discusses that topic.",
                "false": "The passage is about a different topic.",
            },
        },
        "source_type": {
            "type": "choice",
            "instructions": "What kind of source is `url`?",
            "criteria": {
                "official_record": "A government, funder, or standards record.",
                "scholarly": "A paper or bibliographic record.",
                "news": "A news report or press release.",
                "social": "A social or community post.",
                "vendor": "A supplier or product page.",
                "other": "None of those kinds of source.",
            },
        },
        "credibility": {
            "type": "score",
            "instructions": "How credible is `passage` as evidence for `task`?",
            "criteria": list(CREDIBILITY),
        },
    }
    if compare_repost:
        body["is_repost"] = {
            "type": "noul",
            "instructions": "Is `passage` a repost or copy of `other_passage`?",
            "criteria": {
                "true": "They carry the same announcement or wording.",
                "false": "They are independent accounts.",
            },
        }
    if len(body["source_type"]["criteria"]) > 255 or len(body["credibility"]["criteria"]) > 10:
        raise ValueError("a Choice question allows 255 options and a Score question allows 10 levels")
    return body


def decide(judgments: tuple[Judgment, ...], providers: tuple[str, ...]) -> ScoredPassage:
    """Map judgments to an action. A high probability is still unreviewed."""
    by_id = {item.question_id: item for item in judgments}
    about = by_id["about_task"].noul if by_id["about_task"].noul is not None else 0.5
    if about >= _YES:
        relevance = "relevant"
    elif about <= _NO:
        relevance = "irrelevant"
    else:
        relevance = "unsettled"
    source_type = by_id["source_type"].choice or "other"
    level = int(round(by_id["credibility"].score or 0))
    repost_judgment = by_id.get("is_repost")
    if repost_judgment is None or repost_judgment.noul is None:
        repost = "not_asked"
    elif repost_judgment.noul >= _YES:
        repost = "yes"
    elif repost_judgment.noul <= _NO:
        repost = "no"
    else:
        repost = "unsettled"
    prescreen = "candidate" if relevance == "relevant" and repost != "yes" else "not_enough"
    model_id = judgments[0].model_id if judgments else "offline"
    return ScoredPassage(
        relevance,
        source_type if source_type in SOURCE_TYPES else "other",
        max(0, min(level, len(CREDIBILITY) - 1)),
        repost,
        prescreen,
        "unreviewed",
        providers if relevance != "irrelevant" else (),
        judgments,
        model_id,
        "0",
    )


def score_offline(
    *,
    task: str,
    passage: str,
    url: str,
    other_passage: str | None = None,
    providers: tuple[str, ...] = (),
) -> ScoredPassage:
    """Deterministic stand-in used when Jev is off."""
    words = [word for word in task.casefold().split() if len(word) > 3]
    haystack = passage.casefold()
    if not words:
        about = 0.5
    else:
        found = sum(word in haystack for word in words) / len(words)
        about = 1.0 if found == 1 else 0.0 if found == 0 else 0.5
    host = url.split("/")[2].lower() if "://" in url else ""
    if host.endswith(("gov.uk", "europa.eu", "ukri.org")):
        source_type, level = "official_record", 2
    elif "doi.org" in host or host.endswith("openalex.org"):
        source_type, level = "scholarly", 2
    elif any(name in host for name in ("reddit.com", "news.ycombinator.com", "x.com", "youtube.com")):
        source_type, level = "social", 1
    else:
        source_type, level = "news", 1
    judgments = [
        Judgment(
            "about_task",
            "noul",
            {"true": about, "false": 1 - about},
            None,
            None,
            about,
            None,
            "offline",
            "offline",
        ),
        Judgment(
            "source_type", "choice", {source_type: 1.0}, source_type, None, None, 1.0, "offline", "offline"
        ),
        Judgment(
            "credibility", "score", {str(level): 1.0}, None, float(level), None, 1.0, "offline", "offline"
        ),
    ]
    if other_passage is not None:
        same = fingerprint_text(passage) is not None and fingerprint_text(passage) == fingerprint_text(
            other_passage
        )
        probability = 1.0 if same else 0.0
        judgments.append(
            Judgment(
                "is_repost",
                "noul",
                {"true": probability, "false": 1 - probability},
                None,
                None,
                probability,
                None,
                "offline",
                "offline",
            )
        )
    result = decide(tuple(judgments), providers)
    return result


def jev_enabled(config: ResearchConfig, permitted: tuple[str, ...]) -> bool:
    return bool(
        config.decision_scorer == "jev"
        and config.typesafe_api_key
        and config.paid_api_enabled
        and config.live
        and "typesafe_api" in permitted
        and Decimal(config.search_run_budget_usd or "0") > 0
    )


def system_one_request(config: ResearchConfig, state: dict, compare_repost: bool) -> FetchRequest:
    """Build the documented System One POST. The key is a header, not part of the URL."""
    body = {
        "model": config.typesafe_model or "jev-latest",
        "state": state,
        "questions": questions(compare_repost=compare_repost),
    }
    return FetchRequest(
        "POST",
        _ENDPOINT,
        (
            ("Authorization", f"Bearer {config.typesafe_api_key}"),
            ("Content-Type", "application/json"),
            ("Accept", "application/json"),
            ("User-Agent", USER_AGENT),
        ),
        json.dumps(body).encode(),
    )


def score_with_transport(
    config: ResearchConfig,
    *,
    task: str,
    passage: str,
    url: str,
    other_passage: str | None,
    providers: tuple[str, ...],
    permitted: tuple[str, ...],
    transport: Transport,
    resolver: Resolver,
) -> ScoredPassage:
    """Call Jev when enabled. Otherwise use the offline truth-table inputs."""
    if not jev_enabled(config, permitted):
        return score_offline(
            task=task, passage=passage, url=url, other_passage=other_passage, providers=providers
        )
    state = {"task": task, "passage": passage, "url": url}
    if other_passage is not None:
        state["other_passage"] = other_passage
    request = system_one_request(config, state, other_passage is not None)
    validate_destination(request.url, resolver=resolver, api_hosts=frozenset({"api.typesafe.ai"}))
    exchange = transport.exchange(request)
    if exchange.status != 200:
        raise RuntimeError(f"TypeSafe returned HTTP {exchange.status}")
    payload = json.loads(exchange.body.decode())
    judgments = _judgments_from_response(payload)
    result = decide(tuple(judgments), providers)
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    tokens = usage.get("input_tokens")
    cost = "unknown"
    if type(tokens) is int and tokens >= 0:
        cost = format(_INPUT_USD_PER_MILLION * Decimal(tokens) / Decimal(1_000_000), "f")
    return ScoredPassage(
        result.relevance,
        result.source_type,
        result.credibility_level,
        result.repost,
        result.prescreen,
        "unreviewed",
        result.providers_to_query,
        result.judgments,
        str(payload.get("model") or ""),
        cost,
    )


def _judgments_from_response(payload: dict) -> list[Judgment]:
    model_id = str(payload.get("model") or "")
    answers = payload.get("answers") if isinstance(payload.get("answers"), dict) else {}
    judgments = []
    for question_id, answer in answers.items():
        if not isinstance(answer, dict):
            continue
        kind = answer.get("type")
        if kind == "noul":
            probability = float(answer["noul"])
            judgments.append(
                Judgment(
                    question_id,
                    "noul",
                    {"true": probability, "false": 1 - probability},
                    None,
                    None,
                    probability,
                    None,
                    model_id,
                    "jev",
                )
            )
        elif kind == "choice":
            probabilities = {
                str(key): float(value) for key, value in (answer.get("probabilities") or {}).items()
            }
            judgments.append(
                Judgment(
                    question_id,
                    "choice",
                    probabilities,
                    str(answer.get("choice") or ""),
                    None,
                    None,
                    float(answer.get("confidence") or 0),
                    model_id,
                    "jev",
                )
            )
        elif kind == "score":
            probabilities = {
                str(key): float(value) for key, value in (answer.get("probabilities") or {}).items()
            }
            judgments.append(
                Judgment(
                    question_id,
                    "score",
                    probabilities,
                    None,
                    float(answer.get("score") or 0),
                    None,
                    float(answer.get("confidence") or 0),
                    model_id,
                    "jev",
                )
            )
    return judgments
