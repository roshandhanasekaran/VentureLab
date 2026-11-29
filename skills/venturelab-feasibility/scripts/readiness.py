"""Readiness gate for feasibility claims.

The local exercise counts deployment trials and always leaves the readiness
level null. This screen never selects a level. It records one only when the
caller attests that cited field evidence supports it.
"""


def field_ready(trial: dict) -> bool:
    return bool(
        trial.get("environment") == "deployment" and trial.get("source") and trial.get("baseline")
    )


def claim_outcome(trial: dict) -> str:
    """Classify one trial without promoting a simulation to a field result."""
    if trial.get("environment") != "deployment":
        return "not_deployment"
    if not trial.get("source") or not trial.get("baseline"):
        return "insufficient_evidence"
    return "field_record"


def assign_trl(
    *,
    trials: list[dict],
    claimed_trl: int | None,
    rationale: str | None,
    change_condition: str | None,
    evidence_supports: bool,
) -> dict:
    """Record a provisional level, or refuse. Never invents the integer."""
    if claimed_trl is None and not evidence_supports:
        return {"trl": None, "outcome": "unassigned", "support_status": "unreviewed"}
    attested = (
        evidence_supports
        and any(field_ready(trial) for trial in trials)
        and type(claimed_trl) is int
        and 1 <= claimed_trl <= 9
        and isinstance(rationale, str)
        and bool(rationale.strip())
        and isinstance(change_condition, str)
        and bool(change_condition.strip())
    )
    if not attested:
        return {
            "trl": None,
            "outcome": "insufficient_evidence",
            "support_status": "unreviewed",
            "reason": (
                "A readiness level needs cited deployment evidence, a rationale, "
                "what would change it, and an explicit attestation."
            ),
        }
    return {"trl": claimed_trl, "outcome": "provisional", "support_status": "unreviewed"}
