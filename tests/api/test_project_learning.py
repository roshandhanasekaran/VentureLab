from pathlib import Path

from venturelab.backup import transfer
from venturelab.curriculum import CurriculumStore


def test_project_curriculum_preserves_attempts_and_separates_mastery(client, settings, tmp_path):
    project = client.post("/api/projects", json={"name": "Pilot study"}).json()["id"]
    base = "/api/projects/" + project
    assert client.get(base + "/curriculum").status_code == 404
    baseline = client.post(base + "/curriculum/baseline").json()
    assert len(baseline["concepts"]) == 9
    topic = baseline["concepts"][0]["concept_id"]
    path = base + "/learning/" + topic
    assert client.get(path).json()["mastery_status"] == "not_started"
    result = client.post(
        path + "/explanations",
        json={"explanation": "My assumption depends on renewal at the twelve-month anniversary."},
    )
    assert result.status_code == 201, result.text
    assert client.get(path).json()["mastery_status"] == "explanation_recorded"
    assert (
        client.post(path + "/assessments", json={"mastered": True, "rationale": "Human review."}).status_code
        == 403
    )
    backup = tmp_path / "backup"
    transfer(Path(settings.data_root), backup)
    restored = tmp_path / "restored"
    transfer(backup, restored, restore=True)
    assert not (restored / "session.secret").exists()
    from venturelab.curriculum.learning import lesson

    previous = lesson(CurriculumStore(restored / Path(settings.app_db).name), project, topic)
    assert list(previous["explanations"]) == client.get(path).json()["explanations"]


def test_project_experiment_needs_scoped_evidence(client):
    base = "/api/projects/" + client.post("/api/projects", json={"name": "Pilot study"}).json()["id"]
    assert client.get(base + "/experiments").json()["experiments"] == []
    fields = dict(
        experiment_id="trial-a",
        hypothesis="Buyers want a local pilot.",
        expected_observation="A signed pilot order.",
        stopping_criterion="No order after ten visits.",
        owner="Project lead",
    )
    assert client.post(base + "/experiments", json=fields).status_code == 201
    path = base + "/experiments/trial-a/outcomes"
    result = client.post(
        path,
        json={
            "evidence_kind": "paid_pilot",
            "observation": "A purchase was reported.",
            "reference_id": "unverified",
        },
    )
    assert result.status_code == 422
    result = client.post(
        path,
        json={"evidence_kind": "simulated", "observation": "A rehearsal highlighted an unclear question."},
    )
    assert result.status_code == 200
    assert client.get(base + "/experiments").json()["primary_evidence_count"] == 0
    assert client.get("/api/projects/unknown/experiments").status_code == 404


def test_private_discovery_notes_pin_the_recorded_version(client):
    owner = client.post("/api/projects", json={"name": "Water controls"}).json()["id"]
    base = "/api/projects/" + owner
    record = client.post(
        base + "/discovery/notes",
        json={
            "kind": "interview",
            "title": "Operations buyer",
            "recorded_on": "2026-11-29",
            "notes": "The interviewee described a manual purchasing process.",
        },
    )
    assert record.status_code == 201, record.text
    ref = record.json()
    plan = dict(
        experiment_id="buyer-trial",
        hypothesis="Operators approve small orders.",
        expected_observation="An order is approved within the month.",
        stopping_criterion="Stop after ten interviews.",
        owner="Research lead",
    )
    assert client.post(base + "/experiments", json=plan).status_code == 201
    outcome = client.post(
        base + "/experiments/buyer-trial/outcomes",
        json={
            "evidence_kind": "interview",
            "observation": "The buyer needs approval above the local limit.",
            "reference_id": ref["reference_id"],
            "reference_version": ref["reference_version"],
        },
    )
    assert outcome.status_code == 200, outcome.text
    assert outcome.json()["support_class"] == "primary"
    assert client.get(base + "/experiments").json()["primary_evidence_count"] == 1


def test_installed_skill_example_and_validation(client):
    route = "/api/skills/venturelab-finance"
    definition = client.get(route).json()
    assert definition["pin"]["skill_id"] == "venturelab-finance"
    result = client.post(route + "/run", json=definition["example"])
    assert result.status_code == 200 and result.json()["result"]["status"] == "succeeded"
    assert client.post(route + "/run", json={"incorrect": "shape"}).status_code == 422
