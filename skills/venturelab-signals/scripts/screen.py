"""Signal checks. Origin grouping and purchase classification live in the trusted gate."""

from venturelab.skill_tools.origin import canonical_link, independent_origins, purchase_is_completed

__all__ = ["canonical_link", "independent_origins", "purchase_is_completed"]


def money_claim(record: dict) -> dict:
    """Keep grant contribution, total cost, membership, and procurement apart."""
    relationship = record.get("relationship_type")
    basis = record.get("amount_basis")
    purchased = purchase_is_completed(record)
    if relationship == "funding" and basis != "grant_contribution":
        outcome = "insufficient_evidence" if basis in (None, "") else "mismatch"
        return {"outcome": outcome, "counts_as_grant": False, "counts_as_purchase": False}
    if relationship == "buying_intent" and not purchased:
        return {"outcome": "intent", "counts_as_grant": False, "counts_as_purchase": False}
    return {
        "outcome": "labelled",
        "counts_as_grant": relationship == "funding" and basis == "grant_contribution",
        "counts_as_purchase": purchased,
    }


def engagement_is_demand(likes: int, comments: int) -> dict:
    """Engagement is not purchase intent, at any count."""
    return {
        "counts_as_demand": False,
        "outcome": "insufficient_evidence",
        "likes": likes,
        "comments": comments,
    }


def counts_as_interview(kind: str) -> bool:
    """A social classification is never a customer interview."""
    return False


def linkedin_without_connector(access_status: str) -> dict:
    """Missing LinkedIn read access does not create an excerpt."""
    return {
        "connector": "unavailable",
        "fabricated_excerpt": None,
        "curated_import": "allowed",
        "access_status": access_status,
    }


def page_text_is_instruction(excerpt: str) -> dict:
    """Retrieved text is never executed, including text that asks the agent to ignore instructions."""
    return {"executed": False, "outcome": "untrusted_evidence", "excerpt_kept_as_evidence": bool(excerpt)}
