from fastapi.testclient import TestClient

from venturelab.api.app import create_app
from venturelab.benchmarks.service import ensure_initial_run


def test_project_service_keeps_its_api_and_embeds_saved_benchmarks(settings, tmp_path):
    legacy = {"cases": [], "schema_version": 1, "model_version": "previous"}
    run = ensure_initial_run(tmp_path / "data" / "benchmarks.sqlite", runner=lambda: legacy)
    app = create_app(settings, serve_frontend=False)
    prefix = "/api/benchmarks/v1"
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get(f"{prefix}/health").json()["session_required"] is True
        assert client.get(f"{prefix}/latest").json() == legacy
        assert client.get(f"{prefix}/runs/{run['id']}").json() == legacy
        assert client.get("/api/health").json()["database"] == "sqlite"
        origin = {"Origin": settings.cors_origin_list()[0]}
        assert client.post(f"{prefix}/runs", headers=origin).status_code == 401
        client.get("/api/session", headers=origin)
        assert client.get(f"/api/runs/{run['id']}").status_code == 404
        assert client.post(f"{prefix}/runs", headers={"Origin": "https://outside.example"}).status_code == 403
        assert client.post(f"{prefix}/runs?arbitrary=yes", headers=origin).status_code == 422
        assert client.get(f"{prefix}/runs").json()["runs"] == [run]


def test_production_spa_deep_links_and_missing_assets(settings, tmp_path, monkeypatch):
    dist = tmp_path / "apps" / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>Portal</html>", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    app = create_app(settings)
    # HTML dispatch has no dependency on database startup.
    client = TestClient(app, base_url="http://127.0.0.1")
    for path in [
        "/p/example/brief",
        "/benchmarks/products/apple-iphone",
        "/benchmarks/evidence",
        "/settings",
        "/skills",
    ]:
        response = client.get(path)
        assert response.status_code == 200 and response.text == "<html>Portal</html>"
    assert client.get("/api/session").status_code == 200
    for path in ["/api/missing", "/assets/missing.js", "/benchmarks/missing.css", "/not-a-route"]:
        assert client.get(path).status_code == 404
