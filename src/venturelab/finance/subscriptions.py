"""Annual subscription-company KPIs from disclosed revenue, costs and paying units."""

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal

from ._units import FINANCE_CONTEXT, amount, count

ReportingCurrency = Literal["GBP", "USD", "EUR"]


@dataclass(frozen=True)
class SubscriptionKPIs:
    currency: ReportingCurrency
    average_paying_units: Decimal
    annual_arpu: Decimal | None
    gross_profit: Decimal
    gross_margin: Decimal | None


def subscription_kpis(
    *,
    currency: ReportingCurrency,
    annual_revenue: Decimal | str | int,
    annual_cost_of_revenue: Decimal | str | int,
    opening_paying_units: int,
    closing_paying_units: int,
) -> SubscriptionKPIs:
    """Calculate annual revenue per average paying unit, gross profit and margin.

    Supply full reporting-currency amounts and whole paying-unit counts for
    the same scope and year. Average units are the arithmetic mean of opening
    and closing counts. Gross margin is a fraction of revenue. Ratios retain
    calculation precision for the caller to round at the reporting boundary.
    A zero denominator gives None for its ratio. Gross profit can be negative.
    """
    if currency not in ("GBP", "USD", "EUR"):
        raise ValueError("currency must be GBP, USD or EUR")
    opening = count(opening_paying_units, "opening_paying_units")
    closing = count(closing_paying_units, "closing_paying_units")
    with localcontext(FINANCE_CONTEXT):
        revenue = amount(annual_revenue, "annual_revenue")
        cost = amount(annual_cost_of_revenue, "annual_cost_of_revenue")
        average_units = Decimal(opening + closing) / 2
        gross_profit = revenue - cost
        return SubscriptionKPIs(
            currency=currency,
            average_paying_units=average_units,
            annual_arpu=revenue / average_units if average_units else None,
            gross_profit=gross_profit,
            gross_margin=gross_profit / revenue if revenue else None,
        )
