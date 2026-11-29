"""Golden venture fixture, including the month-13 renewal and expiry cases."""

from tests.fixtures.golden_expectations import (
    MONTH_13_EXPIRE_ACTIVE,
    MONTH_13_EXPIRE_DEFERRED,
    MONTH_13_EXPIRE_EARNED,
    MONTH_13_EXPIRE_RECEIPTS,
    MONTH_13_RENEW_ACTIVE,
    MONTH_13_RENEW_DEFERRED,
    MONTH_13_RENEW_EARNED,
    MONTH_13_RENEW_RECEIPTS,
    VENDOR_ACQUISITION,
    VENDOR_CAC,
    VENDOR_CASH_MOVEMENT,
    VENDOR_CLOSING_ARR,
    VENDOR_CLOSING_CASH,
    VENDOR_CLOSING_DEFERRED,
    VENDOR_CLOSING_EQUITY,
    VENDOR_CLOSING_MRR,
    VENDOR_CLOSING_SITES,
    VENDOR_EARNED_SUBSCRIPTION,
    VENDOR_FIXED_OPEX,
    VENDOR_GROSS_PROFIT,
    VENDOR_INSTALL_COST,
    VENDOR_INSTALL_FEE,
    VENDOR_INSTALLATION,
    VENDOR_INSTALLATION_DIRECT,
    VENDOR_MONTHLY_EARN,
    VENDOR_NEW_SITES,
    VENDOR_OPENING_CASH,
    VENDOR_OPERATING_RESULT,
    VENDOR_OPEX,
    VENDOR_PREPAID,
    VENDOR_RECURRING_DIRECT,
    VENDOR_RECURRING_DIRECT_TOTAL,
    VENDOR_SERVICE_MONTHS,
    VENDOR_SUBSCRIPTION_RECEIPTS,
    VENDOR_TOTAL_EARNED,
    VENDOR_TOTAL_RECEIPTS,
)

from venturelab.contracts.finance import VendorAssumptions
from venturelab.finance.venture import calculate_venture


def _vendor(**overrides: object) -> VendorAssumptions:
    payload: dict[str, object] = {
        "new_sites_per_month": VENDOR_NEW_SITES,
        "horizon_months": 12,
        "prepaid_subscription_gbp": VENDOR_PREPAID,
        "monthly_earn_gbp": VENDOR_MONTHLY_EARN,
        "installation_fee_gbp": VENDOR_INSTALL_FEE,
        "installation_direct_cost_gbp": VENDOR_INSTALL_COST,
        "recurring_direct_cost_gbp": VENDOR_RECURRING_DIRECT,
        "cac_per_new_site_gbp": VENDOR_CAC,
        "fixed_opex_per_month_gbp": VENDOR_OPEX,
        "opening_cash_gbp": VENDOR_OPENING_CASH,
        "renew_expiring": False,
        "fictional": True,
    }
    payload.update(overrides)
    return VendorAssumptions.model_validate(payload)


def test_year_one_matches_plan_exactly() -> None:
    result = calculate_venture(_vendor())
    assert result.closing_active_sites == VENDOR_CLOSING_SITES
    assert result.service_site_months == VENDOR_SERVICE_MONTHS
    assert result.closing_mrr_gbp == VENDOR_CLOSING_MRR
    assert result.closing_arr_run_rate_gbp == VENDOR_CLOSING_ARR
    assert result.earned_subscription_revenue_gbp == VENDOR_EARNED_SUBSCRIPTION
    assert result.subscription_receipts_gbp == VENDOR_SUBSCRIPTION_RECEIPTS
    assert result.closing_deferred_subscription_revenue_gbp == VENDOR_CLOSING_DEFERRED
    assert result.installation_revenue_gbp == VENDOR_INSTALLATION
    assert result.installation_receipts_gbp == VENDOR_INSTALLATION
    assert result.total_earned_revenue_gbp == VENDOR_TOTAL_EARNED
    assert result.total_cash_receipts_gbp == VENDOR_TOTAL_RECEIPTS
    assert result.recurring_direct_cost_gbp == VENDOR_RECURRING_DIRECT_TOTAL
    assert result.installation_direct_cost_gbp == VENDOR_INSTALLATION_DIRECT
    assert result.gross_profit_gbp == VENDOR_GROSS_PROFIT
    assert result.acquisition_expense_gbp == VENDOR_ACQUISITION
    assert result.fixed_operating_expenses_gbp == VENDOR_FIXED_OPEX
    assert result.operating_result_gbp == VENDOR_OPERATING_RESULT
    assert result.operating_cash_movement_gbp == VENDOR_CASH_MOVEMENT
    assert result.closing_cash_gbp == VENDOR_CLOSING_CASH
    assert result.closing_equity_gbp == VENDOR_CLOSING_EQUITY
    assert result.closing_cash_gbp == (
        result.closing_deferred_subscription_revenue_gbp + result.closing_equity_gbp
    )
    assert result.cash_increased_while_loss is True
    assert result.operating_result_gbp < 0
    assert result.earned_subscription_revenue_gbp != result.subscription_receipts_gbp


def test_month_13_renewal_matches_plan() -> None:
    result = calculate_venture(_vendor(horizon_months=13, renew_expiring=True))
    month = result.months[12]
    assert result.closing_active_sites == MONTH_13_RENEW_ACTIVE
    assert month.subscription_receipts_gbp == MONTH_13_RENEW_RECEIPTS
    assert month.earned_subscription_revenue_gbp == MONTH_13_RENEW_EARNED
    assert result.closing_deferred_subscription_revenue_gbp == MONTH_13_RENEW_DEFERRED
    assert month.closing_deferred_gbp == MONTH_13_RENEW_DEFERRED


def test_month_13_expiry_without_renewal_matches_plan() -> None:
    result = calculate_venture(_vendor(horizon_months=13, renew_expiring=False))
    month = result.months[12]
    assert result.closing_active_sites == MONTH_13_EXPIRE_ACTIVE
    assert month.subscription_receipts_gbp == MONTH_13_EXPIRE_RECEIPTS
    assert month.earned_subscription_revenue_gbp == MONTH_13_EXPIRE_EARNED
    assert result.closing_deferred_subscription_revenue_gbp == MONTH_13_EXPIRE_DEFERRED
    assert month.expired_sites == 5
    assert month.renewed_sites == 0


def test_installation_is_not_counted_twice_in_customer_costs() -> None:
    """A doubled installation would move first-year costs off the plan's 12000."""
    from tests.fixtures.golden_expectations import (
        CUSTOMER_FIRST_YEAR_COSTS,
        CUSTOMER_INSTALLATION,
        CUSTOMER_MAINTENANCE,
        CUSTOMER_SUBSCRIPTION,
    )
    from tests.unit.test_customer_golden import _customer

    from venturelab.finance.customer import calculate_customer

    result = calculate_customer(_customer())
    assert result.first_year_costs_gbp == CUSTOMER_FIRST_YEAR_COSTS
    doubled = CUSTOMER_SUBSCRIPTION + CUSTOMER_MAINTENANCE + (CUSTOMER_INSTALLATION * 2)
    assert result.first_year_costs_gbp != doubled
