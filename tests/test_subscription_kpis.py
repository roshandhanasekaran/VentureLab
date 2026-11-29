from decimal import ROUND_FLOOR, Decimal, Inexact, localcontext
from fractions import Fraction

import pytest

from venturelab.finance import subscription_kpis

DISCLOSED = dict(
    currency="USD",
    annual_revenue=2_548_200_000,
    annual_cost_of_revenue=445_100_000,
    opening_paying_units=18_120_000,
    closing_paying_units=18_220_000,
)


def test_disclosed_year_reconciles_to_independent_rational_values():
    kpis = subscription_kpis(**DISCLOSED)
    assert kpis.currency == "USD"
    assert kpis.average_paying_units == 18_170_000
    assert kpis.gross_profit == 2_103_100_000
    # Expected rational values use the as-reported figures in millions.
    assert abs(Fraction(kpis.annual_arpu) - Fraction(254820, 1817)) < Fraction(1, 10**60)
    assert abs(Fraction(kpis.gross_margin) - Fraction(21031, 25482)) < Fraction(1, 10**60)
    assert kpis.annual_arpu.quantize(Decimal("0.01")) == Decimal("140.24")


@pytest.mark.parametrize(
    ("revenue", "cost", "opening", "closing", "mean", "arpu", "profit", "margin"),
    [
        ("4.50", "6.75", 0, 3, "1.5", 3, "-2.25", "-0.5"),
        (0, 1, 2, 2, 2, 0, -1, None),
        (8, 2, 0, 0, 0, None, 6, "0.75"),
        (0, 0, 0, 0, 0, None, 0, None),
    ],
)
def test_ratios_preserve_fractional_averages_and_handle_zero(
    revenue, cost, opening, closing, mean, arpu, profit, margin
):
    result = subscription_kpis(
        currency="EUR",
        annual_revenue=revenue,
        annual_cost_of_revenue=cost,
        opening_paying_units=opening,
        closing_paying_units=closing,
    )
    assert result.currency == "EUR"
    assert result.average_paying_units == Decimal(mean)
    assert result.annual_arpu == arpu
    assert result.gross_profit == Decimal(profit)
    if margin is None:
        assert result.gross_margin is None
    else:
        assert result.gross_margin == Decimal(margin)


def test_ratios_are_independent_of_callers_precision_rounding_and_traps():
    expected = subscription_kpis(**DISCLOSED)
    with localcontext() as ctx:
        ctx.prec, ctx.rounding, ctx.Emax = 2, ROUND_FLOOR, 3
        ctx.traps[Inexact] = True
        assert subscription_kpis(**DISCLOSED) == expected


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("currency", "usd"),
        ("currency", "GBP/USD"),
        ("annual_revenue", -1),
        ("annual_revenue", True),
        ("annual_revenue", 0.1),
        ("annual_revenue", Decimal("NaN")),
        ("annual_cost_of_revenue", "Infinity"),
        ("annual_cost_of_revenue", "0.001"),
        ("opening_paying_units", True),
        ("opening_paying_units", -1),
        ("closing_paying_units", Decimal("18.2")),
        ("closing_paying_units", "18.22m"),
    ],
)
def test_bad_disclosed_inputs_are_rejected(key, bad):
    with pytest.raises(ValueError):
        subscription_kpis(**(DISCLOSED | {key: bad}))
