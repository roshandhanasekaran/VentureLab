from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from threading import Barrier, Event

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from venturelab.benchmarks.service import benchmark_router, create_app, ensure_initial_run

LOCAL_URL = "http://127.0.0.1:8765"
BENCHMARK_API = "/api/benchmarks/v1"


def test_standalone_namespaces_share_one_store_and_security_policy(tmp_path):
    calls = []

    def runner():
        calls.append(1)
        return {"edition": len(calls)}

    with TestClient(create_app(tmp_path / "bench.sqlite", runner=runner), base_url=LOCAL_URL) as client:
        assert client.get(f"{BENCHMARK_API}/health").json() == client.get("/api/health").json()
        assert client.get(f"{BENCHMARK_API}/latest").status_code == 404
        old = client.post("/api/runs").json()
        assert client.get(f"{BENCHMARK_API}/runs/{old['id']}").json() == {"edition": 1}
        for prefix in (BENCHMARK_API, "/api"):
            assert (
                client.post(prefix + "/runs", headers={"Origin": "https://outside.example"}).status_code
                == 403
            )
            assert client.post(prefix + "/runs", json={"options": []}).status_code == 422
        new = client.post(f"{BENCHMARK_API}/runs").json()
        assert client.get(f"/api/runs/{new['id']}").json() == {"edition": 2}
        assert client.get("/api/benchmarks").json() == client.get(f"{BENCHMARK_API}/latest").json()
        assert (
            client.get(f"{BENCHMARK_API}/runs").json()
            == client.get("/api/runs").json()
            == {"runs": [new, old]}
        )
        assert calls == [1, 1]


def test_embedded_router_respects_host_deps_and_project_run_contract(tmp_path):
    host = FastAPI()

    @host.get("/api/health")
    def portal_health():
        return {"service": "workbench"}

    @host.get("/api/runs/{run_id}")
    def project_run(run_id: str):
        return {"project_run_id": run_id}

    def session_required(request: Request):
        if request.cookies.get("local-session") != "example":
            raise HTTPException(401)

    host.include_router(
        benchmark_router(tmp_path / "bench.sqlite", runner=lambda: {"cases": []}),
        dependencies=[Depends(session_required)],
    )
    with TestClient(host) as client:
        assert client.get("/api/health").json() == {"service": "workbench"}
        assert client.get("/api/runs/old").json() == {"project_run_id": "old"}
        assert client.get("/api/benchmarks").status_code == 404
        assert client.get("/api/runs").status_code == 404
        assert client.post(f"{BENCHMARK_API}/runs").status_code == 401
        client.cookies.set("local-session", "example")
        assert client.get(f"{BENCHMARK_API}/runs").json() == {"runs": []}
        created = client.post(f"{BENCHMARK_API}/runs")
        assert created.status_code == 201
        run_id = created.json()["id"]
        assert client.get(f"{BENCHMARK_API}/runs/{run_id}").json() == {"cases": []}
        assert client.get(f"/api/runs/{run_id}").json() == {"project_run_id": run_id}


def test_default_runner_serves_observed_product_comparisons(tmp_path):
    database = tmp_path / "products.sqlite"
    first = ensure_initial_run(database)
    with TestClient(create_app(database), base_url=LOCAL_URL) as client:
        latest = client.get("/api/benchmarks").json()
        assert latest["schema_version"] == 1
        cases = {case["id"]: case for case in latest["cases"]}
        assert cases["apple-ipad"]["inputs"]["current_net_sales_usd_millions"] == 26_694
        assert client.get("/api/runs/" + first["id"]).json() == latest
        second = client.post("/api/runs")
        assert second.status_code == 201 and second.json()["id"] != first["id"]
        assert client.get("/api/runs").json()["runs"] == [second.json(), first]


