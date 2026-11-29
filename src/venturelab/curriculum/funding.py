"""Funding scenarios. The default cash path uses committed receipts only.

The installed venturelab-funding procedure adds scenario receipts into the same
cash line. This module does not change that skill. It calls the procedure twice:
once with scenario receipts removed, and once with them kept. The first result
is the default path. A received programme is added to that committed path.
Candidate and applied programmes stay out of cash.
"""

import json
import sqlite3
from decimal import Decimal

from venturelab.fixture_mark import fixture_mark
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
    supplied = [_milestone(item) for item in milestones]
    _reject_unlinked_committed_receipts(supplied, excluded)
    supplied = _include_received(supplied, excluded)
    committed_milestones = [{**item, "scenario_receipts": "0"} for item in supplied]
    base = {
        "fixture": fictional,
        "currency": currency,
        "opening_cash": opening_cash,
        "minimum_buffer": minimum_buffer,
    }
    committed = execute_skill("venturelab-funding", {**base, "milestones": committed_milestones})
    scenario = execute_skill("venturelab-funding", {**base, "milestones": supplied})
    _check_identity(opening_cash, minimum_buffer, committed_milestones, committed)
    _check_identity(opening_cash, minimum_buffer, supplied, scenario)
    payload = {**base, "milestones": supplied}
    result = {
        "scenario_id": scenario_id.strip(),
        "fictional": fictional,
        "demo_label": fixture_mark(fictional),
        "presented_as_research": False,
        "figures": "fictional_fixture" if fictional else "supplied_assumptions",
        "default_basis": "committed",
        "cash_includes_scenario_receipts": False,
        "cash_includes_candidates": False,
        "peak_unfunded_need": committed["peak_unfunded_need"],
        "capital_to_maintain_buffer": committed["capital_to_maintain_buffer"],
        "committed_capital_to_maintain_buffer": committed["capital_to_maintain_buffer"],
        "minimum_buffer": committed["minimum_buffer"],
        "receipt_basis": committed["receipt_basis"],
        "timing": committed["timing"],
        "schedule": committed["schedule"],
        "scenario_path": {
            "cash_includes_scenario_receipts": True,
            "peak_unfunded_need": scenario["peak_unfunded_need"],
            "capital_to_maintain_buffer": scenario["capital_to_maintain_buffer"],
            "scenario_capital_to_maintain_buffer": scenario["capital_to_maintain_buffer"],
            "receipt_basis": scenario["receipt_basis"],
            "schedule": scenario["schedule"],
            "note": "Scenario receipts are not the default cash path.",
        },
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
        "cash_effect": "included" if status == "received" and amount is not None else "excluded",
        "note": (
            "Received programme cash is included on the committed path."
            if status == "received" and amount is not None
            else "Candidate, applied, and unlinked committed programmes stay out of cash."
        ),
    }


def _include_received(milestones: list[dict], programmes: list[dict]) -> list[dict]:
    present = {Decimal(item["committed_receipts"]) for item in milestones}
    combined = list(milestones)
    for item in programmes:
        if item["cash_effect"] != "included" or item["amount"] is None:
            continue
        amount = Decimal(item["amount"])
        if amount in present:
            continue
        present.add(amount)
        combined.append(
            {
                "month": 1,
                "objective": f"Received programme {item['name']}",
                "cost": "0",
                "committed_receipts": format(amount, "f"),
                "scenario_receipts": "0",
            }
        )
    return combined


def _reject_unlinked_committed_receipts(milestones: list[dict], programmes: list[dict]) -> None:
    """A candidate amount cannot be typed into committed receipts without a committed source."""
    blocked = {
        Decimal(item["amount"])
        for item in programmes
        if item["status"] in {"candidate", "applied"} and item["amount"] is not None
    }
    allowed = {
        Decimal(item["amount"])
        for item in programmes
        if item["status"] in {"committed", "received"} and item["amount"] is not None
    }
    for item in milestones:
        amount = Decimal(item["committed_receipts"])
        if amount == 0 or amount in allowed:
            continue
        if amount in blocked:
            raise ValueError(
                "a committed receipt matches an uncommitted programme and is not linked to a committed source"
            )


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


def _check_identity(opening_cash: str, minimum_buffer: str, milestones: list[dict], output: dict) -> None:
    hand = _hand_cash(opening_cash, minimum_buffer, milestones)
    if Decimal(output["peak_unfunded_need"]) != hand["peak_unfunded_need"]:
        raise RuntimeError("funding procedure disagreed with the milestone cash identity")
    if Decimal(output["capital_to_maintain_buffer"]) != hand["capital_to_maintain_buffer"]:
        raise RuntimeError("funding procedure disagreed with the buffer identity")


def _hand_cash(opening_cash: str, minimum_buffer: str, milestones: list[dict]) -> dict:
    """Independent identity used only as a guard against dropping a milestone field."""
    cash = Decimal(opening_cash)
    lowest = cash
    by_month: dict[int, Decimal] = {}
    for item in milestones:
        month = int(item["month"])
        movement = (
            Decimal(item["committed_receipts"]) + Decimal(item["scenario_receipts"]) - Decimal(item["cost"])
        )
        by_month[month] = by_month.get(month, Decimal(0)) + movement
    for month in sorted(by_month):
        cash += by_month[month]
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
