"""Local use cases for the first release and the disabled adapters."""

from __future__ import annotations

import io
import json
import re
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from venturelab.appkit.inputs import validated_finance_assumptions
from venturelab.appkit.paths import data_path
from venturelab.appkit.redact import redact
from venturelab.appkit.rules import (
    reject_if_fixture_presented_as_research,
    require_real_source_for_support,
)
from venturelab.artifacts.office import check_workbook, render_previews
from venturelab.artifacts.render import (
    converter_capability,
    extract_docx_text,
    extract_pptx_text,
    format_gbp,
    write_deck,
    write_monthly_csv,
    write_report,
    write_workbook,
)
from venturelab.errors import (
    AppError,
    BundleRejected,
    ConflictError,
    FixtureResearchRejected,
    NotFound,
    PreconditionRequired,
)
from venturelab.finance.presentation import DEMO_LABEL, SCHEMA_VERSION, present_case
from venturelab.review.history import RevisionConflict, RevisionStore
from venturelab.services import project_revisions as revisions
from venturelab.services import project_runtime
from venturelab.settings import Settings
from venturelab.storage.orm import (
    ArtifactDependencyRow,
    ArtifactRow,
    AssumptionRow,
    ClaimRow,
    ClaimSourceRow,
    DecisionRow,
    FindingRow,
    IdempotencyRow,
    JobRow,
    OrganisationRow,
    PreferenceRow,
    ProjectRevisionRow,
    ProjectRow,
    ProviderRequestRow,
    RelationshipRow,
    RunEventRow,
    RunRow,
    SignalRow,
    SourceRow,
    TaskResultRow,
    TaskRow,
)
from venturelab.util import new_id, sha256_bytes, sha256_json, utcnow

MAX_UPLOAD = 10 * 1024 * 1024
MAX_ARCHIVE = 20 * 1024 * 1024


def project_labels(data_class: str, fictional: bool = False) -> dict:
    """Columns shared by stored records. Research presentation is separate."""
    if data_class == "fixture" or fictional:
        return {"data_class": "fixture", "demo_label": DEMO_LABEL, "fictional": True}
    if data_class == "external":
        return {"data_class": "external", "demo_label": None, "fictional": False}
    return {"data_class": "user", "demo_label": None, "fictional": False}


def presented_flag(labels: dict, presented: bool = False) -> dict:
    if labels["data_class"] == "fixture" or labels["fictional"]:
        presented = False
    return {**labels, "presented_as_research": presented}


