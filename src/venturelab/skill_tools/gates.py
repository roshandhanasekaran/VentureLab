"""Trusted evidence gates. Registered here and called by run_task_skill.

Skill scripts are review data. This module does not load or execute them.
"""

import hashlib
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from venturelab.skill_tools.decisions import profit_claim_kind
from venturelab.skill_tools.origin import independent_origins, purchase_is_completed

GATE_VERSION = "1"
_BLOCKING = frozenset({"insufficient_evidence", "conflict", "blocked"})


_GATE_FILES = ("gates.py", "origin.py", "decisions.py")
_MARKET_INPUTS = (
    "total_units",
    "serviceable_units",
    "channel_reach",
    "sales_capacity",
    "deployment_capacity",
    "annual_price",
    "conversion",
)


def gate_implementation_pin() -> str:
    """Hash the registered gate and the helpers whose bytes change its decisions.

    The digest names each module path, so a change in origin grouping or profit
    wording moves the pin even when this file is unchanged.
    """
    root = Path(__file__).resolve().parent
    payload = b"".join(
        f"venturelab/skill_tools/{name}".encode()
        + b"\0"
        + hashlib.sha256((root / name).read_bytes()).digest()
        for name in _GATE_FILES
    )
    return hashlib.sha256(payload).hexdigest()


def _receipt_amount(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, Decimal)):
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return amount


def _iso_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return False
    return parsed.isoformat() == value


def traceable_reference(label: object) -> bool:
    """A source or assumption id must contain characters after the prefix."""
    if not isinstance(label, str):
        return False
    prefix, separator, rest = label.partition(":")
    return separator == ":" and prefix in {"source", "assumption"} and bool(rest.strip())


def programme_cash(record: dict) -> dict:
    """Only an accessible, project-scoped, dated receipt funds cash.

    An award, a commitment, and a receipt stay different classifications.
    A candidate, invitation, or eligibility decision does not fund cash.
    """
    status = record.get("status")
    empty = {
        "eligible": None,
        "committed_amount": None,
        "slot": None,
        "cash_amount": None,
        "missing": [],
        "classification": "unverified",
    }
    if status in {"candidate", "applied", "invited", "eligible"}:
        return {**empty, "outcome": "candidate", "classification": "candidate"}
    if status == "awarded":
        return {**empty, "outcome": "not_cash", "classification": "award"}
    if status == "committed":
        return {**empty, "outcome": "not_cash", "classification": "commitment"}
    if status != "received":
        return {**empty, "outcome": "insufficient_evidence", "missing": ["status"]}
    amount = _receipt_amount(record.get("amount"))
    missing = [field for field in ("project_id", "version", "evidence_id") if not record.get(field)]
    if amount is None:
        missing.append("amount")
    if not _iso_date(record.get("received_on")):
        missing.append("received_on")
    if record.get("access_status") != "accessible":
        missing.append("access_status")
    if missing:
        return {**empty, "outcome": "insufficient_evidence", "missing": missing}
    return {
        "outcome": "received",
        "eligible": None,
        "committed_amount": format(amount, "f"),
        "slot": "committed_receipts",
        "cash_amount": format(amount, "f"),
        "missing": [],
        "classification": "receipt",
    }


def evidenced_receipt_total(programmes: list[dict], *, project_id: str | None = None) -> Decimal:
    """Sum received amounts scoped to one project. Other projects and bad records add nothing."""
    if not project_id:
        return Decimal(0)
    total = Decimal(0)
    for programme in programmes:
        cash = programme_cash(programme)
        if cash["classification"] == "receipt" and programme.get("project_id") == project_id:
            total += Decimal(cash["cash_amount"])
    return total


def _result(outcome: str, issues: list[dict] | None = None, questions: list[str] | None = None) -> dict:
    return {
        "outcome": outcome,
        "issues": issues or [],
        "unresolved_questions": questions or [],
    }


