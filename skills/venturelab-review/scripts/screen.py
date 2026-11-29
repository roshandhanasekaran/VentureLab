"""Review gates beyond the local numeric exercise.

Support is never granted here. A second model agreeing is not a passage review.
Automatic repair is limited by Workflow.admit(max_reviews=2), not by this module.
"""

_CHOICES = frozenset({"proceed", "pivot", "validate_further", "stop"})
_VERDICTS = frozenset({"supports", "contradicts", "insufficient"})


def commercial_recommendation(local_decision: str, reviewer_choice: str | None) -> str:
    """Local accept is not proceed. Proceed is blocked while the local gate fails."""
    if reviewer_choice not in _CHOICES:
        return "insufficient_evidence"
    if local_decision != "accept" and reviewer_choice == "proceed":
        return "blocked"
    return reviewer_choice


def citation_status(locator: str | None, verdict: str | None) -> dict:
    """A citation string never becomes supported inside this screen."""
    if not locator or verdict not in _VERDICTS:
        return {"outcome": "insufficient_evidence", "support_status": "unreviewed"}
    if verdict == "contradicts":
        return {"outcome": "disputed", "support_status": "disputed"}
    if verdict == "insufficient":
        return {"outcome": "insufficient_evidence", "support_status": "unreviewed"}
    return {"outcome": "needs_adjudication", "support_status": "unreviewed"}


def scope_mismatch(*, stated_year: int, source_year: int, stated_unit: str, source_unit: str) -> str:
    if stated_year != source_year or stated_unit != source_unit:
        return "mismatch"
    return "aligned"

