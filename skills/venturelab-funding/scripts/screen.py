"""Funding-route gates. The cash schedule stays in the local exercise.

Eligibility and rates stay null unless a current page was actually recorded.
This module never fills either one.
"""

_STATUSES = frozenset({"candidate", "applied", "committed", "received"})
_REQUIRED = ("name", "source_url", "retrieved_on", "deadline", "status")
_VALUATION = ("method", "period", "discount_rate", "tax", "terminal_convention")


def programme_status(record: dict) -> dict:
    missing = [field for field in _REQUIRED if not record.get(field)]
    if missing or record.get("status") not in _STATUSES:
        return {
            "outcome": "insufficient_evidence",
            "eligible": None,
            "committed_amount": None,
            "missing": missing,
        }
    if record["status"] in {"candidate", "applied"} or not record.get("evidence_id"):
        outcome = "candidate" if record["status"] in {"candidate", "applied"} else "insufficient_evidence"
        return {"outcome": outcome, "eligible": None, "committed_amount": None, "missing": []}
    return {
        "outcome": record["status"],
        "eligible": None,
        "committed_amount": record.get("amount"),
        "missing": [],
    }


def receipt_slot(record: dict) -> str | None:
    """Only evidenced committed or received amounts belong in committed receipts."""
    screened = programme_status(record)
    if screened["outcome"] in {"committed", "received"} and screened["committed_amount"] is not None:
        return "committed_receipts"
    return None


_OFFICIAL_PAGES = {
    "Innovate UK": "https://apply-for-innovation-funding.service.gov.uk/",
    "SEIS": "https://www.gov.uk/guidance/venture-capital-schemes-apply-for-the-seed-enterprise-investment-scheme",
    "EIS": "https://www.gov.uk/guidance/venture-capital-schemes-apply-to-use-the-enterprise-investment-scheme",
    "R&D tax relief": "https://www.gov.uk/guidance/corporation-tax-research-and-development-rd-relief",
}


def route_without_page(name: str) -> dict:
    """A route name is not an award and not a rate. The page still has to be read."""
    return {
        "name": name,
        "official_page": _OFFICIAL_PAGES.get(name),
        "outcome": "insufficient_evidence",
        "eligible": None,
        "rate_or_amount": None,
        "reason": "Read the current official page. Do not quote a rate or an award from memory.",
    }


def valuation(inputs: dict | None) -> dict:
    if not isinstance(inputs, dict) or any(inputs.get(field) in (None, "") for field in _VALUATION):
        return {"outcome": "insufficient_evidence", "value": None}
    return {
        "outcome": "not_calculated_here",
        "value": None,
        "reason": "DCF and IRR stay in a separately tested module.",
    }


def schedule_outcome(*, milestones_present: bool) -> str:
    if not milestones_present:
        return "insufficient_evidence"
    return "calculated"
