"""Independent QA break tests for PR #1 (dashboard + API).

Each test asserts the behaviour required by the implementation plan
(section 14 / section 23). A failing test is a reproduced defect.
Network is not used: dispatch is exercised with a patched httpx.post.
"""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from venturelab.api.app import create_app

ORIGIN = {"Origin": "http://127.0.0.1:5173"}


def _customer(fictional: bool = False) -> dict:
    return {
        "total_energy_bill_gbp": "120000",
        "addressable_share": "0.60",
        "reduction_on_addressable": "0.20",
        "annual_subscription_gbp": "4800",
        "annual_maintenance_gbp": "1200",
        "installation_gbp": "6000",
        "fictional": fictional,
    }


def _vendor(fictional: bool = False) -> dict:
    return {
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
        "fictional": fictional,
    }


@pytest.fixture
def lenient(settings):
    """Client that returns 500s instead of raising, so status codes can be asserted."""
    application = create_app(settings)
    with TestClient(application, base_url="http://127.0.0.1", raise_server_exceptions=False) as test_client:
        assert test_client.get("/api/session", headers=ORIGIN).status_code == 200
        test_client.headers.update(ORIGIN)
        yield test_client


def _user_project_with_waiting_task(client, mode: str = "assisted"):
    project = client.post("/api/projects", json={"name": "Real user project"}).json()
    assert (
        client.post(
            f"/api/projects/{project['id']}/assumptions",
            json={"customer": _customer(), "vendor": _vendor()},
        ).status_code
        == 201
    )
    assert (
        client.put(
            f"/api/projects/{project['id']}/research/policy", json={"destinations": ["local", "native_grok"]}
        ).status_code
        == 200
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": mode, "workflow": "example"}
    ).json()
    task = next(item for item in run["tasks"] if item["status"] == "waiting_native")
    return project, run, task


def _result(task: dict, **overrides) -> dict:
    body = {
        "schema_version": 1,
        "project_id": task["project_id"],
        "run_id": task["run_id"],
        "task_id": task["id"],
        "input_manifest_hash": task["input_manifest_hash"],
        "status": "succeeded",
        "summary": "QA import",
        "claims": [],
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
    }
    body.update(overrides)
    return body


# --- Workflow control -------------------------------------------------------


def test_paused_run_does_not_execute_queued_jobs(client) -> None:
    project = client.post("/api/projects", json={"name": "Pause"}).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor()},
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "fixture", "workflow": "example"}
    ).json()
    assert client.post(f"/api/runs/{run['id']}/pause").json()["status"] == "paused"
    client.post("/api/worker/tick")
    detail = client.get(f"/api/runs/{run['id']}").json()
    executed = [t["skill"] for t in detail["tasks"] if t["status"] == "succeeded"]
    assert executed == [], f"paused run still executed {executed}; run status {detail['status']}"
    assert detail["status"] == "paused"


def test_failed_branch_run_does_not_stay_running_forever(client) -> None:
    project = client.post("/api/projects", json={"name": "Branches"}).json()
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "fixture", "workflow": "branch-test"}
    ).json()
    for _ in range(3):
        client.post("/api/worker/tick")
    detail = client.get(f"/api/runs/{run['id']}").json()
    tasks = {t["skill"]: t["status"] for t in detail["tasks"]}
    assert tasks["bad-branch"] == "failed"
    # The join can never run. The run must not claim it is still running.
    assert detail["status"] != "running", (detail["status"], tasks)


def test_failed_branch_is_independently_retryable(client) -> None:
    project = client.post("/api/projects", json={"name": "Retry branch"}).json()
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "fixture", "workflow": "branch-test"}
    ).json()
    client.post("/api/worker/tick")
    failed = next(t for t in client.get(f"/api/runs/{run['id']}").json()["tasks"] if t["status"] == "failed")
    replacement = client.post(f"/api/tasks/{failed['id']}/retry")
    assert replacement.status_code == 200 and replacement.json()["task_id"] != failed["id"]
    client.post("/api/worker/tick")
    after = client.get(f"/api/runs/{run['id']}").json()
    assert after["status"] == "succeeded"
    original = next(t for t in after["tasks"] if t["id"] == failed["id"])
    assert original["status"] == "failed" and original["replaced_by"] == replacement.json()["task_id"]


# --- Result import ----------------------------------------------------------


def test_import_rejects_unknown_task_status(client) -> None:
    _, run, task = _user_project_with_waiting_task(client)
    response = client.post(f"/api/tasks/{task['id']}/results", json=_result(task, status="banana"))
    stored = next(t for t in client.get(f"/api/runs/{run['id']}").json()["tasks"] if t["id"] == task["id"])
    assert response.status_code == 422 or stored["status"] != "banana", stored["status"]


def test_import_into_cancelled_run_does_not_revive_the_task(client) -> None:
    _, run, task = _user_project_with_waiting_task(client)
    assert client.post(f"/api/runs/{run['id']}/cancel").json()["status"] == "cancel_requested"
    response = client.post(f"/api/tasks/{task['id']}/results", json=_result(task))
    detail = client.get(f"/api/runs/{run['id']}").json()
    stored = next(t for t in detail["tasks"] if t["id"] == task["id"])
    assert response.status_code == 200
    assert stored["status"] == "partial" and detail["status"] == "cancelled"
    assert all(t["status"] in {"cancelled", "partial"} for t in detail["tasks"])


