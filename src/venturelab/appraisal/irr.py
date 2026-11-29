"""Internal rate of return for one time-zero outflow and later period-end flows.

The rate is per period, in the same convention as :func:`discount_cash_flows`.
A series with more than one sign change is ambiguous: any roots are returned
only as candidates, and no single rate is an IRR conclusion. No root is
reported as infinity.
"""

from dataclasses import dataclass
from decimal import Context, Decimal, InvalidOperation, localcontext
from typing import Literal

_CONTEXT = Context(prec=50)

_TOLERANCE = Decimal("1e-12")
_STEP = Decimal("0.005")
_LOW = Decimal("-0.95")
_HIGH = Decimal("10")


@dataclass(frozen=True)
class IrrResult:
    status: Literal["unique", "ambiguous", "no_sign_change", "no_root", "no_root_in_range"]
    rates: tuple[Decimal, ...]
    sign_changes: int
    candidates_may_be_incomplete: bool
    search_low: Decimal
    search_high: Decimal
    assumptions: tuple[str, ...]


def internal_rate_of_return(
    time_zero_investment: Decimal | int | str,
    period_end_cash_flows: tuple[Decimal | int | str, ...],
    *,
    search_low: Decimal | int | str = _LOW,
    search_high: Decimal | int | str = _HIGH,
) -> IrrResult:
    """Solve NPV = 0. Check ``status`` before using ``rates``."""
    investment = _decimal(time_zero_investment, "time_zero_investment")
    if investment < 0:
        raise ValueError("time_zero_investment is a nonnegative outflow at period zero")
    if not isinstance(period_end_cash_flows, tuple) or not period_end_cash_flows:
        raise ValueError("period_end_cash_flows must be a nonempty tuple")
    flows = tuple(_decimal(value, "period_end_cash_flow") for value in period_end_cash_flows)
    low = _decimal(search_low, "search_low")
    high = _decimal(search_high, "search_high")
    if low <= -1 or high <= low:
        raise ValueError("the search interval must lie above -1 and be ordered")
    series = (-investment, *flows)
    changes = _sign_changes(series)
    assumptions = (
        "Time zero is an outflow equal to the supplied investment.",
        "Later values are period-end cash flows. The solved rate is per period.",
        "More than one sign change makes every root ambiguous.",
        f"Roots are sought on ({low}, {high}] together with an exact zero check.",
        "A missing root is not reported as infinity.",
        "When candidates_may_be_incomplete is true, the rate list is not exhaustive.",
    )
    if changes == 0:
        return IrrResult("no_sign_change", (), 0, False, low, high, assumptions)
    roots = _roots(series, low, high)
    incomplete = changes > 1 and len(roots) < changes
    if not roots and changes == 1:
        return IrrResult("no_root_in_range", (), changes, False, low, high, assumptions)
    if not roots:
        return IrrResult("no_root", (), changes, False, low, high, assumptions)
    if len(roots) == 1 and changes == 1:
        return IrrResult("unique", roots, changes, False, low, high, assumptions)
    return IrrResult("ambiguous", roots, changes, incomplete, low, high, assumptions)


def net_present_value(rate: Decimal, series: tuple[Decimal, ...]) -> Decimal:
    """Discount ``series[t]`` by ``(1 + rate) ** t``. Exposed for tests of the solver."""
    with localcontext(_CONTEXT):
        total = Decimal(0)
        discount = Decimal(1)
        one = Decimal(1) + rate
        for period, cash in enumerate(series):
            if period:
                discount *= one
            total += cash / discount
        return total


def _roots(series: tuple[Decimal, ...], low: Decimal, high: Decimal) -> tuple[Decimal, ...]:
    samples = [low]
    point = low
    while point < high:
        point = min(high, point + _STEP)
        samples.append(point)
    if Decimal(0) not in samples and low < 0 < high:
        samples.append(Decimal(0))
        samples.sort()
    found: list[Decimal] = []
    values = [net_present_value(rate, series) for rate in samples]
    for rate, value in zip(samples, values, strict=True):
        if abs(value) <= _TOLERANCE:
            found.append(rate)
    for index in range(len(samples) - 1):
        left, right = values[index], values[index + 1]
        if abs(left) <= _TOLERANCE or abs(right) <= _TOLERANCE:
            continue
        if (left > 0) == (right > 0):
            continue
        found.append(_bisect(series, samples[index], samples[index + 1], left))
    unique: list[Decimal] = []
    for rate in sorted(found):
        if not unique or abs(rate - unique[-1]) > Decimal("1e-9"):
            unique.append(rate)
    return tuple(unique)


def _bisect(series: tuple[Decimal, ...], low: Decimal, high: Decimal, low_value: Decimal) -> Decimal:
    for _ in range(80):
        if high - low <= Decimal("1e-14"):
            break
        mid = (low + high) / 2
        value = net_present_value(mid, series)
        if abs(value) <= _TOLERANCE:
            return mid
        if (low_value > 0) == (value > 0):
            low, low_value = mid, value
        else:
            high = mid
    return (low + high) / 2


def _sign_changes(series: tuple[Decimal, ...]) -> int:
    nonzero = [value for value in series if value != 0]
    return sum((left > 0) != (right > 0) for left, right in zip(nonzero, nonzero[1:], strict=False))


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
