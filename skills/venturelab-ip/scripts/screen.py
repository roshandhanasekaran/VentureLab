"""Screening rules for patent and constraint records.

Nothing in this module establishes freedom to operate, ownership, or a sector
approval. A venue name does not mean a register was queried.
"""


def owner_is_entitlement(owner: str | None) -> bool:
    """A reported name is not a commercialisation right."""
    return False


def status_means_grant(reported_status: str) -> bool:
    return reported_status == "grant"


def covers_deployment(record: dict, deployment_jurisdiction: str) -> dict:
    """A record never clears a deployment, including a grant in the same place."""
    same_place = (
        isinstance(record.get("jurisdiction"), str)
        and record["jurisdiction"].strip().upper() == deployment_jurisdiction.strip().upper()
    )
    if record.get("reported_status") == "grant" and same_place:
        return {
            "covers": False,
            "outcome": "grant_in_jurisdiction_not_clearance",
            "reason": "A grant is not freedom to operate or proof of performance.",
        }
    return {"covers": False, "outcome": "insufficient_evidence"}


def clearance(*, specialist_opinion_reference: str | None) -> dict:
    """Cite a specialist opinion without turning it into clearance."""
    if isinstance(specialist_opinion_reference, str) and specialist_opinion_reference.strip():
        return {
            "freedom_to_operate": "specialist opinion cited, not re-decided here",
            "legal_clearance": False,
            "outcome": "referred",
            "support_status": "unreviewed",
        }
    return {
        "freedom_to_operate": "requires specialist review",
        "legal_clearance": False,
        "outcome": "insufficient_evidence",
        "support_status": "unreviewed",
    }


def search_venue(name: str) -> dict:
    """UK IPO and Espacenet are places to look. Naming one does not query it."""
    if name not in {"UK IPO", "Espacenet"}:
        return {"outcome": "insufficient_evidence", "queried": False, "clearance": False}
    return {"outcome": "not_run", "queried": False, "clearance": False, "venue": name}


def constraint_status(name: str, approval_reference: str | None) -> dict:
    if isinstance(approval_reference, str) and approval_reference.strip():
        return {
            "constraint": name,
            "outcome": "reference_recorded",
            "approved": False,
            "support_status": "unreviewed",
        }
    return {"constraint": name, "outcome": "insufficient_evidence", "approved": False}
