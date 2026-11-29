"""Single-currency operating model for accepted installations and annually prepaid service.

Eligible starts are won sites ready for deployment after the sales cycle.
Undeployed sites wait in the backlog. An annual contract starts or renews
before that month's service and expires before month thirteen. Installation
is earned once on acceptance. Installation invoices and direct-cost payments
can settle an integer number of months later. Operating expenses and CAC are
paid immediately. Opening cash is funded by equity. This model assumes no tax,
financing, inventory, capex or opening contracts.
"""

from collections.abc import Sequence
from dataclasses import dataclass, fields
from decimal import Decimal, localcontext

from ._units import FINANCE_CONTEXT, TWELVE, ZERO, allocation, amount, count


@dataclass(frozen=True)
class VendorInputs:
    annual_subscription: Decimal
    installation_fee: Decimal
    installation_cost: Decimal
    monthly_service_cost: Decimal
    acquisition_cost: Decimal
    monthly_opex: Decimal
    opening_cash: Decimal
    installation_collection_lag: int = 0
    direct_payment_lag: int = 0

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name in ("installation_collection_lag", "direct_payment_lag"):
                count(value, field.name, 600)
            else:
                object.__setattr__(self, field.name, amount(value, field.name))


@dataclass(frozen=True)
class SalesMonth:
    eligible_starts: int
    deployment_capacity: int
    renewals: int | None = None

    def __post_init__(self) -> None:
        count(self.eligible_starts, "eligible_starts")
        count(self.deployment_capacity, "deployment_capacity")
        if self.renewals is not None:
            count(self.renewals, "renewals", 600 * 10**9)


@dataclass(frozen=True)
class Balance:
    active_sites: int
    backlog: int
    mrr: Decimal
    arr: Decimal
    cash: Decimal
    receivables: Decimal
    payables: Decimal
    deferred_revenue: Decimal
    equity: Decimal

    @property
    def operating_working_capital(self) -> Decimal:
        with localcontext(FINANCE_CONTEXT):
            return self.receivables - self.payables - self.deferred_revenue


@dataclass(frozen=True)
class Flows:
    starts: int
    renewed_sites: int
    expired_sites: int
    service_site_months: int
    subscription_revenue: Decimal
    subscription_receipts: Decimal
    installation_revenue: Decimal
    installation_receipts: Decimal
    recurring_direct_cost: Decimal
    installation_direct_cost: Decimal
    direct_cost_payments: Decimal
    acquisition_expense: Decimal
    fixed_opex: Decimal

    @property
    def earned_revenue(self) -> Decimal:
        with localcontext(FINANCE_CONTEXT):
            return self.subscription_revenue + self.installation_revenue

    @property
    def cash_receipts(self) -> Decimal:
        with localcontext(FINANCE_CONTEXT):
            return self.subscription_receipts + self.installation_receipts

    @property
    def gross_profit(self) -> Decimal:
        with localcontext(FINANCE_CONTEXT):
            return self.earned_revenue - self.recurring_direct_cost - self.installation_direct_cost

    @property
    def operating_result(self) -> Decimal:
        with localcontext(FINANCE_CONTEXT):
            return self.gross_profit - self.acquisition_expense - self.fixed_opex

    @property
    def operating_cash_movement(self) -> Decimal:
        with localcontext(FINANCE_CONTEXT):
            return self.cash_receipts - self.direct_cost_payments - self.acquisition_expense - self.fixed_opex


@dataclass(frozen=True)
class Period:
    first_month: int
    last_month: int
    opening: Balance
    flows: Flows
    closing: Balance


@dataclass(frozen=True)
class Forecast:
    months: tuple[Period, ...]
    years: tuple[Period, ...]
    peak_funding_shortfall: Decimal


def vendor_forecast(inputs: VendorInputs, months: Sequence[SalesMonth]) -> Forecast:
    """Project monthly cash and earned revenue. None renews every expiring site.

    Each service month earns a twelfth of the annual fee with rounding residuals
    allocated per site by contract age. The final annual summary may be partial.
    Funding shortfall uses month-end liquidity and assumes no overdraft interest.
    """
    if not count(len(months), "forecast months", 600):
        raise ValueError("forecast needs at least one month")
    with localcontext(FINANCE_CONTEXT):
        return _forecast(inputs, months)


def _forecast(inputs: VendorInputs, months: Sequence[SalesMonth]) -> Forecast:
    earned_schedule = [allocation(inputs.annual_subscription, m) for m in range(1, 13)]
    cohorts = [0] * 12
    opening = Balance(0, 0, ZERO, ZERO, inputs.opening_cash, ZERO, ZERO, ZERO, inputs.opening_cash)
    installations = []
    direct_costs = []
    periods = []
    for index, sales in enumerate(months):
        due = cohorts[-1]
        renewals = due if sales.renewals is None else sales.renewals
        if renewals > due:
            raise ValueError(f"month {index + 1} renewals exceed {due} expiring sites")
        ready = opening.backlog + sales.eligible_starts
        starts = min(ready, sales.deployment_capacity)
        cohorts = [starts + renewals, *cohorts[:-1]]
        active = sum(cohorts)
        earned = sum((n * fee for n, fee in zip(cohorts, earned_schedule)), ZERO)
        prepaid = (starts + renewals) * inputs.annual_subscription
        install = starts * inputs.installation_fee
        install_cost = starts * inputs.installation_cost
        recurring_cost = active * inputs.monthly_service_cost
        installations.append(install)
        direct_costs.append(install_cost + recurring_cost)
        receipts = (
            installations[index - inputs.installation_collection_lag]
            if index >= inputs.installation_collection_lag
            else ZERO
        )
        paid = direct_costs[index - inputs.direct_payment_lag] if index >= inputs.direct_payment_lag else ZERO
        flow = Flows(
            starts,
            renewals,
            due - renewals,
            active,
            earned,
            prepaid,
            install,
            receipts,
            recurring_cost,
            install_cost,
            paid,
            starts * inputs.acquisition_cost,
            inputs.monthly_opex,
        )
        arr = active * inputs.annual_subscription
        closing = Balance(
            active,
            ready - starts,
            arr / TWELVE,
            arr,
            opening.cash + flow.operating_cash_movement,
            opening.receivables + install - receipts,
            opening.payables + direct_costs[-1] - paid,
            opening.deferred_revenue + prepaid - earned,
            opening.equity + flow.operating_result,
        )
        periods.append(Period(index + 1, index + 1, opening, flow, closing))
        opening = closing
    years = []
    for start in range(0, len(periods), 12):
        chunk = periods[start : start + 12]
        totals = Flows(**{f.name: sum(getattr(p.flows, f.name) for p in chunk) for f in fields(Flows)})
        years.append(
            Period(chunk[0].first_month, chunk[-1].last_month, chunk[0].opening, totals, chunk[-1].closing)
        )
    shortfall = max(ZERO, -min(p.closing.cash for p in periods))
    return Forecast(tuple(periods), tuple(years), shortfall)
