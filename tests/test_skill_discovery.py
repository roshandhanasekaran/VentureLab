"""Discovery behaviour: interviews, pilots, Mom Test questions, and jobs to be done."""

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, skill_input_example


def test_a_guide_without_a_next_step_is_not_usable():
    screen = load_script("venturelab-discovery", "screen.py")
    assert (
        screen.guide_outcome(["When did this last happen?", "What did it cost?"]) == "insufficient_evidence"
    )
    assert screen.guide_steps(["What commitment did you make last time?"])["advancement"] is False


def test_fixture_persona_and_social_post_are_not_interviews_or_payments():
    screen = load_script("venturelab-discovery", "screen.py")
    data = skill_input_example("venturelab-discovery")
    data["observations"][0]["reference"] = "imagined interview 1"
    data["observations"].append(
        {
            "role": "user",
            "kind": "social",
            "reference": "https://example.org/controls",
            "insight": "High bills",
        }
    )
    output = execute_skill("venturelab-discovery", data)
    assert output["fixture"] is True
    assert output["documented_interview_references"] == []
    assert output["reported_paid_pilot_references"] == []
    assert output["missing_roles"] == ["approver", "buyer", "gatekeeper"]
    assert screen.evidence_counts(data["observations"]) == {
        "documented_interview_references": [],
        "reported_paid_pilot_references": [],
    }
    assert screen.willingness(data["observations"][0]) == "insufficient_evidence"
    assert screen.job_map({})["outcome"] == "insufficient_evidence"


def test_a_reference_counts_only_for_the_matching_kind():
    screen = load_script("venturelab-discovery", "screen.py")
    data = skill_input_example("venturelab-discovery")
    data["observations"] = [
        {"role": "buyer", "kind": "interview", "insight": "No reference"},
        {
            "role": "buyer",
            "kind": "interview",
            "reference": "notes:7",
            "insight": "Replaced controls last year",
        },
        {"role": "approver", "kind": "paid_pilot", "insight": "Agreed verbally"},
        {"role": "approver", "kind": "paid_pilot", "reference": "po:4", "insight": "Paid for one site"},
        {"role": "user", "kind": "simulated", "reference": "persona-1", "insight": "Would love it"},
    ]
    output = execute_skill("venturelab-discovery", data)
    assert output["documented_interview_references"] == ["notes:7"]
    assert output["reported_paid_pilot_references"] == ["po:4"]
    assert screen.evidence_counts(output["discovery_records"]) == {
        "documented_interview_references": ["notes:7"],
        "reported_paid_pilot_references": ["po:4"],
    }
    kinds = {
        item["reference"]: screen.willingness(item) for item in data["observations"] if item.get("reference")
    }
    assert kinds["notes:7"] == "discussed"
    assert kinds["po:4"] == "reported_payment"
    assert kinds["persona-1"] == "insufficient_evidence"


def test_leading_questions_are_rejected_and_the_builtin_guide_is_past_behaviour():
    screen = load_script("venturelab-discovery", "screen.py")
    output = execute_skill("venturelab-discovery", skill_input_example("venturelab-discovery"))
    assert screen.guide_outcome(output["interview_guide"]) == "usable"
    assert screen.guide_steps(output["interview_guide"]) == {
        "outcome": "specified",
        "commitment": True,
        "advancement": True,
    }
    assert any(screen.question_kind(question) == "past_behaviour" for question in output["interview_guide"])
    assert screen.question_kind("Would you buy this if it saved 20%?") == "leading"
    assert screen.question_kind("Would you consider buying this for your site?") == "leading"
    assert screen.question_kind("Are you willing to pay for the pilot?") == "leading"
    assert screen.guide_outcome(["Would you pay £4,800 a year?"]) == "revise"
    assert (
        screen.guide_outcome(["When did this last happen?", "What did it cost?"]) == "insufficient_evidence"
    )
    assert screen.guide_outcome(["Tell me about your strategy."]) == "insufficient_evidence"
    assert screen.guide_outcome([]) == "insufficient_evidence"
    assert (
        screen.experiment_outcome(behaviour=None, stop_rule="two refusals", owner="analyst")
        == "insufficient_evidence"
    )
    assert (
        screen.experiment_outcome(behaviour="signs a pilot", stop_rule="two refusals", owner="analyst")
        == "specified"
    )
    assert screen.outreach_status(authorised_to_draft=True) == {"sent": False, "draft_allowed": True}
    assert screen.outreach_status(authorised_to_draft=False)["sent"] is False
    complete = screen.job_map(
        {
            "job": "Keep occupied rooms comfortable",
            "circumstance": "After a heating complaint",
            "pains": "Manual overrides",
            "gains": "Fewer callouts",
            "alternative": "A paper schedule",
        }
    )
    assert complete["outcome"] == "draft" and complete["support_status"] == "unreviewed"
    invalid = skill_input_example("venturelab-discovery")
    invalid["observations"][0]["kind"] = "ai_persona"
    with pytest.raises(ValueError):
        execute_skill("venturelab-discovery", invalid)
