"""Permission-checked native exports and fenced receipts for canonical project runs."""

import io
import zipfile
from dataclasses import asdict

from pydantic import BaseModel, ConfigDict, Field

from venturelab.contracts import SourceRef, TaskResult
from venturelab.errors import AppError, ConflictError, FixtureResearchRejected
from venturelab.handoff import canonical_json, export_native_task
from venturelab.native_results import StaleResult, import_native_result
from venturelab.skills import SkillRegistry
from venturelab.storage.orm import ProjectRow, RunRow
from venturelab.util import utcnow
from venturelab.workflow import Conflict, Workflow

from . import project_runtime as rt


class ImportedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assertion: str = Field(min_length=1, max_length=8192)
    provenance_kind: str = Field(pattern="^(observed|assumed|inferred|calculated)$")
    support_status: str = Field(default="unreviewed", pattern="^unreviewed$")
    citations: list[SourceRef] = Field(default_factory=list, max_length=32)
    source_ids: list[str] = Field(default_factory=list, max_length=32)


def export(session, settings, run_id, task_id, *, for_dispatch=False):
    from .project_sources import native_inputs

    with rt.transaction(session) as (db, engine):
        run = session.get(RunRow, run_id)
        record = engine._task(db, run_id, task_id)
        required = ("native_webhook", "dispatch_unknown") if for_dispatch else ("assisted", "waiting_native")
        if (run.mode, record["status"]) != required or not record["dispatch_id"]:
            raise ConflictError("Only a waiting assisted handoff can be exported.")
        if engine._run(db, run_id)["control"] != "active":
            raise ConflictError("Resume this run before exporting a handoff.")
        plan = rt.load_plan(db, run_id)
        registry = SkillRegistry.load()
        if plan["skills"] != {p.skill_id: asdict(p) for p in registry.pins}:
            raise ConflictError("The pinned skill package is unavailable.")
        try:
            project, extracts = native_inputs(
                session, session.get(ProjectRow, run.project_id), pins=plan["source_pins"]
            )
            task = rt.envelope(next(t for t in rt.public_run(session, run)["tasks"] if t["id"] == task_id))
            payload = export_native_task(
                task,
                project,
                extracts,
                workflow_manifest=engine.input_manifest(run_id, task_id),
                allowed_tools=set(),
                limits=task.limits,
                skill_pins=registry.pins,
                registry=registry,
            )
        except ValueError as exc:
            raise ConflictError(str(exc)) from None
        buf = io.BytesIO(payload)
        with zipfile.ZipFile(buf, mode="a") as archive:
            archive.writestr(
                zipfile.ZipInfo("classification.json"),
                canonical_json({**rt.run_labels(plan), "presented_as_research": False}),
            )
            for f in archive.namelist():
                text = archive.read(f)
                if any(secret.encode() in text for secret in settings.secret_values() if secret):
                    raise ConflictError("The handoff contains a configured credential.")
        return buf.getvalue(), rt.run_labels(plan)


