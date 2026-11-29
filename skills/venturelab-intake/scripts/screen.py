"""Intake gates that the local JSON exercise does not apply.

The exercise groups supplied requirements. It does not know an offer letter from a
marking rubric. Callers pass the exercise output plus the original requirement
records. This module never fills a missing limit.
"""

NON_RUBRIC = frozenset({"offer_letter", "brochure", "supplier_marketing"})


def falsely_coded_as_cohort(requirement: dict) -> bool:
    """A non-rubric document labelled as a cohort rule cannot confirm a marking constraint."""
    return requirement.get("document_kind") in NON_RUBRIC and requirement.get("applicability") == "cohort"


def outcome(curriculum_map: list[dict], requirements: list[dict] | None = None) -> str:
    """Return ready, conflict, or insufficient_evidence.

    Conflict wins over a partial confirmation because the owner has to choose.
    A public or practice row left beside a confirmed row is still not a finished map.
    """
    if requirements and any(falsely_coded_as_cohort(item) for item in requirements):
        return "insufficient_evidence"
    if not curriculum_map:
        return "insufficient_evidence"
    if any(row.get("alignment") == "conflict" for row in curriculum_map):
        return "conflict"
    if all(row.get("alignment") == "confirmed" for row in curriculum_map):
        return "ready"
    return "insufficient_evidence"
