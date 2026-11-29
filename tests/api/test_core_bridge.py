"""The HTTP service calls Astra's registry and graph, and leaves the CLI checkpoint alone."""

from __future__ import annotations

from pathlib import Path

from venturelab.finance.presentation import DEMO_LABEL


def test_learning_and_skills_use_the_installed_registry(client) -> None:
    catalog = client.get("/api/skills")
    assert catalog.status_code == 200
    identifiers = {item["skill_id"] for item in catalog.json()["skills"]}
    assert "venturelab-learning" in identifiers
    assert len(identifiers) == 12
    learning = client.get("/api/learning")
    assert learning.status_code == 200
    body = learning.json()
    assert body["demo_label"] == DEMO_LABEL
    assert body["presented_as_research"] is False
    assert body["skill"]["skill_id"] == "venturelab-learning"
    roi = next(
        item for item in body["exercises"] if item["concept"] == "First-year ROI" or item.get("roi_fraction")
    )
    assert str(roi["annual_benefit"]).startswith("14400") or roi.get("roi_fraction") is not None
    saved = client.put(
        "/api/learning/roi",
        json={"explanation": "The denominator is the first-year cost.", "understands": False},
    )
    assert saved.status_code == 200
    exercise = saved.json()["exercises"][0]
    assert exercise["progress"] == "awaiting_review"
    assert "denominator" in exercise["learner_explanation"]
    unknown = client.put(
        "/api/learning/Supplemental finance", json={"explanation": "no", "understands": False}
    )
    assert unknown.status_code == 404


def test_graph_fixture_does_not_write_the_cli_checkpoint(client, settings) -> None:
    first = client.post("/api/graph/fixture")
    assert first.status_code == 200
    payload = first.json()
    assert payload["cli_checkpoint_used"] is False
    assert payload["checkpoint_file"] == "venturelab-app-graph-checkpoints.sqlite"
    assert payload["snapshot"]["run_id"] == "dashboard-graph-fixture"
    checkpoint = Path(settings.app_db).resolve().with_name("venturelab-app-graph-checkpoints.sqlite")
    assert checkpoint.exists()
    assert not checkpoint.with_name("checkpoints.sqlite").exists()
    second = client.post("/api/graph/fixture")
    assert second.status_code == 200
    assert second.json()["snapshot"]["sequence"] == payload["snapshot"]["sequence"]
    legacy = client.post("/api/worker/fixture-checkpoint", json={"thread_id": "thread-1"})
    assert legacy.status_code == 200
    assert legacy.json()["checkpoint_file"] != "checkpoints.sqlite"
