"""Release-1 behaviour: fixture case, persistence, imports, and safety gates."""

from __future__ import annotations

import io
import json
import socket
import zipfile
from decimal import Decimal

import pytest

from tests.fixtures.golden_expectations import (
    CUSTOMER_FIRST_YEAR_BENEFIT,
    CUSTOMER_GROSS,
    VENDOR_CLOSING_CASH,
    VENDOR_OPERATING_RESULT,
)
from venturelab.api.app import create_app
from venturelab.finance.presentation import DEMO_LABEL

ORIGIN = {"Origin": "http://127.0.0.1:5173"}


def test_demo_case_is_labelled_and_matches_golden_customer_figure(client) -> None:
    seeded = client.post("/api/demo/seed")
    assert seeded.status_code == 200
    project_id = seeded.json()["project_id"]
    detail = client.get(f"/api/projects/{project_id}").json()
    assert detail["project"]["data_class"] == "fixture"
    assert detail["project"]["demo_label"] == DEMO_LABEL
    assert detail["project"]["presented_as_research"] is False
    assert detail["project"]["fictional"] is True
    claims = detail["claims"]
    assert claims
    assert all(item["support_status"] == "unreviewed" for item in claims)
    assert all(item["presented_as_research"] is False for item in claims)
    model = next(item for item in detail["artifacts"] if item["kind"] == "model_results")
    downloaded = client.get(model["download_path"])
    assert downloaded.status_code == 200
    assert downloaded.headers["X-VentureLab-Data-Class"] == "fixture"
    assert downloaded.headers["X-VentureLab-Demo-Label"] == DEMO_LABEL
    assert downloaded.headers["X-Content-SHA256"] == model["content_hash"]
    body = json.loads(downloaded.content)
    assert Decimal(body["customer"]["gross_annual_saving_gbp"]) == CUSTOMER_GROSS
    assert Decimal(body["customer"]["first_year_net_benefit_gbp"]) == CUSTOMER_FIRST_YEAR_BENEFIT
    assert Decimal(body["vendor"]["operating_result_gbp"]) == VENDOR_OPERATING_RESULT
    assert Decimal(body["vendor"]["closing_cash_gbp"]) == VENDOR_CLOSING_CASH
    assert body["presented_as_research"] is False
    workbook = next(item for item in detail["artifacts"] if item["kind"] == "workbook")
    assert workbook["recalculation_status"] == "not_run"
    assert workbook["validation_status"] == "not_run"
    assert workbook["formula_inspection_status"] == "passed"
    preview = client.get(f"/api/artifacts/{workbook['id']}/preview").json()
    assert preview["pdf_preview_status"] == "not_run"
    assert preview["recalculation_status"] == "not_run"


def test_fixture_claim_cannot_be_marked_supported(client) -> None:
    project_id = client.post("/api/demo/seed").json()["project_id"]
    claim_id = client.get(f"/api/projects/{project_id}/claims").json()["claims"][0]["id"]
    rejected = client.post(f"/api/claims/{claim_id}/support", json={"support_status": "supported"})
    assert rejected.status_code == 422
    assert rejected.json()["error_code"] == "fixture_cannot_be_research"


def test_two_projects_survive_reopening_the_app_in_the_same_process(settings) -> None:
    """Two TestClient lifecycles in this process. A separate OS process is a different test."""
    application = create_app(settings)
    with _client(application) as first:
        alpha = first.post("/api/projects", json={"name": "Alpha"}).json()["id"]
        beta = first.post("/api/projects", json={"name": "Beta"}).json()["id"]
        first.post(
            f"/api/projects/{alpha}/documents/text",
            json={"text": "Alpha brief", "filename": "a.md"},
        )
        first.post(f"/api/projects/{beta}/documents/text", json={"text": "Beta brief", "filename": "b.md"})
    reopened = create_app(settings)
    with _client(reopened) as second:
        names = {item["name"] for item in second.get("/api/projects").json()["projects"]}
        assert {"Alpha", "Beta"} <= names
        alpha_sources = second.get(f"/api/projects/{alpha}/sources").json()["sources"]
        beta_sources = second.get(f"/api/projects/{beta}/sources").json()["sources"]
        assert "Alpha brief" in alpha_sources[0]["excerpt"]
        assert "Beta brief" in beta_sources[0]["excerpt"]


def test_stale_editor_gets_conflict(client) -> None:
    project = client.post("/api/projects", json={"name": "Versioned"}).json()
    updated = client.patch(
        f"/api/projects/{project['id']}",
        json={"objective": "First"},
        headers={"If-Match": str(project["version"])},
    )
    assert updated.status_code == 200
    stale = client.patch(
        f"/api/projects/{project['id']}",
        json={"objective": "Stale"},
        headers={"If-Match": str(project["version"])},
    )
    assert stale.status_code == 409


