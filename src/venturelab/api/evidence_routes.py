"""Project-scoped research capture, passage access, review and advisory operations."""

import json
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl
from sqlalchemy import inspect, text

from venturelab.appkit.session import COOKIE, token_ok
from venturelab.contracts import Claim, SourceRef
from venturelab.errors import AppError, NotFound, Unauthorized
from venturelab.judgments.client import JudgmentService
from venturelab.judgments.config import JudgmentSettings
from venturelab.research.capture import capture_fetched
from venturelab.research.http import FetchedPage
from venturelab.research.identity import safe_id
from venturelab.research.public_data import ingest_public_payload
from venturelab.research.social import ParsedPost, record_posts
from venturelab.research.store import ResearchStore, read_blob
from venturelab.review.evidence import PassageReview, adjudicate, review_digest
from venturelab.services import project_sources as sources
from venturelab.services.operations import get_project, update_project
from venturelab.storage.orm import ClaimRow

Destination = Literal["local", "native_grok", "xai_api", "typesafe"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Capture(Input):
    url: HttpUrl
    text: str = Field(min_length=1, max_length=131072)


class Policy(Input):
    destinations: set[Destination]


class Grant(Policy):
    source_id: str
    version: int = Field(ge=1)
    purpose: str = Field(default="Operator processing decision", min_length=1, max_length=1000)


class Query(Input):
    query: str = Field(min_length=1, max_length=256)
    k: int = Field(default=10, ge=1, le=50)
    destination: Destination = "local"


class Advice(Input):
    purpose: Literal["document_kind", "research_triage", "learning_feedback", "requirement_kind"]
    passage: SourceRef
    explanation: SourceRef | None = None


class CuratedPost(Input):
    platform: Literal["x", "reddit", "linkedin", "youtube", "hackernews", "github"]
    url: HttpUrl
    excerpt: str = Field(min_length=1, max_length=8000)
    hypothesis: str = Field(min_length=1, max_length=1000)
    classification: Literal["first_hand", "second_hand", "promotional", "opinion", "repost"] = "opinion"
    author: str | None = Field(default=None, max_length=200)
    posted_on: date | None = None


class Assessment(Input):
    claim_id: str
    passage: SourceRef
    verdict: Literal["supports", "contradicts", "insufficient"]
    rationale: str = Field(min_length=1, max_length=4000)
    use: Literal["general", "customer_interview", "paid_commitment"] = "general"


def build_evidence_router(settings, db_dependency):
    def session_required(request: Request):
        if not token_ok(settings, request.cookies.get(COOKIE)):
            raise Unauthorized()

    router = APIRouter(prefix="/api/projects/{project_id}/research", dependencies=[Depends(session_required)])

    @router.get("/sources")
    def list_sources(project_id: str, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        latest = {s.source_id: s for s in sources.catalog(session, project_id)}
        return {
            "items": [
                s.model_dump(mode="json")
                | {"permitted_processing": sources.version_grants(session, project, s)}
                for s in latest.values()
            ]
        }

    @router.post("/sources", status_code=201)
    def capture(project_id: str, body: Capture, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        if body.url.username or body.url.password or not body.text.strip():
            raise AppError(
                "invalid_capture", "Provide a source URL without credentials and nonempty text.", 422
            )
        url = str(body.url)
        # Curated text is supplied by the operator; no HTTP request has been made.
        page = FetchedPage(
            url, url, None, body.text.encode(), "text/plain", "accessible", "Curated operator import.", ()
        )
        with ResearchStore(settings.app_db) as store:
            captured = capture_fetched(
                store,
                Path(settings.data_root),
                project_id=project_id,
                fetched=page,
                retrieved_at=datetime.now(UTC),
                source_type="curated_import",
                data_label="fixture" if project.fictional else "curated_unverified",
            )
        return {
            "source": captured.source.model_dump(mode="json"),
            "passages": [item.source.model_dump(mode="json") for item in captured.chunks],
        }

    @router.get("/sources/{source_id}/versions/{version}")
    def version(project_id: str, source_id: str, version: int, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        source = sources.find_version(session, project_id, source_id, version)
        return {
            "source": source.model_dump(mode="json")
            | {"permitted_processing": sources.version_grants(session, project, source)},
            "passages": [item.model_dump(mode="json") for item in sources.passages(session, project, source)],
        }

    @router.get("/sources/{source_id}/versions/{version}/original")
    def original(project_id: str, source_id: str, version: int, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        source = sources.find_version(session, project_id, source_id, version)
        if "local" not in sources.version_grants(session, project, source):
            raise AppError("processing_denied", "Local reading is not allowed.", 403)
        if not source.content_hash:
            raise NotFound("original bytes")
        if source.original_file_id == source.source_id:
            if not inspect(session.connection()).has_table("doc_originals"):
                raise NotFound("original bytes")
            original = session.execute(
                text("""SELECT original FROM doc_originals
                WHERE project_id=:p AND content_hash=:h"""),
                dict(p=project_id, h=source.content_hash),
            ).scalar()
            if original is None:
                raise NotFound("original bytes")
        else:
            try:
                original = read_blob(Path(settings.data_root), source.content_hash)
            except (FileNotFoundError, ValueError) as exc:
                raise NotFound("original bytes") from exc
        from hashlib import sha256

        if sha256(original).hexdigest() != source.content_hash:
            raise AppError("content_mismatch", "Stored original differs from the source revision.", 409)
        return Response(
            original,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @router.get("/policy")
    def read_policy(project_id: str, session=Depends(db_dependency)):
        return {"permitted_processing": sources.project_grants(get_project(session, project_id))}

    @router.put("/policy")
    def policy(project_id: str, body: Policy, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        allowed = sorted(body.destinations)
        if allowed != sources.project_grants(project):
            project.source_policy_json = {
                "permitted_processing": allowed,
                "remote_processing": "explicit_grants" if set(allowed) - {"local"} else "local-only",
            }
            update_project(session, project.id, {}, if_match=str(project.version))
        return {"permitted_processing": sources.project_grants(project)}

    @router.put("/grants")
    def grants(project_id: str, body: Grant, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        return {
            "permitted_processing": sources.set_grants(
                session, project, body.source_id, body.version, body.destinations, purpose=body.purpose
            )
        }

    @router.post("/signals")
    def record_signal(project_id: str, body: CuratedPost, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        url = str(body.url)
        post = ParsedPost(
            body.platform,
            safe_id("post-", url),
            url,
            body.author,
            None,
            body.posted_on,
            body.excerpt,
            body.classification,
        )
        with ResearchStore(settings.app_db) as store, store.atomic():
            result = record_posts(
                store,
                Path(settings.data_root),
                project_id=project_id,
                posts=(post,),
                hypothesis=body.hypothesis,
                retrieved_at=datetime.now(UTC),
                route="fixture" if project.fictional else "curated",
                fictional=project.fictional,
            )
            return {"created": len(result), "signals": [s.model_dump(mode="json") for s in result]}

    @router.get("/signals")
    def get_signals(project_id: str, session=Depends(db_dependency)):
        items, _ = sources.signal_views(session, get_project(session, project_id))
        return {"signals": items}

    @router.post("/public-data/{provider}")
    def record_metadata(
        project_id: str,
        provider: Literal["ukri", "cordis", "crossref", "openalex"],
        body: dict,
        session=Depends(db_dependency),
    ):
        project = get_project(session, project_id)
        if len(json.dumps(body, ensure_ascii=False).encode()) > 1024 * 1024:
            raise AppError("import_too_large", "Metadata imports are limited to 1 MiB.", 413)
        with ResearchStore(settings.app_db) as store, store.atomic():
            try:
                results = ingest_public_payload(
                    store,
                    Path(settings.data_root),
                    project_id=project_id,
                    adapter_id=provider,
                    payload=body,
                    retrieved_at=datetime.now(UTC),
                    data_label="fixture" if project.fictional else "curated_unverified",
                )
            except ValueError as exc:
                raise AppError("invalid_metadata", "Check the provider record fields.", 422) from exc
            return {"provider": provider, "consortia": [r.record_id for r in results]}

    @router.get("/organisations")
    def organisations(project_id: str, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        allowed = {
            (r.source_id, r.version)
            for r in sources.catalog(session, project_id)
            if "local" in sources.version_grants(session, project, r)
        }
        with ResearchStore(settings.app_db) as store:
            orgs = {r.organisation_id: r for r in store.list_organisations(project_id)}
            edges = {r.relationship_id: r for r in store.list_relationships(project_id)}
            projects = {r["record_id"]: json.loads(r["payload"]) for r in store.list_consortiums(project_id)}
            return {
                "organisations": [
                    r.model_dump(mode="json")
                    for r in orgs.values()
                    if all((s.source_id, s.version) in allowed for s in r.sources)
                ],
                "relationships": [
                    r.model_dump(mode="json")
                    for r in edges.values()
                    if all((s.source_id, s.version) in allowed for s in r.sources)
                ],
                "consortia": [
                    r for r in projects.values() if (r["source_id"], r["source_version"]) in allowed
                ],
            }

    @router.post("/query")
    def find_passages(project_id: str, body: Query, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        latest = {s.source_id: s for s in sources.catalog(session, project_id)}
        matches = []
        for source in latest.values():
            if body.destination not in sources.version_grants(session, project, source):
                continue
            for chunk in sources.passages(session, project, source, body.destination):
                if body.query.casefold() in chunk.text.casefold():
                    matches.append(chunk.model_dump(mode="json"))
                    if len(matches) == body.k:
                        return {"items": matches}
        return {"items": matches}

    @router.post("/advice")
    def advice(project_id: str, body: Advice, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        config = JudgmentSettings.from_env()
        if config.mode == "off":
            return {"status": "off", "advisory_only": True, "purpose": body.purpose}
        ref = sources.resolve(session, project, body.passage, "typesafe")
        arguments = {
            "entity_ref": sources.entity_key(body.passage),
            "project_id": project_id,
            "run_id": "passage-advice",
            "permissions": [ref.source.permitted_processing],
        }
        client = JudgmentService(config)
        if body.purpose == "learning_feedback":
            if body.explanation is None:
                raise AppError("explanation_required", "Select the learner's explanation passage.", 422)
            explanation = sources.resolve(session, project, body.explanation, "typesafe")
            arguments["permissions"].append(explanation.source.permitted_processing)
            decision = client.learning_feedback(
                **arguments, concept_definition=ref.chunk.text, learner_explanation=explanation.chunk.text
            )
        elif body.purpose == "research_triage":
            decision = client.research_triage(
                **arguments,
                task_objective="Review the relevance of this supplied passage.",
                passage=ref.chunk.text,
            )
        elif body.purpose == "requirement_kind":
            decision = client.requirement_kind(**arguments, passage=ref.chunk.text)
        else:
            decision = client.document_kind(**arguments, document=ref.chunk.text)
        return {
            "advisory_only": True,
            "mode": config.mode,
            "purpose": body.purpose,
            "decision": asdict(decision),
        }

    @router.get("/reviews/{claim_id}")
    def review_history(project_id: str, claim_id: str, session=Depends(db_dependency)):
        get_project(session, project_id)
        claim = session.get(ClaimRow, claim_id)
        if not claim or claim.project_id != project_id:
            raise NotFound("project claim")
        if not inspect(session.connection()).has_table("app_passage_reviews"):
            return {"status": claim.support_status, "history": []}
        records = session.execute(
            text("""SELECT digest,reviewer,verdict,rationale,source_id,version,locator,use_case,recorded_at
            FROM app_passage_reviews WHERE project_id=:p AND claim_id=:c ORDER BY rowid"""),
            dict(p=project_id, c=claim_id),
        ).mappings()
        latest = {s.source_id: s.version for s in sources.catalog(session, project_id)}
        return {
            "status": claim.support_status,
            "history": [
                dict(r) | {"source_superseded": latest.get(r["source_id"]) != r["version"]} for r in records
            ],
        }

    @router.post("/reviews")
    def review(project_id: str, body: Assessment, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        row = session.get(ClaimRow, body.claim_id)
        if row is None or row.project_id != project_id:
            raise NotFound("project claim")
        if not row.task_id:
            raise AppError(
                "independent_review_required", "The local operator cannot review their own claim.", 409
            )
        item = sources.resolve(session, project, body.passage, "local")
        if row.fictional or project.fictional or item.source.data_label == "fixture":
            raise AppError("fixture_review", "Fixture evidence cannot support a real-world claim.", 409)
        if not (row.scope or "").strip():
            raise AppError("missing_scope", "The candidate needs a defined scope before review.", 422)
        review_source = item.source.model_copy(update={"permitted_processing": ["local"]})
        claim = Claim(
            schema_version=1,
            project_id=project_id,
            claim_id=row.id,
            version=1,
            assertion=row.assertion,
            provenance_kind=row.provenance_kind,
            scope=row.scope,
            unit=row.units or None,
            support_status="unreviewed",
            citations=[body.passage],
        )
        digest = review_digest(claim, review_source, item.chunk)
        session.execute(
            text("""CREATE TABLE IF NOT EXISTS app_passage_reviews (
            project_id TEXT NOT NULL, claim_id TEXT NOT NULL, digest TEXT NOT NULL, reviewer TEXT NOT NULL,
            verdict TEXT NOT NULL, rationale TEXT NOT NULL, source_id TEXT NOT NULL, version INTEGER NOT NULL,
            locator TEXT NOT NULL, use_case TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
        )
        # Keep contrary decisions in the record rather than allowing a later click to erase them.
        saved = session.execute(
            text("""SELECT digest,reviewer,verdict,rationale,source_id,version,locator,use_case FROM app_passage_reviews
            WHERE project_id=:p AND claim_id=:c"""),
            dict(p=project.id, c=row.id),
        ).all()
        if any(
            (r.source_id, r.version, r.locator, r.use_case)
            != (body.passage.source_id, body.passage.version, body.passage.locator, body.use)
            for r in saved
        ):
            raise AppError(
                "claim_version_conflict",
                "Create a new claim version to change its reviewed passage or use.",
                409,
            )
        current = PassageReview(digest, "local-operator", body.verdict, body.rationale)
        decision = adjudicate(
            claim,
            sources=[review_source],
            chunks=[item.chunk],
            reviews=[PassageReview(*r[:4]) for r in saved] + [current],
            author_id=row.task_id,
            use=body.use,
        )
        session.execute(
            text("""INSERT INTO app_passage_reviews VALUES(:p,:c,:d,:r,:v,:why,:s,:n,:l,:u,:t)"""),
            dict(
                p=project.id,
                c=row.id,
                d=digest,
                r=current.reviewer_id,
                v=current.verdict,
                why=current.rationale,
                s=body.passage.source_id,
                n=body.passage.version,
                l=body.passage.locator,
                u=body.use,
                t=datetime.now(UTC).isoformat(),
            ),
        )
        row.support_status = decision.status
        return {"claim_id": row.id, "digest": digest, **asdict(decision)}

    return router
