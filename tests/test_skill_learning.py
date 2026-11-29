"""Learning behaviour: prepayment, ROI operands, and no automatic mastery."""

from decimal import Decimal

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, skill_input_example


def test_zero_cost_roi_is_partial_and_not_infinite():
    from venturelab.skill_tools import run_local_skill
    from venturelab.skills import SkillRegistry

    registry = SkillRegistry.load()
    result = run_local_skill(
        registry,
        registry.pin("venturelab-learning"),
        {"fixture": True, "concept": "roi", "annual_benefit": "2400", "annual_cost": "0"},
    )
    assert result["output"]["roi_fraction"] is None
    assert result["output"]["evidence_outcome"] == "insufficient_evidence"
    assert result["result"]["status"] == "partial"
    assert result["output"]["progress"] != "mastered"


def test_prepaid_fixture_separates_receipts_from_earned_revenue():
    screen = load_script("venturelab-learning", "screen.py")
    output = execute_skill("venturelab-learning", skill_input_example("venturelab-learning"))
    assert output["fixture"] is True
    assert output["concept"] == "Prepaid service"
    assert Decimal(output["first_month_cash_receipts"]) == Decimal("24000")
    assert Decimal(output["first_month_service_revenue"]) == Decimal("2000")
    assert Decimal(output["closing_deferred"]) == Decimal("22000")
    assert output["progress"] == "awaiting_explanation"
    assert output["learner_explanation"] is None
    assert screen.mastered(output["progress"], documents_completed=3) is False


def test_an_explanation_is_stored_and_is_still_not_mastery():
    screen = load_script("venturelab-learning", "screen.py")
    data = skill_input_example("venturelab-learning")
    data["explanation"] = "I have mastered this. Cash arrives before the service is earned."
    output = execute_skill("venturelab-learning", data)
    assert output["progress"] == "awaiting_review"
    assert output["learner_explanation"] == data["explanation"]
    assert "mastered" not in output["progress"]
    assert screen.mastered(output["progress"]) is False
    assert screen.team_packet(roles=[], disagreement=None, evidence_needed=None)["mastered"] is False
    recorded = screen.team_packet(
        roles=["learner"],
        disagreement="Whether prepaid cash is revenue",
        evidence_needed="The month-one deferred balance",
    )
    assert recorded == {"outcome": "recorded", "mastered": False, "missing": []}


def test_roi_uses_gross_benefit_and_refuses_a_zero_or_already_net_cost():
    screen = load_script("venturelab-learning", "screen.py")
    gross = {
        "fixture": True,
        "concept": "roi",
        "annual_benefit": "14400",
        "annual_cost": "12000",
    }
    output = execute_skill("venturelab-learning", gross)
    assert Decimal(output["roi_fraction"]) == Decimal("0.2")
    assert output["question"].startswith("Which cost belongs in the denominator")
    screened = screen.roi_operands(
        annual_benefit=Decimal("14400"),
        annual_cost=Decimal("12000"),
        benefit_already_net=False,
    )
    assert screened["roi_fraction"] == Decimal("0.2")
    already_net = execute_skill(
        "venturelab-learning",
        {"fixture": True, "concept": "roi", "annual_benefit": "2400", "annual_cost": "12000"},
    )
    assert Decimal(already_net["roi_fraction"]) == Decimal("-0.8")
    refused = screen.roi_operands(
        annual_benefit=Decimal("2400"),
        annual_cost=Decimal("12000"),
        benefit_already_net=True,
    )
    assert refused == {"outcome": "insufficient_evidence", "roi_fraction": None}
    zero = execute_skill(
        "venturelab-learning",
        {"fixture": True, "concept": "roi", "annual_benefit": "2400", "annual_cost": "0"},
    )
    assert zero["roi_fraction"] is None
    assert (
        screen.roi_operands(
            annual_benefit=Decimal("2400"),
            annual_cost=Decimal(0),
            benefit_already_net=False,
        )["roi_fraction"]
        is None
    )
    with pytest.raises(ValueError):
        execute_skill("venturelab-learning", {"fixture": True, "concept": "valuation"})
    with pytest.raises(ValueError):
        execute_skill("venturelab-learning", {"fixture": True, "concept": "roi"})
