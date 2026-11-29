"""Decimal units and half-up rounding to the common minor unit of GBP, USD and EUR."""

from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation

MINOR_UNIT = Decimal("0.01")
ZERO = Decimal(0)
TWELVE = Decimal(12)
FINANCE_CONTEXT = Context(prec=64)


def amount(value: object, name: str, *, fraction: bool = False) -> Decimal:
    """Accept finite exact nonnegative amounts. Currency inputs use whole minor units."""
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError(f"{name} requires a decimal string, integer or Decimal")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{name} is invalid") from exc
    if not number.is_finite() or number < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    if fraction:
        if number > 1 or number.as_tuple().exponent < -12:
            raise ValueError(f"{name} must be a fraction from 0 to 1 with up to 12 decimal places")
    elif number >= 10**15 or number != money(number):
        raise ValueError(f"{name} must be a currency amount below 10^15 with cent precision")
    return number


def money(value: Decimal) -> Decimal:
    return value.quantize(MINOR_UNIT, rounding=ROUND_HALF_UP, context=FINANCE_CONTEXT)


def count(value: int, name: str, upper: int = 10**9) -> int:
    if type(value) is not int or not 0 <= value <= upper:
        raise ValueError(f"{name} must be an integer from 0 to {upper}")
    return value


def allocation(annual: Decimal, month: int) -> Decimal:
    """Difference of rounded cumulative totals so every twelve months tie to annual."""
    return money(annual * month / TWELVE) - money(annual * (month - 1) / TWELVE)
