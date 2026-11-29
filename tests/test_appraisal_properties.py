"""Hypothesis checks for discounting, IRR status, and committed funding cash."""

import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from venturelab.appraisal import DiscountInputs, Terminal, discount_cash_flows, internal_rate_of_return
from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.funding import run_funding_scenario

amounts = st.integers(min_value=1, max_value=5_000).map(Decimal)
rates = st.integers(min_value=1, max_value=20).map(lambda basis: Decimal(basis) / Decimal(100))


def _npv(rate: Decimal, investment: Decimal, flows: tuple[Decimal, ...]) -> Decimal:
    total = -investment
    discount = Decimal(1)
    for cash in flows:
        discount *= Decimal(1) + rate
        total += cash / discount
    return total


@settings(max_examples=20, deadline=None)
@given(
    investment=amounts,
    flows=st.lists(amounts, min_size=1, max_size=4),
    rate=rates,
)
def test_exact_npv_matches_the_discount_sum(investment, flows, rate):
    result = discount_cash_flows(
        DiscountInputs("GBP", "year", rate, "equity", investment, tuple(flows), Terminal("none"))
    )
    assert result.npv_rounded is None
    assert result.npv == result.npv_exact
    assert abs(result.npv_exact - _npv(rate, investment, tuple(flows))) < Decimal("1e-9")


@settings(max_examples=15, deadline=None)
@given(investment=amounts, flows=st.lists(amounts, min_size=1, max_size=3), rate=rates)
def test_rounded_npv_is_the_half_up_sum(investment, flows, rate):
    result = discount_cash_flows(
        DiscountInputs(
            "GBP",
            "year",
            rate,
            "firm",
            investment,
            tuple(flows),
            Terminal("none"),
            minor_unit=Decimal("0.01"),
        )
    )
    rounded = tuple(
        (cash / ((Decimal(1) + rate) ** period)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        for period, cash in enumerate(flows, start=1)
    )
    expected = sum(rounded, start=Decimal(0)) - investment.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert result.npv_rounded == expected
    assert result.npv == result.npv_rounded
    assert result.npv_exact is not None


@settings(max_examples=15, deadline=None)
@given(flows=st.lists(st.integers(min_value=20, max_value=200).map(Decimal), min_size=4, max_size=4))
def test_conventional_irr_is_either_unique_or_outside_the_window(flows):
    investment = sum(flows, start=Decimal(0)) - Decimal(10)
    result = internal_rate_of_return(investment, tuple(flows))
    assert result.candidates_may_be_incomplete is False
    assert result.status in {"unique", "no_root_in_range"}
    if result.status == "unique":
        assert abs(_npv(result.rates[0], investment, tuple(flows))) < Decimal("1e-6")


@settings(max_examples=12, deadline=None)
@given(
    opening=st.integers(min_value=0, max_value=20_000),
    cost=st.integers(min_value=0, max_value=8_000),
    scenario_receipt=st.integers(min_value=0, max_value=8_000),
)
def test_scenario_receipts_do_not_change_default_cash(opening, cost, scenario_receipt):
    with tempfile.TemporaryDirectory() as directory:
        store = CurriculumStore(Path(directory) / "funding.sqlite")
        result = run_funding_scenario(
            store,
            "project-property",
            "case",
            currency="GBP",
            opening_cash=str(opening),
            minimum_buffer="0",
            milestones=[
                {
                    "month": 1,
                    "objective": "FICTIONAL property case",
                    "cost": str(cost),
                    "committed_receipts": "0",
                    "scenario_receipts": str(scenario_receipt),
                }
            ],
            candidates=[],
            fictional=True,
        )
    default_gap = max(Decimal(0), -(Decimal(opening) - Decimal(cost)))
    assert Decimal(result["peak_unfunded_need"]) == default_gap
    assert result["demo_label"] == "DEMO / FIXTURE"
    if scenario_receipt:
        assert result["cash_includes_scenario_receipts"] is False
