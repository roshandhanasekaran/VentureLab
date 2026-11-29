"""QA break tests for PR #2 curriculum versioning with conflicting sources (proposed)."""

import pytest

from venturelab.curriculum import ConstraintConflict, CurriculumStore, SuppliedRequirement


def _req(**k):
    base = dict(
        requirement_id="req-report",
        deliverable="Commercial feasibility report",
        workflow_id="venturelab-publish",
        basis="cohort",
        source_id="pack-a",
        locator="pack-a p3",
        page=3,
        word_limit=3000,
        page_limit=None,
        slide_limit=None,
        duration_seconds=None,
        permitted_processing=("local",),
        alignment_status="confirmed",
    )
    base.update(k)
    return SuppliedRequirement(**base)


@pytest.fixture
def conflicted(tmp_path):
    store = CurriculumStore(tmp_path / "c.sqlite")
    store.install_public_baseline("prj")
    v = store.add_supplied_requirement("prj", _req(), expected_version=1)["version"]
    snap = store.add_supplied_requirement(
        "prj",
        _req(
            requirement_id="req-report-b",
            source_id="pack-b",
            locator="pack-b p1",
            word_limit=2000,
            alignment_status="provisional",
        ),
        expected_version=v,
    )
    return store, snap


def _status(snap, rid):
    return next(r["alignment_status"] for r in snap["requirements"] if r["requirement_id"] == rid)


def test_existing_confirmed_limit_is_not_left_confirmed_after_a_conflict(conflicted) -> None:
    _, snap = conflicted
    assert snap["conflicts"], "precondition: the conflict is recorded"
    assert _status(snap, "req-report") != "confirmed", "store note says neither side is treated as confirmed"


def test_conflict_is_carried_into_later_versions(conflicted) -> None:
    store, snap = conflicted
    later = store.add_supplied_requirement(
        "prj",
        _req(
            requirement_id="req-video",
            deliverable="Video infomercial",
            locator="pack-a p4",
            word_limit=None,
            duration_seconds=180,
        ),
        expected_version=snap["version"],
    )
    assert later["conflicts"], (
        "unresolved conflict disappeared from the latest version while both rows remain"
    )


def test_deliverable_match_ignores_case(tmp_path) -> None:
    store = CurriculumStore(tmp_path / "c.sqlite")
    store.install_public_baseline("prj")
    v = store.add_supplied_requirement("prj", _req(), expected_version=1)["version"]
    with pytest.raises(ConstraintConflict):
        store.add_supplied_requirement(
            "prj",
            _req(
                requirement_id="req-report-c",
                deliverable="commercial feasibility report",
                source_id="pack-c",
                locator="pack-c p2",
                word_limit=1500,
            ),
            expected_version=v,
        )
