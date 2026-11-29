"""Funding scenarios. Candidate awards stay out of the cash calculation.

Cash uses the installed venturelab-funding procedure. A programme amount changes
the result only when the caller also puts that amount on a milestone receipt.
"""

import json
import sqlite3
from decimal import Decimal

from venturelab.skill_tools import execute_skill

from .learning import _now
from .store import CurriculumStore

_TABLE = """CREATE TABLE IF NOT EXISTS cur_funding_scenarios(
    project_id TEXT NOT NULL,
    scenario_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    fictional INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (project_id, scenario_id, version)
)"""


def run_funding_scenario(
    store: CurriculumStore,
    project_id: str,
    scenario_id: str,
    *,
    currency: str,
    opening_cash: str,
    minimum_buffer: str,
    milestones: list[dict],
    candidates: list[dict] | None = None,
    fictional: bool,
) -> dict:
    """Calculate one cash scenario and list programmes that were not included."""
    if type(fictional) is not bool:
        raise ValueError("fictional must be an explicit boolean")
    if not isinstance(scenario_id, str) or not scenario_id.strip():
        raise ValueError("scenario_id is required")
    listed = [] if candidates is None else [dict(item) for item in candidates]
    excluded = [_candidate(item) for item in listed]
    payload = {
        "fixture": fictional,
        "currency": currency,
        "opening_cash": opening_cash,
        "minimum_buffer": minimum_buffer,
        "milestones": [_milestone(item) for item in milestones],
    }
    output = execute_skill("venturelab-funding", payload)
    hand = _hand_cash(opening_cash, minimum_buffer, payload["milestones"])
    if Decimal(output["peak_unfunded_need"]) != hand["peak_unfunded_need"]:
        raise RuntimeError("funding procedure disagreed with the milestone cash identity")
    if Decimal(output["capital_to_maintain_buffer"]) != hand["capital_to_maintain_buffer"]:
        raise RuntimeError("funding procedure disagreed with the buffer identity")
    result = {
        "scenario_id": scenario_id.strip(),
        "fictional": fictional,
        "presented_as_research": False,
        "figures": "fictional_fixture" if fictional else "supplied_assumptions",
        "cash_includes_candidates": False,
        "peak_unfunded_need": output["peak_unfunded_need"],
        "capital_to_maintain_buffer": output["capital_to_maintain_buffer"],
        "minimum_buffer": output["minimum_buffer"],
        "receipt_basis": output["receipt_basis"],
        "timing": output["timing"],
        "schedule": output["schedule"],
        "excluded_candidates": excluded,
        "skill_version": "venturelab-funding",
    }
    with store._transaction(write=True) as db:
        db.execute(_TABLE)
        version = _next_version(db, project_id, result["scenario_id"])
        db.execute(
            """INSERT INTO cur_funding_scenarios(
                project_id, scenario_id, version, fictional, payload_json, result_json, recorded_at
            ) VALUES (?,?,?,?,?,?,?)""",
            (
                project_id,
                result["scenario_id"],
                version,
                int(fictional),
                json.dumps(payload, sort_keys=True),
                json.dumps(result, sort_keys=True),
                _now(store),
            ),
        )
        result["version"] = version
    return result


def _candidate(item: dict) -> dict:
    status = item.get("status")
    if status not in {"candidate", "applied", "committed", "received"}:
        raise ValueError("programme status must be candidate, applied, committed, or received")
    amount = item.get("amount")
    source_id = item.get("source_id")
    if amount is not None and not source_id:
        raise ValueError("a programme amount needs a source id")
    if not item.get("name"):
        raise ValueError("programme name is required")
    return {
        "name": item["name"],
        "status": status,
        "amount": None if amount is None else str(amount),
        "source_id": source_id,
        "cash_effect": "excluded",
        "note": "A programme record is not a cash receipt. Put an explicit amount on a milestone to include it.",
    }


def _milestone(item: dict) -> dict:
    required = ("month", "objective", "cost", "committed_receipts", "scenario_receipts")
    if any(key not in item for key in required):
        raise ValueError(
            "a milestone needs month, objective, cost, committed_receipts, and scenario_receipts"
        )
    return {
        "month": item["month"],
        "objective": item["objective"],
        "cost": str(item["cost"]),
        "committed_receipts": str(item["committed_receipts"]),
        "scenario_receipts": str(item["scenario_receipts"]),
    }


def _hand_cash(opening_cash: str, minimum_buffer: str, milestones: list[dict]) -> dict:
    """Independent identity used only as a guard against dropping a milestone field."""
    cash = Decimal(opening_cash)
    lowest = cash
    for item in sorted(milestones, key=lambda row: int(row["month"])):
        cash += (
            Decimal(item["committed_receipts"]) + Decimal(item["scenario_receipts"]) - Decimal(item["cost"])
        )
        lowest = min(lowest, cash)
    return {
        "peak_unfunded_need": max(Decimal(0), -lowest),
        "capital_to_maintain_buffer": max(Decimal(0), Decimal(minimum_buffer) - lowest),
    }


def _next_version(db: sqlite3.Connection, project_id: str, scenario_id: str) -> int:
    row = db.execute(
        "SELECT COALESCE(MAX(version), 0) FROM cur_funding_scenarios WHERE project_id=? AND scenario_id=?",
        (project_id, scenario_id),
    ).fetchone()
    return row[0] + 1
