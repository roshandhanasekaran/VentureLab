"""Constant-tariff savings on the addressable bill in the selected currency."""

from dataclasses import dataclass, fields, replace
from decimal import Decimal, InvalidOperation, localcontext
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
    """Calculate savings in the inputs' currency and cash break-even including time-zero investment.

    Installation is paid at time zero. In prepaid mode the first fee falls at
    time zero and subsequent fees at the start of each renewal month. Cash
    points thereafter are month-end. Smooth payback is meaningful only when
    the subscription also accrues evenly. ROI uses all first-year solution costs.
    """
    with localcontext(FINANCE_CONTEXT):
        addressable = money(inputs.annual_energy_bill * inputs.addressable_share)
        gross = money(addressable * inputs.cost_reduction)
    return _customer_cashflow(
        addressable,
        gross,
        inputs.annual_subscription,
        inputs.annual_maintenance,
        inputs.installation,
        months,
        prepaid_subscription,
    )


def _meter_quantity(value: Decimal | str | int, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, str, int)):
        raise ValueError(f"{name} requires a decimal string, integer or Decimal")
    try:
        quantity = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{name} requires a valid decimal") from exc
    if not quantity.is_finite() or not 0 <= quantity < 10**15 or quantity.as_tuple().exponent < -12:
        raise ValueError(f"{name} must be nonnegative, below 10^15 and have at most 12 decimal places")
    return quantity


def metered_customer_value(
    *,
    baseline_kwh: Decimal | str | int,
    retrofit_kwh: Decimal | str | int,
    tariff_per_kwh: Decimal | str | int,
    annual_subscription: Decimal | str | int,
    annual_maintenance: Decimal | str | int,
    installation: Decimal | str | int,
    months: int = 60,
    prepaid_subscription: bool = False,
) -> CustomerValue:
    """Calculate customer cash flows from comparable annual meter readings at a fixed tariff.

    Supply annual kWh normalised to the same meter boundary and operating conditions.
    The tariff is currency units per kWh. Fees and installation use that same
    currency, with two minor-unit decimals. Meter readings and tariff can each
    have up to 12 decimal places and must be nonnegative and below 10^15.

    Addressable spend is the baseline cost of the metered load. The unrounded
    difference in energy times the tariff is rounded once to the minor unit.
    Higher retrofit consumption produces negative gross savings. Recurring
    fees, installation timing, ROI and payback follow customer_value.
    """
    baseline = _meter_quantity(baseline_kwh, "baseline_kwh")
    retrofit = _meter_quantity(retrofit_kwh, "retrofit_kwh")
    tariff = _meter_quantity(tariff_per_kwh, "tariff_per_kwh")
    with localcontext(FINANCE_CONTEXT):
        addressable = money(baseline * tariff)
        gross = money((baseline - retrofit) * tariff)
    return _customer_cashflow(
        addressable,
        gross,
        amount(annual_subscription, "annual_subscription"),
        amount(annual_maintenance, "annual_maintenance"),
        amount(installation, "installation"),
        months,
        prepaid_subscription,
    )


def _customer_cashflow(
    addressable: Decimal,
    gross: Decimal,
    subscription: Decimal,
    maintenance: Decimal,
    installation: Decimal,
    months: int,
    prepaid_subscription: bool,
) -> CustomerValue:
    if not count(months, "months", 600) or type(prepaid_subscription) is not bool:
        raise ValueError("require a positive month count and a boolean timing setting")
    with localcontext(FINANCE_CONTEXT):
        net = gross - subscription - maintenance
        first_year = net - installation
        cost = installation + subscription + maintenance
        smooth_payback = None
        if net > 0 and not prepaid_subscription:
            smooth_payback = installation * TWELVE / net
        cash = -installation - (subscription if prepaid_subscription else ZERO)
        balances = [cash]
        for month in range(1, months + 1):
            position = (month - 1) % 12 + 1
            cash += allocation(gross, position) - allocation(maintenance, position)
            if not prepaid_subscription:
                cash -= allocation(subscription, position)
            elif month > 1 and position == 1:
                cash -= subscription
            balances.append(cash)
        crossing = next((i for i, balance in enumerate(balances) if balance >= 0), None) if net > 0 else None
        status = "no_payback" if net <= 0 else ("outside_horizon" if crossing is None else "achieved")
        return CustomerValue(
            addressable,
            gross,
            net,
            first_year,
            first_year / cost if cost else None,
            5 * net - installation,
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