def test_imported_supported_claim_without_a_source_is_rejected(client) -> None:
    project, _, task = _user_project_with_waiting_task(client)
    claim = {
        "assertion": "62% of UK facilities managers plan to buy predictive controls (Gartner 2025).",
        "provenance_kind": "observed",
        "support_status": "supported",
    }
    response = client.post(f"/api/tasks/{task['id']}/results", json=_result(task, claims=[claim]))
    claims = client.get(f"/api/projects/{project['id']}/claims").json()["claims"]
    landed = [c for c in claims if c["assertion"] == claim["assertion"]]
    assert response.status_code == 422 or all(c["support_status"] != "supported" for c in landed), landed


def test_fixture_result_imported_into_real_project_keeps_fixture_label(client) -> None:
    project, _, task = _user_project_with_waiting_task(client)
    claim = {"assertion": "QA fictional claim", "provenance_kind": "assumed", "support_status": "unreviewed"}
    response = client.post(
        f"/api/tasks/{task['id']}/results",
        json=_result(task, claims=[claim], data_class="fixture", fictional=True),
    )
    claims = client.get(f"/api/projects/{project['id']}/claims").json()["claims"]
    landed = [c for c in claims if c["assertion"] == "QA fictional claim"]
    assert response.status_code in {409, 422} or all(c["data_class"] == "fixture" for c in landed), landed


def test_result_for_superseded_assumptions_is_not_accepted_as_current(client) -> None:
    project, run, task = _user_project_with_waiting_task(client)
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": {**_customer(), "reduction_on_addressable": "0.10"}, "vendor": _vendor()},
    )
    body = client.post(f"/api/tasks/{task['id']}/results", json=_result(task)).json()
    assert body["status"] in {"quarantined", "stale"} or body.get("stale") is True, body["status"]


def test_malformed_result_body_is_a_client_error(lenient) -> None:
    _, _, task = _user_project_with_waiting_task(lenient)
    response = lenient.post(
        f"/api/tasks/{task['id']}/results",
        content=b"{not json",
        headers={"Content-Type": "application/json"},
    )
    assert 400 <= response.status_code < 500, response.status_code


def test_result_missing_assertion_is_a_client_error(lenient) -> None:
    _, _, task = _user_project_with_waiting_task(lenient)
    response = lenient.post(
        f"/api/tasks/{task['id']}/results", json=_result(task, claims=[{"support_status": "unreviewed"}])
    )
    assert 400 <= response.status_code < 500, response.status_code


# --- Events -----------------------------------------------------------------


def test_bad_last_event_id_is_a_client_error(lenient) -> None:
    _, run, _ = _user_project_with_waiting_task(lenient)
    response = lenient.get(f"/api/runs/{run['id']}/events", headers={"Last-Event-ID": "abc"})
    assert 400 <= response.status_code < 500, response.status_code


# --- Dispatch ---------------------------------------------------------------


def test_dispatch_connection_error_becomes_dispatch_unknown(lenient, settings, monkeypatch) -> None:
    def refuse(*_args, **_kwargs):
        raise httpx.ConnectError("Network is unreachable")

    monkeypatch.setattr("httpx.post", refuse)
    settings.grok_routine_webhook_url = "https://example.test/hook"
    _, run, task = _user_project_with_waiting_task(lenient)
    response = lenient.post(f"/api/tasks/{task['id']}/dispatch")
    stored = next(t for t in lenient.get(f"/api/runs/{run['id']}").json()["tasks"] if t["id"] == task["id"])
    assert response.status_code < 500, response.status_code
    assert stored["status"] in {"dispatch_unknown", "waiting_native"}


# --- Diagnostics ------------------------------------------------------------


def test_health_reports_the_applied_migration_head(client, settings) -> None:
    import sqlite3

    applied = (
        sqlite3.connect(settings.app_db).execute("SELECT version_num FROM alembic_version").fetchone()[0]
    )
    assert client.get("/api/health").json()["migration_revision"] == applied


# --- Signals ----------------------------------------------------------------


def _signal(origin: str, permalink: str) -> dict:
    return {
        "platform": "hackernews",
        "permalink": permalink,
        "classification": "repost",
        "independent_origin_id": origin,
        "excerpt": "Same press release",
    }


def test_repost_dedupe_is_the_same_in_one_batch_and_across_batches(client) -> None:
    one = client.post("/api/projects", json={"name": "One batch"}).json()
    many = client.post("/api/projects", json={"name": "Many batches"}).json()
    posts = [_signal("press-1", f"https://news.example/{i}") for i in range(3)]
    client.post(f"/api/projects/{one['id']}/signals/import", json=posts)
    for post in posts:
        client.post(f"/api/projects/{many['id']}/signals/import", json=[post])
    in_one = len(client.get(f"/api/projects/{one['id']}/signals").json()["signals"])
    across = len(client.get(f"/api/projects/{many['id']}/signals").json()["signals"])
    assert in_one == across, f"one batch stored {in_one}, three batches stored {across}"


def test_a_secret_typed_into_a_project_field_is_not_echoed(client, monkeypatch) -> None:
    from venturelab.settings import get_settings

    monkeypatch.setenv("XAI_API_KEY", "vl-secret-canary-value")
    get_settings.cache_clear()
    created = client.post(
        "/api/projects",
        json={"name": "Notes vl-secret-canary-value", "objective": "keep vl-secret-canary-value private"},
    )
    assert created.status_code == 201
    body = client.get("/api/projects").text
    assert "vl-secret-canary-value" not in body
    assert "[redacted]" in body
    get_settings.cache_clear()