def _root(settings: Settings) -> Path:
    root = Path(settings.data_root)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _write(settings: Settings, key: str, data: bytes) -> str:
    path = data_path(_root(settings), *key.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key


def _read(settings: Settings, key: str) -> bytes:
    path = data_path(_root(settings), *key.split("/"))
    return path.read_bytes()


_WRITE_LOCK = threading.Lock()
RESULT_STATUSES = frozenset({"succeeded", "partial", "failed"})


def add_event(session: Session, run: RunRow, event_type: str, actor: str, payload: dict) -> RunEventRow:
    run.event_seq = int(run.event_seq or 0) + 1
    event = RunEventRow(
        id=new_id("evt"),
        run_id=run.id,
        seq=run.event_seq,
        event_type=event_type,
        actor=actor,
        payload_json=redact(payload),
        created_at=utcnow(),
    )
    session.add(event)
    run.updated_at = event.created_at
    return event


def get_project(session: Session, project_id: str) -> ProjectRow:
    project = session.get(ProjectRow, project_id)
    if project is None:
        raise NotFound(f"project {project_id}")
    return project


def public_project(row: ProjectRow) -> dict:
    labels = presented_flag(project_labels(row.data_class, row.fictional), row.presented_as_research)
    return {
        "id": row.id,
        "name": _scrub(row.name),
        "objective": _scrub(row.objective),
        "geography": _scrub(row.geography),
        "reporting_currency": row.reporting_currency,
        "requirements_version": row.requirements_version,
        "source_policy": row.source_policy_json,
        "archived": row.archived,
        "version": row.version,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        **labels,
    }


def _scrub(value: str) -> str:
    from venturelab.settings import get_settings

    cleaned = value
    for secret in get_settings().secret_values():
        if secret and secret in cleaned:
            cleaned = cleaned.replace(secret, "[redacted]")
    return cleaned


def create_project(session: Session, payload: dict) -> ProjectRow:
    labels = project_labels(payload.get("data_class", "user"), bool(payload.get("fictional")))
    if labels["data_class"] == "fixture" and payload.get("presented_as_research"):
        raise FixtureResearchRejected()
    now = utcnow()
    project = ProjectRow(
        id=payload.get("id") or new_id("prj"),
        name=payload["name"],
        objective=payload.get("objective") or "",
        geography=payload.get("geography") or "",
        reporting_currency=payload.get("reporting_currency") or "GBP",
        source_policy_json={"remote_processing": "local-only"},
        requirements_version=None,
        archived=False,
        version=1,
        created_at=now,
        updated_at=now,
        **labels,
    )
    session.add(project)
    session.flush()
    _snapshot(session, project)
    session.commit()
    return project


def _snapshot(session: Session, project: ProjectRow) -> None:
    session.add(
        ProjectRevisionRow(
            id=new_id("rev"),
            project_id=project.id,
            version=project.version,
            snapshot_json=public_project(project),
            created_at=utcnow(),
        )
    )


def update_project(session: Session, project_id: str, changes: dict, if_match: str | None) -> ProjectRow:
    project = get_project(session, project_id)
    if if_match is None:
        raise PreconditionRequired()
    if str(project.version) != if_match:
        raise ConflictError(
            f"Project version is {project.version}. Reload it before saving.",
            resource=project.id,
        )
    if changes.get("presented_as_research") and (project.data_class == "fixture" or project.fictional):
        raise FixtureResearchRejected()
    for field in ("name", "objective", "geography", "reporting_currency"):
        if field in changes and changes[field] is not None:
            setattr(project, field, changes[field])
    if "archived" in changes and changes["archived"] is not None:
        project.archived = bool(changes["archived"])
    project.version += 1
    project.updated_at = utcnow()
    _snapshot(session, project)
    return project


def list_projects(
    session: Session, *, limit: int, cursor: str | None, query: str | None, include_archived: bool
) -> dict:
    if limit < 1:
        raise AppError("invalid_limit", "Page size must be positive.", 422)
    stmt = select(ProjectRow).order_by(ProjectRow.created_at, ProjectRow.id)
    if not include_archived:
        stmt = stmt.where(ProjectRow.archived.is_(False))
    if query:
        stmt = stmt.where(ProjectRow.name.contains(query))
    if cursor:
        created, separator, project_id = cursor.partition("|")
        if not separator or not created or not project_id or "|" in project_id:
            raise AppError("invalid_cursor", "Use the next_cursor returned by the project list.", 422)
        stmt = stmt.where(
            (ProjectRow.created_at > created)
            | ((ProjectRow.created_at == created) & (ProjectRow.id > project_id))
        )
    rows = list(session.scalars(stmt.limit(limit + 1)))
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = f"{last.created_at}|{last.id}"
        rows = rows[:limit]
    return {"projects": [public_project(row) for row in rows], "next_cursor": next_cursor}


def canonical_document_store() -> str:
    """Canonical document owner used by the portal."""
    return "pr2_document_store"


def accept_project_document(
    session: Session,
    settings: Settings,
    project_id: str,
    filename: str,
    content: bytes,
    *,
    text: str | None = None,
    document_id: str | None = None,
) -> dict:
    """Keep the immutable upload and its citations in the canonical document store."""
    from venturelab.curriculum.backend import upload_document
    from venturelab.documents import DocumentStore

    project = get_project(session, project_id)
    content = content or (text or "").encode("utf-8")
    if not content:
        raise AppError("empty_document", "Provide a file or text.", 422)
    lower = filename.lower()
    if lower.endswith(".pdf") or content.startswith(b"%PDF-"):
        media_type = "application/pdf"
    elif lower.endswith(".md"):
        media_type = "text/markdown"
    elif lower.endswith(".csv"):
        media_type = "text/csv"
    else:
        media_type = "text/plain"
    stored = upload_document(
        DocumentStore(settings.app_db),
        project.id,
        data=content,
        body={
            "media_type": media_type,
            "document_id": document_id,
            "category": "working_assumptions",
            "fictional": bool(project.fictional),
            "permitted_processing": ["local"],
            "filename": filename,
        },
    )
    stored["record_status"] = "canonical"
    stored["canonical_store"] = "pr2_document_store"
    return stored


def add_document(
    session: Session,
    settings: Settings,
    project_id: str,
    filename: str,
    content: bytes,
    *,
    text: str | None = None,
) -> dict:
    project = get_project(session, project_id)
    if len(content) > MAX_UPLOAD:
        raise BundleRejected("The file is larger than 10 MB.", "upload_too_large")
    if not content and not text:
        raise BundleRejected("The document is empty.")
    labels = project_labels(project.data_class, project.fictional)
    extracted = text if text is not None else _extract(filename, content)
    digest = sha256_bytes(content or extracted.encode("utf-8"))
    existing = session.scalars(
        select(SourceRow).where(SourceRow.project_id == project.id, SourceRow.content_hash == digest)
    ).first()
    if existing is not None:
        return public_source(existing)
    source_id = new_id("src")
    key = f"projects/{project.id}/sources/{source_id}.bin"
    _write(settings, key, content or (text or "").encode("utf-8"))
    source = SourceRow(
        id=source_id,
        project_id=project.id,
        title=Path(filename).name[:300] or "untitled",
        publisher="local upload",
        url=None,
        storage_key=key,
        original_filename=Path(filename).name[:300],
        content_hash=digest,
        source_type="document",
        access_status="local",
        extracted_text=extracted,
        published_at=None,
        retrieved_at=utcnow(),
        created_at=utcnow(),
        **labels,
    )
    session.add(source)
    session.flush()
    _index_source(session, source)
    session.commit()
    return public_source(source)


def _extract(filename: str, content: bytes) -> str:
    if filename.lower().endswith(".pdf") or content.startswith(b"%PDF-"):
        from venturelab.documents.extract import extract_bounded_pdf

        return "\n".join(chunk.text for chunk in extract_bounded_pdf(content).chunks)
    return content.decode("utf-8", errors="replace")


def _index_source(session: Session, source: SourceRow) -> None:
    from sqlalchemy import text

    session.execute(
        text("INSERT INTO source_fts (source_id, title, body) VALUES (:id, :title, :body)"),
        {"id": source.id, "title": source.title, "body": source.extracted_text[:20000]},
    )


def public_source(row: SourceRow) -> dict:
    labels = presented_flag(
        project_labels(row.data_class, row.fictional),
        getattr(row, "presented_as_research", False),
    )
    return {
        "id": row.id,
        "project_id": row.project_id,
        "title": row.title,
        "publisher": row.publisher,
        "url": row.url,
        "content_hash": row.content_hash,
        "source_type": row.source_type,
        "access_status": row.access_status,
        "original_filename": row.original_filename,
        "published_at": row.published_at,
        "retrieved_at": row.retrieved_at,
        "created_at": row.created_at,
        "excerpt": (row.extracted_text or "")[:600],
        "record_status": "provisional",
        "canonical_store": "pr2_pending",
        "pending_decision": (
            "Provisional lead decision, awaiting Roshan and Astra: "
            "PR #2's document store is the main record. "
            "This dashboard source is temporary until that store is mounted."
        ),
        **labels,
    }


def list_sources(session: Session, project_id: str) -> list[dict]:
    from venturelab.services.project_sources import catalog, passages, project_grants, version_grants

    project = get_project(session, project_id)
    rows = session.scalars(select(SourceRow).where(SourceRow.project_id == project_id)).all()
    older = [public_source(row) for row in rows] if "local" in project_grants(project) else []
    latest = {s.source_id: s for s in catalog(session, project_id)}
    result = []
    for source in latest.values():
        grants = version_grants(session, project, source)
        excerpt = ""
        if "local" in grants:
            readable = passages(session, project, source)
            if readable:
                excerpt = readable[0].text[:600]
        label = "fixture" if source.data_label == "fixture" else "user"
        result.append(
            {
                **source.model_dump(mode="json"),
                "id": source.source_id,
                "canonical_store": "project_evidence",
                "record_status": "canonical",
                "excerpt": excerpt,
                "created_at": source.retrieved_at.isoformat(),
                "permitted_processing": grants,
                **project_labels(label, label == "fixture"),
            }
        )
    return result + [r for r in older if r["id"] not in latest]


def public_claim(row: ClaimRow) -> dict:
    labels = presented_flag(project_labels(row.data_class, row.fictional), row.presented_as_research)
    return {
        "id": row.id,
        "project_id": row.project_id,
        "run_id": row.run_id,
        "task_id": row.task_id,
        "assertion": row.assertion,
        "provenance_kind": row.provenance_kind,
        "support_status": "unreviewed" if labels["data_class"] == "fixture" else row.support_status,
        "scope": row.scope,
        "units": row.units,
        "caveats": row.caveats,
        "created_at": row.created_at,
        **labels,
    }


def list_claims(session: Session, project_id: str) -> list[dict]:
    from venturelab.services.project_sources import visible_claims

    get_project(session, project_id)
    return visible_claims(session, project_id)


def create_assumption(session: Session, project_id: str, payload: dict) -> AssumptionRow:
    db = revisions.connection(session, write=True)
    project = get_project(session, project_id)
    customer, vendor = validated_finance_assumptions(payload["customer"], payload["vendor"])
    previous = session.scalars(
        select(AssumptionRow)
        .where(AssumptionRow.project_id == project.id)
        .order_by(AssumptionRow.version.desc(), AssumptionRow.created_at.desc(), AssumptionRow.id.desc())
        .limit(1)
    ).first()
    prior = revisions.assumption_ref(db, project.id, previous.id) if previous else None
    expected = prior.version if prior else 0
    if payload.get("expected_version") is not None and payload["expected_version"] != expected:
        raise AppError("version_conflict", f"Current assumption version is {expected}.", 409)
    evidence = payload.get("evidence")
    if evidence is None:
        evidence = RevisionStore.bound(db).inspect(project.id, prior)["payload"]["evidence"] if prior else []
    pins, fixture_evidence = revisions.evidence_dependencies(session, project, evidence)
    labels = project_labels(
        project.data_class, project.fictional or customer.fictional or vendor.fictional or fixture_evidence
    )
    family_id = previous.family_id if previous else new_id("fam")
    version = expected + 1
    row = AssumptionRow(
        id=new_id("asm"),
        project_id=project.id,
        family_id=family_id,
        version=version,
        definition=payload.get("definition") or "Assumption version",
        unit=customer.currency,
        rationale=payload.get("rationale") or "",
        owner=payload.get("owner") or "local-user",
        customer_json=customer.model_dump(mode="json"),
        vendor_json=vendor.model_dump(mode="json"),
        created_at=utcnow(),
        **labels,
    )
    session.add(row)
    session.flush()
    snapshot = _assumption_projection(row)
    snapshot["evidence"] = evidence
    try:
        revisions.store_assumption(db, snapshot, expected=expected, pins=pins)
    except RevisionConflict as exc:
        raise AppError("revision_conflict", str(exc), 409) from exc
    _mark_family_stale(session, project.id, family_id, row.id)
    session.commit()
    return row


def _mark_family_stale(session: Session, project_id: str, family_id: str, current_id: str) -> None:
    old_ids = {
        row.id
        for row in session.scalars(select(AssumptionRow).where(AssumptionRow.family_id == family_id)).all()
        if row.id != current_id
    }
    if not old_ids:
        return
    for artifact in session.scalars(select(ArtifactRow).where(ArtifactRow.project_id == project_id)).all():
        if artifact.assumption_version_id in old_ids:
            artifact.freshness = "stale"


def public_assumption(row: AssumptionRow) -> dict:
    session = object_session(row)
    if session is None:
        return _assumption_projection(row)
    ref, snapshot = revisions.assumption_snapshot(session, row.project_id, row.id)
    data = _assumption_projection(row, customer=snapshot["customer"], vendor=snapshot["vendor"])
    data.update(
        evidence=snapshot["evidence"], revision_ref={"record_id": ref.record_id, "version": ref.version}
    )
    return data


def assumption_is_fictional(row, *, customer=None, vendor=None):
    customer = row.customer_json if customer is None else customer
    vendor = row.vendor_json if vendor is None else vendor
    return bool(
        row.fictional
        or row.data_class == "fixture"
        or customer.get("fictional") is True
        or vendor.get("fictional") is True
    )


def _assumption_projection(row: AssumptionRow, *, customer=None, vendor=None) -> dict:
    customer = row.customer_json if customer is None else customer
    vendor = row.vendor_json if vendor is None else vendor
    try:
        validated_finance_assumptions(customer, vendor)
    except AppError as exc:
        validation = {"status": "correction_required", "reason": exc.message}
    else:
        validation = {"status": "ready", "reason": None}
    labels = presented_flag(
        project_labels(row.data_class, assumption_is_fictional(row, customer=customer, vendor=vendor)),
        getattr(row, "presented_as_research", False),
    )
    return {
        "id": row.id,
        "project_id": row.project_id,
        "family_id": row.family_id,
        "version": row.version,
        "definition": row.definition,
        "unit": row.unit,
        "rationale": row.rationale,
        "owner": row.owner,
        "customer": customer,
        "vendor": vendor,
        "calculation_validation": validation,
        "created_at": row.created_at,
        **labels,
    }


def list_assumptions(session: Session, project_id: str) -> list[dict]:
    get_project(session, project_id)
    rows = session.scalars(
        select(AssumptionRow).where(AssumptionRow.project_id == project_id).order_by(AssumptionRow.version)
    ).all()
    return [public_assumption(row) for row in rows]


def latest_assumption(session: Session, project_id: str) -> AssumptionRow:
    row = session.scalars(
        select(AssumptionRow)
        .where(AssumptionRow.project_id == project_id)
        .order_by(AssumptionRow.version.desc())
    ).first()
    if row is None:
        raise AppError("assumptions_missing", "Add assumptions before calculating.", 409, resource=project_id)
    return row


def build_model(customer, vendor, labels: dict) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "customer": customer.model_dump(mode="json"),
        "vendor": {key: value for key, value in vendor.model_dump(mode="json").items() if key != "months"},
        "vendor_months": vendor.model_dump(mode="json")["months"],
        "cash_increased_while_loss": vendor.cash_increased_while_loss,
        **presented_flag(labels, False),
    }


