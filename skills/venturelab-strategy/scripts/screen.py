"""Labels for a ranked route. The rank itself stays in the local exercise.

This module does not invent buyers, prices, or competitor shares.
"""

_FRAMEWORKS = frozenset({"SWOT", "PESTLE", "Five Forces"})


def route_label(result: dict, *, competitor_count: int, workaround: str | None) -> dict:
    """A positive start without alternatives is still only an assumption."""
    route = result.get("provisional_route")
    if not route:
        return {
            "outcome": "insufficient_evidence",
            "route": None,
            "decision_status": "no_route_inside_horizon",
        }
    has_workaround = isinstance(workaround, str) and bool(workaround.strip())
    if competitor_count < 1 or not has_workaround:
        return {"outcome": "insufficient_evidence", "route": route, "decision_status": "assumption_only"}
    return {"outcome": "provisional", "route": route, "decision_status": "evidence_linked"}


def positioning(*, segment: str | None, alternative: str | None, proof_ids: list[str]) -> dict:
    if not (
        isinstance(segment, str)
        and segment.strip()
        and isinstance(alternative, str)
        and alternative.strip()
        and proof_ids
        and all(isinstance(item, str) and item.strip() for item in proof_ids)
    ):
        return {"outcome": "insufficient_evidence", "statement": None}
    return {
        "outcome": "draft",
        "statement": f"For {segment.strip()}, against {alternative.strip()}, on the cited records only.",
        "support_status": "unreviewed",
        "proof_ids": list(proof_ids),
    }


def partner_fit(route: str | None, evidence: dict | None) -> dict:
    if route != "partner":
        return {"outcome": "not_applicable"}
    required = ("incentive", "capacity", "margin_assumption")
    if not isinstance(evidence, dict) or any(not evidence.get(field) for field in required):
        return {"outcome": "insufficient_evidence"}
    return {"outcome": "assumption_recorded", "support_status": "unreviewed"}


def pricing_experiment(*, price: str | None, success_criterion: str | None, owner: str | None) -> dict:
    if not all(isinstance(value, str) and value.strip() for value in (price, success_criterion, owner)):
        return {"outcome": "insufficient_evidence", "price": None}
    return {"outcome": "specified", "price": price, "support_status": "unreviewed"}


def framework_note(name: str, *, informs_decision: bool) -> dict:
    if name not in _FRAMEWORKS:
        return {"outcome": "insufficient_evidence", "used": False}
    if not informs_decision:
        return {
            "outcome": "omitted",
            "used": False,
            "reason": "Use the framework only when it changes the route decision.",
        }
    return {"outcome": "supporting", "used": True, "support_status": "unreviewed"}
