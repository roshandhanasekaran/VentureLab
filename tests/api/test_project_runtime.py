"""Project endpoints and workers share one authoritative SQLite transaction and cursor."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from venturelab.services import operations as ops
from venturelab.storage.orm import RunRow
from venturelab.util import utcnow
from venturelab.worker.runtime import process_available
from venturelab.workflow import Workflow

BRANCH = {"mode": "fixture", "workflow": "branch-test"}


def test_atomic_concurrent_admission_and_two_workers(client, settings):
    project = client.post("/api/projects", json={"name": "Concurrent"}).json()["id"]
    factory = client.app.state.session_factory
    start = Barrier(4)

    def admit(_):
        with factory() as session:
            start.wait(10)
            return ops.create_workflow_run(session, settings, project, BRANCH, "same-client-key")["id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = list(pool.map(admit, range(4)))
    assert len(set(runs)) == 1
    run = runs[0]
    conflict = client.post(
        f"/api/projects/{project}/runs",
        json={**BRANCH, "title": "different"},
        headers={"Idempotency-Key": "same-client-key"},
    )
    assert conflict.status_code == 409
    ready = Barrier(2)

    def work(_):
        ready.wait(10)
        return process_available(factory, settings, limit=5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(work, range(2))) == 2
    wf = Workflow(settings.app_db)
    assert wf.snapshot(run)["status"] == "partial"
    history = client.get(f"/api/runs/{run}/events/history").json()
    assert [e["seq"] for e in history["events"]] == list(range(1, history["current_seq"] + 1))
    assert [e["event_type"] for e in history["events"]].count("claimed") == 2
    assert [e["event_type"] for e in history["events"]].count("result_succeeded") == 1
    with closing(sqlite3.connect(settings.app_db)) as db:
        assert db.execute("SELECT count(*) FROM tasks WHERE run_id=?", (run,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM jobs WHERE run_id=?", (run,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM wf_results").fetchone() == (2,)


def test_failed_admission_rolls_back_project_mapping_tasks_and_key(client, settings, monkeypatch):
    project = client.post("/api/projects", json={"name": "Rollback"}).json()["id"]
    with monkeypatch.context() as corrupt:

        def fail(*args, **kwargs):
            raise RuntimeError("crashed before admission event")

        corrupt.setattr(Workflow, "_event", fail)
        with client.app.state.session_factory() as session, pytest.raises(RuntimeError):
            ops.create_workflow_run(session, settings, project, BRANCH, "same-key")
    with closing(sqlite3.connect(settings.app_db)) as db:
        for table in ("wf_runs", "wf_tasks", "runs", "app_workflow_plans"):
            assert db.execute("SELECT count(*) FROM " + table).fetchone() == (0,)
    assert (
        client.post(
            f"/api/projects/{project}/runs", json=BRANCH, headers={"Idempotency-Key": "same-key"}
        ).status_code
        == 202
    )


def test_legacy_run_keeps_its_own_receipts_and_cursor(client, settings):
    project = client.post("/api/projects", json={"name": "Existing project"}).json()["id"]
    with client.app.state.session_factory() as session:
        now = utcnow()
        run = RunRow(
            id="old-dashboard-run",
            project_id=project,
            mode="fixture",
            workflow="example",
            workflow_version="1",
            config_hash="f" * 64,
            status="partial",
            title="Previous result",
            created_at=now,
            updated_at=now,
        )
        session.add(run)
        session.flush()
        ops.add_event(session, run, "historical_review", "previous-worker", {"old_decision": "keep"})
        session.commit()
    # A historical status mirror with the same identifier must never select the new reader.
    wf = Workflow(settings.app_db)
    wf.admit(project, run.id, "f" * 64, "fixture")
    detail = client.get(f"/api/runs/{run.id}").json()
    assert detail["runtime"] == "legacy-v1" and detail["status"] == "partial"
    assert detail["tasks"] == [] and wf.snapshot(run.id)["status"] == "queued"
    assert client.get(f"/api/runs/{run.id}/events/history").json()["events"][0]["payload"] == {
        "old_decision": "keep"
    }
    assert client.get(f"/api/runs/{run.id}/inputs").json()["available"] is False


def test_worker_rollback_releases_only_uncommitted_fixture_attempt(client, settings, monkeypatch):
    project = client.post("/api/projects", json={"name": "Recover"}).json()["id"]
    run = client.post(f"/api/projects/{project}/runs", json=BRANCH).json()
    factory = client.app.state.session_factory
    with monkeypatch.context() as injected:
        complete = Workflow.complete

        def fail_after_complete(engine, lease, *args, **kwargs):
            complete(engine, lease, *args, **kwargs)
            raise OSError("rollback at transaction boundary")

        injected.setattr(Workflow, "complete", fail_after_complete)
        with pytest.raises(OSError):
            process_available(factory, settings, limit=1)
    wf = Workflow(settings.app_db)
    assert wf.snapshot(run["id"])["tasks"][0]["status"] == "queued"
    assert not any(e["kind"].startswith("result_") for e in wf.events(run["id"]))
    assert process_available(factory, settings, limit=1) == 1
    result = client.get(f"/api/tasks/{run['tasks'][0]['id']}/result").json()
    assert result["result"]["status"] == "succeeded"
    assert wf.snapshot(run["id"])["tasks"][0]["attempts"] == 2


def test_default_requires_explicit_native_project_authorization_and_rechecks_on_export(client):
    project = client.post("/api/projects", json={"name": "Research"}).json()["id"]
    assert client.post(f"/api/projects/{project}/runs", json={}).status_code == 403
    url = f"/api/projects/{project}/research/policy"
    client.put(url, json={"destinations": ["local", "native_grok"]})
    run = client.post(f"/api/projects/{project}/runs", json={}).json()
    first = next(t for t in run["tasks"] if t["stage"] == "intake")
    market = next(t for t in run["tasks"] if t["stage"] == "market")
    assert first["status"] == "waiting_native" and market["status"] == "queued"
    assert client.get(f"/api/tasks/{market['id']}/export").status_code == 409
    assert client.get(f"/api/tasks/{first['id']}/export").status_code == 200
    client.put(url, json={"destinations": ["local"]})
    assert client.get(f"/api/tasks/{first['id']}/export").status_code == 403
    payload = client.get(f"/api/runs/{run['id']}/inputs").json()
    assert payload["project"]["name"] == "Research" and payload["profile"] == "commercial-v1"
    assert len(payload["skills"]) == 12
