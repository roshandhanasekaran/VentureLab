"""FastAPI application. Paid calls stay off unless settings explicitly enable them."""

from __future__ import annotations

import asyncio
import json
import threading
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from venturelab.api.curriculum import curriculum_router
from venturelab.api.evidence_routes import build_evidence_router
from venturelab.api.search import GlobalSearchResults
from venturelab.api.skill_advice import skill_advice_router
from venturelab.appkit.core_bridge import (
    describe_installed_skill,
    learning_catalog,
    run_dashboard_graph,
    run_installed_skill,
    skill_catalog,
)
from venturelab.appkit.inputs import CustomerAssumptions, VendorAssumptions
from venturelab.appkit.session import COOKIE, issue_token, token_ok
from venturelab.benchmarks.service import benchmark_router
from venturelab.contracts import SourceRef
from venturelab.curriculum.backend import ApiError as CurriculumError
from venturelab.curriculum.store import CurriculumStore
from venturelab.errors import AppError, OriginRejected, Unauthorized
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.fixture_case import seed_demo
from venturelab.providers.ledger import CostLedger
from venturelab.research.adapters import adapter_by_id, all_capabilities
from venturelab.services import operations as ops
from venturelab.settings import Settings, get_settings
from venturelab.spa import WorkbenchFiles
from venturelab.storage.db import make_engine, session_factory, upgrade_database
from venturelab.storage.orm import TaskRow
from venturelab.util import sha256_bytes
from venturelab.worker.api_mode import api_capability, langgraph_installed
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

    mode: str | None = None
    workflow: str = "example"
    title: str = ""


class AssumptionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int | None = Field(default=None, ge=0)
    evidence: list[SourceRef] | None = None
    definition: str = "Assumption version"
    rationale: str = ""
    owner: str = "local-user"
    customer: CustomerAssumptions
    vendor: VendorAssumptions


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


class PreferenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str | None = None
    sidebar_collapsed: bool | None = None
    pinned_project_ids: list[str] | None = None


