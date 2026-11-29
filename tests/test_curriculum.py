"""Public EnterpriseTECH placeholders stay empty until a sourced requirement arrives."""

import json

import pytest

from venturelab.curriculum import (
    ASSESSMENT_QUOTATION,
    PUBLIC_URL,
    ConstraintConflict,
    CurriculumStore,
    SuppliedRequirement,
    VersionConflict,
)
from venturelab.skills import CATALOG_SKILL_IDS


def _practice(**overrides):
    body = dict(
        requirement_id="req-practice-report",
        deliverable="practice commercial note",
        workflow_id="venturelab-publish",
        basis="practice",
        source_id="user-practice",
        locator="user-selected practice requirement",
        page=None,
        word_limit=500,
        page_limit=None,
        slide_limit=None,
        duration_seconds=None,
        permitted_processing=("local",),
        alignment_status="provisional",
    )
    body.update(overrides)
    return SuppliedRequirement(**body)


def test_public_baseline_has_no_limits_and_no_confirmed_alignment(tmp_path):
    store = CurriculumStore(tmp_path / "curriculum.sqlite")
    first = store.install_public_baseline("project-a")
    second = store.install_public_baseline("project-a")
    assert second["version"] == first["version"] == 1
    assert first["source"]["url"] == PUBLIC_URL
    assert first["source"]["retrieved_on"] == "2026-11-29"
    assert first["source"]["private_pack"] == "not_supplied"
    assert first["source"]["programme_dates_are_assignment_deadlines"] is False
    assert first["source"]["assessment_quotation"] == ASSESSMENT_QUOTATION
    assert first["source"]["endorsement"] == "none"
    assert "40-hour lecture and workshop intensive" in first["source"]["programme_structure"]
    assert {item["cohort"] for item in first["source"]["programme_dates"]} == {"19", "20"}
    assert first["concepts"]
    assert {item["alignment_status"] for item in first["concepts"]} <= {"provisional", "unmapped"}
    finance = next(item for item in first["concepts"] if item["concept_id"] == "supplemental-finance")
    assert finance["alignment_status"] == "unmapped"
    assert finance["locator"] is None
    assert finance["official_source_id"] is None
    for concept in first["concepts"]:
        assert concept["workflow_id"] in CATALOG_SKILL_IDS
        assert all(note["supports_numeric_limit"] is False for note in concept["evidence"])
        if concept["concept_id"] != "supplemental-finance":
            assert concept["alignment_status"] == "provisional"
            assert concept["locator"]
    for requirement in first["requirements"]:
        assert requirement["alignment_status"] == "provisional"
        assert requirement["supplied"] is False
        assert requirement["permitted_processing"] == ["local"]
        assert requirement["source_id"] == "S17"
        assert requirement["page"] is None
        assert requirement["word_limit"] is None
        assert requirement["page_limit"] is None
        assert requirement["slide_limit"] is None
        assert requirement["duration_seconds"] is None
    encoded = json.dumps(first["requirements"])
    assert "3000" not in encoded
    assert "40" not in encoded


def test_supplied_practice_limit_does_not_rewrite_the_public_version(tmp_path):
    store = CurriculumStore(tmp_path / "curriculum.sqlite")
    store.install_public_baseline("project-a")
    updated = store.add_supplied_requirement("project-a", _practice(), expected_version=1)
    assert updated["version"] == 2
    practice = next(
        item for item in updated["requirements"] if item["requirement_id"] == "req-practice-report"
    )
    assert practice["word_limit"] == 500
    assert practice["basis"] == "practice"
    assert practice["alignment_status"] == "provisional"
    public_report = next(item for item in updated["requirements"] if item["requirement_id"] == "req-report")
    assert public_report["word_limit"] is None
    original = store.snapshot("project-a", 1)
    assert all(item["word_limit"] is None for item in original["requirements"])
    with pytest.raises(VersionConflict):
        store.add_supplied_requirement("project-a", _practice(requirement_id="req-late"), expected_version=1)
    assert store.snapshot("project-a")["version"] == 2


def test_cohort_limits_need_a_source_and_conflicts_stay_unconfirmed(tmp_path):
    store = CurriculumStore(tmp_path / "curriculum.sqlite")
    store.install_public_baseline("project-a")
    with pytest.raises(ValueError, match="provisional"):
        store.add_supplied_requirement(
            "project-a", _practice(alignment_status="confirmed"), expected_version=1
        )
    with pytest.raises(ValueError, match="positive integer"):
        store.add_supplied_requirement("project-a", _practice(word_limit=True), expected_version=1)
    confirmed = SuppliedRequirement(
        "req-pack-report",
        "commercial feasibility report",
        "venturelab-publish",
        "cohort",
        "pack-2026",
        "page 4, report length",
        4,
        1200,
        None,
        None,
        None,
        ("local",),
        "confirmed",
    )
    version = store.add_supplied_requirement("project-a", confirmed, expected_version=1)
    saved = next(item for item in version["requirements"] if item["requirement_id"] == "req-pack-report")
    assert saved["alignment_status"] == "confirmed"
    assert saved["word_limit"] == 1200
    assert saved["page"] == 4
    assert saved["page_limit"] is None
    rival = SuppliedRequirement(
        "req-pack-report-b",
        "commercial feasibility report",
        "venturelab-publish",
        "cohort",
        "pack-note-b",
        "appendix A",
        None,
        800,
        None,
        None,
        None,
        ("local",),
        "confirmed",
    )
    with pytest.raises(ConstraintConflict):
        store.add_supplied_requirement("project-a", rival, expected_version=2)
    assert store.snapshot("project-a")["version"] == 2
    held = store.add_supplied_requirement(
        "project-a",
        SuppliedRequirement(
            "req-pack-report-b",
            "commercial feasibility report",
            "venturelab-publish",
            "cohort",
            "pack-note-b",
            "appendix A",
            None,
            800,
            None,
            None,
            None,
            ("local",),
            "provisional",
        ),
        expected_version=2,
    )
    assert held["version"] == 3
    assert held["conflicts"][0]["field_name"] == "word_limit"
    both = [item for item in held["requirements"] if item["requirement_id"] == "req-pack-report-b"]
    assert both[0]["alignment_status"] == "provisional"
    assert both[0]["word_limit"] == 800
