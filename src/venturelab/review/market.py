"""Bottom-up annual market scenario with explicit selling and delivery limits."""

from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal, localcontext


@dataclass(frozen=True)
class MarketScope:
    geography: str
    segment: str
    buyer_role: str
    buying_unit: str
    currency: str
    year: int


@dataclass(frozen=True)
class MarketEstimate:
    scope: MarketScope
    obtainable_units: int
    annual_tam: Decimal
    annual_sam: Decimal
    annual_som_run_rate: Decimal
    assumptions_version: str


def market_size(
    scope: MarketScope,
    *,
    total_units: int,
    serviceable_units: int,
    channel_reach: int,
    sales_capacity: int,
    conversion: Decimal,
    deployment_capacity: int,
    annual_price: Decimal,
    assumptions_version: str,
) -> MarketEstimate:
    """Size a single segment in one calendar year using comparable, deduplicated units.

    Reach and sales capacity are prospective buying units that can be reached
    and worked during this year. Conversion applies to their intersection
    (assumed to be the smaller set); deployment capacity bounds signed wins.
    Monetary outputs are annualised at a common price, with no timing of cash
    or revenue recognition. The caller pins the evidence and rationale for each
    input in the supplied assumptions version.
    """
    if not all(
        isinstance(s, str) and s.strip()
        for s in (scope.geography, scope.segment, scope.buyer_role, scope.buying_unit, assumptions_version)
    ):
        raise ValueError("Define the market boundary, buyer, unit and assumptions version")
    if not (
        isinstance(scope.currency, str)
        and len(scope.currency) == 3
        and scope.currency.isascii()
        and scope.currency.isalpha()
        and scope.currency.isupper()
    ):
        raise ValueError("Specify a three-letter uppercase reporting currency")
    if type(scope.year) is not int or not 1 <= scope.year <= 9999:
        raise ValueError("Specify a calendar year")
    counts = (total_units, serviceable_units, channel_reach, sales_capacity, deployment_capacity)
    if any(type(v) is not int or not 0 <= v <= 10**15 for v in counts):
        raise ValueError("Unit counts must be non-negative bounded integers")
    if serviceable_units > total_units:
        raise ValueError("Serviceable units exceed the total market")
    for number in (conversion, annual_price):
        if (
            not isinstance(number, Decimal)
            or not number.is_finite()
            or number < 0
            or len(number.as_tuple().digits) > 38
            or abs(number.as_tuple().exponent) > 38
        ):
            raise ValueError(
                "Price and conversion must be nonnegative finite decimals of supported precision"
            )
    if conversion > 1:
        raise ValueError("Conversion is a fraction from zero to one")
    with localcontext() as ctx:
        ctx.prec = 56
        leads = min(channel_reach, sales_capacity, serviceable_units)
        wins = int((leads * conversion).to_integral_value(rounding=ROUND_FLOOR))
        obtainable = min(wins, deployment_capacity)
        return MarketEstimate(
            scope,
            obtainable,
            annual_price * total_units,
            annual_price * serviceable_units,
            annual_price * obtainable,
            assumptions_version,
        )