def prepare_model_artifacts(
    settings: Settings,
    project: ProjectRow,
    run: RunRow | None,
    assumption: AssumptionRow,
    model: dict,
    *,
    pack_id: str | None = None,
) -> list[ArtifactRow]:
    labels = project_labels(model["data_class"], model["fictional"])
    pack = pack_id or new_id("pack")
    if not re.fullmatch(r"pack_[0-9a-f]{16}", pack):
        raise ValueError("invalid publication pack id")
    base = f"projects/{project.id}/artifacts/{pack}"
    customer = model["customer"]
    vendor = {**model["vendor"], "cash_increased_while_loss": model["cash_increased_while_loss"]}
    files: list[tuple[str, str, str, bytes, str]] = []

    json_bytes = json.dumps(model, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    files.append(("model_results.json", "application/json", "model_results", json_bytes, "not_run"))

    xlsx_path = data_path(_root(settings), *f"{base}/model.xlsx".split("/"))
    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    customer_inputs = assumption.customer_json
    formula_status = write_workbook(xlsx_path, customer_inputs, assumption.vendor_json, labels["fictional"])
    workbook_check = check_workbook(xlsx_path, customer_inputs, assumption.vendor_json)
    files.append(
        (
            "model.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "workbook",
            xlsx_path.read_bytes(),
            formula_status,
        )
    )

    docx_path = xlsx_path.parent / "brief.docx"
    write_report(docx_path, project.name, {**model, "vendor": vendor})
    files.append(
        (
            "brief.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "report",
            docx_path.read_bytes(),
            "not_run",
        )
    )

    pptx_path = xlsx_path.parent / "deck.pptx"
    write_deck(pptx_path, project.name, {**model, "vendor": vendor})
    files.append(
        (
            "deck.pptx",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "deck",
            pptx_path.read_bytes(),
            "not_run",
        )
    )

    pdf_check = render_previews(docx_path, pptx_path, model)
    if pdf_check["status"] == "passed":
        for source, kind in ((docx_path, "report_preview"), (pptx_path, "deck_preview")):
            pdf = source.with_suffix(".pdf")
            files.append((pdf.name, "application/pdf", kind, pdf.read_bytes(), "not_run"))
    receipt = {
        "assumption_version_id": assumption.id,
        "assumption_version": assumption.version,
        "workbook": workbook_check,
        "pdf_previews": pdf_check,
        **labels,
    }
    files.append(
        (
            "export-checks.json",
            "application/json",
            "export_checks",
            json.dumps(receipt, indent=2).encode(),
            "not_run",
        )
    )
    script = "\n".join(
        [
            project.name,
            "Video script",
            labels.get("demo_label") or "Conditional model",
            "",
            "Opening · State the customer problem and the assumptions behind the model.",
            f"Customer economics · The assumed saving is {format_gbp(customer['gross_annual_saving_gbp'])} per year before costs. After the first year's solution costs, the benefit is {format_gbp(customer['first_year_net_benefit_gbp'])}.",
            f"Venture economics · The forecast operating result is {format_gbp(vendor['operating_result_gbp'])} and operating cash movement is {format_gbp(vendor['operating_cash_movement_gbp'])}. Prepaid subscriptions affect when cash arrives.",
            "Close · Explain how a metered pilot and customer interviews would test the assumptions.",
            f"Assumption version {assumption.version}",
            "",
        ]
    )
    files.append(("video-script.txt", "text/plain", "video_script", script.encode(), "not_run"))
    csv_path = xlsx_path.parent / "months.csv"
    write_monthly_csv(csv_path, model["vendor_months"])
    files.append(("months.csv", "text/csv", "monthly_csv", csv_path.read_bytes(), "not_run"))

    docx_text = extract_docx_text(docx_path)
    pptx_text = extract_pptx_text(pptx_path)
    gross = format_gbp(customer["gross_annual_saving_gbp"])
    if gross not in docx_text or gross not in pptx_text:
        raise AppError("artifact_mismatch", "The report or deck does not contain the model figure.", 500)
    if labels["fictional"] and (DEMO_LABEL not in docx_text or DEMO_LABEL not in pptx_text):
        raise AppError("fixture_label_missing", "Fixture artifacts must show DEMO / FIXTURE.", 500)

    prepared = []
    for filename, mime, kind, data, formula_status in files:
        key = f"{base}/{filename}"
        if filename != "model.xlsx":
            _write(settings, key, data)
        artifact = ArtifactRow(
            id=new_id("art"),
            project_id=project.id,
            run_id=None if run is None else run.id,
            kind=kind,
            filename=filename,
            mime=mime,
            storage_key=key,
            content_hash=sha256_bytes(data),
            assumption_version_id=assumption.id,
            review_status="generated",
            freshness="fresh",
            validation_status=workbook_check["status"]
            if kind == "workbook"
            else pdf_check["status"]
            if kind in {"report", "deck", "report_preview", "deck_preview"}
            else "not_run",
            formula_inspection_status=formula_status if kind == "workbook" else "not_run",
            recalculation_status=workbook_check["status"] if kind == "workbook" else "not_run",
            pdf_preview_status=pdf_check["status"] if kind in {"report", "deck"} else "not_run",
            created_at=utcnow(),
            **labels,
        )
        if kind == "model_results":
            artifact._revision_model = model
        prepared.append(artifact)
    return prepared


def commit_model_artifacts(
    session: Session, project: ProjectRow, assumption: AssumptionRow, prepared: list[ArtifactRow]
) -> list[dict]:
    """Register checked files and their frozen input dependency within the caller's transaction."""
    freshness = "fresh" if latest_assumption(session, project.id).id == assumption.id else "stale"
    for artifact in prepared:
        if artifact.project_id != project.id or artifact.assumption_version_id != assumption.id:
            raise ValueError("Prepared artifacts belong to a different assumption version or project")
        artifact.freshness = freshness
        session.add(artifact)
    session.flush()
    batch = []
    for artifact in prepared:
        item = revisions.artifact_record(artifact)
        if hasattr(artifact, "_revision_model"):
            item["model"] = artifact._revision_model
        batch.append(item)
    revisions.store_artifact_batch(revisions.connection(session, write=True), batch)
    for artifact in prepared:
        session.add(
            ArtifactDependencyRow(
                id=new_id("dep"),
                artifact_id=artifact.id,
                dependency_type="assumption_version",
                dependency_id=assumption.id,
            )
        )
    return [public_artifact(artifact) for artifact in prepared]


def discard_prepared_artifacts(settings: Settings, prepared: list[ArtifactRow]) -> None:
    """Delete only the caller's uniquely staged files after losing a publication fence."""
    parents = set()
    for artifact in prepared:
        path = data_path(_root(settings), *artifact.storage_key.split("/"))
        path.unlink(missing_ok=True)
        parents.add(path.parent)
    for parent in parents:
        try:
            parent.rmdir()
        except FileNotFoundError:
            pass


def write_model_artifacts(
    session: Session,
    settings: Settings,
    project: ProjectRow,
    run: RunRow | None,
    assumption: AssumptionRow,
    model: dict,
) -> list[dict]:
    prepared = prepare_model_artifacts(settings, project, run, assumption, model)
    return commit_model_artifacts(session, project, assumption, prepared)


def financial_record_labels(row: ArtifactRow | RunRow) -> dict:
    """Surface an original file or run whose financial inputs were classified incorrectly."""
    labels = presented_flag(
        project_labels(row.data_class, row.fictional), getattr(row, "presented_as_research", False)
    )
    session = object_session(row)
    if not labels["fictional"] and session is not None and row.assumption_version_id:
        assumption = session.get(AssumptionRow, row.assumption_version_id)
        if assumption is not None and public_assumption(assumption)["fictional"]:
            return {
                **presented_flag(project_labels("fixture", True)),
                "provenance_warning": "This historical output used fictional inputs. Its original contents may omit the fixture label. Recalculate to generate labelled files.",
            }
    return {**labels, "provenance_warning": None}


def public_artifact(row: ArtifactRow) -> dict:
    labels = financial_record_labels(row)
    rev = None
    session = object_session(row)
    if session is not None and row.assumption_version_id:
        try:
            rev = revisions.inspect_revision(session, row.project_id, "app:artifact:" + row.id, 1)
        except NotFound:
            pass  # Legacy unlinked imports retain the application's original metadata.
    return {
        "id": row.id,
        "project_id": row.project_id,
        "run_id": row.run_id,
        "kind": row.kind,
        "filename": row.filename,
        "mime": row.mime,
        "content_hash": row.content_hash,
        "assumption_version_id": row.assumption_version_id,
        "review_status": row.review_status,
        "freshness": ("fresh" if rev["fresh"] else "stale") if rev else row.freshness,
        "revision_ref": rev["revision_ref"] if rev else None,
        "dependencies": rev["dependencies"] if rev else [],
        "stale_inputs": rev["stale_inputs"] if rev else [],
        "validation_status": row.validation_status,
        "formula_inspection_status": row.formula_inspection_status,
        "recalculation_status": row.recalculation_status,
        "pdf_preview_status": row.pdf_preview_status,
        "created_at": row.created_at,
        "download_path": f"/api/artifacts/{row.id}/download",
        "pdf_path": f"/api/artifacts/{row.id}/preview/pdf" if row.pdf_preview_status == "passed" else None,
        **labels,
    }


def _frozen_finance_inputs(assumption: AssumptionRow):
    values = public_assumption(assumption)
    return SimpleNamespace(
        id=assumption.id,
        version=assumption.version,
        fictional=values["fictional"],
        customer_json=values["customer"],
        vendor_json=values["vendor"],
    )


def calculate_for_assumption(
    session: Session, settings: Settings, project_id: str, assumption_id: str | None
) -> dict:
    project = get_project(session, project_id)
    assumption = (
        session.get(AssumptionRow, assumption_id) if assumption_id else latest_assumption(session, project_id)
    )
    if assumption is None or assumption.project_id != project.id:
        raise NotFound("assumption")
    frozen = _frozen_finance_inputs(assumption)
    labels = project_labels(project.data_class, project.fictional or frozen.fictional)
    model = present_case(frozen.customer_json, frozen.vendor_json, labels)
    prepared = prepare_model_artifacts(settings, project, None, frozen, model)
    try:
        run = _open_run(
            session,
            settings,
            project,
            mode="fixture" if labels["data_class"] == "fixture" else "assisted",
            workflow="finance-calculate",
            title="Scenario calculation",
            assumption_id=assumption.id,
        )
        run.status = "succeeded"
        run.summary = "Deterministic calculation. Not observed research."
        run.finished_at = utcnow()
        add_event(session, run, "calculation_completed", "finance", {"assumption_version_id": assumption.id})
        for row in prepared:
            row.run_id = run.id
        artifacts = commit_model_artifacts(session, project, assumption, prepared)
    except Exception:
        discard_prepared_artifacts(settings, prepared)
        raise
    return {"run": public_run(session, run), "model": model, "artifacts": artifacts}


def _open_run(
    session: Session,
    settings: Settings,
    project: ProjectRow,
    *,
    mode: str,
    workflow: str,
    title: str,
    assumption_id: str | None,
) -> RunRow:
    labels = project_labels(project.data_class, project.fictional)
    if mode == "fixture":
        labels = project_labels("fixture", True)
    now = utcnow()
    run = RunRow(
        id=new_id("run"),
        project_id=project.id,
        parent_run_id=None,
        mode=mode,
        workflow=workflow,
        workflow_version="1",
        config_hash=sha256_json({"mode": mode, "workflow": workflow, "paid": settings.paid_api_enabled}),
        status="queued",
        title=title,
        assumption_version_id=assumption_id,
        event_seq=0,
        summary="",
        created_at=now,
        updated_at=now,
        finished_at=None,
        **labels,
    )
    session.add(run)
    session.flush()
    add_event(session, run, "run_admitted", "api", {"mode": mode, "workflow": workflow, "durable": True})
    return run


def create_workflow_run(
    session: Session, settings: Settings, project_id: str, payload: dict, idempotency_key=None
) -> dict:
    return project_runtime.admit(session, settings, project_id, payload, idempotency_key)


def public_task(row: TaskRow) -> dict:
    labels = presented_flag(
        project_labels(row.data_class, row.fictional),
        getattr(row, "presented_as_research", False),
    )
    return {
        "id": row.id,
        "run_id": row.run_id,
        "project_id": row.project_id,
        "role": row.role,
        "skill": row.skill,
        "skill_version": row.skill_version,
        "objective": row.objective,
        "status": row.status,
        "input_manifest_hash": row.input_manifest_hash,
        "dependencies": row.dependencies_json,
        "allowed_tools": row.allowed_tools_json,
        "limits": row.limits_json,
        "dispatch_state": row.dispatch_state,
        "schema_version": SCHEMA_VERSION,
        **labels,
    }


def public_run(session: Session, row: RunRow, *, cost_ledger=None) -> dict:
    if row.runtime == project_runtime.RUNTIME:
        return project_runtime.public_run(session, row, cost_ledger=cost_ledger)
    labels = financial_record_labels(row)
    tasks = session.scalars(select(TaskRow).where(TaskRow.run_id == row.id)).all()
    return {
        "runtime": row.runtime,
        "id": row.id,
        "project_id": row.project_id,
        "parent_run_id": row.parent_run_id,
        "mode": row.mode,
        "workflow": row.workflow,
        "workflow_version": row.workflow_version,
        "config_hash": row.config_hash,
        "status": row.status,
        "title": row.title,
        "summary": row.summary,
        "assumption_version_id": row.assumption_version_id,
        "event_seq": row.event_seq,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "finished_at": row.finished_at,
        "tasks": [public_task(task) for task in tasks],
        **labels,
    }


def get_run(session: Session, run_id: str) -> RunRow:
    run = session.get(RunRow, run_id)
    if run is None:
        raise NotFound(f"run {run_id}")
    return run


def list_events(session: Session, run_id: str, after_seq: int, limit: int = 200) -> dict:
    run = get_run(session, run_id)
    if run.runtime == project_runtime.RUNTIME:
        return project_runtime.events(session, run, after_seq, limit)
    if after_seq < 0:
        raise AppError("invalid_cursor", "An event cursor must be nonnegative.", 400)
    rows = session.scalars(
        select(RunEventRow)
        .where(RunEventRow.run_id == run_id, RunEventRow.seq > after_seq)
        .order_by(RunEventRow.seq)
        .limit(limit)
    ).all()
    return {
        "run_id": run_id,
        "current_seq": run.event_seq,
        "events": [
            {
                "id": row.id,
                "seq": row.seq,
                "event_type": row.event_type,
                "actor": row.actor,
                "payload": row.payload_json,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "core_events": [],
        "core_event_source": "legacy",
    }


def refresh_run_status(session: Session, run: RunRow) -> None:
    tasks = list(session.scalars(select(TaskRow).where(TaskRow.run_id == run.id)).all())
    if not tasks:
        return
    by_id = {task.id: task for task in tasks}

    def blocked(task: TaskRow) -> bool:
        return any(
            by_id.get(dependency) is not None and by_id[dependency].status in {"failed", "cancelled"}
            for dependency in (task.dependencies_json or [])
        )

    runnable = [
        task for task in tasks if task.status in {"queued", "running", "leased"} and not blocked(task)
    ]
    statuses = {task.status for task in tasks}
    if statuses <= {"succeeded"}:
        run.status = "succeeded"
        run.finished_at = utcnow()
    elif runnable:
        run.status = "running"
    elif "waiting_native" in statuses:
        run.status = "waiting_native"
        run.summary = (
            "Local tasks finished. A native handoff is still waiting. This is not completed research."
        )
    elif "failed" in statuses or "partial" in statuses:
        run.status = "partial" if "succeeded" in statuses or "partial" in statuses else "failed"
        run.finished_at = utcnow()
    elif statuses <= {"cancelled"}:
        run.status = "cancelled"
        run.finished_at = utcnow()
    run.updated_at = utcnow()


def execute_task(session: Session, settings: Settings, task: TaskRow) -> None:
    if task.data_class == "fixture":
        reject_if_fixture_presented_as_research(
            data_class="fixture",
            fictional=True,
            support_status="unreviewed",
            presented_as_research=False,
        )
    task.status = "running"
    task.updated_at = utcnow()
    project = get_project(session, task.project_id)
    run = get_run(session, task.run_id)
    if task.skill == "bad-branch":
        raise RuntimeError("branch failed")
    if task.skill == "project-intake":
        _claim(
            session,
            project,
            run,
            task,
            "The brief was imported. Importing it does not establish demand or a measured saving.",
            "assumed",
        )
    elif task.skill == "customer-and-venture-finance":
        admitted = (
            session.get(AssumptionRow, run.assumption_version_id) if run.assumption_version_id else None
        )
        if run.project_id != project.id or admitted is None or admitted.project_id != project.id:
            raise AppError(
                "assumption_pin_unavailable",
                "The historical run has no resolvable project assumption version.",
                409,
            )
        assumption = _frozen_finance_inputs(admitted)
        model = present_case(
            assumption.customer_json,
            assumption.vendor_json,
            project_labels(project.data_class, project.fictional or assumption.fictional),
        )
        write_model_artifacts(session, settings, project, run, assumption, model)
        _claim(
            session,
            project,
            run,
            task,
            model["customer"]["statement"],
            "calculated",
            fictional=model["fictional"],
        )
        if model["cash_increased_while_loss"]:
            _finding(
                session,
                project,
                run,
                "major",
                "Cash increased while the operating result is a loss. Do not call the venture profitable.",
                "Compare operating_result_gbp with operating_cash_movement_gbp on the stored model.",
                fictional=model["fictional"],
            )
    elif task.skill == "report-and-presentation":
        add_event(
            session,
            run,
            "artifacts_ready",
            "publisher",
            {"task_id": task.id, "recalculation_status": "not_run"},
        )
    elif task.skill in {"ok-branch", "join"}:
        add_event(session, run, "task_note", "worker", {"task_id": task.id, "skill": task.skill})
    else:
        raise AppError("unknown_skill", f"No local handler for {task.skill}.", 500)
    task.status = "succeeded"
    task.updated_at = utcnow()
    add_event(session, run, "task_succeeded", "worker", {"task_id": task.id, "skill": task.skill})
    refresh_run_status(session, run)


def _claim(session, project, run, task, assertion: str, provenance: str, *, fictional=False) -> str:
    labels = project_labels(project.data_class, project.fictional or run.fictional or fictional)
    row = ClaimRow(
        id=new_id("clm"),
        project_id=project.id,
        run_id=run.id,
        task_id=task.id,
        assertion=assertion,
        provenance_kind=provenance,
        support_status="unreviewed",
        scope="fictional scenario" if labels["fictional"] else "",
        units="GBP",
        caveats="Not observed commercial performance." if labels["fictional"] else "",
        created_at=utcnow(),
        **labels,
    )
    session.add(row)
    return row.id


def _finding(
    session, project, run, severity: str, explanation: str, reproduction: str, *, fictional=False
) -> str:
    labels = project_labels(project.data_class, project.fictional or run.fictional or fictional)
    row = FindingRow(
        id=new_id("fnd"),
        project_id=project.id,
        run_id=run.id,
        severity=severity,
        explanation=explanation,
        reproduction=reproduction,
        responsible_role="reviewer",
        status="open",
        affected_version=run.assumption_version_id,
        resolution=None,
        resolved_by=None,
        resolved_reason=None,
        created_at=utcnow(),
        resolved_at=None,
        **labels,
    )
    session.add(row)
    return row.id


def set_support(session: Session, claim_id: str, support_status: str) -> dict:
    claim = session.get(ClaimRow, claim_id)
    if claim is None:
        raise NotFound("claim")
    known = {
        row.id
        for row in session.scalars(select(SourceRow).where(SourceRow.project_id == claim.project_id)).all()
    }
    linked = [
        row.source_id
        for row in session.scalars(select(ClaimSourceRow).where(ClaimSourceRow.claim_id == claim.id)).all()
    ]
    reject_if_fixture_presented_as_research(
        data_class=claim.data_class,
        fictional=claim.fictional,
        support_status=support_status,
        presented_as_research=support_status == "supported",
    )
    require_real_source_for_support(
        support_status=support_status,
        provenance_kind=claim.provenance_kind,
        linked_source_ids=linked,
        known_source_ids=known,
    )
    if support_status != "unreviewed" or claim.support_status != "unreviewed":
        raise AppError(
            "review_required", "Review an exact passage with the authenticated review service.", 409
        )
    claim.support_status = support_status
    return public_claim(claim)


def export_task_bundle(session: Session, settings: Settings, task_id: str) -> tuple[bytes, dict]:
    if run_id := project_runtime.from_task(session, task_id):
        from .project_results import export

        return export(session, settings, run_id, task_id)
    task = session.get(TaskRow, task_id)
    if task is None:
        raise NotFound("task")
    project = get_project(session, task.project_id)
    labels = project_labels(task.data_class, task.fictional)
    envelope = {
        "schema_version": SCHEMA_VERSION,
        **public_task(task),
        "success_conditions": [
            "Every material claim has a source or an explicit assumption.",
            "Fixture output is labelled DEMO / FIXTURE and is not supported research.",
        ],
    }
    secret_blob = json.dumps(envelope)
    for secret in settings.secret_values():
        if secret and secret in secret_blob:
            raise AppError("secret_leak", "Refusing to export a bundle that contains a secret.", 500)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("task.json", json.dumps(envelope, indent=2))
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "schema_version": SCHEMA_VERSION,
                    "files": task.bundle_json.get("files", []),
                    "input_manifest_hash": task.input_manifest_hash,
                },
                indent=2,
            ),
        )
        for entry in task.bundle_json.get("files", []):
            key = f"projects/{project.id}/runs/{task.run_id}/tasks/{task.id}/{entry['path']}"
            archive.writestr(entry["path"], _read(settings, key))
    return buffer.getvalue(), labels


