"""Review gates beyond the local numeric exercise.

Support is never granted here. A second model agreeing is not a passage review,
and automatic repair stops on the third attempt (round index 2).
"""

_CHOICES = frozenset({"proceed", "pivot", "validate_further", "stop"})
_VERDICTS = frozenset({"supports", "contradicts", "insufficient"})


def repair_disposition(round_index: int, finding_count: int) -> str:
    if type(round_index) is not int or round_index < 0 or type(finding_count) is not int or finding_count < 0:
        raise ValueError("round index and finding count must be non-negative integers")
    if finding_count == 0:
        return "accept"
    if round_index >= 2:
        return "human_decision"
    return "repair"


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


def model_agreement_is_support() -> bool:
    return False