def test_reruns_are_independent_immutable_snapshots_across_restart(tmp_path):
    database = tmp_path / "nested" / "bench.sqlite"
    data = {"schema_version": 1, "cases": [{"product": "Example", "values": []}]}

    def runner():
        values = data["cases"][0]["values"]
        values.append(len(values) + 1)
        return data

    with TestClient(create_app(database, runner=runner), base_url=LOCAL_URL) as client:
        assert client.get("/api/health").json()["service"] == "venturelab-benchmarks"
        assert client.get("/api/benchmarks").status_code == 404
        assert client.get("/api/runs").json() == {"runs": []}
        first = client.post("/api/runs", headers={"Origin": LOCAL_URL})
        assert first.status_code == 201
        first_data = deepcopy(data)
        one = first.json()
        assert datetime.fromisoformat(one["created_at"]).utcoffset().total_seconds() == 0
        two = client.post("/api/runs").json()
        assert one["id"] != two["id"]
        assert client.get("/api/benchmarks").json() == data
        assert client.get("/api/runs").json()["runs"] == [two, one]
        assert client.get(f"/api/runs/{one['id']}").json() == first_data

    def unexpected():
        pytest.fail("history reads must not run the benchmarks")

    assert ensure_initial_run(database, runner=unexpected) == two
    with TestClient(create_app(database, runner=unexpected), base_url=LOCAL_URL) as client:
        assert client.get(f"/api/runs/{two['id']}").json() == data
        assert client.get(f"/api/runs/{one['id']}").json() == first_data
        assert client.get("/api/runs/absent").status_code == 404


def test_failed_run_preserves_completed_result(tmp_path):
    database = tmp_path / "history.sqlite"
    snapshot = {"cases": ["first"]}
    first = ensure_initial_run(database, runner=lambda: snapshot)

    def failing():
        raise ValueError("incomplete calculation")

    with TestClient(create_app(database, runner=failing), base_url=LOCAL_URL) as client:
        result = client.post("/api/runs")
        assert result.status_code == 500
        assert client.get("/api/runs").json()["runs"] == [first]
        assert client.get("/api/benchmarks").json() == snapshot


def test_concurrent_bootstrap_only_runs_once(tmp_path):
    database = tmp_path / "initial.sqlite"
    barrier = Barrier(3)
    calls = []

    def counted():
        calls.append(1)
        return {"cases": []}

    def begin(_):
        barrier.wait(timeout=10)
        return ensure_initial_run(database, runner=counted)

    with ThreadPoolExecutor(max_workers=3) as threads:
        results = list(threads.map(begin, range(3)))
    assert results.count(results[0]) == 3
    assert calls == [1]


def test_latest_during_rerun_returns_the_previous_complete_snapshot(tmp_path):
    database = tmp_path / "in-progress.sqlite"
    one = ensure_initial_run(database, runner=lambda: {"edition": 1})
    calculating, finish = Event(), Event()

    def rerun():
        calculating.set()
        if not finish.wait(timeout=5):
            raise RuntimeError("calculation timed out")
        return {"edition": 2}

    with TestClient(create_app(database, runner=rerun), base_url=LOCAL_URL) as client:
        with ThreadPoolExecutor(max_workers=1) as workers:
            active = workers.submit(client.post, "/api/runs")
            try:
                assert calculating.wait(timeout=5)
                assert client.get("/api/benchmarks").json() == {"edition": 1}
                assert client.get("/api/runs").json() == {"runs": [one]}
            finally:
                finish.set()
            assert active.result().status_code == 201
        assert client.get("/api/benchmarks").json() == {"edition": 2}


def test_local_origin_and_fixed_input_boundary(tmp_path):
    with TestClient(create_app(tmp_path / "bench.sqlite", runner=lambda: {}), base_url=LOCAL_URL) as client:
        for origin in ("https://example.org", "null", "http://localhost:8000", LOCAL_URL + "/bad"):
            assert client.post("/api/runs", headers={"Origin": origin}).status_code == 403
        assert client.post("/api/runs", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.post("/api/runs", headers={"Host": "dns.example.org"}).status_code == 403
        assert client.get("/api/benchmarks", headers={"Host": "dns.example.org"}).status_code == 403
        assert client.post("/api/runs", json={"url": "http://example.org"}).status_code == 422
        assert client.post("/api/runs?path=external").status_code == 422
        assert client.get("/api/runs").json()["runs"] == []
        assert client.post("/api/runs", headers={"Origin": LOCAL_URL}).status_code == 201


def test_frontend_and_api_share_origin_without_serving_database(tmp_path):
    assets = tmp_path / "dist"
    assets.mkdir()
    (assets / "index.html").write_text("<main>Benchmark history</main>")
    database = tmp_path / "bench.sqlite"
    with TestClient(create_app(database, frontend=assets, runner=lambda: {}), base_url=LOCAL_URL) as client:
        assert client.get("/").text == "<main>Benchmark history</main>"
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/bench.sqlite").status_code == 404
    with pytest.raises(ValueError, match="outside the frontend"):
        create_app(assets / "bench.sqlite", frontend=assets)
