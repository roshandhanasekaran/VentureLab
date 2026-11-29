"""Trusted evidence gates. Registered here and called by run_task_skill.

Skill scripts are review data. This module does not load or execute them.
"""

import hashlib
from pathlib import Path

from venturelab.skill_tools.origin import independent_origins, purchase_is_completed

GATE_VERSION = "1"
_BLOCKING = frozenset({"insufficient_evidence", "conflict", "blocked"})


def gate_implementation_pin() -> str:
    """SHA-256 of this module. Recovery compares it with the pin stored at admission."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def traceable_reference(label: object) -> bool:
    """A source or assumption id must contain characters after the prefix."""
    if not isinstance(label, str):
        return False
    prefix, separator, rest = label.partition(":")
    return separator == ":" and prefix in {"source", "assumption"} and bool(rest.strip())


def programme_cash(record: dict) -> dict:
    """Only an accessible, project-scoped, dated receipt funds cash.

    A candidate, invitation, eligibility decision, or award does not.
    """
    status = record.get("status")
    empty = {"eligible": None, "committed_amount": None, "slot": None, "cash_amount": None, "missing": []}
    if status in {"candidate", "applied", "invited", "eligible", "awarded", "committed"}:
        outcome = "candidate" if status in {"candidate", "applied"} else "not_cash"
        return {**empty, "outcome": outcome}
    if status != "received":
        return {**empty, "outcome": "insufficient_evidence", "missing": ["status"]}
    missing = [
        field
        for field in ("project_id", "version", "received_on", "evidence_id", "amount")
        if not record.get(field)
    ]
    if record.get("access_status") != "accessible":
        missing.append("access_status")
    if missing:
        return {**empty, "outcome": "insufficient_evidence", "missing": missing}
    return {
        "outcome": "received",
        "eligible": None,
        "committed_amount": record.get("amount"),
        "slot": "committed_receipts",
        "cash_amount": record.get("amount"),
        "missing": [],
    }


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
        if trials and all(
            trial.get("environment") == "deployment" and not (trial.get("source") and trial.get("baseline"))
            for trial in trials
        ):
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "field_record_incomplete",
                        "severity": "critical",
                        "message": "Deployment trial lacks source or baseline.",
                    }
                ],
                ["What baseline and source support the deployment measurement?"],
            )
        if any(
            trial.get("environment") == "deployment" and trial.get("source") and trial.get("baseline")
            for trial in trials
        ):
            return _result("field_recorded")
        return _result("gap", questions=["Which measurement was taken in a customer deployment?"])
    if skill_id == "venturelab-market-sizing":
        labels = payload.get("input_sources") or {}
        if labels and any(not traceable_reference(labels.get(name)) for name in labels):
            return _result(
                "insufficient_evidence",
                [
                    {
                        "code": "empty_source_label",
                        "severity": "critical",
                        "message": "A source or assumption label has no id.",
                    }
                ],
                ["Which source or assumption id supports each market input?"],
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
                        "message": "An award, invitation, or blocked source does not fund the cash balance.",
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
        wording = " ".join([packet.get("recommendation") or "", *(packet.get("limitations") or [])]).lower()
        if any(phrase in wording for phrase in ("profit", "surplus", "in the black")) and not any(
            denial in wording for denial in ("not profit", "not a profit", "no profit")
        ):
            return _result(
                "draft",
                questions=["Which period and structured metric does the profit wording refer to?"],
            )
        return _result("draft")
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
