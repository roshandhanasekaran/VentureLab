"""Feasibility behaviour: field evidence, withheld readiness levels, and fixtures."""

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, run_local_skill, skill_input_example
from venturelab.skills import SkillRegistry


def _trial(**overrides):
    data = skill_input_example("venturelab-feasibility")
    data["trials"][0].update(overrides)
    return data


def test_simulation_text_does_not_become_a_numeric_saving():
    output = execute_skill("venturelab-feasibility", skill_input_example("venturelab-feasibility"))
    assert output["trials"][0]["measurement"] == "20% assumed"
    assert output["comparable_field_records"] == 0 and output["trl"] is None
    assert "gross_annual_saving" not in output and "annual_som_run_rate" not in output


def test_fixture_simulation_has_no_field_record_and_no_readiness_level():
    screen = load_script("venturelab-feasibility", "readiness.py")
    output = execute_skill("venturelab-feasibility", skill_input_example("venturelab-feasibility"))
    trial = output["trials"][0]
    assert output["fixture"] is True
    assert output["comparable_field_records"] == 0
    assert output["trl"] is None
    assert output["next_check"] == "Measure a deployment against a defined baseline."
    assert trial["measurement"] == "20% assumed"
    assert "saving" not in output
    assert screen.claim_outcome(trial) == "not_deployment"
    assert (
        screen.assign_trl(
            trials=output["trials"],
            claimed_trl=None,
            rationale=None,
            change_condition=None,
            evidence_supports=False,
        )["outcome"]
        == "unassigned"
    )


def test_only_a_sourced_deployment_with_a_baseline_counts_as_field_evidence():
    screen = load_script("venturelab-feasibility", "readiness.py")
    cases = [
        {"environment": "laboratory", "baseline": "previous season", "source": "lab-note"},
        {"environment": "deployment", "baseline": None, "source": "site-log"},
        {"environment": "deployment", "baseline": "previous season", "source": None},
        {"environment": "simulation", "baseline": "model control", "source": "fixture:simulation"},
    ]
    for overrides in cases:
        output = execute_skill("venturelab-feasibility", _trial(**overrides))
        assert output["comparable_field_records"] == 0
        assert output["trl"] is None
        assert screen.claim_outcome(output["trials"][0]) != "field_record"

    output = execute_skill(
        "venturelab-feasibility",
        _trial(environment="deployment", baseline="previous season", source="meter:site-1"),
    )
    assert output["comparable_field_records"] == 1
    assert output["trl"] is None
    assert output["next_check"] == "Verify the cited field measurements and baseline."
    assert screen.claim_outcome(output["trials"][0]) == "field_record"


def test_readiness_level_is_recorded_only_with_attested_field_evidence():
    screen = load_script("venturelab-feasibility", "readiness.py")
    simulation = skill_input_example("venturelab-feasibility")["trials"]
    refused = screen.assign_trl(
        trials=simulation,
        claimed_trl=6,
        rationale="The model ran.",
        change_condition="A second site.",
        evidence_supports=True,
    )
    assert refused["trl"] is None and refused["outcome"] == "insufficient_evidence"

    field = [
        {
            "environment": "deployment",
            "source": "meter:site-1",
            "baseline": "previous season",
            "metric": "reduction",
            "measurement": "observed at one site",
        }
    ]
    bare = screen.assign_trl(
        trials=field,
        claimed_trl="6",
        rationale="Cited meters.",
        change_condition="A second season.",
        evidence_supports=True,
    )
    assert bare["trl"] is None and bare["outcome"] == "insufficient_evidence"
    recorded = screen.assign_trl(
        trials=field,
        claimed_trl=6,
        rationale="One metered site matches the claimed environment.",
        change_condition="A failed second site would lower it.",
        evidence_supports=True,
    )
    assert recorded == {"trl": 6, "outcome": "provisional", "support_status": "unreviewed"}
    unattested = screen.assign_trl(
        trials=field,
        claimed_trl=6,
        rationale="Cited meters.",
        change_condition="A second season.",
        evidence_supports=False,
    )
    assert unattested["trl"] is None and unattested["outcome"] == "insufficient_evidence"


def test_a_laboratory_trial_does_not_clear_an_incomplete_deployment():
    data = skill_input_example("venturelab-feasibility")
    data["trials"] = [
        {
            "environment": "laboratory",
            "metric": "cycle",
            "measurement": "stable",
            "baseline": "bench",
            "source": "lab-note",
        },
        {
            "environment": "deployment",
            "metric": "energy",
            "measurement": "lower",
            "baseline": None,
            "source": None,
        },
    ]
    registry = SkillRegistry.load()
    result = run_local_skill(registry, registry.pin("venturelab-feasibility"), data)
    output = result["output"]
    assert output["comparable_field_records"] == 0
    assert output["evidence_outcome"] == "insufficient_evidence"
    assert output["unresolved_questions"]
    assert result["result"]["status"] == "partial"


def test_empty_or_invalid_trials_do_not_invent_a_measurement():
    screen = load_script("venturelab-feasibility", "readiness.py")
    empty = skill_input_example("venturelab-feasibility")
    empty["trials"] = []
    output = execute_skill("venturelab-feasibility", empty)
    assert output["comparable_field_records"] == 0 and output["trl"] is None
    assert screen.claim_outcome({"environment": "deployment"}) == "insufficient_evidence"
    invalid = skill_input_example("venturelab-feasibility")
    invalid["trials"][0]["environment"] = "customer_buildings"
    with pytest.raises(ValueError):
        execute_skill("venturelab-feasibility", invalid)
