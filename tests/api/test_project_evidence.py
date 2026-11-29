"""Exercise the real project session, immutable source refs, and current egress policy."""

from venturelab.services.operations import get_project
from venturelab.services.project_sources import native_inputs


def project(client, name):
    res = client.post("/api/projects", json={"name": name})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def post_source(client, pid, text):
    res = client.post(
        f"/api/projects/{pid}/research/sources", json={"url": "https://example.org/meter", "text": text}
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_import_history_and_per_destination_revocation(client, monkeypatch):
    pid = project(client, "Research")
    other = project(client, "Separate project")
    base = f"/api/projects/{pid}/research"
    one = post_source(client, pid, "The first set of readings.")
    assert post_source(client, pid, "The first set of readings.")["source"]["version"] == 1
    two = post_source(client, pid, "Corrected readings.")
    assert two["source"]["version"] == 2
    pin = one["passages"][0]
    sid = pin["source_id"]
    assert (
        client.get(f"{base}/sources/{sid}/versions/1").json()["passages"][0]["text"]
        == "The first set of readings."
    )
    assert client.get(f"/api/projects/{other}/research/sources/{sid}/versions/1").status_code == 404
    policy = {"destinations": ["local", "native_grok", "typesafe"]}
    assert client.put(f"{base}/policy", json=policy).status_code == 200
    grant = {"source_id": sid, "version": 1, **policy}
    assert client.put(f"{base}/grants", json=grant).status_code == 200
    with client.app.state.session_factory() as s:
        parent = get_project(s, pid)
        _, captured = native_inputs(s, parent, pins=[pin])
        assert captured[0].chunk.text == "The first set of readings."
        assert native_inputs(s, parent)[1] == []  # version two has no external grant
    monkeypatch.setenv("VENTURELAB_JUDGMENTS", "demo")
    monkeypatch.setenv("VENTURELAB_JUDGMENTS_LOG", str(client.app.state.settings.app_db) + ".jev")
    r = client.post(f"{base}/advice", json={"purpose": "document_kind", "passage": pin})
    assert r.status_code == 200, r.text
    assert r.json()["advisory_only"]
    assert client.put(f"{base}/grants", json={**grant, "destinations": ["local"]}).status_code == 200
    r = client.post(f"{base}/advice", json={"purpose": "document_kind", "passage": pin})
    assert r.status_code == 403, r.text
    assert "The first set" not in r.text
    import pytest

    from venturelab.errors import AppError

    with client.app.state.session_factory() as s, pytest.raises(AppError, match="grant"):
        native_inputs(s, get_project(s, pid), pins=[pin])


def test_uploaded_document_visible_as_pinned_source(client):
    pid = project(client, "Reference upload")
    res = client.post(
        f"/api/projects/{pid}/documents",
        data={
            "text": ("Paragraph one. " * 12).strip() + "\n\n" + ("Paragraph two. " * 12).strip(),
            "filename": "assessment.md",
        },
    )
    assert res.status_code == 201, res.text
    source = client.get(f"/api/projects/{pid}/research/sources").json()["items"][0]
    version = client.get(f"/api/projects/{pid}/research/sources/{source['source_id']}/versions/1")
    assert version.status_code == 200, version.text
    chunks = version.json()["passages"]
    assert [c["text"] for c in chunks] == [("Paragraph one. " * 12).strip(), ("Paragraph two. " * 12).strip()]
    assert len({c["source"]["locator"] for c in chunks}) == 2


def test_only_review_can_promote_claim_and_dissent_survives(client):
    from venturelab.storage.orm import ClaimRow
    from venturelab.util import utcnow

    pid = project(client, "Review")
    base = f"/api/projects/{pid}/research"
    pin = post_source(client, pid, "The meter supplied one hour of readings.")["passages"][0]
    with client.app.state.session_factory() as session:
        session.add(
            ClaimRow(
                id="candidate",
                project_id=pid,
                task_id="research-agent",
                assertion="The meter supplied one hour of readings.",
                provenance_kind="observed",
                scope="The supplied meter and observed hour",
                created_at=utcnow(),
            )
        )
        session.commit()
    body = {
        "claim_id": "candidate",
        "passage": pin,
        "verdict": "supports",
        "rationale": "I compared the meter, duration and surrounding passage.",
    }
    res = client.post(base + "/reviews", json=body)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "supported"
    res = client.post(
        base + "/reviews",
        json={
            **body,
            "verdict": "contradicts",
            "rationale": "The meter description differs from the reviewed installation.",
        },
    )
    assert res.json()["status"] == "disputed"
    assert client.post(base + "/reviews", json=body).json()["status"] == "disputed"
    assert client.post(base + "/reviews", json={**body, "reviewer_id": "jev"}).status_code == 422


def test_document_original_and_versioned_grants_survive_new_content(client):
    pid = project(client, "Originals")
    base = f"/api/projects/{pid}"

    def upload(text):
        r = client.post(
            base + "/documents/text", json={"filename": "report.md", "document_id": "report", "text": text}
        )
        assert r.status_code == 201, r.text
        return r.json()

    assert upload("Before.")["version"] == 1
    assert upload("After.")["version"] == 2
    original = client.get(base + "/research/sources/report/versions/1/original")
    assert original.content == b"Before."
    assert original.headers["content-disposition"] == "attachment"
    assert (
        client.put(
            base + "/research/grants", json={"source_id": "report", "version": 1, "destinations": []}
        ).status_code
        == 200
    )
    assert client.get(base + "/research/sources/report/versions/1/original").status_code == 403


def test_curated_signals_and_public_projects_keep_their_source(client):
    import json
    from pathlib import Path

    pid = project(client, "Public programmes")
    base = f"/api/projects/{pid}/research"
    item = {
        "platform": "linkedin",
        "url": "https://example.org/post/1",
        "excerpt": "A participant described repeated meter failures.",
        "hypothesis": "Does meter reliability affect maintenance costs?",
        "classification": "first_hand",
    }
    assert client.post(base + "/signals", json=item).json()["created"] == 1
    assert client.post(base + "/signals", json=item).json()["created"] == 0
    signals = client.get(base + "/signals").json()["signals"]
    assert len(signals) == 1 and signals[0]["data_label"] == "curated_unverified"
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "research" / "cordis.json"
    data = json.loads(fixture.read_text())
    assert client.post(base + "/public-data/cordis", json=data).status_code == 200
    assert client.post(base + "/public-data/cordis", json=data).status_code == 200
    result = client.get(base + "/organisations").json()
    assert len(result["consortia"]) == 1
    assert result["consortia"][0]["grant_contribution"] == "800000"
    assert result["consortia"][0]["total_cost"] == "1000000"
    assert result["relationships"] and all(r["sources"] for r in result["relationships"])
    ref = result["relationships"][0]["sources"][0]
    src = client.get(f"{base}/sources/{ref['source_id']}/versions/{ref['version']}").json()
    assert src["source"]["data_label"] == "curated_unverified"
    assert ref["locator"] in {p["source"]["locator"] for p in src["passages"]}
