"""Search the authenticated workbench without invoking a provider."""


def test_search_finds_cross_project_runs_and_treats_sql_wildcards_literally(client):
    p = client.post("/api/projects", json={"name": "Target %_ Workbench"}).json()["id"]
    assert client.post("/api/projects", json={"name": "Other Workbench"}).status_code == 201
    created = client.post(
        f"/api/projects/{p}/runs",
        json={"workflow": "branch-test", "mode": "fixture", "title": "Final %_ Run"},
    )
    assert created.status_code == 202, created.text
    run = created.json()["id"]
    by_term = client.get("/api/search", params={"q": "  %_  "})
    assert by_term.status_code == 200
    data = by_term.json()
    assert data["query"] == "%_"
    assert [r["id"] for r in data["projects"]] == [p]
    assert data["runs"] == [
        {"id": run, "project_id": p, "project_name": "Target %_ Workbench", "title": "Final %_ Run"}
    ]
    assert client.get("/api/search", params={"q": run}).json()["runs"] == data["runs"]
    assert client.get("/api/search", params={"q": " "}).json() == dict(
        query="", projects=[], runs=[], claims=[], sources=[]
    )
    assert client.get("/api/search", params={"q": "x" * 201}).status_code == 422
    client.cookies.clear()
    assert client.get("/api/search", params={"q": run}).status_code == 401
