"""Invariants for the financial models. These are not copies of the golden totals."""

from decimal import Decimal

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from venturelab.contracts.finance import CustomerAssumptions, VendorAssumptions
from venturelab.finance.customer import calculate_customer
from venturelab.finance.venture import calculate_venture

money = st.decimals(
    min_value=0, max_value=1_000_000, places=2, allow_nan=False, allow_infinity=False
)
fraction = st.decimals(min_value=0, max_value=1, places=4, allow_nan=False, allow_infinity=False)


@given(
    bill=money,
    share=fraction,
    reduction=fraction,
    subscription=money,
    maintenance=money,
    installation=money,
)
@settings(max_examples=40)
def test_customer_payback_is_finite_and_typed(
    bill: Decimal,
    share: Decimal,
    reduction: Decimal,
    subscription: Decimal,
    maintenance: Decimal,
    installation: Decimal,
) -> None:
    result = calculate_customer(
        CustomerAssumptions(
            total_energy_bill_gbp=bill,
            addressable_share=share,
            reduction_on_addressable=reduction,
            annual_subscription_gbp=subscription,
            annual_maintenance_gbp=maintenance,
            installation_gbp=installation,
            fictional=True,
        )
    )
    assert result.payback_status in {"achieved", "no_payback"}
    if result.recurring_annual_net_saving_gbp <= 0:
        assert result.payback_status == "no_payback"
        assert result.simple_payback_months is None
    else:
        assert result.simple_payback_months is not None
        assert result.simple_payback_months.is_finite()
        assert result.simple_payback_months > 0
    assert result.addressable_annual_bill_gbp.is_finite()
    assert result.first_year_net_benefit_gbp.is_finite()


@given(
    new_sites=st.integers(min_value=0, max_value=8),
    horizon=st.integers(min_value=1, max_value=18),
    renew=st.booleans(),
    prepaid=st.decimals(min_value="0", max_value="5000", places=2),
    earn=st.decimals(min_value="0", max_value="400", places=2),
)
@settings(max_examples=25)
def test_venture_identities_hold(
    new_sites: int,
    horizon: int,
    renew: bool,
    prepaid: Decimal,
    earn: Decimal,
) -> None:
    # Recognition cannot exceed the cash prepaid for the term. Impossible
    # tariffs are rejected by the model and are outside this invariant.
    assume(earn * Decimal(12) <= prepaid)
    assumptions = VendorAssumptions(
        new_sites_per_month=new_sites,
        horizon_months=horizon,
        prepaid_subscription_gbp=prepaid,
        monthly_earn_gbp=earn,
        installation_fee_gbp=Decimal("100"),
        installation_direct_cost_gbp=Decimal("40"),
        recurring_direct_cost_gbp=Decimal("5"),
        cac_per_new_site_gbp=Decimal("10"),
        fixed_opex_per_month_gbp=Decimal("20"),
        opening_cash_gbp=Decimal("1000"),
        renew_expiring=renew,
        fictional=True,
    )
    result = calculate_venture(assumptions)
    assert result.closing_deferred_subscription_revenue_gbp >= 0
    assert result.closing_cash_gbp == result.opening_cash_gbp + result.operating_cash_movement_gbp
    assert result.closing_cash_gbp == (
        result.closing_deferred_subscription_revenue_gbp + result.closing_equity_gbp
    )
    assert result.total_earned_revenue_gbp == (
        result.earned_subscription_revenue_gbp + result.installation_revenue_gbp
    )
    assert result.closing_active_sites >= 0
    assert all(month.closing_deferred_gbp >= 0 for month in result.months)
