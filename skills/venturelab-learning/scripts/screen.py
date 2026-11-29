"""Learning gates. The worked arithmetic stays in the local exercise.

Mastery is never set here. An already-net benefit is refused because the ROI
exercise subtracts cost again.
"""

from decimal import Decimal


def roi_operands(
    *,
    annual_benefit: Decimal,
    annual_cost: Decimal,
    benefit_already_net: bool,
) -> dict:
    if benefit_already_net or annual_cost == 0:
        return {"outcome": "insufficient_evidence", "roi_fraction": None}
    return {
        "outcome": "calculated",
        "roi_fraction": (annual_benefit - annual_cost) / annual_cost,
    }


def mastered(progress: str, documents_completed: int = 0) -> bool:
    """Generated documents and stored explanations do not confer mastery."""
    return False


def team_packet(*, roles: list[str], disagreement: str | None, evidence_needed: str | None) -> dict:
    missing = []
    if not roles or not all(isinstance(role, str) and role.strip() for role in roles):
        missing.append("roles")
    if not isinstance(disagreement, str) or not disagreement.strip():
        missing.append("disagreement")
    if not isinstance(evidence_needed, str) or not evidence_needed.strip():
        missing.append("evidence_needed")
    if missing:
        return {"outcome": "insufficient_evidence", "mastered": False, "missing": missing}
    return {"outcome": "recorded", "mastered": False, "missing": []}
