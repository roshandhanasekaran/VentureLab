"""Project funding scenarios with separate verified and hypothetical cash paths."""

import json
import sqlite3
from decimal import Decimal, localcontext

from venturelab.fixture_mark import fixture_mark
from venturelab.skill_tools import run_local_skill
from venturelab.skill_tools.decisions import ReceiptLedger
from venturelab.skills import SkillRegistry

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
    schedule_start: str | None = None,
    receipt_ledger: ReceiptLedger | None = None,
) -> dict:
    """Calculate one cash scenario and list programmes that were not included."""
    if type(fictional) is not bool:
        raise ValueError("fictional must be an explicit boolean")
    if not isinstance(scenario_id, str) or not scenario_id.strip():
        raise ValueError("scenario_id is required")
    listed = [] if candidates is None else [dict(item) for item in candidates]
    excluded = [_candidate(item) for item in listed]
    supplied = [_milestone(item) for item in milestones]
    committed_milestones = [{**item, "scenario_receipts": "0"} for item in supplied]
    base = {
        "fixture": fictional,
        "currency": currency,
        "opening_cash": opening_cash,
        "minimum_buffer": minimum_buffer,
        "schedule_start": schedule_start,
        "programmes": [
            {
                "name": p["name"],
                "status": p["status"],
                "evidence_id": p["source_id"],
                "version": p["version"],
                "project_id": p["project_id"],
            }
            for p in excluded
        ],
    }
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-funding")

    def calculate(rows):
        return run_local_skill(
            registry,
            pin,
            {**base, "milestones": rows},
            assigned_project=project_id,
            receipt_ledger=receipt_ledger,
        )["output"]

    committed = calculate(committed_milestones)
    scenario = calculate(supplied)
    with localcontext() as context:
        context.prec = 180
        _check_identity(opening_cash, minimum_buffer, committed_milestones, committed)
        _check_identity(opening_cash, minimum_buffer, supplied, scenario)
    applied = {
        (ref["evidence_id"], ref["version"]) for row in committed["schedule"] for ref in row["receipt_refs"]
    }
    for candidate in excluded:
        if (
            candidate["status"] == "received"
            and candidate["project_id"] in (None, project_id)
            and (candidate["source_id"], candidate["version"]) in applied
        ):
            candidate["cash_effect"] = "included"
    payload = {**base, "milestones": supplied, "candidates": listed}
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
        "unverified_committed": committed["unverified_committed"],
        "issues": committed["issues"],
        "evidence_outcome": committed["evidence_outcome"],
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
        "skill_pin": pin.content_hash,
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
        "version": item.get("version"),
        "project_id": item.get("project_id"),
        "cash_effect": "unverified" if status == "received" else "excluded",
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
        "receipt_refs": item.get("receipt_refs", []),
    }


def _check_identity(opening_cash: str, minimum_buffer: str, milestones: list[dict], output: dict) -> None:
    hand = _hand_cash(opening_cash, minimum_buffer, milestones, output["schedule"])
    if Decimal(output["peak_unfunded_need"]) != hand["peak_unfunded_need"]:
        raise RuntimeError("funding procedure disagreed with the milestone cash identity")
    if Decimal(output["capital_to_maintain_buffer"]) != hand["capital_to_maintain_buffer"]:
        raise RuntimeError("funding procedure disagreed with the buffer identity")


def _hand_cash(opening_cash: str, minimum_buffer: str, milestones: list[dict], schedule: list[dict]) -> dict:
    """Independent identity used only as a guard against dropping a milestone field."""
    cash = Decimal(opening_cash)
    lowest = cash
    by_month: dict[int, Decimal] = {}
    for item in milestones:
        month = int(item["month"])
        movement = Decimal(item["scenario_receipts"]) - Decimal(item["cost"])
        by_month[month] = by_month.get(month, Decimal(0)) + movement
    seen = set()
    for row in schedule:
        for receipt in row["receipt_refs"]:
            identity = receipt["evidence_id"]
            if identity in seen:
                raise RuntimeError("A receipt contributed cash more than once")
            seen.add(identity)
            month = row["month"]
            by_month[month] = by_month.get(month, Decimal(0)) + Decimal(receipt["amount"])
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
