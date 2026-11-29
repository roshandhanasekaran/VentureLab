"""Compare like-for-like reported figures using their stated display precision."""

from decimal import Decimal, localcontext

from venturelab.finance._units import FINANCE_CONTEXT


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (str, Decimal, int)):
        raise ValueError("Use exact decimal values for a benchmark")
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError("Benchmark values must be finite")
    return number


def compare(
    label,
    calculated,
    reference,
    unit,
    *,
    basis="reconstruction",
    quantum=None,
    input_bounds=None,
    source_ids=(),
):
    """Compare point estimates and optional input/output rounding intervals.

    A missing operand is unknown. Delta always means calculated minus published.
    A target or forecast can differ from the realised outcome in a correct run.
    """
    calc = None if calculated is None else _number(calculated)
    reported = None if reference is None else _number(reference)
    step = None if quantum is None else _number(quantum)
    if step is not None and step <= 0:
        raise ValueError("The reported display step must be positive")
    bounds = None if input_bounds is None else tuple(_number(value) for value in input_bounds)
    if bounds is not None and (len(bounds) != 2 or calc is None or not bounds[0] <= calc <= bounds[1]):
        raise ValueError("Input precision bounds must contain the calculated value")
    delta = None
    status = "unknown"
    with localcontext(FINANCE_CONTEXT):
        if calc is not None and reported is not None:
            delta = calc - reported
            low, high = bounds or (calc, calc)
            half = (step or Decimal(0)) / 2
            if delta == 0:
                status = "exact"
            elif low <= reported + half and high >= reported - half:
                status = "consistent_with_rounding"
            else:
                status = "different"
    return {
        "label": label,
        "unit": unit,
        "basis": basis,
        "calculated": format(calc, "f") if calc is not None else None,
        "published": format(reported, "f") if reported is not None else None,
        "delta": format(delta, "f") if delta is not None else None,
        "status": status,
        "calculated_bounds": [format(v, "f") for v in bounds] if bounds else None,
        "published_quantum": format(step, "f") if step is not None else None,
        "source_ids": list(source_ids),
    }
