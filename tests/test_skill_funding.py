"""Funding behaviour: buffer maths, candidate grants, and refused rates."""

from decimal import Decimal

import pytest
from procedure_support import load_script

from venturelab.skill_tools import execute_skill, skill_input_example


def test_an_empty_funding_schedule_is_partial():
    from venturelab.skill_tools import run_local_skill
    from venturelab.skills import SkillRegistry

    registry = SkillRegistry.load()
    data = skill_input_example("venturelab-funding")
    data["milestones"] = []
    result = run_local_skill(registry, registry.pin("venturelab-funding"), data)
    assert result["output"]["schedule"] == []
    assert result["output"]["evidence_outcome"] == "insufficient_evidence"
    assert result["result"]["status"] == "partial"


def test_fixture_buffer_gap_excludes_the_unawarded_call():
    screen = load_script("venturelab-funding", "screen.py")
    output = execute_skill("venturelab-funding", skill_input_example("venturelab-funding"))
    assert output["fixture"] is True
    assert Decimal(output["peak_unfunded_need"]) == 0
    assert Decimal(output["capital_to_maintain_buffer"]) == Decimal("8000")
    assert output["receipt_basis"] == "committed"
    assert Decimal(output["schedule"][0]["closing_cash"]) == Decimal("29000")
    assert Decimal(output["schedule"][-1]["closing_cash"]) == Decimal("22000")
    candidate = {
        "name": "Example competition",
        "source_url": "https://example.org/call",
        "retrieved_on": "2026-11-29",
        "deadline": "2026-12-31",
        "status": "candidate",
        "amount": "10000",
    }
    assert screen.programme_status(candidate)["eligible"] is None
    assert screen.receipt_slot(candidate) is None
    assert screen.schedule_outcome(milestones_present=True) == "calculated"
    assert screen.schedule_outcome(milestones_present=False) == "insufficient_evidence"


def test_scenario_receipts_change_cash_and_must_stay_labelled_scenario():
    data = skill_input_example("venturelab-funding")
    data["milestones"][1]["scenario_receipts"] = "10000"
    output = execute_skill("venturelab-funding", data)
    assert output["receipt_basis"] == "scenario"
    assert Decimal(output["schedule"][-1]["closing_cash"]) == Decimal("32000")
    short = skill_input_example("venturelab-funding")
    short["opening_cash"] = "0"
    short["minimum_buffer"] = "0"
    short["milestones"] = [{"month": 1, "objective": "Pilot", "cost": "5000", "committed_receipts": "0"}]
    output = execute_skill("venturelab-funding", short)
    assert Decimal(output["peak_unfunded_need"]) == Decimal("5000")
    assert Decimal(output["schedule"][0]["closing_cash"]) == Decimal("-5000")


def test_programmes_and_valuations_do_not_invent_amounts():
    screen = load_script("venturelab-funding", "screen.py")
    pages = {
        "Innovate UK": "https://apply-for-innovation-funding.service.gov.uk/",
        "SEIS": "https://www.gov.uk/guidance/venture-capital-schemes-apply-for-the-seed-enterprise-investment-scheme",
        "EIS": "https://www.gov.uk/guidance/venture-capital-schemes-apply-to-use-the-enterprise-investment-scheme",
        "R&D tax relief": "https://www.gov.uk/guidance/corporation-tax-research-and-development-rd-relief",
    }
    for name, page in pages.items():
        route = screen.route_without_page(name)
        assert route["eligible"] is None and route["rate_or_amount"] is None
        assert route["outcome"] == "insufficient_evidence"
        assert route["official_page"] == page
    unpaid = screen.programme_status(
        {
            "name": "Innovate UK",
            "source_url": "https://example.org/innovate",
            "retrieved_on": "2026-11-29",
            "deadline": "2026-12-01",
            "status": "committed",
            "amount": "10000",
        }
    )
    assert unpaid["outcome"] == "insufficient_evidence" and unpaid["committed_amount"] is None
    paid = screen.programme_status(
        {
            "name": "Innovate UK",
            "source_url": "https://example.org/innovate",
            "retrieved_on": "2026-11-29",
            "deadline": "2026-12-01",
            "status": "received",
            "amount": "10000",
            "evidence_id": "receipt:1",
        }
    )
    assert (
        paid["eligible"] is None
        and screen.receipt_slot(
            {
                "name": "Innovate UK",
                "source_url": "https://example.org/innovate",
                "retrieved_on": "2026-11-29",
                "deadline": "2026-12-01",
                "status": "received",
                "amount": "10000",
                "evidence_id": "receipt:1",
            }
        )
        == "committed_receipts"
    )
    assert screen.valuation(None)["value"] is None
    assert (
        screen.valuation(
            {
                "method": "DCF",
                "period": "5y",
                "discount_rate": "0.1",
                "tax": "explicit",
                "terminal_convention": "none",
            }
        )["outcome"]
        == "not_calculated_here"
    )
    invalid = skill_input_example("venturelab-funding")
    invalid["opening_cash"] = "-1"
    with pytest.raises(ValueError):
        execute_skill("venturelab-funding", invalid)
