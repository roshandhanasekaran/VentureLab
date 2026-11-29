"""Bind authenticated project records and the canonical workflow on one SQLite connection."""

import json
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256

from sqlalchemy import select

from venturelab.appkit.inputs import validated_finance_assumptions
from venturelab.contracts import Limits, TaskEnvelope
from venturelab.errors import AppError, ConflictError, NotFound, PaidApiDisabled
from venturelab.handoff import canonical_json, native_manifest
from venturelab.providers.ledger import ticks_to_usd
from venturelab.skill_tools import STAGE_SKILLS, fixture_skill_inputs, local_limits, skill_grants
from venturelab.skill_tools.gates import GATE_VERSION, gate_implementation_pin
from venturelab.skills import SkillRegistry
from venturelab.storage.orm import AssumptionRow, RunRow
from venturelab.util import new_id, utcnow
from venturelab.workflow import Conflict, Workflow
from venturelab.workflow.planner import PROFILES

RUNTIME = "workflow-v1"


def digest(value):
    return sha256(canonical_json(value)).hexdigest()


@contextmanager
def transaction(session, *, write=False):
    """SQLAlchemy owns commit and rollback. Core readers share its exact SQLite snapshot."""
    connection = session.connection()
    db = connection.connection.driver_connection
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    with Workflow.in_transaction(connection.engine.url.database, db) as engine:
        yield db, engine


def from_task(session, task_id):
    row = (
        session.connection()
        .exec_driver_sql(
            "SELECT t.run_id FROM wf_tasks t JOIN runs a ON a.id=t.run_id WHERE a.runtime=? AND t.task_id=?",
            (RUNTIME, task_id),
        )
        .first()
    )
    return row[0] if row else None


