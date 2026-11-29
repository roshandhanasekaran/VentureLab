"""Measure authenticated read latency on a disposable Linux loopback server.

Run from the repository virtual environment. The workload never opens a user database.
"""

import json
import math
import os
import platform
import socket
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

import httpx
from sqlalchemy import create_engine, insert

from venturelab.documents import DocumentStore
from venturelab.fixture_case import CUSTOMER, VENDOR
from venturelab.storage.orm import ClaimRow, ProjectRow

PROJECTS = 1_000
CLAIMS_PER_PROJECT = 12
RUNS = 60
WARMUPS = 3
SAMPLES = 40
FOCUS = "perf-0987"
TERM = "District-0987"
STAMP = "2026-01-01T00:00:00+00:00"


def populate(database):
    engine = create_engine(f"sqlite:///{database}")
    labels = {"data_class": "fixture", "fictional": True, "demo_label": "DEMO / FIXTURE", "created_at": STAMP}
    with engine.begin() as db:
        db.execute(
            insert(ProjectRow),
            [
                {
                    **labels,
                    "id": f"perf-{i:04}",
                    "name": f"District-{i:04} energy retrofit",
                    "objective": "Assess local customer savings and vendor operating cash flow.",
                    "updated_at": STAMP,
                }
                for i in range(PROJECTS)
            ],
        )
        db.execute(
            insert(ClaimRow),
            [
                {
                    **labels,
                    "id": f"claim-{i:04}-{j}",
                    "project_id": f"perf-{i:04}",
                    "provenance_kind": "assumed",
                    "assertion": f"District-{i:04} assumption {j}: confirm building control schedules with a site representative.",
                    "scope": "Fictional building cohort",
                    "caveats": "Needs measured data.",
                }
                for i in range(PROJECTS)
                for j in range(CLAIMS_PER_PROJECT)
            ],
        )
    engine.dispose()
    documents = DocumentStore(database, clock=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    for i in range(PROJECTS):
        text = (
            f"District-{i:04} energy retrofit. Validate the schedule against onsite measurements. " * 8
        ).encode()
        documents.upload(
            f"perf-{i:04}",
            text,
            media_type="text/plain",
            category="working_assumptions",
            fictional=True,
            permitted_processing=["local"],
            filename=f"District-{i:04}-scope.txt",
            document_id=f"scope-{i:04}",
        )


@contextmanager
def server(root):
    database = root / "app.sqlite"
    env = {k: os.environ[k] for k in ("HOME", "PATH", "PYTHONPATH", "LANG", "LC_ALL") if k in os.environ}
    env.update(
        VENTURELAB_APP_DB=str(database),
        VENTURELAB_DATA_ROOT=str(root),
        VENTURELAB_SESSION_SECRET_FILE=str(root / "session.secret"),
        VENTURELAB_EMBEDDED_WORKER="false",
        VENTURELAB_PAID_API_ENABLED="false",
        VENTURELAB_RESEARCH_LIVE="false",
    )
    with socket.socket() as listener:
        # uvicorn's --fd wrapper describes the pre-bound socket as AF_UNIX. Apply
        # the same TCP_NODELAY setting asyncio normally installs for a TCP listener.
        listener.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        fd = listener.fileno()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        command = [
            sys.executable,
            "-m",
            "uvicorn",
            "venturelab.api.app:app_factory",
            "--factory",
            "--fd",
            str(fd),
            "--no-access-log",
            "--log-level",
            "error",
        ]
        process = subprocess.Popen(command, cwd=root, env=env, pass_fds=(fd,))
        try:
            with httpx.Client(
                base_url=url, trust_env=False, timeout=30, headers={"Origin": "http://127.0.0.1:5173"}
            ) as client:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        if client.get("/api/health", timeout=1).is_success:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Loopback API failed to start.")
                assert client.get("/api/history").status_code == 401
                assert client.get("/api/session").raise_for_status().json()["authenticated"]
                yield client, database, process.pid
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def memory(pid):
    return {
        k: int(v.split()[0])
        for k, v in [line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines()]
        if k in {"VmRSS", "VmHWM"}
    }


def benchmark(root):
    with server(root) as (client, database, pid):
        populate(database)
        base = "/api/projects/" + FOCUS
        client.post(base + "/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR}).raise_for_status()
        model = client.post(base + "/finance/calculate", json={}).raise_for_status().json()
        download = next(a["download_path"] for a in model["artifacts"] if a["kind"] == "model_results")
        for i in range(RUNS):
            run = (
                client.post(base + "/runs", json={"mode": "fixture", "title": f"Fictional evaluation {i:02}"})
                .raise_for_status()
                .json()
            )
            if i % 3 in (1, 2):
                action = "pause" if i % 3 == 1 else "cancel"
                client.post(f"/api/runs/{run['id']}/{action}").raise_for_status()
        first = client.get("/api/projects?limit=50").raise_for_status().json()
        second = "/api/projects?" + urlencode({"limit": 50, "cursor": first["next_cursor"]})
        history = "/api/history?" + urlencode({"project_id": FOCUS})
        cases = {
            "projects_1": (
                "/api/projects?limit=50",
                lambda d: len(d["projects"]) == 50 and d["projects"][0]["id"] == "perf-0000",
            ),
            "projects_2": (
                second,
                lambda d: len(d["projects"]) == 50 and d["projects"][0]["id"] == "perf-0050",
            ),
            "search_hit": (
                "/api/search?q=" + TERM,
                lambda d: [len(d[k]) for k in ("projects", "claims", "sources")] == [1, 12, 1],
            ),
            "search_miss": (
                "/api/search?q=absent-marker",
                lambda d: all(not d[k] for k in ("projects", "claims", "sources")),
            ),
            "project_history": (
                history,
                lambda d: len(d["runs"]) == 50 and all(r["runtime"] == "workflow-v1" for r in d["runs"]),
            ),
            "finance_workspace": (base, lambda d: len(d["assumptions"]) == 1 and len(d["claims"]) == 12),
            "stored_model": (
                download,
                lambda d: (
                    len(d["vendor_months"]) == 12 and d["customer"]["first_year_net_benefit_gbp"] == "2400.00"
                ),
            ),
        }
        timings = {label: [] for label in cases}
        sizes = {}
        for turn in range(WARMUPS + SAMPLES):
            for label, (url, valid) in cases.items():
                start = time.perf_counter_ns()
                response = client.get(url)
                elapsed = (time.perf_counter_ns() - start) / 1_000_000
                response.raise_for_status()
                if not valid(response.json()):
                    raise AssertionError(f"Unexpected response from {label}.")
                if turn >= WARMUPS:
                    timings[label].append(elapsed)
                    sizes[label] = len(response.content)
        storage = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        with sqlite3.connect(database) as db:
            stored = {
                table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in (
                    "projects",
                    "claims",
                    "doc_documents",
                    "doc_chunks",
                    "runs",
                    "wf_tasks",
                    "artifacts",
                )
            }
            checkpointed = (
                db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
            )
        return {
            "host": {
                "system": platform.platform(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "cpu": next(
                    (
                        v.split(":", 1)[1].strip()
                        for v in Path("/proc/cpuinfo").read_text().splitlines()
                        if v.startswith("model name")
                    ),
                    "unknown",
                ),
                "cpu_quota": Path("/sys/fs/cgroup/cpu.max").read_text().strip()
                if Path("/sys/fs/cgroup/cpu.max").exists()
                else None,
                "memory_limit": Path("/sys/fs/cgroup/memory.max").read_text().strip()
                if Path("/sys/fs/cgroup/memory.max").exists()
                else None,
            },
            "rows": stored,
            "server_memory_kib": memory(pid),
            "workload_files_bytes": storage,
            "sqlite_pages_bytes": checkpointed,
            "warmups": WARMUPS,
            "samples_per_endpoint": SAMPLES,
            "endpoints": {
                k: {
                    "median_ms": round(statistics.median(v), 2),
                    "p95_ms": round(sorted(v)[math.ceil(0.95 * len(v)) - 1], 2),
                    "payload_bytes": sizes[k],
                }
                for k, v in timings.items()
            },
        }


if __name__ == "__main__":
    with TemporaryDirectory(prefix="venturelab-perf-") as directory:
        print(json.dumps(benchmark(Path(directory)), indent=2))
