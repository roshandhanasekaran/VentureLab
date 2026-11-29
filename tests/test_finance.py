import json
from dataclasses import replace
from decimal import ROUND_DOWN, localcontext
from decimal import Decimal as D
from random import Random

import pytest

from venturelab.finance import (
    CustomerInputs,
    SalesMonth,
    VendorInputs,
    customer_scenarios,
    customer_value,
    finance_fixture,
    finance_fixture_inputs,
    vendor_forecast,
)


@pytest.fixture
def customer():
    return CustomerInputs("120000", ".60", ".20", "4800", "1200", "6000")


@pytest.fixture
def vendor():
    return VendorInputs("4800", "6000", "4500", "70", "1800", "12000", "100000")


def test_customer_section_16(customer):
    result = customer_value(customer)
    assert result.addressable_spend == 72000
    assert result.gross_annual_saving == 14400
    assert result.recurring_annual_net_saving == 8400
    assert result.first_year_net_benefit == result.cumulative_cash[12] == 2400
    assert result.first_year_roi == D(".20")
    assert result.five_year_net_benefit == result.cumulative_cash[60] == 36000
    assert round(result.simple_payback_months, 9) == D("8.571428571")
    assert result.cash_payback_month == 9 and result.cash_payback_status == "achieved"


def test_customer_prepaid_and_short_horizon(customer):
    result = customer_value(customer, prepaid_subscription=True)
    assert result.cumulative_cash[0] == -10800
    assert result.cumulative_cash[9:13] == (-900, 200, 1300, 2400)
    assert result.cumulative_cash[13] == -1300  # Renewal fee paid again
    assert result.cash_payback_month == 10
    assert result.simple_payback_months is None
    assert customer_value(customer, months=8).cash_payback_status == "outside_horizon"


def test_scenarios_change_calculations(customer):
    scenarios = customer_scenarios(customer, {"down": D(".1"), "up": D(".25")})
    down, up = scenarios.values()
    assert (
        down.gross_annual_saving,
        down.recurring_annual_net_saving,
        down.first_year_net_benefit,
        down.simple_payback_months,
    ) == (7200, 1200, -4800, 60)
    assert (
        up.gross_annual_saving,
        up.recurring_annual_net_saving,
        up.first_year_net_benefit,
        up.simple_payback_months,
    ) == (18000, 12000, 6000, 6)
    assert customer.cost_reduction == D(".20")


@pytest.mark.parametrize("bad", [20, None, -1, "NaN", "Infinity", "abc", True, 0.2])
def test_fraction_validation(customer, bad):
    with pytest.raises(ValueError):
        replace(customer, addressable_share=bad)


def test_unprofitable_customer_and_undefined_roi(customer):
    for subscription in (0, 4800):
        loss = replace(customer, cost_reduction=0, annual_subscription=subscription, annual_maintenance=0)
        result = customer_value(loss)
        assert result.cash_payback_status == "no_payback"
        assert result.cash_payback_month is result.simple_payback_months is None
    free = replace(customer, annual_subscription=0, annual_maintenance=0, installation=0)
    result = customer_value(free)
    assert result.first_year_roi is None
    assert result.simple_payback_months == result.cash_payback_month == 0


def test_year_one_vendor_section_16(vendor):
    result = vendor_forecast(vendor, [SalesMonth(5, 5)] * 24)
    first, second = result.years
    flow, closing = first.flows, first.closing
    assert closing.active_sites == 60
    assert flow.service_site_months == 390
    assert (closing.mrr, closing.arr) == (24000, 288000)
    assert (flow.subscription_revenue, flow.subscription_receipts, closing.deferred_revenue) == (
        156000,
        288000,
        132000,
    )
    assert flow.installation_revenue == flow.installation_receipts == 360000
    assert (flow.earned_revenue, flow.cash_receipts) == (516000, 648000)
    assert (flow.recurring_direct_cost, flow.installation_direct_cost) == (27300, 270000)
    assert flow.gross_profit == 218700
    assert (flow.acquisition_expense, flow.fixed_opex) == (108000, 144000)
    assert (flow.operating_result, flow.operating_cash_movement) == (-33300, 98700)
    assert (closing.cash, closing.equity) == (198700, 66700)
    assert second.opening == first.closing
    assert result.peak_funding_shortfall == 0


