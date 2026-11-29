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


def test_revision_bound_native_claims_and_repeatable_export(client):
    import io
    import zipfile

    project = client.post("/api/projects", json={"name": "Research"}).json()["id"]
    base = f"/api/projects/{project}/research"
    saved = client.post(
        base + "/sources",
        json={"url": "https://example.org/study", "text": "Reported installation costs were £12,000."},
    ).json()
    ref = saved["passages"][0]
    policy = {"destinations": ["local", "native_grok"]}
    assert client.put(base + "/policy", json=policy).status_code == 200
    assert (
        client.put(
            base + "/grants", json={**policy, "source_id": ref["source_id"], "version": ref["version"]}
        ).status_code
        == 200
    )
    run = client.post(f"/api/projects/{project}/runs", json={}).json()
    task = next(t for t in run["tasks"] if t["stage"] == "intake")
    path = f"/api/tasks/{task['id']}"
    first = client.get(path + "/export").content
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert all(info.date_time == (1980, 1, 1, 0, 0, 0) for info in archive.infolist())
        assert archive.read("inputs/0001.txt").decode() == "Reported installation costs were £12,000."
    assert client.get(path + "/export").content == first
    result = {
        "schema_version": 1,
        "project_id": project,
        "run_id": run["id"],
        "task_id": task["id"],
        "input_manifest_hash": task["input_manifest_hash"],
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
        "summary": "Recorded scoped source detail.",
        "status": "succeeded",
    }
    claim = {
        "assertion": "This installation cost £12,000.",
        "provenance_kind": "observed",
        "citations": [ref],
    }
    wrong = {**claim, "citations": [{**ref, "locator": "fabricated page 109"}]}
    assert client.post(path + "/results", json={**result, "claims": [wrong]}).status_code == 422
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "waiting_native"
    assert client.post(path + "/results", json={**result, "claims": [claim]}).json()["committed"]
    stored = client.get(f"/api/projects/{project}/claims").json()["claims"]
    assert (
        len(stored) == 1 and stored[0]["citations"] == [ref] and stored[0]["support_status"] == "unreviewed"
    )
    client.post("/api/worker/tick")
    progressed = client.get(f"/api/runs/{run['id']}").json()
    assert next(t for t in progressed["tasks"] if t["stage"] == "scope")["status"] == "waiting_native"


def test_queued_finance_pins_prior_price_and_publishes_stale_artifacts(client, monkeypatch):
    import shutil
    from decimal import Decimal

    from venturelab.fixture_case import CUSTOMER, VENDOR

    # This acceptance flow exercises the supported converter-unavailable path.
    # Dedicated Office acceptance tests verify recalculation and PDF contents.
    original = shutil.which
    monkeypatch.setattr(
        shutil,
        "which",
        lambda executable, *a, **kw: (
            None if executable in ("soffice", "libreoffice") else original(executable, *a, **kw)
        ),
    )
    pid = client.post("/api/projects", json={"name": "Pinned price"}).json()["id"]
    base = f"/api/projects/{pid}"
    a = client.post(base + "/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR}).json()
    run = client.post(base + "/runs", json={"mode": "fixture", "workflow": "example"}).json()
    client.post(
        base + "/assumptions",
        json={"customer": {**CUSTOMER, "annual_subscription_gbp": "6000"}, "vendor": VENDOR},
    )
    assert client.post("/api/worker/tick").status_code == 200
    finished = client.get(f"/api/runs/{run['id']}").json()
    assert finished["status"] == "succeeded" and finished["assumption_version_id"] == a["id"]
    finance = next(t for t in finished["tasks"] if t["stage"] == "finance")
    output = client.get(f"/api/tasks/{finance['id']}/result").json()["output"]
    assert (
        output["assumptions_version"] == a["id"]
        and Decimal(output["customer"]["first_year_net_benefit"]) == 2400
    )
    artifacts = client.get(base).json()["artifacts"]
    assert artifacts and all(
        r["freshness"] == "stale" and r["assumption_version_id"] == a["id"] for r in artifacts
    )
    events = client.get(f"/api/runs/{run['id']}/events/history").json()
    saved = events["current_seq"] - 2
    resumed = client.get(f"/api/runs/{run['id']}/events?after_seq={saved}&live=false")
    assert [int(x.removeprefix("id: ")) for x in resumed.text.splitlines() if x.startswith("id: ")] == [
        saved + 1,
        saved + 2,
    ]


def test_project_finance_renews_the_entire_due_cohort_in_month_25():
    from venturelab.fixture_case import CUSTOMER, VENDOR
    from venturelab.skill_tools import execute_skill, fixture_skill_inputs
    from venturelab.worker.project import _finance_inputs

    for renew, expected_renewed, expected_expired in [(True, 10, 0), (False, 0, 5)]:
        data = fixture_skill_inputs()["venturelab-finance"]
        _finance_inputs(
            data,
            {
                "id": "assumption-25",
                "customer": CUSTOMER,
                "vendor": dict(VENDOR, horizon_months=25, renew_expiring=renew),
            },
        )
        finance = execute_skill("venturelab-finance", data)
        flows = finance["vendor_months"][24]["flows"]
        assert flows["renewed_sites"] == expected_renewed and flows["expired_sites"] == expected_expired


def test_borrowed_workflow_expires_and_rejects_a_different_database(tmp_path):
    first, second = tmp_path / "first.sqlite", tmp_path / "second.sqlite"
    Workflow(first)
    Workflow(second)
    with closing(sqlite3.connect(first)) as db:
        db.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError, match="different databases"):
            with Workflow.in_transaction(second, db):
                pytest.fail("wrong database received a bound workflow")
        with Workflow.in_transaction(first, db) as scoped:
            scoped.admit("p", "r", "a" * 64)
        db.rollback()
        with pytest.raises(RuntimeError, match="ended"):
            scoped.snapshot("r")
    with pytest.raises(KeyError):
        Workflow(first).snapshot("r")
