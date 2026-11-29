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


_SOURCES = {
    "UK IPO": (
        "uk_register",
        "https://www.gov.uk/government/organisations/intellectual-property-office",
    ),
    "European Patent Register": ("epo_legal_status", "https://register.epo.org/"),
    "Espacenet": ("search", "https://worldwide.espacenet.com/"),
}


def search_venue(name: str) -> dict:
    """Naming a register or a search tool does not query it and does not clear anything."""
    spec = _SOURCES.get(name)
    if spec is None:
        return {"outcome": "insufficient_evidence", "queried": False, "clearance": False, "url": None}
    role, url = spec
    return {
        "outcome": "not_run",
        "queried": False,
        "clearance": False,
        "venue": name,
        "role": role,
        "url": url,
    }


def other_right_questions() -> tuple[dict, ...]:
    """Trade mark, design, and copyright stay open. A patent row does not answer them."""
    pages = {
        "trade mark": "https://www.gov.uk/topic/intellectual-property/trade-marks",
        "design": "https://www.gov.uk/topic/intellectual-property/designs",
        "copyright": "https://www.gov.uk/topic/intellectual-property/copyright",
    }
    questions = {
        "trade mark": "Is a relevant trade mark applied for or registered, and who owns it?",
        "design": "Is a registered or unregistered design claimed, and who owns it?",
        "copyright": "Who owns copyright in the software, drawings, and documentation?",
    }
    return tuple(
        {"right": right, "question": questions[right], "url": url, "answered": False, "clearance": False}
        for right, url in pages.items()
    )


def constraint_status(name: str, approval_reference: str | None) -> dict:
    if isinstance(approval_reference, str) and approval_reference.strip():
        return {
            "constraint": name,
            "outcome": "reference_recorded",
            "approved": False,
            "support_status": "unreviewed",
        }
    return {"constraint": name, "outcome": "insufficient_evidence", "approved": False}
