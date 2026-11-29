"""Constant-tariff GBP savings on the addressable bill; fractions represent cost savings."""

from dataclasses import dataclass, fields, replace
from decimal import Decimal, localcontext
from typing import Literal, Mapping

from ._units import FINANCE_CONTEXT, TWELVE, ZERO, allocation, amount, count, money


@dataclass(frozen=True)
class CustomerInputs:
    annual_energy_bill: Decimal
    addressable_share: Decimal
    cost_reduction: Decimal
    annual_subscription: Decimal
    annual_maintenance: Decimal
    installation: Decimal

    def __post_init__(self) -> None:
        for field in fields(self):
            value = amount(
                getattr(self, field.name),
                field.name,
                fraction=field.name in ("addressable_share", "cost_reduction"),
            )
            object.__setattr__(self, field.name, value)


@dataclass(frozen=True)
class CustomerValue:
    addressable_spend: Decimal
    gross_annual_saving: Decimal
    recurring_annual_net_saving: Decimal
    first_year_net_benefit: Decimal
    first_year_roi: Decimal | None
    five_year_net_benefit: Decimal
    simple_payback_months: Decimal | None
    cash_payback_month: int | None
    cash_payback_status: Literal["achieved", "no_payback", "outside_horizon"]
    cumulative_cash: tuple[Decimal, ...]


def customer_value(
    inputs: CustomerInputs, *, prepaid_subscription: bool = False, months: int = 60
) -> CustomerValue:
    """Calculate GBP savings and first cash break-even including time-zero investment.

    Installation is paid at time zero. In prepaid mode the first fee falls at
    time zero and subsequent fees at the start of each renewal month. Cash
    points thereafter are month-end. Smooth payback is meaningful only when
    the subscription also accrues evenly. ROI uses all first-year solution costs.
    """
    if not count(months, "months", 600) or type(prepaid_subscription) is not bool:
        raise ValueError("require a positive month count and a boolean timing setting")
    with localcontext(FINANCE_CONTEXT):
        addressable = money(inputs.annual_energy_bill * inputs.addressable_share)
        gross = money(addressable * inputs.cost_reduction)
        net = gross - inputs.annual_subscription - inputs.annual_maintenance
        first_year = net - inputs.installation
        cost = inputs.installation + inputs.annual_subscription + inputs.annual_maintenance
        smooth_payback = None
        if net > 0 and not prepaid_subscription:
            smooth_payback = inputs.installation * TWELVE / net
        cash = -inputs.installation - (inputs.annual_subscription if prepaid_subscription else ZERO)
        balances = [cash]
        for month in range(1, months + 1):
            position = (month - 1) % 12 + 1
            cash += allocation(gross, position) - allocation(inputs.annual_maintenance, position)
            if not prepaid_subscription:
                cash -= allocation(inputs.annual_subscription, position)
            elif month > 1 and position == 1:
                cash -= inputs.annual_subscription
            balances.append(cash)
        crossing = next((i for i, balance in enumerate(balances) if balance >= 0), None) if net > 0 else None
        status = "no_payback" if net <= 0 else ("outside_horizon" if crossing is None else "achieved")
        return CustomerValue(
            addressable,
            gross,
            net,
            first_year,
            first_year / cost if cost else None,
            5 * net - inputs.installation,
            smooth_payback,
            crossing,
            status,
            tuple(balances),
        )


def customer_scenarios(
    inputs: CustomerInputs, reductions: Mapping[str, Decimal], *, prepaid_subscription: bool = False
) -> dict[str, CustomerValue]:
    """Recompute each scenario using the same frozen base inputs and timing."""
    return {
        name: customer_value(
            replace(inputs, cost_reduction=reduction), prepaid_subscription=prepaid_subscription
        )
        for name, reduction in reductions.items()
    }
