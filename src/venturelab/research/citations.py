"""Link an unreviewed claim to the passage that was actually captured."""

from __future__ import annotations

from dataclasses import dataclass

from venturelab.contracts import Claim, Source
from venturelab.contracts.base import SourceRef
from venturelab.research.store import ResearchStore


@dataclass(frozen=True)
class OpenedCitation:
    """What a reader gets when they open a claim's source."""

    claim_id: str
    source_id: str
    version: int
    locator: str
    access_status: str
    access_reason: str
    url: str | None
    passage: str | None
    extraction_quality: str | None


def link_claim(
    store: ResearchStore,
    *,
    project_id: str,
    claim_id: str,
    assertion: str,
    scope: str,
    source: Source,
    locator: str,
    time_basis: str | None = None,
    unit: str | None = None,
    caveats: tuple[str, ...] = (),
    provenance_kind: str = "observed",
) -> Claim:
    """Store a claim that cites one captured locator. Support stays unreviewed."""
    if source.project_id != project_id:
        raise ValueError("claim and source are in different projects")
    if source.access_status in {"accessible", "partial"}:
        chunk = store.load_chunk(project_id, source.source_id, source.version, locator)
        if chunk is None:
            raise ValueError("citation locator does not match a captured passage")
    claim = Claim(
        schema_version=1,
        project_id=project_id,
        claim_id=claim_id,
        version=1,
        assertion=assertion,
        provenance_kind=provenance_kind,
        support_status="unreviewed",
        scope=scope,
        unit=unit,
        time_basis=time_basis,
        citations=[SourceRef(source_id=source.source_id, version=source.version, locator=locator)],
        caveats=list(caveats),
    )
    return store.save_claim(claim)


def open_claim_source(store: ResearchStore, claim: Claim) -> tuple[OpenedCitation, ...]:
    """Open each citation at its stored locator. A blocked source stays blocked."""
    opened: list[OpenedCitation] = []
    for citation in claim.citations:
        try:
            stored = store.load_source(claim.project_id, citation.source_id, citation.version)
        except KeyError:
            opened.append(
                OpenedCitation(
                    claim.claim_id,
                    citation.source_id,
                    citation.version,
                    citation.locator,
                    "unavailable",
                    "missing project source",
                    None,
                    None,
                    None,
                )
            )
            continue
        chunk = store.load_chunk(claim.project_id, citation.source_id, citation.version, citation.locator)
        opened.append(
            OpenedCitation(
                claim.claim_id,
                citation.source_id,
                citation.version,
                citation.locator,
                stored.source.access_status,
                stored.access_reason,
                str(stored.source.url) if stored.source.url else None,
                chunk.text if chunk else None,
                chunk.extraction_quality if chunk else None,
            )
        )
    return tuple(opened)
