"""Intake behaviour: curriculum alignment, offer letters, and the local exercise."""

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, run_local_skill, skill_input_example
from venturelab.skills import SkillRegistry


def _cohort(limit, locator, *, kind=None, applicability="cohort", source="brief"):
    item = {
        "deliverable": "Report",
        "applicability": applicability,
        "word_limit": limit,
        "source": source,
        "locator": locator,
    }
    if kind is not None:
        item["document_kind"] = kind
    return item


def test_public_programme_fixture_stays_a_gap_and_does_not_invent_a_limit():
    registry = SkillRegistry.load()
    result = run_local_skill(
        registry, registry.pin("venturelab-intake"), skill_input_example("venturelab-intake")
    )
    row = result["output"]["curriculum_map"][0]
    assert row["alignment"] == "provisional" and row["word_limit"] is None
    assert result["output"]["evidence_outcome"] == "gap"
    assert result["result"]["status"] == "succeeded"


def test_public_programme_page_is_not_a_confirmed_marking_rule():
    screen = load_script("venturelab-intake", "screen.py")
    data = skill_input_example("venturelab-intake")
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-intake")
    executed = run_local_skill(registry, pin, data)
    row = executed["output"]["curriculum_map"][0]
    assert executed["result"]["status"] == "succeeded"
    assert executed["output"]["fixture"] is True
    assert row["alignment"] == "provisional" and row["word_limit"] is None
    assert "Report" in executed["output"]["clarification_needed"]
    assert (
        screen.outcome(executed["output"]["curriculum_map"], data["requirements"]) == "insufficient_evidence"
    )


def test_cohort_conflict_nulls_the_limit_and_a_single_sourced_limit_confirms():
    screen = load_script("venturelab-intake", "screen.py")
    conflict = skill_input_example("venturelab-intake")
    conflict["requirements"] = [_cohort(1500, "p.1"), _cohort(1800, "p.3")]
    row = execute_skill("venturelab-intake", conflict)["curriculum_map"][0]
    assert row["alignment"] == "conflict" and row["word_limit"] is None
    assert screen.outcome([row]) == "conflict"

    agreed = skill_input_example("venturelab-intake")
    agreed["requirements"] = [_cohort(1500, "p.1"), _cohort(1500, "p.2")]
    row = execute_skill("venturelab-intake", agreed)["curriculum_map"][0]
    assert row["alignment"] == "confirmed" and row["word_limit"] == 1500
    assert screen.outcome([row]) == "ready"


def test_unknown_limit_locator_practice_and_public_limit_do_not_invent_a_rubric():
    screen = load_script("venturelab-intake", "screen.py")
    unknown = skill_input_example("venturelab-intake")
    unknown["requirements"] = [_cohort(None, "p.4")]
    row = execute_skill("venturelab-intake", unknown)["curriculum_map"][0]
    assert row["alignment"] == "confirmed" and row["word_limit"] is None
    assert screen.outcome([row]) == "ready"

    unlocated = skill_input_example("venturelab-intake")
    unlocated["requirements"] = [_cohort(1500, None)]
    row = execute_skill("venturelab-intake", unlocated)["curriculum_map"][0]
    assert row["alignment"] == "provisional" and row["word_limit"] is None

    practice = skill_input_example("venturelab-intake")
    practice["requirements"] = [_cohort(800, "exercise", applicability="practice")]
    assert execute_skill("venturelab-intake", practice)["curriculum_map"][0]["alignment"] == "provisional"

    mixed = skill_input_example("venturelab-intake")
    mixed["requirements"] = [
        _cohort(1500, "p.1"),
        _cohort(9000, "schedule", applicability="public_programme", source="programme page"),
    ]
    row = execute_skill("venturelab-intake", mixed)["curriculum_map"][0]
    assert row["alignment"] == "confirmed" and row["word_limit"] == 1500
    assert screen.outcome([row]) == "ready"


def test_offer_letter_coded_as_cohort_stays_unconfirmed_even_if_the_exercise_accepts_it():
    screen = load_script("venturelab-intake", "screen.py")
    offer = _cohort(2000, "letter p.1", kind="offer_letter")
    exercise = skill_input_example("venturelab-intake")
    exercise["requirements"] = [{key: offer[key] for key in offer if key != "document_kind"}]
    row = execute_skill("venturelab-intake", exercise)["curriculum_map"][0]
    assert row["alignment"] == "confirmed"
    assert screen.falsely_coded_as_cohort(offer) is True
    assert screen.outcome([row], [offer]) == "insufficient_evidence"


def test_empty_map_is_insufficient_and_bad_records_fail_closed():
    screen = load_script("venturelab-intake", "screen.py")
    empty = skill_input_example("venturelab-intake")
    empty["requirements"] = []
    output = execute_skill("venturelab-intake", empty)
    assert output["curriculum_map"] == [] and output["clarification_needed"] == []
    assert screen.outcome(output["curriculum_map"]) == "insufficient_evidence"
    with pytest.raises(ValueError):
        execute_skill("venturelab-intake", {**empty, "word_limit": 2000})
