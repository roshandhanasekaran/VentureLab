"""Candidate awards do not change cash unless a milestone receipt says so."""

from decimal import Decimal

import pytest

from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.funding import run_funding_scenario


def _run(store, scenario_id, opening, buffer, milestones, candidates):
    return run_funding_scenario(
        store,
        "project-a",
        scenario_id,
        currency="GBP",
        opening_cash=opening,
        minimum_buffer=buffer,
        milestones=milestones,
        candidates=candidates,
        fictional=True,
    )


def test_candidate_award_is_excluded_and_cash_matches_the_hand_total(tmp_path):
    store = CurriculumStore(tmp_path / "funding.sqlite")
    # Opening 22000 and a 30000 buffer. No milestone. The gap is 8000.
    base = _run(
        store,
        "base",
        "22000",
        "30000",
        [],
        [{"name": "Advertised call", "status": "candidate", "amount": "10000", "source_id": "call-page"}],
    )
    assert base["fictional"] is True
    assert base["demo_label"] == "DEMO / FIXTURE"
    assert base["presented_as_research"] is False
    assert base["cash_includes_candidates"] is False
    assert Decimal(base["peak_unfunded_need"]) == Decimal(0)
    assert Decimal(base["capital_to_maintain_buffer"]) == Decimal(8000)
    assert base["excluded_candidates"][0]["cash_effect"] == "excluded"
    # Month 3 spends 15000. Cash falls to 7000. The buffer gap is 23000.
    downside = _run(
        store,
        "downside",
        "22000",
        "30000",
        [
            {
                "month": 3,
                "objective": "FICTIONAL pilot cost",
                "cost": "15000",
                "committed_receipts": "0",
                "scenario_receipts": "0",
            }
        ],
        [{"name": "Advertised call", "status": "committed", "amount": "10000", "source_id": "call-page"}],
    )
    assert Decimal(downside["peak_unfunded_need"]) == Decimal(0)
    assert Decimal(downside["capital_to_maintain_buffer"]) == Decimal(23000)
    # Opening 5000 and a month-1 cost of 8000. The unfunded need is 3000.
    short = _run(
        store,
        "shortfall",
        "5000",
        "0",
        [
            {
                "month": 1,
                "objective": "FICTIONAL shortfall",
                "cost": "8000",
                "committed_receipts": "0",
                "scenario_receipts": "0",
            }
        ],
        [],
    )
    assert Decimal(short["peak_unfunded_need"]) == Decimal(3000)
    assert Decimal(short["capital_to_maintain_buffer"]) == Decimal(3000)
    assert short["default_basis"] == "committed"
    assert Decimal(short["scenario_path"]["peak_unfunded_need"]) == Decimal(3000)


def test_late_award_and_delayed_scenario_receipt_do_not_fund_the_default_gap(tmp_path):
    store = CurriculumStore(tmp_path / "funding.sqlite")
    late = _run(
        store,
        "late-award",
        "5000",
        "0",
        [
            {
                "month": 1,
                "objective": "FICTIONAL month-one cost",
                "cost": "8000",
                "committed_receipts": "0",
                "scenario_receipts": "0",
            },
            {
                "month": 6,
                "objective": "FICTIONAL late committed award",
                "cost": "0",
                "committed_receipts": "10000",
                "scenario_receipts": "0",
            },
        ],
        [],
    )
    assert Decimal(late["peak_unfunded_need"]) == Decimal(3000)
    assert Decimal(late["scenario_path"]["peak_unfunded_need"]) == Decimal(3000)
    assert late["schedule"][0]["closing_cash"] == "-3000"
    assert late["schedule"][1]["closing_cash"] == "-3000"
    assert late["unverified_committed"] == "10000"
    assert late["evidence_outcome"] == "insufficient_evidence"
    delayed = _run(
        store,
        "delayed-scenario",
        "5000",
        "0",
        [
            {
                "month": 1,
                "objective": "FICTIONAL month-one cost",
                "cost": "8000",
                "committed_receipts": "0",
                "scenario_receipts": "10000",
            }
        ],
        [],
    )
    assert delayed["cash_includes_scenario_receipts"] is False
    assert Decimal(delayed["peak_unfunded_need"]) == Decimal(3000)
    assert Decimal(delayed["scenario_path"]["peak_unfunded_need"]) == Decimal(0)
    assert delayed["scenario_path"]["cash_includes_scenario_receipts"] is True
    postponed = _run(
        store,
        "postponed-scenario",
        "5000",
        "0",
        [
            {
                "month": 1,
                "objective": "FICTIONAL month-one cost",
                "cost": "8000",
                "committed_receipts": "0",
                "scenario_receipts": "0",
            },
            {
                "month": 5,
                "objective": "FICTIONAL delayed scenario receipt",
                "cost": "0",
                "committed_receipts": "0",
                "scenario_receipts": "10000",
            },
        ],
        [],
    )
    assert Decimal(postponed["peak_unfunded_need"]) == Decimal(3000)
    assert Decimal(postponed["scenario_path"]["peak_unfunded_need"]) == Decimal(3000)
    with pytest.raises(ValueError, match="source"):
        _run(
            store,
            "missing-source",
            "22000",
            "30000",
            [],
            [{"name": "Untitled call", "status": "candidate", "amount": "10000"}],
        )
