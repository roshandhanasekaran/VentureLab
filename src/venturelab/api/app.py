"""FastAPI application. Paid calls stay off unless settings explicitly enable them."""

from __future__ import annotations

import json
import threading
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from venturelab.appkit.core_bridge import (
    learning_from_skill,
    run_dashboard_graph,
    run_installed_skill,
    skill_catalog,
)
from venturelab.appkit.session import COOKIE, issue_token, token_ok
from venturelab.errors import AppError, OriginRejected, Unauthorized
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.fixture_case import seed_demo
from venturelab.providers.ledger import CostLedger
from venturelab.research.adapters import adapter_by_id, all_capabilities
from venturelab.services import operations as ops
from venturelab.settings import Settings, get_settings
from venturelab.storage.db import make_engine, session_factory, upgrade_database
from venturelab.storage.orm import TaskRow
from venturelab.util import sha256_bytes
from venturelab.worker.api_mode import langgraph_installed
from venturelab.worker.runtime import process_available, worker_loop


class ProjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    objective: str = ""
    geography: str = ""
    reporting_currency: str = "GBP"
    data_class: str = "user"
    fictional: bool = False
    presented_as_research: bool = False


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    objective: str | None = None
    geography: str | None = None
    reporting_currency: str | None = None
    archived: bool | None = None
    presented_as_research: bool | None = None


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = "fixture"
    workflow: str = "example"
    title: str = ""


class AssumptionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    definition: str = "Assumption version"
    rationale: str = ""
    owner: str = "local-user"
    customer: dict
    vendor: dict


class CalculateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assumption_version_id: str | None = None


class SupportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    support_status: str


class ResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor: str
    reason: str
    resolution: str = "noted"


class SignalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str
    permalink: str
    author: str = ""
    classification: str
    independent_origin_id: str
    excerpt: str
    fictional: bool = False


class SignalSearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adapter: str
    query: str
    mode: str = "fixture"


class LearningNoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation: str = ""
    understands: bool = False


class CheckpointIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: str


class PreferenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str | None = None
    sidebar_collapsed: bool | None = None
    pinned_project_ids: list[str] | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.assert_safe_bind()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        upgrade_database(settings)
        CostLedger(settings.app_db)
        from venturelab.workflow.engine import Workflow

        Workflow(settings.app_db)
        engine = make_engine(settings)
        app.state.engine = engine
        app.state.session_factory = session_factory(engine)
        stop = threading.Event()
        thread = None
        if settings.embedded_worker:
            thread = threading.Thread(
                target=worker_loop,
                args=(app.state.session_factory, settings, stop),
                daemon=True,
            )
            thread.start()
        yield
        stop.set()
        if thread is not None:
            thread.join(timeout=2)
        engine.dispose()

    app = FastAPI(title="VentureLab", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings

    @app.middleware("http")
    async def trace_and_protect(request: Request, call_next):
        request.state.trace_id = uuid4().hex[:16]
        if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith("/api"):
            origin = request.headers.get("origin")
            if origin not in settings.cors_origin_list():
                return JSONResponse(
                    _error(
                        request,
                        "origin_rejected",
                        "The request origin is not allowed.",
                        False,
                        None,
                    ),
                    status_code=403,
                )
            if not token_ok(settings, request.cookies.get(COOKIE)):
                return JSONResponse(
                    _error(request, "unauthorized", "A local session is required.", False, None),
                    status_code=401,
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def db(request: Request):
        session = request.app.state.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return JSONResponse(
            _error(request, exc.code, exc.message, exc.retryable, exc.resource),
            status_code=exc.status_code,
        )

    @app.get("/api/health")
    def health(request: Request):
        return {
            "status": "ok",
            "version": "0.1.0",
            "database": "sqlite",
            "migration_revision": _migration_revision(request.app.state.engine),
            "paid_api_enabled": settings.paid_api_enabled,
            "execution_mode": settings.execution_mode,
            "fixture_mode": settings.fixture_mode,
            "bind_host": settings.bind_host,
            "research_live": settings.research_live,
            "converter": "not_run",
            "secrets_present": bool(settings.secret_values()),
        }

    @app.get("/api/session")
    def session_route(request: Request):
        origin = request.headers.get("origin")
        if origin and origin not in settings.cors_origin_list():
            raise OriginRejected()
        response = JSONResponse({"authenticated": True, "bind_host": settings.bind_host})
        response.set_cookie(COOKIE, issue_token(settings), httponly=True, samesite="lax", path="/")
        return response

    @app.get("/api/capabilities")
    def capabilities():
        return {
            "execution_mode": settings.execution_mode,
            "paid_api_enabled": settings.paid_api_enabled,
            "fixture_mode": settings.fixture_mode,
            "demo_label": DEMO_LABEL,
            "research_live": settings.research_live,
            "modes": {
                "assisted": {
                    "enabled": True,
                    "reason": "Export a task bundle and import a result.",
                },
                "webhook": {
                    "enabled": bool(settings.grok_routine_webhook_url),
                    "reason": "GROK_ROUTINE_WEBHOOK_URL is empty."
                    if not settings.grok_routine_webhook_url
                    else "Configured.",
                },
                "api": {
                    "enabled": False,
                    "reason": "Paid API execution is disabled."
                    if not settings.paid_api_enabled
                    else "Scaffold only.",
                },
                "fixture": {
                    "enabled": True,
                    "reason": "Local deterministic fixtures. Labelled DEMO / FIXTURE.",
                },
            },
            "research_adapters": all_capabilities(settings),
            "worker": {
                "queue": "sqlite",
                "embedded": settings.embedded_worker,
                "langgraph_installed": langgraph_installed(),
                "api_calls": "disabled" if not settings.paid_api_enabled else "scaffold",
                "graph_entry": "venturelab.graph_worker.run_graph_fixture",
            },
            "installed_skills": [item["skill_id"] for item in skill_catalog()],
            "native_usage": {
                "meter_connected": False,
                "statement": "No live meter is connected for native Grok subscription usage. This is not zero and it is not an API cost.",
            },
            "budgets": {
                "run_usd": format(settings.api_run_budget_usd, "f"),
                "month_usd": format(settings.api_month_budget_usd, "f"),
            },
        }

    @app.get("/api/projects")
    def projects(
        limit: int = 50,
        cursor: str | None = None,
        q: str | None = None,
        include_archived: bool = False,
        session: Session = Depends(db),
    ):
        return ops.list_projects(
            session,
            limit=min(limit, 100),
            cursor=cursor,
            query=q,
            include_archived=include_archived,
        )

    @app.post("/api/projects", status_code=201)
    def post_project(payload: ProjectIn, session: Session = Depends(db)):
        return ops.public_project(ops.create_project(session, payload.model_dump()))

    @app.get("/api/projects/{project_id}")
    def project_detail(project_id: str, session: Session = Depends(db)):
        project = ops.get_project(session, project_id)
        return {
            "project": ops.public_project(project),
            "sources": ops.list_sources(session, project_id),
            "claims": ops.list_claims(session, project_id),
            "assumptions": ops.list_assumptions(session, project_id),
            "findings": ops.list_findings(session, project_id),
            "artifacts": ops.list_artifacts(session, project_id),
        }

    @app.patch("/api/projects/{project_id}")
    def patch_project(
        project_id: str, payload: ProjectPatch, request: Request, session: Session = Depends(db)
    ):
        return ops.public_project(
            ops.update_project(session, project_id, payload.model_dump(), request.headers.get("if-match"))
        )

    @app.post("/api/projects/{project_id}/documents", status_code=201)
    async def documents(
        project_id: str,
        session: Session = Depends(db),
        upload: UploadFile | None = File(default=None),
        text: str | None = Form(default=None),
        filename: str | None = Form(default=None),
    ):
        if upload is not None:
            content = await upload.read()
            name = upload.filename or "upload.txt"
            return ops.add_document(session, settings, project_id, name, content)
        if text is None:
            raise AppError("empty_document", "Provide a file or text.", 422)
        return ops.add_document(
            session, settings, project_id, filename or "brief.md", text.encode("utf-8"), text=text
        )

    @app.post("/api/projects/{project_id}/documents/text", status_code=201)
    def documents_text(project_id: str, payload: dict, session: Session = Depends(db)):
        text = payload.get("text") or ""
        return ops.add_document(
            session,
            settings,
            project_id,
            payload.get("filename") or "brief.md",
            text.encode("utf-8"),
            text=text,
        )

    @app.get("/api/projects/{project_id}/sources")
    def sources(project_id: str, session: Session = Depends(db)):
        return {"sources": ops.list_sources(session, project_id)}

    @app.get("/api/projects/{project_id}/claims")
    def claims(project_id: str, session: Session = Depends(db)):
        return {"claims": ops.list_claims(session, project_id)}

    @app.post("/api/claims/{claim_id}/support")
    def support(claim_id: str, payload: SupportIn, session: Session = Depends(db)):
        return ops.set_support(session, claim_id, payload.support_status)

    @app.get("/api/projects/{project_id}/assumptions")
    def assumptions(project_id: str, session: Session = Depends(db)):
        return {"assumptions": ops.list_assumptions(session, project_id)}

    @app.post("/api/projects/{project_id}/assumptions", status_code=201)
    def post_assumption(project_id: str, payload: AssumptionIn, session: Session = Depends(db)):
        return ops.public_assumption(ops.create_assumption(session, project_id, payload.model_dump()))

    @app.post("/api/projects/{project_id}/finance/calculate")
    def calculate(project_id: str, payload: CalculateIn, session: Session = Depends(db)):
        return ops.calculate_for_assumption(session, settings, project_id, payload.assumption_version_id)

    @app.post("/api/projects/{project_id}/runs", status_code=202)
    def post_run(project_id: str, payload: RunIn, session: Session = Depends(db)):
        return ops.create_workflow_run(session, settings, project_id, payload.model_dump())

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str, session: Session = Depends(db)):
        return ops.public_run(session, ops.get_run(session, run_id))

    @app.get("/api/runs/{run_id}/events/history")
    def event_history(run_id: str, after_seq: int = 0, session: Session = Depends(db)):
        return ops.list_events(session, run_id, after_seq)

    @app.get("/api/runs/{run_id}/events")
    def events(run_id: str, request: Request, session: Session = Depends(db)):
        raw_cursor = request.headers.get("last-event-id") or "0"
        try:
            after = int(raw_cursor)
        except ValueError as exc:
            raise AppError("invalid_cursor", "Last-Event-ID must be an integer.", 400) from exc
        payload = ops.list_events(session, run_id, after)

        def generate():
            for event in payload["events"]:
                yield f"id: {event['seq']}\ndata: {json.dumps(event)}\n\n"

        return StreamingResponse(generate(), media_type="text/event-stream")

    @app.post("/api/runs/{run_id}/pause")
    def pause(run_id: str, session: Session = Depends(db)):
        return ops.pause_run(session, run_id)

    @app.post("/api/runs/{run_id}/resume")
    def resume(run_id: str, session: Session = Depends(db)):
        return ops.resume_run(session, run_id)

    @app.post("/api/runs/{run_id}/cancel")
    def cancel(run_id: str, session: Session = Depends(db)):
        return ops.cancel_run(session, run_id)

    @app.post("/api/tasks/{task_id}/retry")
    def retry_task(task_id: str, session: Session = Depends(db)):
        return ops.retry_task(session, task_id)

    @app.get("/api/tasks/{task_id}/export")
    def export_task(task_id: str, session: Session = Depends(db)):
        data, labels = ops.export_task_bundle(session, settings, task_id)
        headers = {
            "Content-Disposition": f'attachment; filename="{task_id}.zip"',
            "X-VentureLab-Data-Class": labels["data_class"],
            "X-Content-SHA256": sha256_bytes(data),
        }
        if labels["demo_label"]:
            headers["X-VentureLab-Demo-Label"] = labels["demo_label"]
        return Response(content=data, media_type="application/zip", headers=headers)

    @app.post("/api/tasks/{task_id}/results")
    async def results(task_id: str, request: Request, session: Session = Depends(db)):
        raw = await request.body()
        if raw.startswith(b"PK"):
            payload = ops.read_result_zip(raw)
        else:
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError as exc:
                raise AppError("invalid_json", "The result body is not JSON.", 400) from exc
        return ops.import_result(session, settings, task_id, payload, request.headers.get("idempotency-key"))

    @app.post("/api/tasks/{task_id}/dispatch")
    def dispatch(task_id: str, session: Session = Depends(db)):
        import httpx

        task = session.get(TaskRow, task_id)
        if task is None:
            from venturelab.errors import NotFound

            raise NotFound("task")
        if not settings.grok_routine_webhook_url:
            raise AppError(
                "webhook_not_configured",
                "GROK_ROUTINE_WEBHOOK_URL is empty. Nothing was dispatched and research has not started.",
                409,
                resource=task_id,
            )
        run = ops.get_run(session, task.run_id)
        try:
            response = httpx.post(
                settings.grok_routine_webhook_url,
                headers={"Authorization": f"Bearer {settings.grok_routine_webhook_secret}"},
                json={"task_id": task.id},
                timeout=settings.request_timeout_seconds,
            )
        except httpx.HTTPError:
            task.dispatch_state = "dispatch_unknown"
            task.status = "dispatch_unknown"
            ops.add_event(
                session,
                run,
                "dispatch_unknown",
                "webhook",
                {"task_id": task.id, "research_completed": False},
            )
            return {"dispatch_status": "dispatch_unknown", "research_completed": False}
        if response.status_code == 200:
            task.dispatch_state = "dispatched"
            task.status = "waiting_native"
            ops.add_event(
                session,
                run,
                "dispatch_acknowledged",
                "webhook",
                {"task_id": task.id, "research_completed": False},
            )
            return {"dispatch_status": "dispatched", "research_completed": False}
        task.dispatch_state = "dispatch_unknown"
        task.status = "dispatch_unknown"
        ops.add_event(
            session,
            run,
            "dispatch_unknown",
            "webhook",
            {"task_id": task.id, "research_completed": False},
        )
        return {"dispatch_status": "dispatch_unknown", "research_completed": False}

    @app.post("/api/projects/{project_id}/artifacts")
    def make_artifacts(project_id: str, session: Session = Depends(db)):
        return ops.calculate_for_assumption(session, settings, project_id, None)

    @app.get("/api/artifacts/{artifact_id}")
    def artifact(artifact_id: str, session: Session = Depends(db)):
        return ops.public_artifact(ops.get_artifact(session, artifact_id))

    @app.get("/api/artifacts/{artifact_id}/download")
    def download(artifact_id: str, request: Request, session: Session = Depends(db)):
        if not token_ok(settings, request.cookies.get(COOKIE)):
            raise Unauthorized()
        row = ops.get_artifact(session, artifact_id)
        data = ops.artifact_bytes(settings, row)
        headers = {
            "Content-Disposition": f'attachment; filename="{row.filename}"',
            "X-Content-SHA256": row.content_hash,
            "X-VentureLab-Data-Class": row.data_class,
        }
        if row.demo_label:
            headers["X-VentureLab-Demo-Label"] = row.demo_label
        return Response(content=data, media_type=row.mime, headers=headers)

    @app.get("/api/artifacts/{artifact_id}/preview")
    def preview(artifact_id: str, session: Session = Depends(db)):
        return ops.preview_artifact(settings, ops.get_artifact(session, artifact_id))

    @app.post("/api/findings/{finding_id}/resolve")
    def resolve(finding_id: str, payload: ResolveIn, session: Session = Depends(db)):
        return ops.resolve_finding(session, finding_id, payload.model_dump())

    @app.get("/api/projects/{project_id}/findings")
    def findings(project_id: str, session: Session = Depends(db)):
        return {"findings": ops.list_findings(session, project_id)}

    @app.get("/api/history")
    def history(project_id: str | None = None, session: Session = Depends(db)):
        return ops.history(session, project_id)

    @app.get("/api/costs")
    def costs():
        month = datetime.now(UTC).strftime("%Y-%m")
        summary = CostLedger(settings.app_db).summary(month=month)
        return {
            "month": month,
            "known_ticks": summary["known_ticks"],
            "held_ticks": summary["held_ticks"],
            "uncertain_requests": summary["uncertain_requests"],
            "ticks_per_usd": 10_000_000_000,
            "source": "providers.ledger.CostLedger",
            "native_meter_connected": False,
            "native_usage_statement": (
                "No live meter is connected for native subscription usage. "
                "Unknown native usage is not shown as zero. "
                "known_ticks, held_ticks and uncertain_requests are the provider ledger, in ticks."
            ),
            "paid_api_enabled": settings.paid_api_enabled,
        }

    @app.get("/api/search")
    def search(q: str, session: Session = Depends(db)):
        return ops.search_records(session, q)

    @app.get("/api/preferences")
    def preferences(session: Session = Depends(db)):
        return ops.get_preferences(session)

    @app.patch("/api/preferences")
    def patch_preferences(payload: PreferenceIn, session: Session = Depends(db)):
        return ops.update_preferences(session, payload.model_dump(exclude_none=True))

    @app.post("/api/projects/{project_id}/signals/import")
    def import_signals(project_id: str, payload: list[SignalIn], session: Session = Depends(db)):
        return ops.import_signals(session, project_id, [item.model_dump() for item in payload])

    @app.get("/api/projects/{project_id}/signals")
    def signals(project_id: str, session: Session = Depends(db)):
        return {
            "signals": ops.list_signals(session, project_id),
            "live": settings.research_live,
            "demo_label": DEMO_LABEL,
        }

    @app.post("/api/projects/{project_id}/signals/search")
    def search_signals(project_id: str, payload: SignalSearchIn, session: Session = Depends(db)):
        adapter = adapter_by_id(payload.adapter)
        if payload.mode == "fixture":
            records = adapter.fixture_signals(payload.query)
        elif payload.mode == "live":
            records = adapter.live_search(settings, payload.query)
        else:
            raise AppError("unsupported_mode", "Signal search mode must be fixture or live.", 422)
        stored = ops.import_signals(session, project_id, records)
        return {
            **stored,
            "mode": payload.mode,
            "live": payload.mode == "live",
            "signals": ops.list_signals(session, project_id),
        }

    @app.get("/api/skills")
    def skills():
        return {"skills": skill_catalog()}

    @app.post("/api/skills/{skill_id}/run")
    def run_skill(skill_id: str, payload: dict):
        return run_installed_skill(skill_id, payload)

    @app.post("/api/graph/fixture")
    def graph_fixture():
        return run_dashboard_graph(settings)

    @app.get("/api/learning")
    def learning():
        return learning_from_skill()

    @app.put("/api/learning/{concept}")
    def put_learning(concept: str, payload: LearningNoteIn):
        return learning_from_skill(payload.explanation, concept)

    @app.post("/api/worker/fixture-checkpoint")
    def fixture_checkpoint(payload: CheckpointIn):
        del payload
        return run_dashboard_graph(settings)

    @app.get("/api/projects/{project_id}/relationships")
    def relationships(project_id: str, session: Session = Depends(db)):
        return ops.list_relationships(session, project_id)

    @app.post("/api/providers/{provider_id}/probe")
    def probe(provider_id: str):
        if provider_id == "xai":
            return {
                "provider": "xai",
                "auth_present": bool(settings.xai_api_key),
                "paid_api_enabled": settings.paid_api_enabled,
                "probed_network": False,
                "failure_reason": ""
                if settings.paid_api_enabled and settings.xai_api_key
                else "Paid API is disabled or XAI_API_KEY is empty. No request was sent.",
            }
        capability = adapter_by_id(provider_id).capability(settings)
        capability["probed_network"] = False
        return capability

    @app.post("/api/worker/tick")
    def tick():
        processed = process_available(app.state.session_factory, settings)
        return {"processed": processed, "network": False}

    @app.post("/api/demo/seed")
    def demo(session: Session = Depends(db)):
        result = seed_demo(session, settings)
        return result

    dist = Path("apps/web/dist")
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    else:

        @app.get("/")
        def root():
            return {
                "service": "venturelab",
                "health": "/api/health",
                "dashboard": "run the Vite dev server",
            }

    return app


def _migration_revision(engine) -> str:
    from alembic.runtime.migration import MigrationContext

    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        return context.get_current_revision() or ""


def _error(request: Request, code: str, message: str, retryable: bool, resource: str | None) -> dict:
    return {
        "error_code": code,
        "message": message,
        "retryable": retryable,
        "trace_id": getattr(request.state, "trace_id", ""),
        "resource": resource,
    }


def app_factory() -> FastAPI:
    return create_app()
