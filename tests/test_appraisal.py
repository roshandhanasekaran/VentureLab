"""Hand-computed DCF and IRR cases. Expected rates are not taken from the solver."""

from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from fractions import Fraction
from random import Random

import pytest

from venturelab.appraisal import DiscountInputs, Terminal, discount_cash_flows, internal_rate_of_return
from venturelab.appraisal.irr import net_present_value

PENNY = Decimal("0.01")


def _npv(rate: Decimal, investment: Decimal, flows: tuple[Decimal, ...]) -> Decimal:
    total = -investment
    discount = Decimal(1)
    for cash in flows:
        discount *= Decimal(1) + rate
        total += cash / discount
    return total


def test_three_period_npv_matches_the_closed_discount():
    flows = (Decimal(500), Decimal(500), Decimal(500))
    result = discount_cash_flows(
        DiscountInputs(
            "GBP",
            "year",
            Decimal("0.1"),
            "equity",
            Decimal(1000),
            flows,
            Terminal("none"),
        )
    )
    # 500/1.1 + 500/1.21 + 500/1.331 - 1000, with 1.1 = 11/10.
    expected = -1000 + Fraction(5000, 11) + Fraction(50000, 121) + Fraction(500000, 1331)
    with localcontext(Context(prec=40)):
        exact = Decimal(expected.numerator) / Decimal(expected.denominator)
    assert abs(result.npv - exact) < Decimal("1e-20")
    assert abs(result.present_value_of_inflows - result.time_zero_investment - result.npv) < Decimal("1e-20")
    assert result.terminal_value_at_horizon == 0
    assert result.rounding == "exact"
    assert "No tax" in " ".join(result.assumptions)


def test_penny_rounding_is_half_up_on_each_present_value():
    flows = (Decimal(500), Decimal(500), Decimal(500))
    result = discount_cash_flows(
        DiscountInputs(
            "GBP",
            "year",
            "0.1",
            "firm",
            "1000",
            flows,
            Terminal("none"),
            minor_unit=PENNY,
        )
    )
    rounded = tuple(
        (Decimal(500) / (Decimal("1.1") ** period)).quantize(PENNY, rounding=ROUND_HALF_UP)
        for period in (1, 2, 3)
    )
    assert result.present_values == rounded
    assert result.npv_rounded == sum(rounded, start=Decimal(0)) - Decimal(1000)
    assert result.npv == result.npv_rounded == Decimal("243.43")
    exact = -1000 + Fraction(5000, 11) + Fraction(50000, 121) + Fraction(500000, 1331)
    with localcontext(Context(prec=40)):
        exact_npv = Decimal(exact.numerator) / Decimal(exact.denominator)
    assert abs(result.npv_exact - exact_npv) < Decimal("1e-20")


def test_gordon_terminal_uses_the_supplied_next_cash_flow():
    rate = Decimal("0.1")
    growth = Decimal("0.02")
    nxt = Decimal(102)
    terminal = nxt / (rate - growth)
    flows = (Decimal(100), Decimal(100))
    result = discount_cash_flows(
        DiscountInputs(
            "GBP",
            "year",
            rate,
            "firm",
            Decimal(1000),
            flows,
            Terminal("gordon", next_cash_flow=nxt, growth_rate_per_period=growth),
        )
    )
    assert result.terminal_value_at_horizon == Decimal(1275)
    assert terminal == Decimal(1275)
    # 100/1.1 + (100 + 1275)/1.21 - 1000.
    expected = Fraction(1000, 11) + Fraction(137500, 121) - 1000
    with localcontext(Context(prec=40)):
        exact = Decimal(expected.numerator) / Decimal(expected.denominator)
    assert abs(result.npv - exact) < Decimal("1e-20")


def test_monthly_rate_is_not_divided_by_twelve():
    result = discount_cash_flows(
        DiscountInputs(
            "GBP",
            "month",
            Decimal("0.1"),
            "equity",
            Decimal(0),
            (Decimal(110),),
            Terminal("none"),
        )
    )
    assert result.npv == Decimal(100)
    assert result.period == "month"