def test_task_export_import_duplicate_and_stale_hash(client, settings) -> None:
    settings.xai_api_key = "vl-canary-xai-secret-value"
    settings.grok_routine_webhook_secret = "vl-canary-webhook-secret"
    project = client.post(
        "/api/projects",
        json={"name": "Handoff", "data_class": "fixture", "fictional": True},
    ).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor(), "definition": "fixture"},
    )
    client.post(
        f"/api/projects/{project['id']}/documents/text",
        json={"text": "Brief", "filename": "brief.md"},
    )
    assert (
        client.put(
            f"/api/projects/{project['id']}/research/policy", json={"destinations": ["local", "native_grok"]}
        ).status_code
        == 200
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "assisted", "workflow": "example"}
    ).json()
    client.post("/api/worker/tick")
    task = next(
        item
        for item in client.get(f"/api/runs/{run['id']}").json()["tasks"]
        if item["stage"] == "intake" and item["status"] == "waiting_native"
    )
    exported = client.get(f"/api/tasks/{task['id']}/export")
    assert exported.status_code == 200
    assert exported.headers["X-VentureLab-Demo-Label"] == DEMO_LABEL
    blob = exported.content
    assert b"vl-canary-xai-secret-value" not in blob
    assert b"vl-canary-webhook-secret" not in blob
    assert b"XAI_API_KEY" not in blob
    archive = zipfile.ZipFile(io.BytesIO(blob))
    envelope = json.loads(archive.read("task.json"))
    assert envelope["task_id"] == task["id"]
    labels = json.loads(archive.read("classification.json"))
    assert labels["data_class"] == "fixture" and labels["presented_as_research"] is False
    result = {
        "schema_version": 1,
        "project_id": task["project_id"],
        "run_id": task["run_id"],
        "task_id": task["id"],
        "input_manifest_hash": task["input_manifest_hash"],
        "status": "partial",
        "summary": "Fixture import. Not research.",
        "claims": [
            {
                "assertion": "A fictional note, not a customer interview.",
                "provenance_kind": "assumed",
                "support_status": "unreviewed",
            }
        ],
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
        "data_class": "fixture",
        "presented_as_research": False,
    }
    first = client.post(f"/api/tasks/{task['id']}/results", json=result)
    assert first.status_code == 200
    assert first.json()["committed"] is True
    second = client.post(f"/api/tasks/{task['id']}/results", json=result)
    assert second.status_code == 200
    assert second.json()["idempotent"] is True
    changed = {**result, "summary": "A different result"}
    conflict = client.post(f"/api/tasks/{task['id']}/results", json=changed)
    assert conflict.status_code == 409
    stale = {
        **result,
        "summary": "stale",
        "input_manifest_hash": "0" * 64,
        "claims": [
            {
                "assertion": "should not land",
                "provenance_kind": "observed",
                "support_status": "unreviewed",
            }
        ],
    }
    # Conflicting duplicate is rejected before the stale hash can be tested on this task.
    # Use a fresh task by checking quarantine on a new run.
    run_two = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "assisted", "workflow": "example"}
    ).json()
    client.post("/api/worker/tick")
    waiting = next(
        item
        for item in client.get(f"/api/runs/{run_two['id']}").json()["tasks"]
        if item["status"] == "waiting_native"
    )
    stale["project_id"] = waiting["project_id"]
    stale["run_id"] = waiting["run_id"]
    stale["task_id"] = waiting["id"]
    quarantined = client.post(f"/api/tasks/{waiting['id']}/results", json=stale)
    assert quarantined.status_code == 200
    assert quarantined.json()["status"] == "quarantined"
    assertions = [
        item["assertion"] for item in client.get(f"/api/projects/{project['id']}/claims").json()["claims"]
    ]
    assert "should not land" not in assertions


def test_events_replay_without_duplication(client) -> None:
    project = client.post(
        "/api/projects", json={"name": "Events", "data_class": "fixture", "fictional": True}
    ).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor()},
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "fixture", "workflow": "example"}
    ).json()
    client.post("/api/worker/tick")
    history = client.get(f"/api/runs/{run['id']}/events/history").json()
    seqs = [item["seq"] for item in history["events"]]
    assert seqs == sorted(seqs)
    assert len(seqs) == len(set(seqs))
    assert seqs
    replay = client.get(f"/api/runs/{run['id']}/events/history", params={"after_seq": seqs[0]}).json()
    assert all(item["seq"] > seqs[0] for item in replay["events"])
    assert seqs[0] not in {item["seq"] for item in replay["events"]}


def test_failed_branch_keeps_sibling(client) -> None:
    project = client.post("/api/projects", json={"name": "Branches"}).json()
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "fixture", "workflow": "branch-test"}
    ).json()
    client.post("/api/worker/tick")
    tasks = {item["skill"]: item["status"] for item in client.get(f"/api/runs/{run['id']}").json()["tasks"]}
    assert tasks["ok-branch"] == "succeeded"
    assert tasks["bad-branch"] == "failed"
    assert tasks["join"] == "queued"


