"""Turn a fetched document into a source and its located passages."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from venturelab.contracts import Source, SourceChunk
from venturelab.contracts.base import SourceRef
from venturelab.pdfread import EXTRACTOR_VERSION
from venturelab.research.extract import Extraction, extract_visible_evidence
from venturelab.research.http import FetchedPage
from venturelab.research.identity import canonical_url, safe_id, sha256_hex
from venturelab.research.store import ResearchStore, write_blob

_PROCESSING = {"local", "native_grok", "xai_api", "typesafe_api"}


@dataclass(frozen=True)
class CaptureResult:
    source: Source
    chunks: tuple[SourceChunk, ...]
    access_reason: str
    storage_key: str | None
    canonical: str | None


def capture_fetched(
    store: ResearchStore,
    data_root: Path,
    *,
    project_id: str,
    fetched: FetchedPage,
    retrieved_at: datetime,
    source_type: str = "web_page",
    publisher: str | None = None,
    published_on: date | None = None,
    permitted_processing: tuple[str, ...] = ("local",),
    independent_origin_id: str | None = None,
    data_label: str = "real",
) -> CaptureResult:
    """Persist original bytes and passages. Blocked fetches store no invented text."""
    if any(item not in _PROCESSING for item in permitted_processing) or not permitted_processing:
        raise ValueError("permitted processing must be a known non-empty route")
    if fetched.access_status in {"blocked", "unavailable"} or not fetched.body:
        return _store(
            store,
            data_root,
            project_id=project_id,
            fetched=fetched,
            retrieved_at=retrieved_at,
            source_type=source_type,
            publisher=publisher,
            published_on=published_on,
            permitted_processing=permitted_processing,
            independent_origin_id=independent_origin_id,
            extraction=None,
            body=b"",
            data_label=data_label,
        )
    extraction = extract_visible_evidence(fetched.body, fetched.content_type)
    return _store(
        store,
        data_root,
        project_id=project_id,
        fetched=fetched,
        retrieved_at=retrieved_at,
        source_type=source_type,
        publisher=publisher,
        published_on=published_on,
        permitted_processing=permitted_processing,
        independent_origin_id=independent_origin_id,
        extraction=extraction,
        body=fetched.body,
        data_label=data_label,
    )


def _store(
    store: ResearchStore,
    data_root: Path,
    *,
    project_id: str,
    fetched: FetchedPage,
    retrieved_at: datetime,
    source_type: str,
    publisher: str | None,
    published_on: date | None,
    permitted_processing: tuple[str, ...],
    independent_origin_id: str | None,
    extraction: Extraction | None,
    body: bytes,
    data_label: str,
) -> CaptureResult:
    location = fetched.final_url or fetched.requested_url
    canonical = canonical_url(location) if "://" in location else None
    host = urlsplit(location).hostname if "://" in location else None
    access_status = fetched.access_status
    reason = fetched.reason
    passages = () if extraction is None else extraction.passages
    if access_status in {"accessible", "partial"} and not body:
        access_status = "unavailable"
        reason = "empty response"
    elif access_status == "accessible" and not passages:
        access_status = "partial"
        reason = "fetched but no visible text was extracted"
    content_hash = sha256_hex(body) if body and access_status in {"accessible", "partial"} else None
    storage_key = write_blob(data_root, body) if content_hash else None
    origin = independent_origin_id or safe_id("origin-", canonical or location)
    title = (extraction.title if extraction and extraction.title else None) or host or "Untitled source"
    source = Source(
        schema_version=1,
        project_id=project_id,
        source_id=safe_id("src-", canonical or location),
        version=1,
        url=location if "://" in location else None,
        original_file_id=safe_id("blob-", content_hash) if content_hash else None,
        publisher=publisher or host,
        title=title,
        published_on=published_on,
        retrieved_at=retrieved_at,
        content_hash=content_hash,
        source_type=source_type,
        access_status=access_status,
        permitted_processing=list(permitted_processing),
        independent_origin_id=origin,
        data_label=data_label if data_label in {"real", "fixture", "curated_unverified"} else "real",
    )
    chunks: list[SourceChunk] = []
    if content_hash and passages:
        for passage in passages:
            reference = SourceRef(source_id=source.source_id, version=source.version, locator=passage.locator)
            chunks.append(
                SourceChunk(
                    schema_version=1,
                    project_id=project_id,
                    chunk_id=safe_id("chk-", f"{source.source_id}:{passage.locator}"),
                    source=reference,
                    text=passage.text,
                    extraction_quality=passage.quality,
                )
            )
    stored, stored_chunks = store.save_capture(
        source,
        tuple(chunks),
        canonical_url=canonical,
        access_reason=reason,
        media_type=fetched.content_type or None,
        storage_key=storage_key,
        redirect_chain=json.dumps(list(fetched.hops)),
        extractor_version=EXTRACTOR_VERSION,
    )
    return CaptureResult(stored, stored_chunks, reason, storage_key, canonical)
