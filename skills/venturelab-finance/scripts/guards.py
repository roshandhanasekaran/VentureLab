"""Labels around the finance exercise. Arithmetic stays in venturelab.finance.

These guards stop a skipped workbook check, or a cash increase, from being
described as a passed review or a profit. They do not invent a missing input.
"""

from decimal import Decimal


def missing_figure() -> dict:
    """The value to use when an input was not supplied. Never a borrowed fixture number."""
    return {"outcome": "insufficient_evidence", "value": None}


def payback_label(status: str, simple_payback_months: str | None) -> str:
    if status == "no_payback":
        if simple_payback_months is not None:
            raise ValueError("no_payback must not carry a month count")
        return "no_payback"
    if status not in {"achieved", "outside_horizon"}:
        raise ValueError("unknown payback status")
    return status


def scenario_values_differ(scenarios: dict, metric: str) -> bool:
    values = [row[metric] for row in scenarios.values()]
    return len(set(values)) > 1


def may_call_profitable(operating_result: Decimal) -> bool:
    """Prepaid cash can rise while the operating result is negative."""
    return operating_result > 0


def claim_recalculation(local_status: str, independently_observed: bool) -> str:
    """A local not_run status cannot be reported as a passed workbook check."""
    if local_status == "passed" and independently_observed:
        return "passed"
    return "not_run"
