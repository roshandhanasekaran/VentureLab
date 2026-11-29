"""Period-end discounted cash flow with an explicit terminal specification.

Cash flows are incremental and already defined by the caller as equity or
firm cash flows. This function does not reconcile an operating forecast,
capital expenditure, debt, tax, or working capital. A yearly discount rate
is not converted into a monthly rate: the rate must match ``period``.

End-of-period convention: the cash flow for period t is divided by
``(1 + discount_rate_per_period) ** t``. Time zero is the investment only.
An explicit terminal amount, or a Gordon terminal value, is an additional
cash flow at the final supplied period. It is discounted once. Do not also
place that amount inside ``period_end_cash_flows``.

When ``minor_unit`` is set, each period's discounted cash flow and the
time-zero investment are rounded half-up to that unit, and the net present
value is the sum of the rounded present values minus the rounded investment.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation, localcontext
from typing import Literal

# Exact mode keeps guard digits so a rational discount does not depend on addition order.
_CONTEXT = Context(prec=50)


@dataclass(frozen=True)
class Terminal:
    """How value after the explicit horizon is treated.

    ``kind="none"`` means the horizon cash flows are complete.
    ``kind="explicit"`` adds ``amount`` at the final period.
    ``kind="gordon"`` uses ``next_cash_flow / (discount_rate - growth_rate)``
    at the final period. ``next_cash_flow`` is an input, not a growth applied
    silently to the last cash flow.
    """

    kind: Literal["none", "explicit", "gordon"]
    amount: Decimal | None = None
    next_cash_flow: Decimal | None = None
    growth_rate_per_period: Decimal | None = None


@dataclass(frozen=True)
class DiscountInputs:
    currency: str
    period: Literal["year", "month"]
    discount_rate_per_period: Decimal
    cash_flow_basis: Literal["equity", "firm"]
    time_zero_investment: Decimal
    period_end_cash_flows: tuple[Decimal, ...]
    terminal: Terminal
    minor_unit: Decimal | None = None


@dataclass(frozen=True)
class DcfResult:
    currency: str
    period: Literal["year", "month"]
    cash_flow_basis: Literal["equity", "firm"]
    discount_rate_per_period: Decimal
    time_zero_investment: Decimal
    present_values: tuple[Decimal, ...]
    terminal_value_at_horizon: Decimal
    present_value_of_inflows: Decimal
    npv: Decimal
    npv_exact: Decimal
    npv_rounded: Decimal | None
    rounding: str
    assumptions: tuple[str, ...]


def discount_cash_flows(inputs: DiscountInputs) -> DcfResult:
    """Discount the supplied flows. Every convention is taken from ``inputs``."""
    currency = _currency(inputs.currency)
    if inputs.period not in ("year", "month"):
        raise ValueError("period must be year or month, matching the discount rate")
    if inputs.cash_flow_basis not in ("equity", "firm"):
        raise ValueError("cash_flow_basis must be equity or firm")
    rate = _decimal(inputs.discount_rate_per_period, "discount_rate_per_period")
    if rate <= -1:
        raise ValueError("discount_rate_per_period must be greater than -1")
    if rate > 1:
        raise ValueError(
            "discount_rate_per_period must be a fraction such as 0.20, not a whole-number percentage"
        )
    investment = _decimal(inputs.time_zero_investment, "time_zero_investment")
    if investment < 0:
        raise ValueError("time_zero_investment is a nonnegative outflow")
    if not isinstance(inputs.period_end_cash_flows, tuple) or not inputs.period_end_cash_flows:
        raise ValueError("period_end_cash_flows must be a nonempty tuple")
    flows = tuple(_decimal(value, "period_end_cash_flow") for value in inputs.period_end_cash_flows)
    terminal_amount = _terminal_amount(inputs.terminal, rate)
    unit = None if inputs.minor_unit is None else _decimal(inputs.minor_unit, "minor_unit")
    if unit is not None and unit <= 0:
        raise ValueError("minor_unit must be positive when rounding is requested")
    with localcontext(_CONTEXT):
        one = Decimal(1) + rate
        exact_values: list[Decimal] = []
        rounded_values: list[Decimal] = []
        factor = Decimal(1)
        last = len(flows)
        for index, cash in enumerate(flows, start=1):
            factor *= one
            amount = cash + (terminal_amount if index == last else Decimal(0))
            discounted = amount / factor
            exact_values.append(discounted)
            if unit is not None:
                rounded_values.append(_money(discounted, unit))
        exact_inflows = sum(exact_values, start=Decimal(0))
        npv_exact = exact_inflows - investment
        if unit is None:
            present = exact_values
            inflows = exact_inflows
            reported_investment = investment
            npv_rounded = None
            npv = npv_exact
        else:
            present = rounded_values
            inflows = sum(rounded_values, start=Decimal(0))
            reported_investment = _money(investment, unit)
            npv_rounded = inflows - reported_investment
            npv = npv_rounded
    rounding = "exact" if unit is None else f"exact_and_half_up:{unit}"
    assumptions = (
        "Caller-supplied incremental period-end cash flows.",
        "The discount rate applies to one stated period and is not converted.",
        "Time zero contains only the investment.",
        "Terminal value, when requested, is an extra final-period cash flow discounted once.",
        "No tax, financing, or operating-forecast reconciliation is applied here.",
        f"Cash-flow basis: {inputs.cash_flow_basis}.",
        f"Rounding: {rounding}.",
    )
    return DcfResult(
        currency,
        inputs.period,
        inputs.cash_flow_basis,
        rate,
        reported_investment,
        tuple(present),
        terminal_amount,
        inflows,
        npv,
        npv_exact,
        npv_rounded,
        rounding,
        assumptions,
    )


def _terminal_amount(terminal: Terminal, rate: Decimal) -> Decimal:
    if not isinstance(terminal, Terminal):
        raise ValueError("terminal assumptions are required")
    if terminal.kind == "none":
        if (
            terminal.amount is not None
            or terminal.next_cash_flow is not None
            or terminal.growth_rate_per_period is not None
        ):
            raise ValueError("a none terminal does not take an amount or a growth rate")
        return Decimal(0)
    if terminal.kind == "explicit":
        if (
            terminal.amount is None
            or terminal.next_cash_flow is not None
            or terminal.growth_rate_per_period is not None
        ):
            raise ValueError("an explicit terminal requires only amount")
        return _decimal(terminal.amount, "terminal.amount")
    if terminal.kind == "gordon":
        if (
            terminal.amount is not None
            or terminal.next_cash_flow is None
            or terminal.growth_rate_per_period is None
        ):
            raise ValueError("a Gordon terminal requires next_cash_flow and growth_rate_per_period")
        if rate <= 0:
            raise ValueError("a Gordon terminal requires a positive discount rate")
        growth = _decimal(terminal.growth_rate_per_period, "growth_rate_per_period")
        if growth <= -1:
            raise ValueError("Gordon growth_rate_per_period must be greater than -1")
        nxt = _decimal(terminal.next_cash_flow, "next_cash_flow")
        if nxt < 0:
            raise ValueError(
                "Gordon next_cash_flow must be nonnegative; supply an explicit terminal for a cost"
            )
        if growth >= rate:
            raise ValueError("Gordon growth_rate_per_period must be below the discount rate")
        return nxt / (rate - growth)
    raise ValueError("terminal kind must be none, explicit, or gordon")


def _money(value: Decimal, unit: Decimal | None) -> Decimal:
    if unit is None:
        return value
    return value.quantize(unit, rounding=ROUND_HALF_UP)


def _currency(value: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 3
        or not value.isascii()
        or not value.isalpha()
        or value != value.upper()
    ):
        raise ValueError("currency must be three uppercase letters")
    return value


def _decimal(value: object, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
        raise ValueError(f"{name} must be a decimal string, int, or Decimal")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{name} is invalid") from exc
    if not number.is_finite():
        raise ValueError(f"{name} must be finite")
    return number
