from decimal import ROUND_DOWN, Decimal, Inexact, localcontext

import pytest

from venturelab.finance.customer import CustomerInputs, customer_value, metered_customer_value


def metered(**changes):
    inputs = dict(
        baseline_kwh=688858,
        retrofit_kwh=589031,
        tariff_per_kwh="0.425",
        annual_subscription=0,
        annual_maintenance=0,
        installation=0,
    )
    return metered_customer_value(**(inputs | changes))


def test_metered_difference_is_priced_before_minor_unit_rounding():
    # Subtracting separately rounded bills would produce 42,426.47.
    original = metered()
    assert original.addressable_spend == Decimal("292764.65")
    assert original.gross_annual_saving == Decimal("42426.48")
    assert original.cumulative_cash[12] == Decimal("42426.48")
    assert metered(retrofit_kwh=589032).gross_annual_saving == Decimal("42426.05")


@pytest.mark.parametrize("prepaid", [False, True])
def test_equivalent_legacy_case_preserves_all_cashflow_outputs(prepaid):
    legacy = CustomerInputs(120000, "0.60", "0.20", 4800, 1200, 6000)
    calculated = metered_customer_value(
        baseline_kwh=720000,
        retrofit_kwh=576000,
        tariff_per_kwh="0.10",
        annual_subscription=4800,
        annual_maintenance="1200.00",
        installation=Decimal("6000"),
        months=25,
        prepaid_subscription=prepaid,
    )
    assert calculated == customer_value(legacy, prepaid_subscription=prepaid, months=25)


def test_increased_usage_separately_reports_negative_savings_and_costs():
    result = metered(
        baseline_kwh="10",
        retrofit_kwh=Decimal("14.5"),
        tariff_per_kwh="2.00",
        annual_subscription=7,
        annual_maintenance=8,
        installation=100,
        months=12,
    )
    assert result.gross_annual_saving == -9
    assert result.recurring_annual_net_saving == -24
    assert result.first_year_net_benefit == result.cumulative_cash[-1] == -124
    assert result.cash_payback_status == "no_payback"
    assert result.simple_payback_months is result.cash_payback_month is None


def test_metered_uses_own_precision_even_for_close_fractional_meter_readings():
    # Subtract before multiplying: at this magnitude even full cents would lose the change.
    values = dict(
        baseline_kwh="999999999999999.000000000009",
        retrofit_kwh="999999999999999.000000000008",
        tariff_per_kwh="5000000000",
    )
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = ROUND_DOWN
        ctx.traps[Inexact] = True
        assert metered(**values).gross_annual_saving == Decimal("0.01")


def test_zero_baseline_and_zero_tariff_are_defined():
    assert metered(baseline_kwh=0, retrofit_kwh=1, tariff_per_kwh="2.50").gross_annual_saving == Decimal(
        "-2.50"
    )
    free = metered(tariff_per_kwh=0)
    assert free.addressable_spend == free.gross_annual_saving == 0
    assert free.first_year_roi is None and free.cash_payback_status == "no_payback"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("baseline_kwh", True),
        ("baseline_kwh", "NaN"),
        ("baseline_kwh", 10**15),
        ("baseline_kwh", "0.0000000000001"),
        ("retrofit_kwh", -1),
        ("retrofit_kwh", None),
        ("tariff_per_kwh", 0.425),
        ("tariff_per_kwh", "-0.001"),
        ("tariff_per_kwh", "Infinity"),
        ("tariff_per_kwh", "bad"),
        ("installation", ".001"),
        ("annual_maintenance", -1),
        ("annual_subscription", False),
        ("months", 0),
        ("prepaid_subscription", "false"),
    ],
)
def test_metered_inputs_are_bounded_exact_quantities(field, value):
    with pytest.raises(ValueError):
        metered(**{field: value})