def receive(session, settings, run_id, task_id, payload, decision=None):
    with rt.transaction(session) as (db, engine):
        run = session.get(RunRow, run_id)
        if run.mode not in ("assisted", "native_webhook"):
            raise ConflictError("This task has no native dispatch.")
        row = engine._task(db, run_id, task_id)
        dispatch = row["dispatch_id"]
        if run.mode == "native_webhook":
            from venturelab.worker.native_routine import has_submission

            if not has_submission(db, run_id, task_id, dispatch):
                raise ConflictError("No granted webhook submission for this task.")
        if not dispatch:
            raise ConflictError("This task has not been dispatched.")
        project_id = run.project_id
        assumption_id = run.assumption_version_id
        stale = bool(
            assumption_id
            and db.execute(
                """SELECT 1 FROM assumptions a JOIN assumptions b ON b.family_id=a.family_id
                AND b.project_id=a.project_id AND b.version>a.version WHERE a.id=? LIMIT 1""",
                (assumption_id,),
            ).fetchone()
        )
        plan = rt.load_plan(db, run_id)
        labels = rt.run_labels(plan)
        pinned = {tuple(pin) for pin in plan["source_pins"]}
    # Release the inspector's read snapshot before the native service opens its own transaction.
    session.commit()
    if not isinstance(payload, dict):
        raise AppError("invalid_result", "A result object is required.", 422)
    if len(canonical_json(payload)) > 256 * 1024:
        raise AppError("too_large", "Native result exceeds 256 KiB.", 413)
    wire = dict(payload)
    classification = wire.pop("data_class", None)
    fixture = wire.pop("fictional", False) or classification == "fixture" or labels["fictional"]
    if wire.pop("presented_as_research", False):
        raise (
            FixtureResearchRejected()
            if fixture
            else AppError("review_required", "Import requires independent evidence review.", 422)
        )
    claims = wire.pop("claims", [])
    try:
        if not isinstance(claims, list) or len(claims) > 128:
            raise ValueError("invalid claims")
        assertions = [ImportedClaim.model_validate(item) for item in claims]
        new_claims = {
            "clm_" + rt.digest([run_id, task_id, i, c.model_dump()])[:32]: c for i, c in enumerate(assertions)
        }
        requested = list(wire.get("claim_ids", []))
        wire["claim_ids"] = list(dict.fromkeys([*requested, *new_claims]))
        result = TaskResult.model_validate(wire)
    except (ValueError, TypeError):
        raise AppError(
            "invalid_result", "Invalid result fields or unsupported claim classification.", 422
        ) from None
    records = {"claims": {k: c.model_dump() for k, c in new_claims.items()}, "fixture": bool(fixture)}

    def save(db, accepted):
        for claim_id, claim in new_claims.items():
            citations = {(ref.source_id, ref.version, ref.locator) for ref in claim.citations}
            for source_id in claim.source_ids:
                matches = {pin for pin in pinned if pin[0] == source_id}
                if len(matches) != 1:
                    raise ValueError("Use an exact admitted source revision and passage locator.")
                citations.update(matches)
            if not citations <= pinned:
                raise ValueError("Claim citation is outside the admitted source passages.")
            db.execute(
                """INSERT INTO claims(id,project_id,run_id,task_id,assertion,provenance_kind,support_status,
                scope,units,caveats,data_class,demo_label,fictional,presented_as_research,created_at)
                VALUES(?,?,?,?,?,?,'unreviewed','','','',?,?,?,0,?)""",
                (
                    claim_id,
                    project_id,
                    run_id,
                    task_id,
                    claim.assertion,
                    claim.provenance_kind,
                    "fixture" if fixture else labels["data_class"],
                    "DEMO / FIXTURE" if fixture else None,
                    bool(fixture),
                    utcnow(),
                ),
            )
            db.executemany(
                "INSERT INTO app_native_claim_refs VALUES(?,?,?,?)",
                [(claim_id, *ref) for ref in sorted(citations)],
            )
        for table, ids in (
            ("claims", accepted.claim_ids),
            ("artifacts", accepted.output_artifact_ids),
            ("findings", accepted.finding_ids),
        ):
            for ref in ids:
                if table == "claims":
                    found = db.execute(
                        "SELECT 1 FROM claims WHERE id=? AND project_id=? AND run_id=? AND task_id=?",
                        (ref, project_id, run_id, task_id),
                    ).fetchone()
                else:
                    # A project-level file or finding alone does not establish that this task produced it.
                    found = False
                if not found:
                    raise ValueError("Unknown output reference for this project and run")

    try:
        stored = import_native_result(
            Workflow(settings.app_db),
            canonical_json(result.model_dump(mode="json")),
            project_id=project_id,
            run_id=run_id,
            task_id=task_id,
            dispatch_id=dispatch,
            decision=decision,
            commit_records=save,
            records_hash=rt.digest(records),
        )
    except StaleResult:
        return {"status": "quarantined", "stale": True, "committed": False}
    except Conflict as exc:
        raise ConflictError(str(exc)) from None
    except ValueError as exc:
        raise AppError("invalid_result", str(exc), 422) from None
    return {
        "status": "accepted",
        "committed": stored,
        "idempotent": not stored,
        "task_id": task_id,
        "stale": stale,
        "assumption_version_id": assumption_id,
    }
