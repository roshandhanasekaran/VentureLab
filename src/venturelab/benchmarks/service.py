"""Local HTTP access to immutable benchmark snapshots and the built dashboard."""

import json
import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from venturelab.spa import WorkbenchFiles

Runner = Callable[[], dict]
_LOG = logging.getLogger(__name__)


def _run_public_cases() -> dict:
    from venturelab.benchmarks import run_benchmarks

    return run_benchmarks()


class _History:
    def __init__(self, database: str | Path, runner: Runner | None):
        if not str(database) or str(database) == ":memory:":
            raise ValueError("dashboard history requires a database file")
        self.path = Path(database)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.runner = runner if runner is not None else _run_public_cases
        with closing(self.connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS benchmark_snapshots (
                    sequence INTEGER PRIMARY KEY,
                    id TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    dataset TEXT NOT NULL
                )"""
            )

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def save(self, *, first_only: bool = False) -> dict:
        with closing(self.connect()) as db, db:
            # Two startup processes can race to create the first snapshot. A single
            # reservation protects that check and its insert. Regular reruns perform
            # their calculations before taking SQLite's write lock.
            if first_only:
                db.execute("BEGIN IMMEDIATE")
                existing = db.execute(
                    "SELECT id,created_at FROM benchmark_snapshots ORDER BY sequence DESC LIMIT 1"
                ).fetchone()
                if existing is not None:
                    return dict(existing)
            result = self.runner()
            if not isinstance(result, dict):
                raise ValueError("benchmark runner must return a JSON object")
            payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            metadata = {"id": uuid4().hex, "created_at": datetime.now(UTC).isoformat()}
            db.execute(
                "INSERT INTO benchmark_snapshots(id,created_at,dataset) VALUES (?,?,?)",
                (metadata["id"], metadata["created_at"], payload),
            )
            return metadata

    def list_runs(self) -> list[dict]:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id,created_at FROM benchmark_snapshots ORDER BY sequence DESC")
            return [dict(row) for row in rows]

    def read(self, run_id: str | None = None) -> dict:
        with closing(self.connect()) as db:
            if run_id is None:
                row = db.execute(
                    "SELECT dataset FROM benchmark_snapshots ORDER BY sequence DESC LIMIT 1"
                ).fetchone()
            else:
                row = db.execute("SELECT dataset FROM benchmark_snapshots WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="No completed benchmark run found")
        return json.loads(row["dataset"])


def ensure_initial_run(database: str | Path, *, runner: Runner | None = None) -> dict:
    """Return the latest run or execute the first run before starting the server."""
    return _History(database, runner).save(first_only=True)


def _loopback_endpoint(url: str) -> tuple[str, str, int] | None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if (
        parts.scheme not in {"http", "https"}
        or parts.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parts.username is not None
        or parts.password is not None
        or parts.path
        or parts.query
        or parts.fragment
    ):
        return None
    return (
        parts.scheme,
        parts.hostname,
        port if port is not None else (443 if parts.scheme == "https" else 80),
    )


def _routes(history: _History, *, legacy: bool = False, session_required: bool = False) -> APIRouter:
    router = APIRouter(prefix="/api" if legacy else "/api/benchmarks/v1", tags=["benchmarks"])

    @router.get("/health")
    def health():
        return {
            "service": "venturelab-benchmarks",
            "status": "ok",
            "schema_version": 1,
            **({"session_required": True} if session_required else {}),
        }

    @router.get("/benchmarks" if legacy else "/latest")
    def latest():
        return history.read()

    @router.get("/runs")
    def runs():
        return {"runs": history.list_runs()}

    @router.get("/runs/{run_id}")
    def read(run_id: str):
        return history.read(run_id)

    @router.post("/runs", status_code=201)
    async def rerun(request: Request):
        if request.query_params:
            raise HTTPException(status_code=422, detail="This benchmark run takes no parameters")
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(status_code=422, detail="This benchmark run takes no request body")
        try:
            return await run_in_threadpool(history.save)
        except Exception as exc:
            _LOG.exception("Benchmark run could not be saved")
            raise HTTPException(status_code=500, detail="Benchmark run failed") from exc

    return router


def benchmark_router(
    database: str | Path, *, runner: Runner | None = None, session_required: bool = False
) -> APIRouter:
    """Build the /api/benchmarks/v1 router for a host with its own session and origin controls.

    The database is the existing benchmark snapshot file. Including the router does
    not seed, rerun or migrate project data. Attach the host's authorization dependencies
    via include_router and register API routes before mounting a static frontend.
    """
    return _routes(_History(database, runner), session_required=session_required)


def create_app(
    database: str | Path, *, frontend: str | Path | None = None, runner: Runner | None = None
) -> FastAPI:
    """Construct a loopback service. Reading history never triggers a benchmark run."""
    if frontend is not None:
        dist = Path(frontend).resolve()
        if not (dist / "index.html").is_file():
            raise ValueError("frontend directory must contain the built index.html")
        if Path(database).resolve().is_relative_to(dist):
            raise ValueError("store the dashboard database outside the frontend directory")
    history = _History(database, runner)
    app = FastAPI(title="VentureLab benchmarks", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        hosts = request.headers.getlist("host")
        endpoint = _loopback_endpoint(f"{request.scope['scheme']}://{hosts[0]}") if len(hosts) == 1 else None
        if endpoint is None:
            return JSONResponse({"detail": "Loopback host required"}, status_code=403)
        if request.method == "POST":
            origins = request.headers.getlist("origin")
            if (
                origins
                and (len(origins) != 1 or _loopback_endpoint(origins[0]) != endpoint)
                or request.headers.get("sec-fetch-site") == "cross-site"
            ):
                return JSONResponse({"detail": "Same-origin request required"}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(_routes(history))
    app.include_router(_routes(history, legacy=True))
    if frontend is not None:

        @app.get("/", include_in_schema=False)
        def benchmark_home():
            return RedirectResponse("/benchmarks")

        app.mount("/", WorkbenchFiles(directory=dist, html=True), name="dashboard")
    return app
