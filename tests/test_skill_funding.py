"""Funding behaviour: buffer maths, candidate grants, and refused rates."""

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from tests.procedure_support import load_script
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
    assert Decimal(output["capital_to_maintain_buffer"]) == Decimal("9000")
    assert Decimal(output["unverified_committed"]) == Decimal("1000")
    assert output["receipt_basis"] == "unverified"
    assert Decimal(output["schedule"][0]["closing_cash"]) == Decimal("28000")
    assert Decimal(output["schedule"][-1]["closing_cash"]) == Decimal("21000")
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
    assert Decimal(output["schedule"][-1]["closing_cash"]) == Decimal("31000")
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
            "status": "committed",
            "amount": "10000",
            "evidence_id": "award:1",
        }
    )
    assert unpaid["outcome"] == "not_cash" and unpaid["committed_amount"] is None
    assert unpaid["classification"] == "commitment"
    blocked = {
        "name": "Innovate UK",
        "status": "received",
        "amount": "10000",
        "evidence_id": "receipt:1",
        "access_status": "blocked",
        "project_id": "project-1",
        "version": "1",
        "received_on": "2026-11-29",
    }
    assert screen.programme_status(blocked)["committed_amount"] is None
    assert screen.programme_status(blocked)["classification"] == "unverified"
    assert screen.receipt_slot(blocked) is None
    unversioned = {**blocked, "access_status": "accessible"}
    del unversioned["version"]
    assert screen.programme_status(unversioned)["classification"] == "unverified"
    assert screen.receipt_slot(unversioned) is None
    paid = {
        "name": "Innovate UK",
        "status": "received",
        "amount": "10000",
        "evidence_id": "receipt:1",
        "access_status": "accessible",
        "project_id": "project-1",
        "version": "1",
        "received_on": "2026-11-29",
    }
    assert screen.programme_status(paid)["eligible"] is None
    assert screen.receipt_slot(paid) == "committed_receipts"
    assert screen.programme_status(paid)["committed_amount"] == "10000"
    assert screen.programme_status(paid)["classification"] == "receipt"
    covered = skill_input_example("venturelab-funding")
    covered["project_id"] = "project-1"
    covered["opening_cash"] = "0"
    covered["minimum_buffer"] = "0"
    covered["milestones"] = [{"month": 1, "objective": "Pilot", "cost": "5000", "committed_receipts": "5000"}]
    covered["programmes"] = [paid]
    funded = execute_skill("venturelab-funding", covered)
    # The CLI task is scoped to local. A claimed project and evidence object in
    # the exercise cannot stand in for the operator's ledger.
    assert funded["evidence_outcome"] == "insufficient_evidence"
    assert Decimal(funded["schedule"][0]["closing_cash"]) == -5000
    assert Decimal(funded["peak_unfunded_need"]) == 5000
    assert Decimal(funded["unverified_committed"]) == 5000
    bogus = skill_input_example("venturelab-funding")
    bogus["project_id"] = "project-1"
    bogus["opening_cash"] = "0"
    bogus["minimum_buffer"] = "0"
    bogus["milestones"] = [{"month": 1, "objective": "Pilot", "cost": "5000", "committed_receipts": "5000"}]
    bogus["programmes"] = [
        {
            "name": "Innovate UK",
            "status": "received",
            "amount": "lots",
            "evidence_id": "receipt:2",
            "access_status": "accessible",
            "project_id": "other-project",
            "version": "1",
            "received_on": "yesterday",
        }
    ]
    refused = execute_skill("venturelab-funding", bogus)
    assert refused["evidence_outcome"] == "insufficient_evidence"
    assert Decimal(refused["schedule"][0]["closing_cash"]) == Decimal("-5000")
    assert Decimal(refused["peak_unfunded_need"]) == Decimal("5000")
    blocked_cash = skill_input_example("venturelab-funding")
    blocked_cash["project_id"] = "project-1"
    blocked_cash["opening_cash"] = "0"
    blocked_cash["minimum_buffer"] = "0"
    blocked_cash["milestones"] = [
        {"month": 1, "objective": "Pilot", "cost": "5000", "committed_receipts": "5000"}
    ]
    blocked_cash["programmes"] = [{**paid, "access_status": "blocked"}]
    blocked_out = execute_skill("venturelab-funding", blocked_cash)
    assert blocked_out["evidence_outcome"] == "insufficient_evidence"
    assert Decimal(blocked_out["schedule"][0]["closing_cash"]) == Decimal("-5000")
    assert Decimal(blocked_out["peak_unfunded_need"]) == Decimal("5000")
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


def _receipt(**overrides):
    return {
        "project_id": "local",
        "evidence_id": "bank:123",
        "version": "v2",
        "amount": "2500.00",
        "currency": "GBP",
        "received_on": "2026-02-05",
        "status": "received",
        "access_status": "accessible",
        **overrides,
    }