@pytest.mark.parametrize(
    "renewals,active,receipts,earned,deferred",
    [(None, 65, 48000, 26000, 154000), (0, 60, 24000, 24000, 132000), (2, 62, 33600, 24800, 140800)],
)
def test_month_thirteen(vendor, renewals, active, receipts, earned, deferred):
    result = vendor_forecast(vendor, [SalesMonth(5, 5)] * 12 + [SalesMonth(5, 5, renewals)])
    last = result.months[-1]
    assert (
        last.closing.active_sites,
        last.flows.subscription_receipts,
        last.flows.subscription_revenue,
        last.closing.deferred_revenue,
    ) == (active, receipts, earned, deferred)
    assert last.flows.starts == 5
    assert last.flows.installation_revenue == 30000
    assert result.years[1] == last


def test_capacity_releases_backlog_and_working_capital(vendor):
    inputs = replace(vendor, opening_cash=0, installation_collection_lag=2, direct_payment_lag=1)
    result = vendor_forecast(inputs, [SalesMonth(2, 1), SalesMonth(0, 1), SalesMonth(0, 0)])
    one, two, three = result.months
    assert (one.closing.backlog, two.closing.backlog, two.flows.starts, three.flows.starts) == (1, 0, 1, 0)
    assert [p.closing.receivables for p in result.months] == [6000, 12000, 6000]
    assert [p.flows.direct_cost_payments for p in result.months] == [0, 4570, 4640]
    assert [p.closing.payables for p in result.months] == [4570, 4640, 140]
    assert three.closing.cash == -33210
    assert result.peak_funding_shortfall == 33210
    for p in result.months:
        assert p.flows.operating_cash_movement == (
            p.flows.operating_result
            - (p.closing.operating_working_capital - p.opening.operating_working_capital)
        )


def test_contract_pennies_on_expiry_and_repeated_renewals(vendor):
    inputs = replace(vendor, annual_subscription="100.01")
    months = [SalesMonth(1, 1)] + [SalesMonth(0, 0)] * 23 + [SalesMonth(0, 0, 0)]
    forecast = vendor_forecast(inputs, months)
    assert [year.flows.subscription_revenue for year in forecast.years] == [D("100.01"), D("100.01"), 0]
    assert all(year.closing.deferred_revenue == 0 for year in forecast.years)
    assert forecast.months[-1].closing.arr == 0


def test_monthly_reconciliation_under_varied_pipeline_and_terms(vendor):
    rng = Random(528)
    for _ in range(20):
        inputs = replace(
            vendor,
            installation_collection_lag=rng.randint(0, 4),
            direct_payment_lag=rng.randint(0, 4),
            annual_subscription="124.37",
        )
        months = [
            SalesMonth(rng.randint(0, 13), rng.randint(0, 10), rng.choice([0, None])) for _ in range(44)
        ]
        forecast = vendor_forecast(inputs, months)
        for month, period in zip(months, forecast.months):
            opening, flow, close = period.opening, period.flows, period.closing
            assert close.cash + close.receivables == close.payables + close.deferred_revenue + close.equity
            assert (
                close.deferred_revenue
                == opening.deferred_revenue + flow.subscription_receipts - flow.subscription_revenue
            )
            assert close.deferred_revenue >= 0 and close.payables >= 0 and close.receivables >= 0
            assert close.active_sites == opening.active_sites + flow.starts - flow.expired_sites
            assert flow.starts <= month.deployment_capacity
            assert close.backlog == opening.backlog + month.eligible_starts - flow.starts


def test_invalid_vendor_configuration(vendor):
    with pytest.raises(ValueError, match="renewals exceed"):
        vendor_forecast(vendor, [SalesMonth(0, 0, 2)])
    with pytest.raises(ValueError):
        SalesMonth(5, -1)
    with pytest.raises(ValueError):
        replace(vendor, annual_subscription=".001")
    with pytest.raises(ValueError):
        replace(vendor, direct_payment_lag=True)
    with pytest.raises(ValueError):
        vendor_forecast(vendor, [])


def test_exported_case_is_json_reproducible_and_matches_inputs():
    inputs = finance_fixture_inputs()
    inputs["vendor"]["annual_subscription"] = "1"
    assert finance_fixture_inputs()["vendor"]["annual_subscription"] == "4800"
    result = json.loads(json.dumps(finance_fixture()))
    assert result["fixture"] and result["model_version"] == inputs["model_version"]
    assert D(result["customer"]["first_year_roi"]) == D(".2")
    assert D(result["year_one_vendor"]["flows"]["operating_result"]) == -33300
    assert result == finance_fixture()


def test_finance_is_independent_of_callers_decimal_context():
    baseline = finance_fixture()
    with localcontext() as ctx:
        ctx.prec = 4
        ctx.rounding = ROUND_DOWN
        assert finance_fixture() == baseline