def load_plan(db, run_id):
    row = db.execute("SELECT plan FROM app_workflow_plans WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        raise NotFound("project workflow plan")
    return json.loads(row[0])


def run_labels(plan):
    """Read immutable plans predating financial input labels without changing their digest."""
    from .operations import project_labels

    labels = plan["labels"]
    assumption = plan.get("assumption") or {}
    return project_labels(
        labels["data_class"],
        labels["fictional"]
        or assumption.get("fictional", False)
        or assumption.get("customer", {}).get("fictional", False)
        or assumption.get("vendor", {}).get("fictional", False),
    )


def admit(session, settings, project_id, payload, key=None):
    from . import operations as ops

    mode = payload.get("mode") or settings.execution_mode
    if mode == "api":
        if not settings.paid_api_enabled:
            raise PaidApiDisabled()
        from venturelab.worker.api_mode import api_capability

        cap = api_capability(settings)
        if not cap["enabled"]:
            raise AppError(cap["code"], cap["reason"], 409)
    if mode == "native_webhook":
        from venturelab.worker.native_routine import capability

        configured = capability(settings)
        if not configured["enabled"]:
            raise AppError("webhook_not_configured", configured["reason"], 409)
    if mode not in {"fixture", "assisted", "api", "native_webhook"}:
        raise ConflictError("This execution mode has no verified return route.")
    name = payload.get("workflow") or "example"
    if name not in PROFILES or (name == "branch-test" and mode != "fixture"):
        raise AppError("unknown_workflow", "Unsupported workflow for this mode.", 422)
    if key is not None and (not key.strip() or len(key) > 200):
        raise AppError("invalid_key", "Supply an idempotency key of 1–200 characters.", 422)
    scoped_key = digest(["admit", project_id, key]) if key else None
    request_hash = digest(
        {"project": project_id, "mode": mode, "workflow": name, "title": payload.get("title") or name}
    )
    with transaction(session, write=True) as (db, engine):
        project = ops.get_project(session, project_id)
        if scoped_key is not None:
            old = db.execute(
                "SELECT run_id,request_hash FROM app_workflow_plans WHERE request_key=?", (scoped_key,)
            ).fetchone()
            if old:
                if old["request_hash"] != request_hash:
                    raise ConflictError("This admission key already identifies a different request.")
                return public_run(session, session.get(RunRow, old["run_id"]))
        from .project_sources import catalog

        registry = SkillRegistry.load()
        assumption = session.scalars(
            select(AssumptionRow)
            .where(AssumptionRow.project_id == project_id)
            .order_by(AssumptionRow.version.desc(), AssumptionRow.created_at.desc())
            .limit(1)
        ).first()
        if mode == "fixture" and name != "branch-test" and assumption is None:
            raise AppError(
                "missing_input", "Create the project's financial assumptions before this fixture run.", 422
            )
        pinned_assumption = ops.public_assumption(assumption) if assumption else None
        if pinned_assumption and name != "branch-test":
            validated_finance_assumptions(pinned_assumption["customer"], pinned_assumption["vendor"])
        labels = ops.project_labels(
            project.data_class,
            mode == "fixture"
            or project.fictional
            or (pinned_assumption is not None and pinned_assumption["fictional"]),
        )
        plan = {
            "profile": PROFILES[name],
            "project": ops.public_project(project),
            "assumption": pinned_assumption,
            "skills": {p.skill_id: asdict(p) for p in registry.pins},
            "stage_skills": STAGE_SKILLS,
            "gate_version": GATE_VERSION,
            "gate_pin": gate_implementation_pin(),
            "mode": mode,
            "limits": local_limits().model_dump()
            if mode == "fixture"
            else Limits(max_opened_pages=0, max_model_calls=0, max_seconds=60).model_dump(),
            "sources": [
                {"source_id": r.source_id, "version": r.version, "title": r.title, "sha256": r.content_hash}
                for r in catalog(session, project_id)
            ],
            "labels": labels,
        }
        run_id, now = new_id("run"), utcnow()
        if mode == "native_webhook":
            plan["native_routine_url_sha256"] = settings.grok_routine_verified_url_sha256
        if mode in ("assisted", "native_webhook"):
            from .project_sources import native_inputs

            try:
                authorized, extracts = native_inputs(session, project)
                manifest = native_manifest(authorized, extracts, skill_pins=registry.pins)
            except ValueError as exc:
                raise ConflictError(str(exc)) from None
            plan["source_pins"] = [[f["source_id"], f["version"], f["locator"]] for f in manifest["files"]]
            root = digest(manifest)
        elif mode == "api":
            from venturelab.worker.api_mode import admit_project_api, api_source_pins

            plan["source_pins"] = api_source_pins(session, project)
            plan["limits"] = Limits(max_opened_pages=0, max_model_calls=1, max_seconds=60).model_dump()
            root = admit_project_api(engine, settings, project_id, run_id, plan)
        else:
            plan["fixture_inputs_hash"] = digest(fixture_skill_inputs())
            root = digest(plan)
        row = RunRow(
            id=run_id,
            project_id=project_id,
            parent_run_id=None,
            mode=mode,
            workflow=name,
            workflow_version=PROFILES[name],
            config_hash=root,
            status="queued",
            runtime=RUNTIME,
            title=payload.get("title") or name,
            assumption_version_id=assumption.id if assumption else None,
            event_seq=0,
            summary="",
            created_at=now,
            updated_at=now,
            **labels,
        )
        session.add(row)
        session.flush()
        if mode != "api":
            engine.admit(
                project_id,
                run_id,
                root,
                mode,
                profile=PROFILES[name],
                max_parallel=settings.max_concurrent_tasks,
                max_reviews=settings.max_review_rounds,
            )
        db.execute(
            "INSERT INTO app_workflow_plans VALUES(?,?,?,?)",
            (run_id, canonical_json(plan).decode(), scoped_key, request_hash),
        )
        if mode in ("assisted", "native_webhook"):
            # The first task has no dependencies. Persist a repeatable export identity at admission.
            lease = engine.claim(run_id, "assisted-coordinator")
            engine.handoff(lease)
        body = public_run(session, row)
    session.commit()
    return body


def task_view(plan, run_id, task, deps):
    stage = task["stage"]
    pin = plan["skills"].get("venturelab-" + plan["stage_skills"].get(stage, ""))
    return {
        "id": task["task_id"],
        "run_id": run_id,
        "project_id": plan["project"]["id"],
        "stage": stage,
        "skill": pin["skill_id"] if pin else stage,
        "skill_version": pin["version"] if pin else "1",
        "role": pin["role"] if pin else "director",
        "objective": f"Complete the {stage.replace('_', ' ')} stage.",
        "dependencies": deps,
        "input_manifest_hash": task["input_hash"],
        "limits": plan["limits"],
        "allowed_tools": skill_grants(pin["skill_id"]) if pin and plan["mode"] == "fixture" else [],
        "status": task["status"],
        "replaced_by": task["replaced_by"],
        "round": task["round"],
        "question": task["question"],
        "dispatch_state": task["status"]
        if task["status"] in ("waiting_native", "dispatch_unknown")
        else "none",
        "schema_version": 1,
        "presented_as_research": False,
        **run_labels(plan),
    }


def envelope(view):
    return TaskEnvelope(
        schema_version=1,
        project_id=view["project_id"],
        run_id=view["run_id"],
        task_id=view["id"],
        input_manifest_hash=view["input_manifest_hash"],
        role=view["role"],
        skill=view["skill"],
        skill_version=view["skill_version"],
        objective=view["objective"],
        dependencies=view["dependencies"],
        allowed_tools=view["allowed_tools"],
        limits=view["limits"],
        required_outputs=["structured findings"],
        success_conditions=["Identify source support or surface unresolved assumptions."],
        status=view["status"],
    )


def public_run(session, row, *, cost_ledger=None):
    with transaction(session) as (db, engine):
        plan = load_plan(db, row.id)
        snapshot = engine.snapshot(row.id)
        edges = {}
        for child, parent in db.execute(
            "SELECT child,parent FROM wf_edges JOIN wf_tasks ON child=task_id WHERE run_id=? ORDER BY child,parent",
            (row.id,),
        ):
            edges.setdefault(child, []).append(parent)
        tasks = [task_view(plan, row.id, t, edges.get(t["task_id"], [])) for t in snapshot["tasks"]]
        latest = db.execute(
            "SELECT at FROM wf_events WHERE run_id=? AND seq=?", (row.id, snapshot["sequence"])
        ).fetchone()[0]
        updated = datetime.fromtimestamp(latest, UTC).isoformat()
        control = engine._run(db, row.id)["control"]
        policy = {"control": control, "profile": plan["profile"]}
        submissions = {}
        if row.mode == "native_webhook":
            from venturelab.worker.native_routine import submission_states

            submissions = submission_states(db, row.id)
        for projected, canonical in zip(tasks, snapshot["tasks"], strict=True):
            projected["can_retry"] = engine.can_retry(policy, canonical)
            projected["can_dispatch"] = False
            if row.mode == "native_webhook" and canonical["status"] in ("dispatch_unknown", "waiting_native"):
                actual = submissions.get(canonical["task_id"])
                projected["dispatch_state"] = actual or "ready"
                projected["can_dispatch"] = control == "active" and actual is None
        actions = (
            []
            if snapshot["status"] in ("succeeded", "cancelled")
            else {"active": ["pause", "cancel"], "paused": ["resume", "cancel"]}.get(control, [])
        )
        billing = {}
        if cost_ledger is not None and row.mode == "api":
            with cost_ledger.in_transaction(db) as ledger:
                amounts = ledger.summary(run_id=row.id)
            billing["api_cost"] = {
                "known_usd": ticks_to_usd(amounts["known_ticks"]),
                "reserved_usd": ticks_to_usd(amounts["held_ticks"]),
                "uncertain_requests": amounts["uncertain_requests"],
            }
        return {
            **billing,
            "id": row.id,
            "project_id": row.project_id,
            "parent_run_id": row.parent_run_id,
            "mode": row.mode,
            "workflow": row.workflow,
            "workflow_version": row.workflow_version,
            "config_hash": row.config_hash,
            "available_actions": actions,
            "runtime": RUNTIME,
            "status": snapshot["status"],
            "title": row.title,
            "summary": row.summary,
            "assumption_version_id": row.assumption_version_id,
            "event_seq": snapshot["sequence"],
            "created_at": row.created_at,
            "updated_at": updated,
            "finished_at": updated if snapshot["status"] in ("succeeded", "cancelled") else None,
            "tasks": tasks,
            "core_snapshot": snapshot,
            "presented_as_research": False,
            **run_labels(plan),
        }


def events(session, row, after_seq, limit):
    with transaction(session) as (_, engine):
        sequence = engine.snapshot(row.id)["sequence"]
        if after_seq < 0 or after_seq > sequence:
            raise AppError("cursor_resync", "Cursor is outside this run's history. Reload the snapshot.", 409)
        records = engine.events(row.id, after_seq, limit)
        return {
            "run_id": row.id,
            "current_seq": sequence,
            "events": [
                {
                    "id": f"{row.id}.{e['seq']}",
                    "seq": e["seq"],
                    "actor": e["actor"],
                    "event_type": e["kind"],
                    "payload": {"task_id": e["task_id"]},
                    "created_at": datetime.fromtimestamp(e["at"], UTC).isoformat(),
                }
                for e in records
            ],
            "core_events": records,
            "core_event_source": "workflow.Workflow.events",
        }


def command(session, run_id, action, task_id=None):
    with transaction(session, write=True) as (_, engine):
        try:
            if action == "retry":
                replacement = engine.retry(run_id, task_id)
                response = {"status": "queued", "task_id": replacement, "replaces": task_id}
            else:
                engine.control(run_id, action)
                response = {
                    "status": engine.snapshot(run_id)["status"],
                    "remote_pause_supported": False,
                    "remote_cancel_supported": False,
                    "remote_cancelled": False,
                }
        except Conflict as exc:
            raise ConflictError(str(exc)) from None
    session.commit()
    return response