def _dated_schedule():
    ref = {"evidence_id": "bank:123", "version": "v2"}
    return {
        "schedule_start": "2026-01-01",
        "currency": "GBP",
        "opening_cash": "0",
        "minimum_buffer": "0",
        "milestones": [
            {
                "month": 2,
                "objective": "Delivery",
                "cost": "0",
                "committed_receipts": "2500",
                "receipt_refs": [ref],
            },
            {"month": 1, "objective": "Start", "cost": "5000", "receipt_refs": [ref, ref]},
        ],
    }


def _funding_cli(tmp_path, payload, ledger=None):
    payload_path = tmp_path / "plan.json"
    payload_path.write_text(json.dumps(payload))
    args = [
        str(Path(sys.executable).with_name("venturelab")),
        "skills",
        "run",
        "venturelab-funding",
        "--input",
        str(payload_path),
    ]
    if ledger is not None:
        ledger_path = tmp_path / "receipts.json"
        ledger_path.write_text(json.dumps({"receipts": ledger}))
        args.extend(["--receipt-ledger", str(ledger_path)])
    return subprocess.run(args, text=True, capture_output=True)


def test_cli_counts_each_actual_receipt_once_in_its_calendar_month(tmp_path):
    # Reversing the milestone order cannot move February's cash into January.
    payload = _dated_schedule()
    payload["programmes"] = [
        {"name": "Imported receipt", **{k: v for k, v in _receipt().items() if k != "currency"}}
    ]
    command = _funding_cli(tmp_path, payload, [_receipt(), _receipt()])
    assert command.returncode == 0, command.stderr
    result = json.loads(command.stdout)
    assert result["result"]["status"] == "succeeded"
    output = result["output"]
    jan, feb = output["schedule"]
    assert (jan["month"], Decimal(jan["closing_cash"]), Decimal(jan["verified_receipts"])) == (1, -5000, 0)
    assert (feb["month"], Decimal(feb["closing_cash"]), Decimal(feb["verified_receipts"])) == (2, -2500, 2500)
    assert feb["receipt_refs"] == [
        {"evidence_id": "bank:123", "version": "v2", "amount": "2500.00", "received_on": "2026-02-05"}
    ]
    assert Decimal(output["peak_unfunded_need"]) == 5000
    assert Decimal(output["unverified_committed"]) == 0
    assert output["receipt_basis"] == "committed"
    # A corrected operator ledger has a distinct standalone task identity.
    changed = json.loads(_funding_cli(tmp_path, payload, [_receipt(amount="2400")]).stdout)
    assert result["result"]["input_manifest_hash"] != changed["result"]["input_manifest_hash"]
    assert Decimal(changed["output"]["unverified_committed"]) == 100


@pytest.mark.parametrize(
    "wrong",
    [
        {"project_id": "other-project"},
        {"currency": "USD"},
        {"version": "v1"},
        {"received_on": "2025-12-31"},
        {"received_on": "2026-03-01"},
    ],
)
def test_cli_excludes_unmatched_receipts(tmp_path, wrong):
    result = json.loads(_funding_cli(tmp_path, _dated_schedule(), [_receipt(**wrong)]).stdout)
    assert result["result"]["status"] == "partial"
    output = result["output"]
    assert Decimal(output["schedule"][-1]["closing_cash"]) == -5000
    assert Decimal(output["unverified_committed"]) == 2500
    assert output["receipt_issues"]


def test_cli_rejects_conflicting_current_versions_for_one_receipt(tmp_path):
    command = _funding_cli(tmp_path, _dated_schedule(), [_receipt(), _receipt(version="v3", amount="2510")])
    assert command.returncode != 0
    assert "Receipt ledger" in command.stderr


def test_cli_receipt_refs_need_a_calendar_and_a_separate_lookup(tmp_path):
    payload = _dated_schedule()
    del payload["schedule_start"]
    result = json.loads(_funding_cli(tmp_path, payload, [_receipt()]).stdout)
    assert result["output"]["receipt_issues"] == ["missing_schedule_start"]
    assert Decimal(result["output"]["schedule"][-1]["closing_cash"]) == -5000
    payload = _dated_schedule()
    payload["project_id"] = "foreign"
    paid = _receipt(project_id="foreign")
    payload["programmes"] = [
        {"name": "Cross-project", **{k: v for k, v in paid.items() if k != "currency"}}
    ] * 2
    result = json.loads(_funding_cli(tmp_path, payload, [paid, paid]).stdout)
    assert result["result"]["status"] == "partial"
    assert Decimal(result["output"]["unverified_committed"]) == 2500
    assert Decimal(result["output"]["peak_unfunded_need"]) == 5000
