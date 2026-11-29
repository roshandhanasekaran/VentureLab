def test_health_reports_paid_api_off(client) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["paid_api_enabled"] is False
    assert body["bind_host"] == "127.0.0.1"
    assert "XAI_API_KEY" not in response.text


def test_mutation_without_origin_is_rejected(settings) -> None:
    from fastapi.testclient import TestClient

    from venturelab.api.app import create_app

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as raw:
        response = raw.post("/api/projects", json={"name": "No origin"})
        assert response.status_code == 403
        assert response.json()["error_code"] == "origin_rejected"


def test_create_project_and_import_brief(client) -> None:
    created = client.post(
        "/api/projects",
        json={"name": "Practice", "objective": "Learn the workflow", "geography": "UK"},
    )
    assert created.status_code == 201
    project = created.json()
    assert project["data_class"] == "user"
    assert project["presented_as_research"] is False
    uploaded = client.post(
        f"/api/projects/{project['id']}/documents/text",
        json={"filename": "brief.md", "text": "A fictional practice brief."},
    )
    assert uploaded.status_code == 201
    assert uploaded.json()["record_status"] == "canonical"
    assert uploaded.json()["canonical_store"] == "pr2_document_store"
    from venturelab.services.operations import canonical_document_store

    assert canonical_document_store() == "pr2_document_store"
    sources = client.get(f"/api/projects/{project['id']}/sources")
    assert sources.json()["sources"][0]["title"] == "brief.md"
