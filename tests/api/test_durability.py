"""Restart, stream reconnect, and expired job recovery."""

from __future__ import annotations

import subprocess
import sys

from venturelab.api.app import create_app
from venturelab.storage.db import make_engine, session_factory, upgrade_database
from venturelab.storage.orm import JobRow
from venturelab.util import utcnow
from venturelab.worker.runtime import recover_expired

ORIGIN = {"Origin": "http://127.0.0.1:5173"}


def test_projects_survive_a_separate_process(settings) -> None:
    script = r"""
import sys
from fastapi.testclient import TestClient
from venturelab.api.app import create_app
from venturelab.settings import Settings

settings = Settings(
    _env_file=None,
    app_db=sys.argv[2],
    data_root=sys.argv[3],
    session_secret_file=sys.argv[3] + "/session.secret",
    embedded_worker=False,
    paid_api_enabled=False,
    research_live=False,
)
application = create_app(settings)
origin = {"Origin": "http://127.0.0.1:5173"}
with TestClient(application, base_url="http://127.0.0.1") as client:
    assert client.get("/api/session", headers=origin).status_code == 200
    client.headers.update(origin)
    if sys.argv[1] == "create":
        created = client.post("/api/projects", json={"name": "Separate process"})
        assert created.status_code == 201
    else:
        names = [item["name"] for item in client.get("/api/projects").json()["projects"]]
        assert "Separate process" in names
"""
    data = settings.data_root
    for action in ("create", "read"):
        completed = subprocess.run(
            [sys.executable, "-c", script, action, settings.app_db, data],
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr


def test_event_stream_reconnect_does_not_repeat_the_cursor(client) -> None:
    project = client.post("/api/projects", json={"name": "Stream"}).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={
            "customer": {
                "total_energy_bill_gbp": "120000",
                "addressable_share": "0.60",
                "reduction_on_addressable": "0.20",
                "annual_subscription_gbp": "4800",
                "annual_maintenance_gbp": "1200",
                "installation_gbp": "6000",
            },
            "vendor": {
                "new_sites_per_month": 5,
                "horizon_months": 12,
                "prepaid_subscription_gbp": "4800",
                "monthly_earn_gbp": "400",
                "installation_fee_gbp": "6000",
                "installation_direct_cost_gbp": "4500",
                "recurring_direct_cost_gbp": "70",
                "cac_per_new_site_gbp": "1800",
                "fixed_opex_per_month_gbp": "12000",
                "opening_cash_gbp": "100000",
            },
        },
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "fixture", "workflow": "example"}
    ).json()
    assert run["runtime"] == "workflow-v1"
    assert run["core_snapshot"]["status"] == run["status"]
    history = client.get(f"/api/runs/{run['id']}/events/history").json()
    assert isinstance(history["core_events"], list)
    first = history["events"][0]["seq"]
    with client.stream(
        "GET", f"/api/runs/{run['id']}/events", headers={"Last-Event-ID": str(first)}
    ) as response:
        assert response.status_code == 200
        body = response.read().decode()
    assert f"id: {first}\n" not in body
    later = [line for line in body.splitlines() if line.startswith("id: ")]
    assert all(int(line.removeprefix("id: ")) > first for line in later)


def test_expired_job_lease_returns_to_the_queue(settings) -> None:
    upgrade_database(settings)
    factory = session_factory(make_engine(settings))
    session = factory()
    now = utcnow()
    session.add(
        JobRow(
            id="job_expired",
            kind="execute_task",
            payload_json={"task_id": "missing"},
            status="leased",
            run_id=None,
            task_id=None,
            lease_owner="local-worker",
            lease_expires_at="2000-01-01T00:00:00Z",
            attempts=1,
            last_error=None,
            created_at=now,
            updated_at=now,
        )
    )
    session.commit()
    assert recover_expired(session) == 1
    session.commit()
    assert session.get(JobRow, "job_expired").status == "queued"
    session.close()


def test_dashboard_run_does_not_leave_an_unadvanced_core_run(settings) -> None:
    application = create_app(settings)
    from fastapi.testclient import TestClient

    with TestClient(application, base_url="http://127.0.0.1") as test_client:
        assert test_client.get("/api/session", headers=ORIGIN).status_code == 200
        test_client.headers.update(ORIGIN)
        project = test_client.post("/api/projects", json={"name": "Core"}).json()
        test_client.post(
            f"/api/projects/{project['id']}/assumptions",
            json={
                "customer": {
                    "total_energy_bill_gbp": "120000",
                    "addressable_share": "0.60",
                    "reduction_on_addressable": "0.20",
                    "annual_subscription_gbp": "4800",
                    "annual_maintenance_gbp": "1200",
                    "installation_gbp": "6000",
                },
                "vendor": {
                    "new_sites_per_month": 5,
                    "horizon_months": 12,
                    "prepaid_subscription_gbp": "4800",
                    "monthly_earn_gbp": "400",
                    "installation_fee_gbp": "6000",
                    "installation_direct_cost_gbp": "4500",
                    "recurring_direct_cost_gbp": "70",
                    "cac_per_new_site_gbp": "1800",
                    "fixed_opex_per_month_gbp": "12000",
                    "opening_cash_gbp": "100000",
                },
            },
        )
        run = test_client.post(
            f"/api/projects/{project['id']}/runs",
            json={"mode": "fixture", "workflow": "example"},
        ).json()
        from venturelab.worker.runtime import process_available

        process_available(application.state.session_factory, settings)
        detail = test_client.get(f"/api/runs/{run['id']}").json()
        from venturelab.workflow.engine import Workflow

        assert Workflow(settings.app_db).snapshot(run["id"])["status"] == detail["status"]
        graph = test_client.post("/api/graph/fixture")
        assert graph.status_code == 200
        snapshot = graph.json()["snapshot"]
        assert snapshot["run_id"] == "dashboard-graph-fixture"
        assert snapshot["status"] == "succeeded"
        assert any(task["status"] == "succeeded" for task in snapshot["tasks"])


def test_project_list_has_stable_pages_and_rejects_invalid_cursors(client):
    ids = {client.post("/api/projects", json={"name": f"Page {index}"}).json()["id"] for index in range(5)}
    cursor = None
    seen = []
    for expected_size in [2, 2, 1]:
        params = {"limit": 2, "q": "Page"}
        if cursor is not None:
            params["cursor"] = cursor
        response = client.get("/api/projects", params=params)
        response.raise_for_status()
        batch = response.json()
        assert len(batch["projects"]) == expected_size
        seen.extend(item["id"] for item in batch["projects"])
        cursor = batch["next_cursor"]
    assert cursor is None and len(seen) == len(ids) and set(seen) == ids
    for params in ({"cursor": "incomplete"}, {"cursor": "time|"}, {"limit": 0}, {"limit": -1}):
        assert client.get("/api/projects", params=params).status_code == 422