def evidence_gate(skill_id: str, payload: dict, output: dict) -> dict:
    """Return a structured gate result. Blocking outcomes are partial tasks."""
    if skill_id == "venturelab-intake":
        if any(row.get("alignment") == "conflict" for row in output.get("curriculum_map", [])):
            return _result(
                "conflict",
                [
                    {
                        "code": "requirement_conflict",
                        "severity": "critical",
                        "message": "Cohort limits disagree.",
                    }
                ],
                ["Which cohort limit applies?"],
            )
        if not output.get("curriculum_map"):
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "no_requirements",
                        "severity": "critical",
                        "message": "No requirements were supplied.",
                    }
                ],
                ["Which deliverables are in scope?"],
            )
        if any(row.get("alignment") != "confirmed" for row in output["curriculum_map"]):
            return _result("gap", questions=["Which requirements are confirmed by a cohort source?"])
        return _result("ready")
    if skill_id == "venturelab-feasibility":
        trials = output.get("trials") or []
        deployments = [trial for trial in trials if trial.get("environment") == "deployment"]
        incomplete = [
            trial
            for trial in deployments
            if not str(trial.get("source") or "").strip() or not str(trial.get("baseline") or "").strip()
        ]
        if incomplete:
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "field_record_incomplete",
                        "severity": "critical",
                        "message": "Deployment trial lacks source or baseline.",
                    }
                ],
                ["What baseline and source support each deployment measurement?"],
            )
        if deployments:
            return _result("field_recorded")
        return _result("gap", questions=["Which measurement was taken in a customer deployment?"])
    if skill_id == "venturelab-market-sizing":
        labels = payload.get("input_sources") or {}
        unbound = [name for name in _MARKET_INPUTS if not traceable_reference(labels.get(name))]
        if labels and unbound:
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "unbound_market_input",
                        "severity": "critical",
                        "message": f"{name} has no source or assumption id.",
                    }
                    for name in unbound
                ],
                [f"Which source or assumption id supports {name}?" for name in unbound],
            )
        if not output.get("alternatives"):
            return _result("gap", questions=["What is the current workaround or adjacent alternative?"])
        if not labels:
            return _result("gap", questions=["Which source or assumption id supports each market count?"])
        return _result("calculated")
    if skill_id == "venturelab-signals":
        screened = independent_origins(payload.get("posts") or [])
        issues = []
        for record in payload.get("relationships") or []:
            if record.get("relationship_type") == "buying_intent" and not purchase_is_completed(record):
                issues.append(
                    {
                        "code": "procurement_intent",
                        "severity": "info",
                        "message": "Buying intent or an invitation to tender is not a purchase.",
                    }
                )
        if screened["outcome"] == "insufficient_evidence":
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "origin_unresolved",
                        "severity": "critical",
                        "message": screened.get("reason") or "Origin is unresolved.",
                    }
                ],
                ["What is the upstream identity of this announcement?"],
            )
        return _result("counted", issues)
    if skill_id == "venturelab-discovery":
        if not (
            output.get("documented_interview_references") or output.get("reported_paid_pilot_references")
        ):
            return _result("gap", questions=["Which permitted interview or paid pilot supports the segment?"])
        return _result("recorded")
    if skill_id == "venturelab-ip":
        if not output.get("records"):
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "no_ip_records",
                        "severity": "critical",
                        "message": "No patent records were supplied.",
                    }
                ],
                ["Which register entry was read?"],
            )
        return _result(
            "gap",
            questions=["Who owns the rights, and has a specialist reviewed freedom to operate?"],
        )
    if skill_id == "venturelab-strategy":
        if output.get("provisional_route") is None:
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "no_route",
                        "severity": "critical",
                        "message": "No route starts inside the horizon.",
                    }
                ],
                ["Which channel can start inside the horizon?"],
            )
        return _result("gap", questions=["Which competitor or workaround evidence supports the route?"])
    if skill_id == "venturelab-finance":
        return _result("calculated", questions=["Spreadsheet recalculation is not run in this exercise."])
    if skill_id == "venturelab-funding":
        if not payload.get("milestones"):
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "no_schedule",
                        "severity": "critical",
                        "message": "No funding milestones were supplied.",
                    }
                ],
                ["Which dated costs and receipts fund the plan?"],
            )
        issues = []
        for programme in payload.get("programmes") or []:
            cash = programme_cash(programme)
            if cash["slot"] is None and programme.get("amount"):
                issues.append(
                    {
                        "code": "not_cash",
                        "severity": "critical",
                        "message": (
                            f"A {cash['classification']} is not an accessible dated receipt "
                            "and does not fund the cash balance."
                        ),
                    }
                )
        committed = sum(
            (Decimal(str(item.get("committed_receipts") or 0)) for item in payload.get("milestones") or []),
            Decimal(0),
        )
        if committed > evidenced_receipt_total(
            payload.get("programmes") or [], project_id=payload.get("project_id")
        ):
            issues.append(
                {
                    "code": "unverified_cash",
                    "severity": "critical",
                    "message": "Committed receipts have no accessible, dated, project-scoped evidence.",
                }
            )
        if issues:
            return _result(
                "insufficient_evidence", issues, ["Which receipt was accessible, scoped, and dated?"]
            )
        return _result("calculated")
    if skill_id == "venturelab-review":
        return _result("repair" if output.get("decision") == "repair" else "accept")
    if skill_id == "venturelab-publish":
        if output.get("status") == "blocked":
            return _result(
                "blocked",
                [
                    {"code": "packet_blocked", "severity": "critical", "message": issue}
                    for issue in output.get("blocking_issues") or ["Packet blocked."]
                ],
                ["Which figure, unit, or wording must be corrected?"],
            )
        packet = output.get("decision_packet") or {}
        if not packet.get("figures") or not packet.get("limitations"):
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "incomplete_packet",
                        "severity": "critical",
                        "message": "The packet has no figures or limitations.",
                    }
                ],
                ["Which limitations and figures belong in the packet?"],
            )
        texts = [
            packet.get("title") or "",
            packet.get("recommendation") or "",
            *(packet.get("limitations") or []),
        ]
        kinds = {profit_claim_kind(text) for text in texts}
        questions = []
        if "ambiguous" in kinds:
            questions.append("Name the metric and the period before describing profit or surplus.")
        if "gross" in kinds:
            questions.append(
                "Gross profit is a different metric from the operating result. Cite its signed figure and period."
            )
        if (
            "operating" in kinds
            and payload.get("operating_result") is None
            and output.get("operating_result") is None
        ):
            questions.append("Attach the signed operating result and period for this profit claim.")
        return _result("draft", questions=questions)
    if skill_id == "venturelab-learning":
        if output.get("roi_fraction") is None and output.get("concept") == "First-year ROI":
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "roi_undefined",
                        "severity": "critical",
                        "message": "ROI is undefined when cost is zero.",
                    }
                ],
                ["Which positive cost belongs in the denominator?"],
            )
        return _result(
            "gap" if output.get("progress") == "awaiting_explanation" else "awaiting_review",
            questions=["What assumption would reverse the recommendation?"],
        )
    raise ValueError(f"no registered evidence gate for {skill_id}")


def is_blocking(outcome: str) -> bool:
    return outcome in _BLOCKING
