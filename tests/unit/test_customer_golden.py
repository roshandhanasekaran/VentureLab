"""Golden customer fixture. Expected values are hard-coded in tests/fixtures."""

from decimal import Decimal

import pytest
from pydantic import ValidationError
from tests.fixtures.golden_expectations import (
    CUSTOMER_ADDRESSABLE,
    CUSTOMER_ADDRESSABLE_SHARE,
    CUSTOMER_FIRST_YEAR_BENEFIT,
    CUSTOMER_FIRST_YEAR_COSTS,
    CUSTOMER_FIVE_YEAR,
    CUSTOMER_GROSS,
    CUSTOMER_INSTALLATION,
    CUSTOMER_MAINTENANCE,
    CUSTOMER_PAYBACK_MONTHS,
    CUSTOMER_RECURRING_NET,
    CUSTOMER_REDUCTION,
    CUSTOMER_ROI,
    CUSTOMER_SUBSCRIPTION,
    CUSTOMER_TOTAL_ENERGY_BILL,
    NEGATIVE_BENEFIT,
    NEGATIVE_GROSS,
    NEGATIVE_RECURRING,
    NEGATIVE_REDUCTION,
    SCENARIOS,
    WRONG_WHOLE_BILL_GROSS,
    ZERO_SAVINGS_BENEFIT,
    ZERO_SAVINGS_GROSS,
    ZERO_SAVINGS_RECURRING,
)

from venturelab.contracts.finance import CustomerAssumptions
from venturelab.errors import FractionOutOfRange
from venturelab.finance.customer import calculate_customer


def _customer(**overrides: object) -> CustomerAssumptions:
    payload: dict[str, object] = {
        "total_energy_bill_gbp": CUSTOMER_TOTAL_ENERGY_BILL,
        "addressable_share": CUSTOMER_ADDRESSABLE_SHARE,
        "reduction_on_addressable": CUSTOMER_REDUCTION,
        "annual_subscription_gbp": CUSTOMER_SUBSCRIPTION,
        "annual_maintenance_gbp": CUSTOMER_MAINTENANCE,
        "installation_gbp": CUSTOMER_INSTALLATION,
        "fictional": True,
    }
    payload.update(overrides)
    return CustomerAssumptions.model_validate(payload)


def test_base_case_matches_plan_exactly() -> None:
    result = calculate_customer(_customer())
    assert result.addressable_annual_bill_gbp == CUSTOMER_ADDRESSABLE
    assert result.gross_annual_saving_gbp == CUSTOMER_GROSS
    assert result.recurring_annual_net_saving_gbp == CUSTOMER_RECURRING_NET
    assert result.first_year_net_benefit_gbp == CUSTOMER_FIRST_YEAR_BENEFIT
    assert result.first_year_costs_gbp == CUSTOMER_FIRST_YEAR_COSTS
    assert result.first_year_roi == CUSTOMER_ROI
    assert result.simple_payback_months == CUSTOMER_PAYBACK_MONTHS
    assert result.payback_status == "achieved"
    assert result.five_year_undiscounted_net_benefit_gbp == CUSTOMER_FIVE_YEAR
    assert result.gross_annual_saving_gbp != WRONG_WHOLE_BILL_GROSS
    assert result.fictional_inputs is True
    assert "not an observed saving" in result.statement


@pytest.mark.parametrize("scenario", SCENARIOS, ids=["10pct", "20pct", "25pct"])
def test_reduction_scenarios_match_plan(scenario: dict[str, Decimal | str]) -> None:
    result = calculate_customer(_customer(reduction_on_addressable=scenario["reduction"]))
    assert result.gross_annual_saving_gbp == scenario["gross"]
    assert result.recurring_annual_net_saving_gbp == scenario["recurring"]
    assert result.first_year_net_benefit_gbp == scenario["benefit"]
    assert result.simple_payback_months == scenario["payback_months"]
    assert result.payback_status == scenario["payback_status"]


def test_zero_savings_has_finite_no_payback() -> None:
    result = calculate_customer(_customer(reduction_on_addressable=Decimal("0")))
    assert result.gross_annual_saving_gbp == ZERO_SAVINGS_GROSS
    assert result.recurring_annual_net_saving_gbp == ZERO_SAVINGS_RECURRING
    assert result.first_year_net_benefit_gbp == ZERO_SAVINGS_BENEFIT
    assert result.payback_status == "no_payback"
    assert result.simple_payback_months is None


def test_negative_recurring_value_has_finite_no_payback() -> None:
    result = calculate_customer(_customer(reduction_on_addressable=NEGATIVE_REDUCTION))
    assert result.gross_annual_saving_gbp == NEGATIVE_GROSS
    assert result.recurring_annual_net_saving_gbp == NEGATIVE_RECURRING
    assert result.first_year_net_benefit_gbp == NEGATIVE_BENEFIT
    assert result.recurring_annual_net_saving_gbp < 0
    assert result.payback_status == "no_payback"
    assert result.simple_payback_months is None


def test_fraction_of_20_is_rejected() -> None:
    with pytest.raises(FractionOutOfRange) as caught:
        _customer(addressable_share=Decimal("20"))
    assert caught.value.code == "fraction_out_of_range"
    assert caught.value.status_code == 422


def test_reduction_of_20_is_rejected() -> None:
    with pytest.raises(FractionOutOfRange) as caught:
        _customer(reduction_on_addressable=Decimal("20"))
    assert caught.value.code == "fraction_out_of_range"


def test_missing_addressable_share_is_rejected() -> None:
    payload = {
        "total_energy_bill_gbp": CUSTOMER_TOTAL_ENERGY_BILL,
        "reduction_on_addressable": CUSTOMER_REDUCTION,
        "annual_subscription_gbp": CUSTOMER_SUBSCRIPTION,
        "annual_maintenance_gbp": CUSTOMER_MAINTENANCE,
        "installation_gbp": CUSTOMER_INSTALLATION,
    }
    with pytest.raises(ValidationError) as caught:
        CustomerAssumptions.model_validate(payload)
    assert any(err["loc"] == ("addressable_share",) for err in caught.value.errors())


def test_float_money_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _customer(total_energy_bill_gbp=120000.0)