def test_missing_or_inconsistent_terminal_assumptions_fail():
    base = dict(
        currency="GBP",
        period="year",
        discount_rate_per_period=Decimal("0.1"),
        cash_flow_basis="equity",
        time_zero_investment=Decimal(1000),
        period_end_cash_flows=(Decimal(100),),
    )
    with pytest.raises(ValueError, match="terminal"):
        discount_cash_flows(DiscountInputs(**base, terminal=None))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="below the discount rate"):
        discount_cash_flows(
            DiscountInputs(
                **base,
                terminal=Terminal(
                    "gordon", next_cash_flow=Decimal(10), growth_rate_per_period=Decimal("0.1")
                ),
            )
        )
    with pytest.raises(ValueError, match="greater than -1"):
        discount_cash_flows(
            DiscountInputs(
                "GBP",
                "year",
                Decimal(-1),
                "equity",
                Decimal(1000),
                (Decimal(100),),
                Terminal("none"),
            )
        )
    with pytest.raises(ValueError, match="decimal"):
        discount_cash_flows(
            DiscountInputs(
                "GBP",
                "year",
                0.1,  # type: ignore[arg-type]
                "equity",
                Decimal(1000),
                (Decimal(100),),
                Terminal("none"),
            )
        )


def test_unique_irr_matches_the_quadratic_formula():
    investment = Decimal(1000)
    flows = (Decimal(600), Decimal(600))
    result = internal_rate_of_return(investment, flows)
    expected = (Decimal(3) + Decimal(69).sqrt()) / 10 - 1
    assert result.status == "unique"
    assert result.candidates_may_be_incomplete is False
    assert len(result.rates) == 1
    assert abs(result.rates[0] - expected) < Decimal("1e-12")
    series = (-investment, *flows)
    assert abs(net_present_value(result.rates[0], series)) < Decimal("1e-9")
    assert abs(_npv(expected, investment, flows)) < Decimal("1e-18")


def test_close_positive_roots_are_flagged_when_the_grid_misses_them():
    # (1+r-1.11)(1+r-1.13)=0 gives rates 11% and 13%, both between 0.05 grid points.
    result = internal_rate_of_return(Decimal(100), (Decimal("224"), Decimal("-125.43")))
    assert result.status == "ambiguous"
    assert result.rates == ()
    assert result.sign_changes == 2
    assert result.candidates_may_be_incomplete is True


def test_two_sign_changes_are_ambiguous_even_though_both_roots_are_known():
    # -100 + 300/(1+r) - 200/(1+r)^2 = 0 at r = 0 and r = 1.
    result = internal_rate_of_return(Decimal(100), (Decimal(300), Decimal(-200)))
    assert result.status == "ambiguous"
    assert result.sign_changes == 2
    assert result.candidates_may_be_incomplete is False
    assert len(result.rates) == 2
    assert abs(result.rates[0]) < Decimal("1e-9")
    assert abs(result.rates[1] - 1) < Decimal("1e-9")


def test_irr_without_a_sign_change_has_no_rate():
    result = internal_rate_of_return(Decimal(100), (Decimal(-10), Decimal(-10)))
    assert result.status == "no_sign_change"
    assert result.rates == ()
    flat = internal_rate_of_return(Decimal(0), (Decimal(25), Decimal(25)))
    assert flat.status == "no_sign_change"
    assert flat.rates == ()


def test_rate_outside_the_default_window_is_not_invented():
    # One inflow of 4000 on an investment of 100 pays 3900 percent. 39 is outside the default window.
    outside = internal_rate_of_return(Decimal(100), (Decimal(4000),))
    assert outside.status == "no_root_in_range"
    assert outside.rates == ()
    widened = internal_rate_of_return(Decimal(100), (Decimal(4000),), search_high=Decimal(40))
    assert widened.status == "unique"
    assert abs(widened.rates[0] - Decimal(39)) < Decimal("1e-9")


def test_conventional_solver_zeros_are_small_for_fixed_random_cases():
    generator = Random(5)
    for _ in range(20):
        flows = tuple(Decimal(generator.randint(20, 200)) for _ in range(4))
        investment = sum(flows, start=Decimal(0)) - Decimal(generator.randint(1, 30))
        result = internal_rate_of_return(investment, flows)
        assert result.status == "unique"
        residual = _npv(result.rates[0], investment, flows)
        assert abs(residual) < Decimal("1e-6")
