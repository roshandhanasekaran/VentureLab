"""QA break tests for PR #2 funding scenarios: an uncommitted award must never reach cash (proposed)."""

from decimal import Decimal

from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.funding import run_funding_scenario


def _run(tmp_path, milestones, candidates):
    return run_funding_scenario(
        CurriculumStore(tmp_path / "c.sqlite"),
        "prj",
        "qa",
        currency="GBP",
        opening_cash="22000",
        minimum_buffer="30000",
        milestones=milestones,
        candidates=candidates,
        fictional=True,
    )


def _m(**k):
    return {
        "month": 1,
        "objective": "FICTIONAL pilot",
        "cost": "15000",
        "committed_receipts": "0",
        "scenario_receipts": "0",
    } | k


CANDIDATE = [{"name": "Advertised call", "status": "candidate", "amount": "10000", "source_id": "call-page"}]


def test_candidate_award_amount_cannot_be_booked_as_committed_receipt(tmp_path) -> None:
    # At PR head: capital_to_maintain_buffer drops 23000 -> 13000, receipt_basis "committed", cash_includes_candidates False.
    baseline = _run(tmp_path, [_m()], CANDIDATE)
    try:
        booked = _run(tmp_path, [_m(committed_receipts="10000")], CANDIDATE)
    except ValueError:
        return
    if Decimal(booked["capital_to_maintain_buffer"]) < Decimal(baseline["capital_to_maintain_buffer"]):
        assert booked["cash_includes_candidates"] is True, (
            "uncommitted award entered cash while the result says it did not"
        )


def test_scenario_receipts_do_not_change_the_committed_cash_figure(tmp_path) -> None:
    committed = _run(tmp_path, [_m()], CANDIDATE)
    scenario = _run(tmp_path, [_m(scenario_receipts="10000")], CANDIDATE)
    committed_only = {
        k: v for k, v in scenario.items() if "committed" in k and k != "cash_includes_candidates"
    }
    assert (
        scenario["capital_to_maintain_buffer"] == committed["capital_to_maintain_buffer"] or committed_only
    ), (
        "scenario (uncommitted) receipts reduce the only capital figure and no committed-only figure is returned"
    )


def test_received_programme_is_not_reported_as_excluded_from_cash(tmp_path) -> None:
    result = _run(
        tmp_path,
        [_m()],
        [{"name": "Received grant", "status": "received", "amount": "50000", "source_id": "s"}],
    )
    # At PR head a programme whose money has been RECEIVED is still listed with cash_effect "excluded".
    assert result["excluded_candidates"][0]["cash_effect"] != "excluded"