def import_result(
    session: Session, settings: Settings, task_id: str, payload: dict, idempotency_key: str | None
) -> dict:
    if run_id := project_runtime.from_task(session, task_id):
        from .project_results import receive

        return receive(session, settings, run_id, task_id, payload)
    with _WRITE_LOCK:
        return _import_result_locked(session, settings, task_id, payload, idempotency_key)


def _import_result_locked(
    session: Session, settings: Settings, task_id: str, payload: dict, idempotency_key: str | None
) -> dict:
    task = session.get(TaskRow, task_id)
    if task is None:
        raise NotFound("task")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise BundleRejected("schema_version is not supported.")
    expected = {"project_id": task.project_id, "run_id": task.run_id, "task_id": task.id}
    for field, value in expected.items():
        if payload.get(field) != value:
            raise BundleRejected(f"The result {field} does not match the task.", "identity_mismatch")
    status = payload.get("status") or "succeeded"
    if status not in RESULT_STATUSES:
        raise AppError("invalid_task_status", f"Result status {status} is not allowed.", 422)
    run = get_run(session, task.run_id)
    if run.status in {"cancelled", "cancel_requested"}:
        raise ConflictError("A cancelled run does not accept a new result.", resource=run.id)
    latest = session.scalars(
        select(AssumptionRow)
        .where(AssumptionRow.project_id == task.project_id)
        .order_by(AssumptionRow.version.desc())
    ).first()
    if run.assumption_version_id and latest is not None and latest.id != run.assumption_version_id:
        return {"status": "stale", "stale": True, "committed": False, "task": public_task(task)}
    labels = project_labels(task.data_class, task.fictional)
    if payload.get("fictional") or payload.get("data_class") == "fixture":
        labels = project_labels("fixture", True)
    reject_if_fixture_presented_as_research(
        data_class=labels["data_class"],
        fictional=labels["fictional"],
        support_status="supported"
        if any(item.get("support_status") == "supported" for item in payload.get("claims", []))
        else "unreviewed",
        presented_as_research=bool(payload.get("presented_as_research")),
    )
    if labels["data_class"] == "fixture" and payload.get("data_class") not in {None, "fixture"}:
        raise FixtureResearchRejected()
    payload_hash = sha256_json(payload)
    if idempotency_key:
        prior = session.get(IdempotencyRow, idempotency_key)
        if prior is not None:
            if prior.request_hash != payload_hash:
                raise ConflictError("This Idempotency-Key was already used for a different body.")
            return prior.response_json
    accepted = session.scalars(
        select(TaskResultRow).where(TaskResultRow.task_id == task.id, TaskResultRow.status == "accepted")
    ).all()
    if accepted:
        if any(row.payload_hash == payload_hash for row in accepted):
            return {
                "status": "duplicate",
                "committed": False,
                "duplicate": True,
                "task": public_task(task),
                "idempotent": True,
            }
        raise ConflictError("A different result was already committed for this task.", resource=task.id)
    if payload.get("input_manifest_hash") != task.input_manifest_hash:
        session.add(
            TaskResultRow(
                id=new_id("res"),
                task_id=task.id,
                project_id=task.project_id,
                run_id=task.run_id,
                input_manifest_hash=payload.get("input_manifest_hash") or "",
                payload_hash=payload_hash,
                status="quarantined",
                summary=payload.get("summary") or "",
                payload_json=redact(payload),
                created_at=utcnow(),
            )
        )
        add_event(
            session,
            run,
            "result_quarantined",
            "import",
            {"task_id": task.id, "reason": "stale_input_hash"},
        )
        body = {"status": "quarantined", "committed": False, "task": public_task(task)}
        _remember_idempotency(session, idempotency_key, payload_hash, body)
        return body
    usage = payload.get("usage") or {}
    actual = usage.get("actual_cost_usd")
    session.add(
        ProviderRequestRow(
            id=new_id("preq"),
            task_id=task.id,
            run_id=task.run_id,
            provider=str(usage.get("billing_kind") or "none"),
            model="",
            intent_hash=task.input_manifest_hash,
            dispatch_state="imported",
            reserved_usd=None,
            actual_usd=None if actual is None else str(actual),
            cost_state="unmetered" if actual is None else "reconciled",
            created_at=utcnow(),
        )
    )
    for claim in payload.get("claims") or []:
        if "assertion" not in claim:
            raise AppError("missing_assertion", "Each claim needs an assertion.", 422)
        support = claim.get("support_status") or "unreviewed"
        if support != "unreviewed":
            raise BundleRejected("Imported claims must begin unreviewed.", "review_required")
        known_sources = set(
            session.scalars(select(SourceRow.id).where(SourceRow.project_id == task.project_id)).all()
        )
        require_real_source_for_support(
            support_status=support,
            provenance_kind=claim.get("provenance_kind") or "inferred",
            linked_source_ids=list(claim.get("source_ids") or []),
            known_source_ids=known_sources,
        )
        reject_if_fixture_presented_as_research(
            data_class=labels["data_class"],
            fictional=labels["fictional"],
            support_status=support,
            presented_as_research=bool(claim.get("presented_as_research")),
        )
        session.add(
            ClaimRow(
                id=new_id("clm"),
                project_id=task.project_id,
                run_id=task.run_id,
                task_id=task.id,
                assertion=claim["assertion"],
                provenance_kind=claim.get("provenance_kind") or "inferred",
                support_status=support,
                scope=claim.get("scope") or "",
                units=claim.get("units") or "",
                caveats=claim.get("caveats") or "",
                created_at=utcnow(),
                **labels,
            )
        )
    session.add(
        TaskResultRow(
            id=new_id("res"),
            task_id=task.id,
            project_id=task.project_id,
            run_id=task.run_id,
            input_manifest_hash=task.input_manifest_hash,
            payload_hash=payload_hash,
            status="accepted",
            summary=payload.get("summary") or "",
            payload_json=redact(payload),
            created_at=utcnow(),
        )
    )
    task.status = status
    task.updated_at = utcnow()
    add_event(
        session,
        run,
        "result_committed",
        "import",
        {"task_id": task.id, "payload_hash": payload_hash},
    )
    refresh_run_status(session, run)
    body = {
        "status": "accepted",
        "committed": True,
        "duplicate": False,
        "task": public_task(task),
        "idempotent": False,
    }
    _remember_idempotency(session, idempotency_key, payload_hash, body)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        winner = session.scalars(
            select(TaskResultRow).where(TaskResultRow.task_id == task.id, TaskResultRow.status == "accepted")
        ).first()
        if winner is not None and winner.payload_hash == payload_hash:
            return {"status": "duplicate", "committed": False, "duplicate": True, "task": public_task(task)}
        raise ConflictError("A different result was already committed for this task.", resource=task.id)
    return body


