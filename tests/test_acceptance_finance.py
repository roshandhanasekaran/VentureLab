"""Independent customer cash-flow examples for spreadsheet and API consumers."""

from decimal import Decimal

from venturelab.finance import CustomerInputs, SalesMonth, VendorInputs, customer_value, vendor_forecast


def test_prepayment_shifts_first_break_even_and_renewal_cash():
    # Annual gross saving £1,200, subscription £600, installation £300.
    case = CustomerInputs(
        annual_energy_bill=6000,
        addressable_share="0.50",
        cost_reduction="0.40",
        annual_subscription=600,
        annual_maintenance=0,
        installation=300,
    )
    monthly = customer_value(case, months=24)
    prepaid = customer_value(case, prepaid_subscription=True, months=24)
    assert monthly.cash_payback_month == 6
    assert prepaid.cash_payback_month == 9
    assert prepaid.cumulative_cash[0] == -900
    assert prepaid.cumulative_cash[12] == monthly.cumulative_cash[12] == 300
    assert prepaid.cumulative_cash[13] == -200
    assert prepaid.cumulative_cash[24] == monthly.cumulative_cash[24] == 900
    assert prepaid.first_year_net_benefit == 300
    assert abs(prepaid.first_year_roi * 3 - 1) < Decimal("0.00000001")


def test_fractional_monthly_allocation_does_not_lose_pennies_across_years():
    case = CustomerInputs(
        annual_energy_bill="204.02",
        addressable_share="0.5",
        cost_reduction="1",
        annual_subscription="0.07",
        annual_maintenance="1.03",
        installation="0.19",
    )
    for prepaid in (False, True):
        result = customer_value(case, prepaid_subscription=prepaid, months=60)
        assert result.cumulative_cash[12] == Decimal("100.72")
        assert result.cumulative_cash[60] == Decimal("504.36")
        assert result.cumulative_cash[60] == result.five_year_net_benefit


def test_capacity_backlog_then_mixed_cohort_expiry_with_working_capital():
    # Two deployments roll into month two, two others renew in month thirteen.
    terms = VendorInputs(
        annual_subscription=120,
        installation_fee=50,
        installation_cost=30,
        monthly_service_cost=1,
        acquisition_cost=10,
        monthly_opex=0,
        opening_cash=0,
        installation_collection_lag=2,
        direct_payment_lag=1,
    )
    months = [SalesMonth(5, 3), SalesMonth(0, 2)] + [SalesMonth(0, 0)] * 10
    months.extend([SalesMonth(0, 0, renewals=2), SalesMonth(0, 0, renewals=0)])
    result = vendor_forecast(terms, months)
    one, two, three = result.months[:3]
    assert (one.closing.backlog, one.closing.active_sites) == (2, 3)
    assert (one.closing.cash, one.closing.receivables, one.closing.payables) == (330, 150, 93)
    assert (two.closing.cash, two.closing.receivables, two.closing.payables) == (457, 250, 65)
    assert (three.closing.cash, three.closing.receivables, three.closing.payables) == (542, 100, 5)
    first_year, remainder = result.years
    assert first_year.flows.service_site_months == 58
    assert first_year.flows.subscription_receipts == 600
    assert first_year.closing.deferred_revenue == 20
    assert remainder.flows.service_site_months == 6
    assert remainder.flows.expired_sites == 3
    assert remainder.flows.renewed_sites == 2
    assert remainder.closing.active_sites == 2
    assert remainder.closing.deferred_revenue == 200
    for period in result.months:
        b = period.closing
        assert b.cash + b.receivables == b.equity + b.payables + b.deferred_revenue
