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


def test_claiming_received_does_not_qualify_a_programme_as_cash(tmp_path) -> None:
    result = _run(
        tmp_path,
        [_m()],
        [{"name": "Received grant", "status": "received", "amount": "50000", "source_id": "s"}],
    )
    assert result["excluded_candidates"][0]["cash_effect"] == "unverified"
    assert Decimal(result["schedule"][0]["closing_cash"]) == 7000
    assert result["evidence_outcome"] == "insufficient_evidence"


def test_project_service_books_actual_distinct_payments_in_their_receipt_month(tmp_path) -> None:
    import json

    from venturelab.curriculum.backend import submit_funding_scenario
    from venturelab.skill_tools.decisions import ReceiptLedger

    store = CurriculumStore(tmp_path / "c.sqlite")
    base = {
        "project_id": "prj",
        "version": "1",
        "status": "received",
        "access_status": "accessible",
        "currency": "GBP",
        "amount": "5000",
        "received_on": "2026-02-02",
    }
    ledger = ReceiptLedger.model_validate_json(
        json.dumps(
            {
                "receipts": [
                    {**base, "evidence_id": "a"},
                    {**base, "evidence_id": "b"},
                    {**base, "project_id": "foreign", "evidence_id": "x"},
                ]
            }
        )
    )

    def programme(i):
        return {"name": "Agency", "status": "received", "amount": "5000", "source_id": i, "version": "1"}

    body = {
        "scenario_id": "cash",
        "currency": "GBP",
        "opening_cash": "0",
        "minimum_buffer": "0",
        "fictional": True,
        "schedule_start": "2026-01-01",
        "milestones": [_m(month=1, cost="8000"), _m(month=2, cost="0", committed_receipts="10000")],
        "candidates": [programme("a"), programme("b"), programme("a")],
    }
    result = submit_funding_scenario(store, "prj", body, receipt_ledger=ledger)
    assert result["evidence_outcome"] == "calculated"
    assert [Decimal(m["closing_cash"]) for m in result["schedule"]] == [-8000, 2000]
    assert Decimal(result["peak_unfunded_need"]) == 8000
    assert len(result["schedule"][1]["receipt_refs"]) == 2
    # A request-supplied snapshot cannot authorise a payment.
    untrusted = submit_funding_scenario(
        store, "prj", {**body, "receipt_ledger": ledger.model_dump(mode="json")}
    )
    assert Decimal(untrusted["schedule"][-1]["closing_cash"]) == -8000
    wrong = submit_funding_scenario(store, "other", body, receipt_ledger=ledger)
    assert all(x["cash_effect"] == "unverified" for x in wrong["excluded_candidates"])
    assert Decimal(wrong["unverified_committed"]) == 10000
