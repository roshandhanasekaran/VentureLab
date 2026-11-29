"""Adjudicate passage-level review decisions against the application's trusted records."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from venturelab.contracts import Claim, Source, SourceChunk, SourceRef

# Jev and TypeSafe record probabilities. They are not reviewers and cannot change support.
_MODEL_REVIEWERS = frozenset({"jev", "typesafe"})


@dataclass(frozen=True)
class PassageReview:
    """Independent review of the exact assertion against one captured passage.

    The service supplies the authenticated reviewer identity when saving this
    record. The reviewer compares the assertion, scope, units and time period to
    the passage and records a rationale. Digest binds that decision to the actual
    inputs they saw. A digest alone conveys no semantic judgment.
    """

    digest: str
    reviewer_id: str
    verdict: Literal["supports", "contradicts", "insufficient"]
    rationale: str


@dataclass(frozen=True)
class EvidenceDecision:
    status: Literal["supported", "disputed", "unreviewed"]
    provenance_kind: str
    supporting_origins: tuple[str, ...]
    reasons: tuple[str, ...]


def review_digest(claim: Claim, source: Source, chunk: SourceChunk) -> str:
    """Fingerprint claim meaning, citation, versioned source and displayed passage."""
    components = [
        claim.model_dump(mode="json", exclude={"reviewer_id", "review_rationale", "support_status"}),
        source.model_dump(mode="json"),
        chunk.model_dump(mode="json"),
    ]
    canonical = json.dumps(components, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def _key(ref: SourceRef):
    return ref.source_id, ref.version, ref.locator


def _origins(sources: list[Source]) -> tuple[str, ...]:
    """Coalesce captures sharing an origin, original URL/file or content fingerprint."""
    groups: dict[tuple[str, str], set[str]] = {}
    # Link each capture identity to each origin carrying it. Walk connected
    # components so a syndicated copy cannot bridge two nominally distinct groups.
    identities: dict[str, set[tuple[str, str]]] = {}
    for source in sources:
        origin = source.independent_origin_id
        keys = {("content", source.content_hash)}
        if source.url:
            keys.add(("url", str(source.url).partition("#")[0]))
        if source.original_file_id:
            keys.add(("file", source.original_file_id))
        identities.setdefault(origin, set()).update(keys)
        for key in keys:
            groups.setdefault(key, set()).add(origin)
    seen = set()
    representatives = []
    for origin in sorted(identities):
        if origin in seen:
            continue
        representatives.append(origin)
        stack = [origin]
        while stack:
            item = stack.pop()
            if item not in seen:
                seen.add(item)
                for key in identities[item]:
                    stack.extend(groups.pop(key, ()))
    return tuple(representatives)


def adjudicate(
    claim: Claim,
    *,
    sources: Iterable[Source],
    chunks: Iterable[SourceChunk],
    reviews: Iterable[PassageReview],
    author_id: str,
    processing: Literal["local", "native_grok", "xai_api"] = "local",
    use: Literal["general", "customer_interview", "paid_commitment"] = "general",
    minimum_origins: int = 1,
) -> EvidenceDecision:
    """Check a direct citation claim using project records and recorded reviewer decisions.

    The caller obtains the candidate's author and saved reviews from its trusted
    store. Imported status and review fields are ignored. Pass an explicit
    evidence use for claims of customer interviews or paid commitments. The
    independent-origin threshold belongs to the question's research protocol.
    Computed and dependency-backed conclusions require a separate model review.
    """
    if type(minimum_origins) is not int or minimum_origins < 1 or not author_id.strip():
        raise ValueError("A positive origin threshold and an identified author are required")
    if use not in {"general", "customer_interview", "paid_commitment"}:
        raise ValueError("Unknown evidence use")
    source_map = {}
    for source in sources:
        if source.project_id == claim.project_id:
            key = (source.source_id, source.version)
            if key in source_map:
                raise ValueError("Ambiguous source version")
            source_map[key] = source
    passages = {}
    for chunk in chunks:
        if chunk.project_id == claim.project_id:
            key = _key(chunk.source)
            if key in passages:
                raise ValueError("Ambiguous locator within source version")
            passages[key] = chunk
    by_digest: dict[str, list[PassageReview]] = {}
    for review in reviews:
        reviewer = review.reviewer_id.strip()
        if (
            reviewer
            and reviewer != author_id
            and reviewer.casefold() not in _MODEL_REVIEWERS
            and review.rationale.strip()
        ):
            by_digest.setdefault(review.digest, []).append(review)

    reasons = []
    supporting = []
    disputed = False
    if claim.dependencies or claim.provenance_kind == "calculated":
        reasons.append("Pin and independently check the derivation and its upstream inputs")
    if not claim.citations:
        reasons.append("A captured passage with an exact locator is required")
    for citation in claim.citations:
        label = f"{citation.source_id}@{citation.version} {citation.locator}"
        source = source_map.get((citation.source_id, citation.version))
        chunk = passages.get(_key(citation))
        if not source or not chunk:
            reasons.append(f"{label}: missing project source or passage")
            continue
        if (
            source.access_status != "accessible"
            or not source.content_hash
            or chunk.extraction_quality != "complete"
        ):
            reasons.append(f"{label}: access, capture or extraction is incomplete")
            continue
        if processing not in source.permitted_processing:
            reasons.append(f"{label}: processing permission unavailable")
            continue
        if use == "customer_interview" and source.source_type != "interview_notes":
            reasons.append(f"{label}: requires a primary interview record")
            continue
        if use == "paid_commitment" and source.source_type not in {"purchase_order", "paid_pilot_contract"}:
            reasons.append(f"{label}: requires a documented purchasing commitment")
            continue
        assessments = by_digest.get(review_digest(claim, source, chunk), [])
        if any(a.verdict == "contradicts" for a in assessments):
            disputed = True
            reasons.append(f"{label}: reviewer recorded counterevidence")
        if not assessments or any(a.verdict != "supports" for a in assessments):
            reasons.append(f"{label}: independent review of the assertion and scope is incomplete or adverse")
            continue
        supporting.append(source)
    origins = _origins(supporting)
    if len(origins) < minimum_origins:
        reasons.append(f"{len(origins)} independent supporting origins; {minimum_origins} required")
    status = "disputed" if disputed else "unreviewed" if reasons else "supported"
    return EvidenceDecision(status, claim.provenance_kind, origins, tuple(reasons))