def create_app(settings: Settings | None = None, *, serve_frontend: bool = True) -> FastAPI:
    settings = settings or get_settings()
    settings.assert_safe_bind()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        upgrade_database(settings)
        app.state.curriculum = CurriculumStore(settings.app_db)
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
        try:
            host = urlsplit("//" + request.headers.get("host", "")).hostname
        except ValueError:
            host = None
        if host not in {"127.0.0.1", "::1", "localhost"}:
            return JSONResponse(
                _error(request, "host_rejected", "Use the local application address.", False, None),
                status_code=403,
            )
        path = request.url.path
        if (
            request.method in {"GET", "HEAD"}
            and path.startswith("/api/")
            and path not in {"/api/session", "/api/health"}
            and not path.startswith("/api/benchmarks/v1/")
            and not token_ok(settings, request.cookies.get(COOKIE))
        ):
            return JSONResponse(
                _error(request, "unauthorized", "Open a local session to access this project.", False, None),
                status_code=401,
            )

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

    app.include_router(curriculum_router(db))

    @app.exception_handler(CurriculumError)
    async def curriculum_error(request: Request, exc: CurriculumError):
        status = {"not_found": 404, "version_conflict": 409, "constraint_conflict": 409}.get(exc.code, 422)
        return JSONResponse(
            _error(request, exc.code, exc.message, exc.retryable, exc.resource), status_code=status
        )

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return JSONResponse(
            _error(request, exc.code, exc.message, exc.retryable, exc.resource),
            status_code=exc.status_code,
        )

    @app.get("/api/health")
    def health(request: Request):
        from venturelab.artifacts.render import converter_capability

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
            "converter": "available" if converter_capability()["libreoffice_binary"] else "unavailable",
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
        from venturelab.worker.native_routine import capability as routine_capability

        paid = api_capability(settings)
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
                "webhook": routine_capability(settings),
                "api": paid,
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
                "api_calls": "configured" if paid["enabled"] else "disabled",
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
            content = await upload.read(8 * 1024 * 1024 + 1)
            name = upload.filename or "upload.txt"
            return ops.accept_project_document(session, settings, project_id, name, content)
        if text is None:
            raise AppError("empty_document", "Provide a file or text.", 422)
        return ops.accept_project_document(
            session,
            settings,
            project_id,
            filename or "brief.md",
            text.encode("utf-8"),
            text=text,
        )

    @app.post("/api/projects/{project_id}/documents/text", status_code=201)
    def documents_text(project_id: str, payload: dict, session: Session = Depends(db)):
        text = payload.get("text") or ""
        return ops.accept_project_document(
            session,
            settings,
            project_id,
            payload.get("filename") or "brief.md",
            text.encode("utf-8"),
            text=text,
            document_id=payload.get("document_id"),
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

    @app.get("/api/projects/{project_id}/revisions/{record_id}/{version}")
    def analytical_revision(
        project_id: str, record_id: str, version: int, request: Request, session: Session = Depends(db)
    ):
        if not token_ok(settings, request.cookies.get(COOKIE)):
            raise Unauthorized()
        ops.get_project(session, project_id)
        return ops.revisions.inspect_revision(session, project_id, record_id, version)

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
    def post_run(project_id: str, payload: RunIn, request: Request, session: Session = Depends(db)):
        return ops.create_workflow_run(
            session, settings, project_id, payload.model_dump(), request.headers.get("idempotency-key")
        )

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str, session: Session = Depends(db)):
        return ops.public_run(session, ops.get_run(session, run_id))

    @app.get("/api/runs/{run_id}/inputs")
    def run_inputs(run_id: str, request: Request, session: Session = Depends(db)):
        if not token_ok(settings, request.cookies.get(COOKIE)):
            raise AppError("unauthorized", "A local session is required for project inputs.", 401)
        run = ops.get_run(session, run_id)
        if run.runtime != ops.project_runtime.RUNTIME:
            return {"available": False, "reason": "This historical run predates frozen project plans."}
        with ops.project_runtime.transaction(session) as (connection, _):
            plan = ops.project_runtime.load_plan(connection, run_id)
            return {
                "available": True,
                **{
                    k: plan.get(k, [])
                    for k in (
                        "project",
                        "assumption",
                        "sources",
                        "source_pins",
                        "gate_version",
                        "gate_pin",
                        "profile",
                        "skills",
                    )
                },
            }

    @app.post("/api/runs/{run_id}/continue")
    def continue_api(run_id: str, body: dict, session: Session = Depends(db)):
        run = ops.get_run(session, run_id)
        if run.runtime != ops.project_runtime.RUNTIME or run.mode != "api":
            raise AppError("unavailable", "Only an API graph can be continued here.", 409)
        answer = body.get("answer")
        if answer is not None:
            if not isinstance(answer, str) or not answer.strip() or len(answer) > 8192:
                raise AppError("invalid_answer", "A nonempty bounded answer is required.", 422)
            tasks = ops.public_run(session, run)["tasks"]
            if not any(
                t["id"] == body.get("task_id") and t["status"] in ("waiting_input", "waiting_commit")
                for t in tasks
            ):
                raise AppError("stale_input", "The referenced task no longer awaits this input.", 409)
        session.commit()
        from venturelab.worker.api_mode import run_api_workflow

        return run_api_workflow(settings, run_id, answer=answer)

    @app.get("/api/runs/{run_id}/events/history")
    def event_history(run_id: str, after_seq: int = 0, session: Session = Depends(db)):
        return ops.list_events(session, run_id, after_seq)

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: str, request: Request, live: bool | None = None, after_seq: int = 0):
        raw_cursor = request.headers.get("last-event-id") or str(after_seq)
        try:
            cursor = int(raw_cursor)
        except ValueError as exc:
            raise AppError("invalid_cursor", "Last-Event-ID must be an integer.", 400) from exc
        streaming = "text/event-stream" in request.headers.get("accept", "") if live is None else live

        def page(after):
            with request.app.state.session_factory() as session:
                return ops.list_events(session, run_id, after)

        first = await asyncio.to_thread(page, cursor)

        async def generate():
            after, batch = cursor, first
            while True:
                for event in batch["events"]:
                    after = event["seq"]
                    yield f"id: {after}\ndata: {json.dumps(event)}\n\n"
                if after >= batch["current_seq"]:
                    if not streaming or await request.is_disconnected():
                        return
                    yield ": heartbeat\n\n"
                    await asyncio.sleep(2)
                batch = await asyncio.to_thread(page, after)

        return StreamingResponse(
            generate(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/api/tasks/{task_id}/result")
    def task_result(task_id: str, session: Session = Depends(db)):
        from venturelab.errors import NotFound

        if run_id := ops.project_runtime.from_task(session, task_id):
            with ops.project_runtime.transaction(session) as (connection, engine):
                try:
                    result = engine.result(run_id, task_id)
                except KeyError:
                    raise NotFound("accepted task result") from None
                saved = connection.execute(
                    "SELECT record FROM app_workflow_outputs WHERE task_id=?", (task_id,)
                ).fetchone()
                return {"result": result, "output": json.loads(saved[0])["output"] if saved else None}
        from venturelab.storage.orm import TaskResultRow

        stored = session.scalars(
            select(TaskResultRow).where(TaskResultRow.task_id == task_id, TaskResultRow.status == "accepted")
        ).first()
        if stored is None:
            raise NotFound("accepted task result")
        return {"result": stored.payload_json, "output": None}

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
    def export_task(task_id: str, request: Request, session: Session = Depends(db)):
        if not token_ok(settings, request.cookies.get(COOKIE)):
            raise AppError("unauthorized", "A local session is required to export sources.", 401)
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
    async def results(
        task_id: str, request: Request, review_decision: str | None = None, session: Session = Depends(db)
    ):
        raw = bytearray()
        async for piece in request.stream():
            raw.extend(piece)
            if len(raw) > ops.MAX_ARCHIVE:
                raise AppError("too_large", "Result exceeds the upload limit.", 413)
        raw = bytes(raw)
        if raw.startswith(b"PK"):
            payload = ops.read_result_zip(raw)
        else:
            try:
                payload = ops.decode_result_json(raw)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise AppError("invalid_json", "The result body is not JSON.", 400) from exc
        if review_decision is not None:
            from venturelab.services.project_results import receive

            run_id = ops.project_runtime.from_task(session, task_id)
            if not run_id or review_decision not in ("accept", "repair"):
                raise AppError(
                    "invalid_review_decision", "Choose accept or repair for a canonical review task.", 422
                )
            return receive(session, settings, run_id, task_id, payload, decision=review_decision)
        return ops.import_result(session, settings, task_id, payload, request.headers.get("idempotency-key"))

    @app.post("/api/tasks/{task_id}/dispatch")
    def dispatch(task_id: str, session: Session = Depends(db)):
        run_id = ops.project_runtime.from_task(session, task_id)
        if run_id and ops.get_run(session, run_id).mode == "native_webhook":
            from venturelab.worker.native_routine import dispatch_routine

            return dispatch_routine(session, settings, run_id, task_id)
        if not run_id and session.get(TaskRow, task_id) is None:
            from venturelab.errors import NotFound

            raise NotFound("task")
        raise AppError(
            "webhook_not_configured",
            "No verified return route is configured. Use assisted export and import.",
            409,
            resource=task_id,
        )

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
        labels = ops.financial_record_labels(row)
        headers = {
            "Content-Disposition": f'attachment; filename="{row.filename}"',
            "X-Content-SHA256": row.content_hash,
            "X-VentureLab-Data-Class": labels["data_class"],
        }
        if labels["demo_label"]:
            headers["X-VentureLab-Demo-Label"] = labels["demo_label"]
        if labels["provenance_warning"]:
            headers["X-VentureLab-Provenance-Warning"] = labels["provenance_warning"]
        return Response(content=data, media_type=row.mime, headers=headers)

    @app.get("/api/artifacts/{artifact_id}/preview")
    def preview(artifact_id: str, session: Session = Depends(db)):
        return ops.preview_artifact(settings, ops.get_artifact(session, artifact_id))

    @app.get("/api/artifacts/{artifact_id}/preview/pdf")
    def rendered_preview(artifact_id: str, request: Request, session: Session = Depends(db)):
        if not token_ok(settings, request.cookies.get(COOKIE)):
            raise Unauthorized()
        row = ops.get_preview_pdf(session, ops.get_artifact(session, artifact_id))
        return Response(
            content=ops.artifact_bytes(settings, row),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{row.filename}"',
                "X-Content-SHA256": row.content_hash,
                "X-Content-Type-Options": "nosniff",
            },
        )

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

    @app.get("/api/search", response_model=GlobalSearchResults)
    def search(q: str = Query(max_length=200), session: Session = Depends(db)):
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
        project = ops.get_project(session, project_id)
        adapter = adapter_by_id(payload.adapter)
        if payload.mode == "fixture":
            records = adapter.fixture_signals(payload.query)
        elif payload.mode == "live":
            records = adapter.live_search(
                settings, payload.query, project_id=project.id, fictional=project.fictional
            )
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

    @app.get("/api/skills/{skill_id}")
    def skill_definition(skill_id: str):
        return describe_installed_skill(skill_id)

    @app.post("/api/skills/{skill_id}/run")
    def run_skill(skill_id: str, payload: dict):
        return run_installed_skill(skill_id, payload)

    @app.post("/api/graph/fixture")
    def graph_fixture():
        return run_dashboard_graph(settings)

    @app.get("/api/learning")
    def learning():
        return learning_catalog()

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

    app.include_router(build_evidence_router(settings, db))
    app.include_router(skill_advice_router(settings, db))
    app.include_router(
        benchmark_router(Path(settings.data_root) / "benchmarks.sqlite", session_required=True)
    )

    dist = Path("apps/web/dist")
    if serve_frontend and dist.exists():
        app.mount("/", WorkbenchFiles(directory=dist, html=True), name="dashboard")
    elif serve_frontend:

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
