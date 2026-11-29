"""Bottom-up market checks around Astra's market_size calculator.

The calculator multiplies supplied counts. This module names the binding
constraint, and it refuses headline-share and mismatched top-down shortcuts.
It does not invent a count.
"""

from decimal import ROUND_FLOOR, Decimal

from venturelab.review.market import MarketScope, market_size

_COUNTED = (
    "total_units",
    "serviceable_units",
    "channel_reach",
    "sales_capacity",
    "deployment_capacity",
    "annual_price",
    "conversion",
)


def _decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str):
        return Decimal(value)
    raise ValueError("price and conversion must be decimal strings")


def input_status(inputs: dict) -> dict:
    """Require a source id or an explicit assumption id for every multiplied input."""
    sources = inputs.get("input_sources") or {}
    missing = []
    for name in _COUNTED:
        label = sources.get(name)
        if not isinstance(label, str) or not (
            label.startswith("source:") or label.startswith("assumption:")
        ):
            missing.append(name)
    return {"outcome": "insufficient_evidence" if missing else "traceable", "missing": missing}


def explain(payload: dict) -> dict:
    """Call market_size and name the constraint that binds SOM. Does not change the year."""
    scope = MarketScope(
        payload["geography"],
        payload["segment"],
        payload["buyer_role"],
        payload["buying_unit"],
        payload["currency"],
        payload["year"],
    )
    conversion = _decimal(payload["conversion"])
    price = _decimal(payload["annual_price"])
    estimate = market_size(
        scope,
        total_units=payload["total_units"],
        serviceable_units=payload["serviceable_units"],
        channel_reach=payload["channel_reach"],
        sales_capacity=payload["sales_capacity"],
        conversion=conversion,
        deployment_capacity=payload["deployment_capacity"],
        annual_price=price,
        assumptions_version=payload["assumptions_version"],
    )
    leads = min(payload["channel_reach"], payload["sales_capacity"], payload["serviceable_units"])
    wins = int((Decimal(leads) * conversion).to_integral_value(rounding=ROUND_FLOOR))
    lead_constraints = [
        name
        for name, value in (
            ("serviceable_units", payload["serviceable_units"]),
            ("channel_reach", payload["channel_reach"]),
            ("sales_capacity", payload["sales_capacity"]),
        )
        if value == leads
    ]
    if payload["deployment_capacity"] < wins:
        som_limit = "deployment_capacity"
    elif wins < leads:
        som_limit = "whole_wins_after_conversion"
    else:
        som_limit = "lead_pool"
    if estimate.obtainable_units != min(wins, payload["deployment_capacity"]):
        raise RuntimeError("bottleneck explanation diverged from market_size")
    return {
        "outcome": "calculated",
        "provenance_kind": "calculated",
        "annual_tam": estimate.annual_tam,
        "annual_sam": estimate.annual_sam,
        "annual_som_run_rate": estimate.annual_som_run_rate,
        "obtainable_units": estimate.obtainable_units,
        "lead_constraints": lead_constraints,
        "som_limit": som_limit,
        "year": scope.year,
        "fixture": bool(payload.get("fixture", False)),
    }


def reject_headline_share() -> dict:
    """A percentage of a headline market is not a SOM. No figure is returned."""
    return {
        "outcome": "insufficient_evidence",
        "annual_som_run_rate": None,
        "reason": "An arbitrary percentage of a headline market is not a defensible SOM.",
    }


def dedupe_sites(rows: list[dict]) -> dict:
    seen: dict[str, dict] = {}
    duplicates: list[str] = []
    for row in rows:
        site_id = row.get("site_id")
        if not isinstance(site_id, str) or not site_id.strip():
            return {
                "outcome": "insufficient_evidence",
                "unique_sites": None,
                "reason": "Each site needs an id before it can be counted.",
            }
        if site_id in seen:
            duplicates.append(site_id)
        seen[site_id] = row
    return {
        "outcome": "counted",
        "unique_sites": len(seen),
        "duplicate_ids": sorted(set(duplicates)),
    }


def reconcile_top_down(*, bottom_up: dict, top_down: dict) -> dict:
    """Keep mismatched definitions apart. Never average them into a SOM."""
    required = ("geography", "year", "buying_unit", "currency", "amount")
    missing = [key for key in required if top_down.get(key) in (None, "")]
    if missing:
        return {"outcome": "insufficient_evidence", "reconciled_amount": None, "missing": missing}
    same_definition = all(bottom_up.get(key) == top_down.get(key) for key in required[:-1])
    if not same_definition:
        return {
            "outcome": "unreconciled",
            "reconciled_amount": None,
            "reason": "Different market definitions are retained separately and are not averaged.",
        }
    return {
        "outcome": "comparable",
        "reconciled_amount": None,
        "bottom_up_amount": bottom_up.get("amount"),
        "top_down_amount": top_down.get("amount"),
        "reason": "Definitions match. Report both figures and do not replace the bottom-up count.",
    }


def alternatives_outcome(alternatives: list[str]) -> str:
    if any(isinstance(item, str) and item.strip() for item in alternatives):
        return "recorded"
    return "insufficient_evidence"
