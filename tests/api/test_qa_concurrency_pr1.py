"""Concurrency against a real uvicorn server on loopback (QA proposal).

A response that says committed=true must match what is in the database.
"""

from __future__ import annotations

import socket
import sqlite3
import threading
import time

import httpx
import pytest
import uvicorn

from venturelab.api.app import create_app

ORIGIN = {"Origin": "http://127.0.0.1:5173"}
CUSTOMER = {
    "total_energy_bill_gbp": "120000",
    "addressable_share": "0.60",
    "reduction_on_addressable": "0.20",
    "annual_subscription_gbp": "4800",
    "annual_maintenance_gbp": "1200",
    "installation_gbp": "6000",
}
VENDOR = {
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
}


@pytest.fixture
def server(settings):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    instance = uvicorn.Server(config)
    thread = threading.Thread(target=instance.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(base + "/api/health", timeout=0.5)
            break
        except httpx.HTTPError:
            time.sleep(0.05)
    yield base
    instance.should_exit = True
    thread.join(timeout=5)


def _client(base: str) -> httpx.Client:
    client = httpx.Client(base_url=base, headers=ORIGIN, timeout=30)
    assert client.get("/api/session").status_code == 200
    return client


def _waiting_task(base: str) -> dict:
    client = _client(base)
    project = client.post("/api/projects", json={"name": "Concurrency"}).json()
    client.post(f"/api/projects/{project['id']}/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR})
    assert (
        client.put(
            f"/api/projects/{project['id']}/research/policy", json={"destinations": ["local", "native_grok"]}
        ).status_code
        == 200
    )
    run = client.post(
        f"/api/projects/{project['id']}/runs", json={"mode": "assisted", "workflow": "example"}
    ).json()
    return next(t for t in run["tasks"] if t["status"] == "waiting_native")


def _hammer(n, target):
    barrier = threading.Barrier(n)
    threads = [threading.Thread(target=target, args=(i, barrier)) for i in range(n)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def test_concurrent_conflicting_results_never_report_a_lost_commit(server, settings) -> None:
    task = _waiting_task(server)
    told: list[str] = []

    def post(i, barrier):
        client = _client(server)
        body = {
            "schema_version": 1,
            "project_id": task["project_id"],
            "run_id": task["run_id"],
            "task_id": task["id"],
            "input_manifest_hash": task["input_manifest_hash"],
            "status": "succeeded",
            "summary": f"variant {i}",
            "claims": [],
            "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
        }
        barrier.wait()
        response = client.post(f"/api/tasks/{task['id']}/results", json=body)
        if response.status_code == 200 and response.json().get("committed") is True:
            told.append(body["summary"])

    _hammer(8, post)
    time.sleep(1.0)  # FastAPI runs the yield-dependency commit after the response is sent
    stored = [
        row[0]
        for row in sqlite3.connect(settings.app_db).execute(
            "SELECT json_extract(body,'$.summary') FROM wf_results WHERE task_id=?", (task["id"],)
        )
    ]
    assert len(stored) == 1 and told == stored, f"clients told committed: {sorted(told)}; persisted: {stored}"


def test_concurrent_demo_seed_has_no_server_error(server) -> None:
    codes: list[int] = []

    def seed(_i, barrier):
        client = _client(server)
        barrier.wait()
        codes.append(client.post("/api/demo/seed").status_code)

    _hammer(5, seed)
    assert all(code < 500 for code in codes), sorted(codes)


def test_same_document_twice_is_one_source(server, settings) -> None:
    client = _client(server)
    project = client.post("/api/projects", json={"name": "Duplicate import"}).json()
    codes = []
    for _ in range(2):
        codes.append(
            client.post(
                f"/api/projects/{project['id']}/documents/text",
                json={"text": "Identical brief", "filename": "b.md"},
            ).status_code
        )
    assert all(code < 500 for code in codes), codes
    sources = client.get(f"/api/projects/{project['id']}/sources").json()["sources"]
    assert len(sources) == 1, [s["id"] for s in sources]