def test_api_mode_is_refused_and_fixture_makes_no_network(client, monkeypatch) -> None:
    def explode(*_args, **_kwargs):
        raise AssertionError("network was attempted")

    monkeypatch.setattr(socket, "create_connection", explode)
    project = client.post(
        "/api/projects", json={"name": "Offline", "data_class": "fixture", "fictional": True}
    ).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor()},
    )
    refused = client.post(f"/api/projects/{project['id']}/runs", json={"mode": "api", "workflow": "example"})
    assert refused.status_code == 409
    assert refused.json()["error_code"] == "paid_api_disabled"
    created = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "fixture", "workflow": "example"}
    )
    assert created.status_code == 202
    ticked = client.post("/api/worker/tick")
    assert ticked.status_code == 200
    probe = client.post("/api/providers/hackernews/probe")
    assert probe.json()["probed_network"] is False
    assert probe.json()["enabled"] is False


def test_path_traversal_archive_is_rejected(client, tmp_path) -> None:
    project = client.post(
        "/api/projects", json={"name": "Zip", "data_class": "fixture", "fictional": True}
    ).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor()},
    )
    assert (
        client.put(
            f"/api/projects/{project['id']}/research/policy", json={"destinations": ["local", "native_grok"]}
        ).status_code
        == 200
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "assisted", "workflow": "example"}
    ).json()
    task = next(item for item in run["tasks"] if item["status"] == "waiting_native")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("../escape.txt")
        archive.writestr(info, "nope")
    response = client.post(
        f"/api/tasks/{task['id']}/results",
        content=buffer.getvalue(),
        headers={"Content-Type": "application/zip"},
    )
    assert response.status_code == 400
    assert response.json()["error_code"] == "path_traversal"
    assert not (tmp_path.parent / "escape.txt").exists()


def test_new_assumption_marks_artifacts_stale(client) -> None:
    project = client.post(
        "/api/projects", json={"name": "Stale", "data_class": "fixture", "fictional": True}
    ).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor()},
    )
    first = client.post(f"/api/projects/{project['id']}/finance/calculate", json={})
    assert first.status_code == 200
    artifact_id = next(item["id"] for item in first.json()["artifacts"] if item["kind"] == "workbook")
    changed = _customer()
    changed["annual_subscription_gbp"] = "5000"
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": changed, "vendor": _vendor(), "definition": "higher subscription"},
    )
    listing = client.get(f"/api/projects/{project['id']}").json()["artifacts"]
    stale = next(item for item in listing if item["id"] == artifact_id)
    assert stale["freshness"] == "stale"


def test_webhook_requires_verified_return_route(client, settings, monkeypatch) -> None:
    class FakeResponse:
        status_code = 200

    def fake_post(url, **kwargs):
        assert url == "https://example.test/hook"
        assert kwargs["headers"]["Authorization"].endswith("vl-canary-webhook-secret")
        return FakeResponse()

    monkeypatch.setattr("httpx.post", fake_post)
    settings.grok_routine_webhook_url = "https://example.test/hook"
    settings.grok_routine_webhook_secret = "vl-canary-webhook-secret"
    project = client.post("/api/projects", json={"name": "Hook"}).json()
    client.post(
        f"/api/projects/{project['id']}/assumptions",
        json={"customer": _customer(), "vendor": _vendor()},
    )
    assert (
        client.put(
            f"/api/projects/{project['id']}/research/policy", json={"destinations": ["local", "native_grok"]}
        ).status_code
        == 200
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "assisted", "workflow": "example"}
    ).json()
    task = next(item for item in run["tasks"] if item["status"] == "waiting_native")
    dispatched = client.post(f"/api/tasks/{task['id']}/dispatch")
    assert dispatched.status_code == 409
    assert dispatched.json()["error_code"] == "webhook_not_configured"
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "waiting_native"
    assert b"vl-canary-webhook-secret" not in dispatched.content
    cancelled = client.post(f"/api/runs/{run['id']}/cancel")
    assert cancelled.json()["remote_cancelled"] is False
    assert cancelled.json()["status"] == "cancel_requested"


def test_zero_budget_refuses_reservation(settings) -> None:
    import hashlib
    from pathlib import Path

    from venturelab.providers.ledger import BudgetDenied, CostLedger, RequestBound, RequestIntent

    Path(settings.app_db).parent.mkdir(parents=True, exist_ok=True)
    ledger = CostLedger(settings.app_db)
    intent = RequestIntent(
        "intent-disabled",
        "project",
        "run",
        "task",
        "operation",
        "fixture-model",
        hashlib.sha256(b"fixture request").hexdigest(),
        RequestBound(2, 5, 2, 2),
    )
    with pytest.raises(BudgetDenied, match="disabled"):
        ledger.reserve(intent)


def _client(application):
    from fastapi.testclient import TestClient

    test_client = TestClient(application, base_url="http://127.0.0.1")
    test_client.__enter__()
    assert test_client.get("/api/session", headers=ORIGIN).status_code == 200
    test_client.headers.update(ORIGIN)
    return test_client


def _customer() -> dict:
    return {
        "total_energy_bill_gbp": "120000",
        "addressable_share": "0.60",
        "reduction_on_addressable": "0.20",
        "annual_subscription_gbp": "4800",
        "annual_maintenance_gbp": "1200",
        "installation_gbp": "6000",
        "fictional": True,
    }


def _vendor() -> dict:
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
        "fictional": True,
    }
