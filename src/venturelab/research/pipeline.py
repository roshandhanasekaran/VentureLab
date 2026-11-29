"""Send captured records through Astra's public evidence adjudication.

Ingested claims stay unreviewed in the research store. ``adjudicate`` decides
whether the captured passage supports the assertion. This package does not
write ``supported`` back onto the stored claim: reviewer identity belongs to
the authenticated service.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from venturelab.contracts import Claim, Signal
from venturelab.research.store import ResearchStore
from venturelab.review import PassageReview, adjudicate


@dataclass(frozen=True)
class ResearchConclusion:
    question: str
    status: Literal["partial", "answered"]
    evidence_outcome: Literal["insufficient_evidence", "disputed", "supported"]
    summary: str
    support_status: Literal["unreviewed", "disputed", "supported"]
    unresolved_questions: tuple[str, ...]


def adjudicate_stored(
    store: ResearchStore,
    claim: Claim,
    *,
    reviews: Sequence[PassageReview] = (),
    author_id: str,
    processing: Literal["local", "native_grok", "xai_api"] = "local",
    use: Literal["general", "customer_interview", "paid_commitment"] = "general",
    minimum_origins: int = 1,
):
    """Load this project's captures and call ``adjudicate``. Imported status is ignored."""
    sources = []
    chunks = []
    for citation in claim.citations:
        try:
            stored = store.load_source(claim.project_id, citation.source_id, citation.version)
        except KeyError:
            continue
        sources.append(stored.source)
        chunk = store.load_chunk(claim.project_id, citation.source_id, citation.version, citation.locator)
        if chunk is not None:
            chunks.append(chunk)
    return adjudicate(
        claim,
        sources=sources,
        chunks=chunks,
        reviews=reviews,
        author_id=author_id,
        processing=processing,
        use=use,
        minimum_origins=minimum_origins,
    )


def conclude(question: str, decisions: Sequence) -> ResearchConclusion:
    """Turn adjudication decisions into an explicit outcome, including insufficient evidence."""
    if not question.strip():
        raise ValueError("a research question is required")
    text = question.strip()
    if any(item.status == "disputed" for item in decisions):
        return ResearchConclusion(
            text,
            "partial",
            "disputed",
            "A reviewer recorded counterevidence. The conclusion is not supported.",
            "disputed",
            ("Which narrower statement does the passage support?",),
        )
    if decisions and all(item.status == "supported" for item in decisions):
        return ResearchConclusion(
            text,
            "answered",
            "supported",
            "The recorded reviews support the cited statements.",
            "supported",
            (),
        )
    return ResearchConclusion(
        text,
        "partial",
        "insufficient_evidence",
        "Evidence is insufficient for a supported conclusion.",
        "unreviewed",
        ("What independent, accessible passage supports the assertion in its stated scope?",),
    )


def validation_questions(
    *,
    accessible_sources: int,
    signals: Sequence[Signal],
    consortiums: int,
) -> tuple[str, ...]:
    """Questions that follow from missing, syndicated or non-commercial evidence."""
    questions = []
    if accessible_sources < 1:
        questions.append("Which permitted original page can be opened for this question?")
    if not any(signal.classification == "first_hand" for signal in signals):
        questions.append("What did the last buyer actually do, and what did it cost?")
    origins = {signal.independent_origin_id for signal in signals}
    if signals and (
        len(origins) < len(list(signals)) or any(signal.classification == "repost" for signal in signals)
    ):
        questions.append(
            "Does an independent operator report the same experience, or is this one syndicated announcement?"
        )
    if consortiums:
        questions.append(
            "Did any named partner later procure the product, as distinct from receiving or coordinating a grant?"
        )
    return tuple(questions)