def _remember_idempotency(session, key, payload_hash, body) -> None:
    if not key:
        return
    session.add(
        IdempotencyRow(
            key=key,
            request_hash=payload_hash,
            response_json=body,
            status_code=200,
            created_at=utcnow(),
        )
    )


def decode_result_json(raw):
    def distinct(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate result field")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("invalid numeric constant")

    try:
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=distinct, parse_constant=invalid_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise BundleRejected("A valid UTF-8 result JSON object with unique fields is required.") from None
    if not isinstance(result, dict):
        raise BundleRejected("A result object is required.")
    return result


def read_result_zip(data: bytes) -> dict:
    if len(data) > MAX_ARCHIVE:
        raise BundleRejected("Archive is too large.", "bundle_too_large")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise BundleRejected("The upload is not a zip archive.") from exc
    total = 0
    for info in archive.infolist():
        name = info.filename
        parts = Path(name).parts
        if name.startswith("/") or ".." in parts or name.startswith("\\"):
            raise BundleRejected("Archive path is not allowed.", "path_traversal")
        total += max(info.file_size, 0)
        if total > MAX_ARCHIVE:
            raise BundleRejected("Archive expands too far.", "decompression_bomb")
        if Path(name).suffix.lower() in {".exe", ".sh", ".so", ".dll", ".command"}:
            raise BundleRejected("Executable files are not allowed.", "executable_rejected")
    if archive.namelist().count("result.json") != 1:
        raise BundleRejected("The archive must contain one result.json.")
    raw = archive.read("result.json")
    if len(raw) > MAX_UPLOAD:
        raise BundleRejected("result.json is too large.")
    return decode_result_json(raw)


def list_artifacts(session: Session, project_id: str) -> list[dict]:
    get_project(session, project_id)
    rows = session.scalars(select(ArtifactRow).where(ArtifactRow.project_id == project_id)).all()
    return [public_artifact(row) for row in rows]


def get_artifact(session: Session, artifact_id: str) -> ArtifactRow:
    row = session.get(ArtifactRow, artifact_id)
    if row is None:
        raise NotFound("artifact")
    return row


def artifact_bytes(settings: Settings, row: ArtifactRow) -> bytes:
    data = _read(settings, row.storage_key)
    if sha256_bytes(data) != row.content_hash:
        raise AppError(
            "checksum_mismatch",
            "The file bytes do not match the stored checksum.",
            409,
            resource=row.id,
        )
    return data


def preview_artifact(settings: Settings, row: ArtifactRow) -> dict:
    labels = financial_record_labels(row)
    data = io.BytesIO(artifact_bytes(settings, row))
    sheets: list[str] = []
    if row.kind == "report":
        text = extract_docx_text(data)
    elif row.kind == "deck":
        text = extract_pptx_text(data)
    elif row.kind == "workbook":
        from openpyxl import load_workbook

        book = load_workbook(data, read_only=True)
        try:
            sheets = book.sheetnames
        finally:
            book.close()
        text = "\n".join(sheets)
    elif row.mime == "application/pdf":
        from pypdf import PdfReader

        text = "\n".join(page.extract_text() or "" for page in PdfReader(data).pages)
    else:
        text = data.read(4000).decode("utf-8", errors="replace")
    return {
        "artifact": public_artifact(row),
        "preview_kind": "pdf" if row.pdf_preview_status == "passed" else "text_extract",
        "pdf_rendered": row.pdf_preview_status == "passed",
        "pdf_path": f"/api/artifacts/{row.id}/preview/pdf" if row.pdf_preview_status == "passed" else None,
        "pdf_preview_status": row.pdf_preview_status,
        "recalculation_status": row.recalculation_status,
        "formula_inspection_status": row.formula_inspection_status,
        "sheets": sheets,
        "text": text[:5000],
        "converter": converter_capability(),
        **labels,
    }


def get_preview_pdf(session: Session, row: ArtifactRow) -> ArtifactRow:
    if row.kind not in {"report", "deck"} or row.pdf_preview_status != "passed":
        raise NotFound("PDF preview")
    preview = session.scalars(
        select(ArtifactRow).where(
            ArtifactRow.project_id == row.project_id,
            ArtifactRow.storage_key == str(Path(row.storage_key).with_suffix(".pdf")),
            ArtifactRow.kind == f"{row.kind}_preview",
        )
    ).one_or_none()
    if preview is None:
        raise NotFound("PDF preview")
    return preview


def resolve_finding(session: Session, finding_id: str, payload: dict) -> dict:
    finding = session.get(FindingRow, finding_id)
    if finding is None:
        raise NotFound("finding")
    if not payload.get("actor") or not payload.get("reason"):
        raise AppError("resolution_incomplete", "A resolution needs an actor and a reason.", 422)
    finding.status = "resolved"
    finding.resolution = payload.get("resolution") or "noted"
    finding.resolved_by = payload["actor"]
    finding.resolved_reason = payload["reason"]
    finding.resolved_at = utcnow()
    return public_finding(finding)


def public_finding(row: FindingRow) -> dict:
    labels = presented_flag(
        project_labels(row.data_class, row.fictional),
        getattr(row, "presented_as_research", False),
    )
    return {
        "id": row.id,
        "project_id": row.project_id,
        "run_id": row.run_id,
        "severity": row.severity,
        "explanation": row.explanation,
        "reproduction": row.reproduction,
        "responsible_role": row.responsible_role,
        "status": row.status,
        "affected_version": row.affected_version,
        "resolution": row.resolution,
        "resolved_by": row.resolved_by,
        "resolved_reason": row.resolved_reason,
        "created_at": row.created_at,
        "resolved_at": row.resolved_at,
        **labels,
    }


def list_findings(session: Session, project_id: str) -> list[dict]:
    get_project(session, project_id)
    rows = session.scalars(select(FindingRow).where(FindingRow.project_id == project_id)).all()
    return [public_finding(row) for row in rows]


def history(session: Session, project_id: str | None) -> dict:
    runs = select(RunRow).order_by(RunRow.created_at.desc())
    decisions = select(DecisionRow).order_by(DecisionRow.created_at.desc())
    if project_id:
        runs = runs.where(RunRow.project_id == project_id)
        decisions = decisions.where(DecisionRow.project_id == project_id)
    return {
        "runs": [public_run(session, row) for row in session.scalars(runs.limit(50)).all()],
        "decisions": [
            {
                "id": row.id,
                "project_id": row.project_id,
                "run_id": row.run_id,
                "title": row.title,
                "chosen_path": row.chosen_path,
                "reasoning": row.reasoning,
                "actor": row.actor,
                "created_at": row.created_at,
                **project_labels(row.data_class, row.fictional),
            }
            for row in session.scalars(decisions.limit(50)).all()
        ],
    }


def search_records(session: Session, query: str) -> dict:
    from venturelab.services.project_sources import search_claims, search_titles

    query = query.strip()
    result = {"query": query, "projects": [], "runs": [], "claims": [], "sources": []}
    if not query:
        return result
    projects = session.scalars(
        select(ProjectRow)
        .where(
            ProjectRow.name.icontains(query, autoescape=True)
            | ProjectRow.id.icontains(query, autoescape=True)
        )
        .order_by(ProjectRow.name, ProjectRow.id)
        .limit(20)
    )
    result["projects"] = [public_project(row) for row in projects]
    runs = session.execute(
        select(RunRow.id, RunRow.project_id, RunRow.title)
        .where(RunRow.title.icontains(query, autoescape=True) | RunRow.id.icontains(query, autoescape=True))
        .order_by(RunRow.created_at.desc(), RunRow.id)
        .limit(20)
    ).mappings()
    result["runs"] = [dict(row) for row in runs]
    result["claims"] = search_claims(session, query)
    result["sources"] = search_titles(session, query)
    records = [*result["runs"], *result["claims"], *result["sources"]]
    project_ids = {record["project_id"] for record in records}
    names = dict(
        session.execute(select(ProjectRow.id, ProjectRow.name).where(ProjectRow.id.in_(project_ids))).all()
    )
    for record in records:
        record["project_name"] = _scrub(names[record["project_id"]])
    return result


def get_preferences(session: Session) -> dict:
    rows = session.scalars(select(PreferenceRow)).all()
    stored = {row.key: row.value_json for row in rows}
    return {
        "theme": stored.get("theme", {"value": "system"}),
        "sidebar_collapsed": stored.get("sidebar_collapsed", {"value": False}),
        "pinned_project_ids": stored.get("pinned_project_ids", {"value": []}),
    }


def update_preferences(session: Session, payload: dict) -> dict:
    for key, value in payload.items():
        if key not in {"theme", "sidebar_collapsed", "pinned_project_ids"}:
            continue
        existing = session.get(PreferenceRow, key)
        wrapped = value if isinstance(value, dict) else {"value": value}
        if existing is None:
            session.add(PreferenceRow(key=key, value_json=wrapped, updated_at=utcnow()))
        else:
            existing.value_json = wrapped
            existing.updated_at = utcnow()
    session.flush()
    return get_preferences(session)


def import_signals(session: Session, project_id: str, signals: list[dict]) -> dict:
    project = get_project(session, project_id)
    labels = project_labels(project.data_class, project.fictional)
    created = 0
    existing = 0
    for item in signals:
        from venturelab.appkit.rules import reject_interview_classification

        reject_interview_classification(item["classification"])
        if item.get("fictional") or labels["fictional"]:
            item_labels = project_labels("fixture", True)
        elif item.get("data_class") == "external":
            item_labels = {"data_class": "external", "demo_label": None, "fictional": False}
        else:
            item_labels = project_labels("user", False)
        found = session.scalars(
            select(SignalRow).where(
                SignalRow.project_id == project.id,
                SignalRow.independent_origin_id == item["independent_origin_id"],
            )
        ).first()
        if found is not None:
            existing += 1
            continue
        session.add(
            SignalRow(
                id=new_id("sig"),
                project_id=project.id,
                platform=item["platform"],
                permalink=item["permalink"],
                author=item.get("author") or "",
                classification=item["classification"],
                independent_origin_id=item["independent_origin_id"],
                excerpt=item["excerpt"],
                payload_json=item,
                created_at=utcnow(),
                **item_labels,
            )
        )
        session.flush()
        created += 1
    origins = session.scalars(
        select(SignalRow.independent_origin_id).where(SignalRow.project_id == project.id)
    ).all()
    from venturelab.appkit.rules import independent_origin_count

    return {
        "created": created,
        "duplicates": existing,
        "independent_origin_count": independent_origin_count(
            list(origins) + [item["independent_origin_id"] for item in signals]
        ),
    }


def list_signals(session: Session, project_id: str) -> list[dict]:
    from venturelab.services.project_sources import signal_views

    project = get_project(session, project_id)
    canonical, owned = signal_views(session, project)
    rows = session.scalars(select(SignalRow).where(SignalRow.project_id == project_id)).all()
    return canonical + [
        {
            "id": row.id,
            "platform": row.platform,
            "permalink": row.permalink,
            "author": row.author,
            "classification": row.classification,
            "independent_origin_id": row.independent_origin_id,
            "excerpt": row.excerpt,
            "created_at": row.created_at,
            **project_labels(row.data_class, row.fictional),
        }
        for row in rows
        if row.permalink not in owned
    ]


def list_relationships(session: Session, project_id: str) -> dict:
    get_project(session, project_id)
    orgs = session.scalars(select(OrganisationRow).where(OrganisationRow.project_id == project_id)).all()
    rels = session.scalars(select(RelationshipRow).where(RelationshipRow.project_id == project_id)).all()
    return {
        "organisations": [
            {
                "id": row.id,
                "name": row.name,
                "org_type": row.org_type,
                **project_labels(row.data_class, row.fictional),
            }
            for row in orgs
        ],
        "relationships": [
            {
                "id": row.id,
                "from_id": row.from_id,
                "to_id": row.to_id,
                "relationship_type": row.relationship_type,
                "source_id": row.source_id,
                "note": row.note,
                **project_labels(row.data_class, row.fictional),
            }
            for row in rels
        ],
    }


def retry_task(session: Session, task_id: str) -> dict:
    if run_id := project_runtime.from_task(session, task_id):
        return project_runtime.command(session, run_id, "retry", task_id)
    task = session.get(TaskRow, task_id)
    if task is None:
        raise NotFound("task")
    if task.status != "failed":
        raise ConflictError("Only a failed task can be retried.", resource=task_id)
    task.status = "queued"
    task.updated_at = utcnow()
    session.add(
        JobRow(
            id=new_id("job"),
            kind="execute_task",
            payload_json={"task_id": task.id},
            status="queued",
            run_id=task.run_id,
            task_id=task.id,
            lease_owner=None,
            lease_expires_at=None,
            attempts=0,
            last_error=None,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
    )
    run = get_run(session, task.run_id)
    run.status = "queued"
    add_event(session, run, "task_retried", "user", {"task_id": task.id})
    return {"status": "queued", "task_id": task.id}


def pause_run(session: Session, run_id: str) -> dict:
    run = get_run(session, run_id)
    if run.runtime == project_runtime.RUNTIME:
        return project_runtime.command(session, run_id, "pause")
    run.status = "paused"
    add_event(session, run, "pause_requested", "user", {"remote_pause_supported": False})
    return {
        "status": "paused",
        "remote_pause_supported": False,
        "note": "Local scheduling paused. This does not prove a remote bot has paused.",
    }


def resume_run(session: Session, run_id: str) -> dict:
    run = get_run(session, run_id)
    if run.runtime == project_runtime.RUNTIME:
        return project_runtime.command(session, run_id, "resume")
    refresh_run_status(session, run)
    if run.status == "paused":
        run.status = "queued"
    add_event(session, run, "resume_requested", "user", {})
    return {"status": run.status}


def cancel_run(session: Session, run_id: str) -> dict:
    from venturelab.storage.orm import JobRow

    run = get_run(session, run_id)
    if run.runtime == project_runtime.RUNTIME:
        return project_runtime.command(session, run_id, "cancel")
    tasks = list(session.scalars(select(TaskRow).where(TaskRow.run_id == run.id)).all())
    remote = any(task.dispatch_state == "dispatched" for task in tasks)
    if remote:
        run.status = "cancel_requested"
        add_event(session, run, "cancel_requested", "user", {"remote_cancel_supported": False})
        return {
            "status": "cancel_requested",
            "remote_cancel_supported": False,
            "remote_cancelled": False,
        }
    for task in tasks:
        if task.status in {"queued", "waiting_native", "running"}:
            task.status = "cancelled"
    for job in session.scalars(
        select(JobRow).where(JobRow.run_id == run.id, JobRow.status == "queued")
    ).all():
        job.status = "cancelled"
    run.status = "cancelled"
    run.finished_at = utcnow()
    add_event(
        session,
        run,
        "cancelled",
        "user",
        {"remote_cancel_supported": False, "remote_cancelled": False},
    )
    return {"status": "cancelled", "remote_cancel_supported": False, "remote_cancelled": False}
