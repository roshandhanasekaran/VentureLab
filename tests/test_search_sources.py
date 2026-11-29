"""Search and the evidence inspector must apply local, version-specific rights."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from venturelab.contracts import Claim
from venturelab.research.social import ParsedPost, record_posts
from venturelab.research.store import ResearchStore
from venturelab.services.project_sources import search_claims, search_titles, visible_claims
from venturelab.storage.orm import ClaimRow, ClaimSourceRow, SourceRow
from venturelab.util import utcnow


def _project(client, name):
    response = client.post("/api/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _upload(client, pid, sid, name, body):
    response = client.post(
        f"/api/projects/{pid}/documents/text", json={"document_id": sid, "filename": name, "text": body}
    )
    assert response.status_code == 201, response.text
    version = response.json()["version"]
    return client.get(f"/api/projects/{pid}/research/sources/{sid}/versions/{version}").json()["passages"][0][
        "source"
    ]


def _grant(client, pid, ref, destinations):
    response = client.put(
        f"/api/projects/{pid}/research/grants",
        json={k: ref[k] for k in ("source_id", "version")} | {"destinations": destinations},
    )
    assert response.status_code == 200, response.text


def _old_source(pid, sid, title):
    return SourceRow(
        id=sid,
        project_id=pid,
        title=title,
        content_hash="a" * 64,
        source_type="document",
        access_status="local",
        created_at=utcnow(),
        extracted_text="Private original content",
    )


def _research_claim(pid, cid, assertion, citations, version=1):
    return Claim.model_validate(
        {
            "schema_version": 1,
            "project_id": pid,
            "claim_id": cid,
            "version": version,
            "assertion": assertion,
            "provenance_kind": "observed",
            "support_status": "unreviewed",
            "scope": "One site",
            "unit": "kWh",
            "citations": citations,
            "caveats": ["One observation."],
        }
    )


def test_source_search_preserves_revisions_and_hides_revoked_shadow(client):
    pid = _project(client, "Two revisions")
    denied = _project(client, "Project is private")
    one = _upload(client, pid, "s-meter", "Heating first.md", "Private paragraph one")
    two = _upload(client, pid, "s-meter", "Heating second.md", "Private paragraph two")
    _grant(client, pid, two, [])
    _upload(client, denied, "s-other", "Heating across projects.md", "Private project")
    client.put(f"/api/projects/{denied}/research/policy", json={"destinations": []}).raise_for_status()
    with client.app.state.session_factory() as session:
        session.add_all(
            [
                _old_source(pid, "s-meter", "Heating duplicated old title"),
                _old_source(pid, "z-legacy", "Heating legacy"),
            ]
        )
        session.commit()
        expected = [
            {
                "id": "s-meter",
                "project_id": pid,
                "version": 1,
                "title": "Heating first.md",
                "store": "canonical",
            },
            {"id": "z-legacy", "project_id": pid, "version": 1, "title": "Heating legacy", "store": "legacy"},
        ]
        assert search_titles(session, "heating") == expected
        assert search_titles(session, "s-meter") == expected[:1]
        assert not search_titles(session, "duplicated")
        assert not search_titles(session, "private paragraph")
    _grant(client, pid, two, ["local"])
    _grant(client, pid, one, [])
    with client.app.state.session_factory() as session:
        by_id = search_titles(session, "S-METER")
        assert [(r["version"], r["title"]) for r in by_id] == [(2, "Heating second.md")]


def test_all_three_citation_paths_enforce_current_grants_before_limit(client, settings):
    pid = _project(client, "Research")
    allowed = _upload(client, pid, "doc-allowed", "Allowed source.md", "One meter recorded five.")
    hidden = _upload(client, pid, "doc-denied", "Withdrawn source.md", "Sensitive passage.")
    _grant(client, pid, hidden, [])
    with ResearchStore(settings.app_db) as research:
        research.save_claim(_research_claim(pid, "r-forbidden", "Meter secret", [allowed, hidden]))
        research.save_claim(_research_claim(pid, "r-allowed", "Meter observation one", [allowed]))
        research.save_claim(_research_claim(pid, "r-allowed", "Meter observation two", [allowed], version=2))
    with client.app.state.session_factory() as session:
        for cid in ("a-forbidden", "b-review", "c-legacy", "z-permitted"):
            session.add(
                ClaimRow(
                    id=cid,
                    project_id=pid,
                    assertion="A meter statement",
                    provenance_kind="observed",
                    created_at=utcnow(),
                )
            )
        session.add(_old_source(pid, "doc-denied", "Legacy record shadow"))
        session.flush()
        session.add(ClaimSourceRow(id="legacy-ref", source_id="doc-denied", claim_id="c-legacy"))
        for cid, ref in (("a-forbidden", hidden), ("b-review", hidden), ("z-permitted", allowed)):
            if cid == "b-review":
                session.execute(
                    text("""CREATE TABLE IF NOT EXISTS app_passage_reviews(
                    project_id TEXT,claim_id TEXT,source_id TEXT,version INTEGER,locator TEXT)""")
                )
                session.execute(
                    text("INSERT INTO app_passage_reviews VALUES(:pid,:id,:source_id,:version,:locator)"),
                    dict(pid=pid, id=cid, **ref),
                )
            else:
                session.execute(
                    text("INSERT INTO app_native_claim_refs VALUES(:id,:source_id,:version,:locator)"),
                    dict(id=cid, **ref),
                )
        session.commit()
        expected = [
            ("r-allowed", 2, "research"),
            ("r-allowed", 1, "research"),
            ("z-permitted", 1, "workbench"),
        ]
        search = search_claims(session, "meter")
        inspector = visible_claims(session, pid)
        assert [(r["id"], r["version"], r["store"]) for r in search] == expected
        assert [(r["id"], r["version"], r["store"]) for r in inspector] == expected
        assert search_claims(session, "meter", limit=1) == search[:1]
        assert inspector[0]["citations"] == [allowed]
        assert inspector[0]["units"] == "kWh" and inspector[0]["caveats"] == "One observation."
        assert inspector[-1]["citations"] == [allowed]
        assert search_claims(session, "z-permitted") == search[-1:]
    client.put(f"/api/projects/{pid}/research/policy", json={"destinations": []}).raise_for_status()
    with client.app.state.session_factory() as session:
        assert not search_claims(session, "meter") and not visible_claims(session, pid)


def test_expired_signal_hides_source_and_claim(client, settings, tmp_path):
    pid = _project(client, "Social evidence")
    with ResearchStore(settings.app_db) as research:
        signal = record_posts(
            research,
            tmp_path,
            project_id=pid,
            posts=(
                ParsedPost(
                    "github",
                    "sample",
                    "https://github.com/example/issues/1",
                    None,
                    None,
                    None,
                    "Past meeting notes described a heating problem.",
                ),
            ),
            hypothesis="Meter reliability",
            retrieved_at=datetime.now(UTC) - timedelta(days=7),
            route="curated",
            fictional=False,
            retention_days=1,
        )[0]
        ref = signal.source.model_dump(mode="json")
        research.save_claim(_research_claim(pid, "expired-claim", "Sensitive expired meter", [ref]))
    with client.app.state.session_factory() as session:
        assert not search_titles(session, ref["source_id"])
        assert not search_claims(session, "expired") and not visible_claims(session, pid)
