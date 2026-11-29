"""Local admission and worker for opt-in text-only, source-granted xAI runs."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
from dataclasses import asdict
from pathlib import Path

from venturelab.contracts import SourceRef
from venturelab.errors import AppError, PaidApiDisabled
from venturelab.graph_worker import admit_api_graph, run_api_graph
from venturelab.handoff import canonical_json
from venturelab.providers import BudgetPolicy, CostLedger, usd_to_ticks
from venturelab.providers.xai import XaiPolicy, XaiResponses
from venturelab.services import project_sources
from venturelab.settings import Settings
from venturelab.storage.db import make_engine, session_factory
from venturelab.storage.orm import ProjectRow
from venturelab.workflow import Workflow


def langgraph_installed() -> bool:
    try:
        return all(
            importlib.util.find_spec(name) is not None
            for name in ("langgraph.graph", "langgraph.checkpoint.sqlite.aio")
        )
    except (ModuleNotFoundError, ImportError, ValueError):
        return False


def _configuration(settings):
    if not settings.paid_api_enabled or min(settings.api_run_budget_usd, settings.api_month_budget_usd) <= 0:
        raise PaidApiDisabled()
    if not settings.xai_api_key.strip():
        raise AppError("api_not_configured", "Supply the server-side xAI API credential.", 409)
    if not langgraph_installed():
        raise AppError(
            "api_extra_not_installed", "Install the api extra with the LangGraph SQLite driver.", 409
        )
    try:
        policy = XaiPolicy.from_settings(settings)
        budget = BudgetPolicy(
            enabled=True,
            run_limit_ticks=usd_to_ticks(settings.api_run_budget_usd),
            month_limit_ticks=usd_to_ticks(settings.api_month_budget_usd),
            max_concurrent=settings.max_concurrent_provider_requests,
            max_calls_per_task=settings.max_model_calls_per_task,
            max_attempts=1,
        )
    except ValueError as exc:
        raise AppError("api_config_invalid", str(exc), 409) from None
    if policy.bound().reservation > min(budget.run_limit_ticks, budget.month_limit_ticks):
        raise AppError(
            "api_budget_insufficient",
            "The verified maximum charge for one call exceeds the configured budget.",
            409,
        )
    return policy, budget


def api_capability(settings: Settings) -> dict:
    """Report local preconditions. This never probes provider credentials or account access."""
    try:
        _configuration(settings)
    except AppError as exc:
        return {"enabled": False, "reason": exc.message, "code": exc.code}
    return {
        "enabled": True,
        "reason": "Text-only xAI configured. Account access has not been probed.",
        "code": "configured",
    }


def api_source_pins(session, project):
    """Freeze only the latest explicitly eligible revisions. Never export project metadata."""
    if "xai_api" not in project_sources.project_grants(project):
        raise AppError("processing_denied", "The project does not grant xAI processing.", 403)
    latest = {source.source_id: source for source in project_sources.catalog(session, project.id)}
    result = []
    for source in latest.values():
        if "xai_api" not in project_sources.version_grants(session, project, source):
            continue
        for chunk in project_sources.passages(session, project, source, "xai_api"):
            result.append(
                dict(**chunk.source.model_dump(), text_sha256=hashlib.sha256(chunk.text.encode()).hexdigest())
            )
    if not result:
        raise AppError(
            "api_source_required",
            "Grant at least one exact source revision with extracted passages for xAI.",
            422,
        )
    return result


def admit_project_api(engine, settings, project_id, run_id, plan) -> str:
    """Participate in the caller's existing project admission transaction. No provider I/O."""
    policy, _ = _configuration(settings)
    if plan.get("mode") != "api" or plan.get("profile") != "commercial-v1" or not plan.get("source_pins"):
        raise AppError(
            "api_plan_invalid",
            "The text-only API needs the commercial workflow and granted source pins.",
            422,
        )
    plan["xai"] = asdict(policy)
    admit_api_graph(
        engine,
        project_id,
        run_id,
        hashlib.sha256(canonical_json(plan)).hexdigest(),
        max_output_tokens=policy.output_tokens,
    )
    with engine._tx(write=False) as db:
        return engine._run(db, run_id)["seed"]


def _pinned_passages(factory, project_id, pins, secrets):
    with factory() as session:
        session.connection().exec_driver_sql("BEGIN")
        project = session.get(ProjectRow, project_id)
        if not project or "xai_api" not in project_sources.project_grants(project):
            raise AppError("processing_denied", "Project permission for xAI is unavailable.", 403)
        approved = []
        for pin in pins:
            ref = SourceRef(source_id=pin["source_id"], version=pin["version"], locator=pin["locator"])
            extract = project_sources.resolve(session, project, ref, "xai_api")
            text = extract.chunk.text
            if hashlib.sha256(text.encode()).hexdigest() != pin["text_sha256"]:
                raise AppError("source_mismatch", "The pinned passage digest changed.", 409)
            record = {"source": ref.model_dump(), "text": text}
            if any(secret and secret in canonical_json(record).decode() for secret in secrets):
                raise AppError(
                    "sensitive_source", "An approved passage contains configured credentials.", 403
                )
            approved.append(record)
        return approved


def run_api_workflow(settings: Settings, run_id: str, *, answer=None, http_transport=None) -> dict:
    """Drive a previously admitted project. Invoke from an ordinary synchronous worker thread."""
    policy, budget = _configuration(settings)
    workflow = Workflow(settings.app_db)
    with workflow._tx(write=False) as db:
        row = db.execute(
            """SELECT p.plan,g.policy,w.project_id FROM app_workflow_plans p
               JOIN graph_policies g ON g.run=p.run_id JOIN wf_runs w ON w.run_id=p.run_id
               WHERE p.run_id=? AND w.mode='api'""",
            (run_id,),
        ).fetchone()
        if row is None:
            raise AppError("api_run_not_admitted", "The project has no admitted xAI graph.", 409)
        plan = json.loads(row["plan"])
        if hashlib.sha256(canonical_json(plan)).hexdigest() != json.loads(row["policy"])["source_hash"]:
            raise AppError("api_plan_changed", "The pinned xAI source plan changed.", 409)
        if plan.get("xai") != asdict(policy):
            raise AppError(
                "api_policy_changed", "The configured xAI model, tariff or bounds differ from admission.", 409
            )
        pins, project_id = plan["source_pins"], row["project_id"]
    ledger = CostLedger(settings.app_db)
    ledger.configure(budget)
    app_engine = make_engine(settings)
    try:
        sessions = session_factory(app_engine)

        def prior_results(task):
            records = []
            for dependency in task.dependencies:
                record = workflow.result(run_id, dependency)
                if record["project_id"] != project_id or record["usage"]["billing_kind"] != "api":
                    raise AppError("api_input_invalid", "A predecessor is outside this API run.", 409)
                records.append(
                    {
                        field: record[field]
                        for field in ("task_id", "status", "summary", "unresolved_questions")
                    }
                )
            return records

        adapter = XaiResponses(
            policy,
            settings.xai_api_key,
            lambda: _pinned_passages(sessions, project_id, pins, settings.secret_values()),
            dependencies=prior_results,
            transport=http_transport,
        )
        return asyncio.run(
            run_api_graph(
                workflow,
                Path(settings.data_root) / "xai-checkpoints.sqlite",
                run_id,
                adapter=adapter,
                ledger=ledger,
                answer=answer,
            )
        )
    finally:
        app_engine.dispose()
