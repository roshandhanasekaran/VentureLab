"""A persistent, entirely fictional acceptance run of the Astra core."""

import json
import sqlite3
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from .finance import finance_fixture, finance_fixture_inputs
from .handoff import canonical_json
from .workflow import Workflow

PROJECT = "predictive-building-controls"
DEFAULT_RUN = "building-controls-fixture-v1"


def fixture_stage(database: Path, run_id: str, stage: str) -> dict:
    """Read the last committed fixture output for a stage across both fixture runners."""
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='graph_outputs'").fetchone():
            row = db.execute(
                """SELECT o.record FROM graph_outputs o JOIN wf_tasks t ON t.task_id=o.task_id
                                WHERE t.run_id=? AND t.stage=? ORDER BY t.round DESC LIMIT 1""",
                (run_id, stage),
            ).fetchone()
            if row is not None:
                return json.loads(row[0])
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='fixture_outputs'").fetchone():
            row = db.execute(
                "SELECT payload FROM fixture_outputs WHERE run_id=? AND stage=?", (run_id, stage)
            ).fetchone()
            if row is not None:
                return json.loads(row[0])
    raise KeyError((run_id, stage))


def _records(database: Path, run_id: str) -> dict:
    with closing(sqlite3.connect(database)) as db:
        rows = db.execute(
            "SELECT stage, payload FROM fixture_outputs WHERE run_id=? ORDER BY rowid", (run_id,)
        )
        return {stage: json.loads(payload) for stage, payload in rows}


def _review(model: dict) -> dict:
    """Compare persisted output with independently supplied section 16 expectations."""
    customer = model["customer"]
    vendor = model["year_one_vendor"]
    checks = {
        "customer_net_gbp": (customer["first_year_net_benefit"], "2400"),
        "customer_roi_fraction": (customer["first_year_roi"], "0.20"),
        "vendor_operating_result_gbp": (vendor["flows"]["operating_result"], "-33300"),
        "vendor_closing_cash_gbp": (vendor["closing"]["cash"], "198700"),
        "vendor_cash_movement_gbp": (vendor["flows"]["operating_cash_movement"], "98700"),
    }
    failures = [key for key, (actual, expected) in checks.items() if Decimal(actual) != Decimal(expected)]
    return {"fixture": True, "checked": list(checks), "failures": failures}


def run_demo(database: Path, run_id: str = DEFAULT_RUN, *, operations=None) -> dict:
    """Run or resume the pinned case. Repeat calls reuse committed output and events."""
    inputs = finance_fixture_inputs()
    case = {
        "intake": {"case": inputs["case"], "currency": "GBP", "fixture": True},
        "scope": {"question": "Can conditional savings justify a controls installation?"},
        "technology": {"hypothesis": "Controls reduce the addressable energy bill.", "provenance": "assumed"},
        "market": {"gap": "Eligible sites and willingness to pay have no field evidence."},
        "signals": {"observed_posts": [], "verified_interviews": []},
        "strategy": {"decision": "Model a conditional case and validate the savings in a metered pilot."},
    }
    seed = {"workflow_version": "fixture-v1", "case": case, "assumptions": inputs}
    database.parent.mkdir(parents=True, exist_ok=True)
    engine = Workflow(database, operations=operations)
    with closing(sqlite3.connect(database)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS fixture_outputs (
            run_id TEXT NOT NULL, stage TEXT NOT NULL, task_id TEXT NOT NULL UNIQUE,
            payload BLOB NOT NULL, PRIMARY KEY(run_id,stage))""")
    engine.admit(PROJECT, run_id, sha256(canonical_json(seed)).hexdigest(), mode="fixture")
    while (lease := engine.claim(run_id, "offline-fixture", local_process=True)) is not None:
        stage = lease.stage
        previous = _records(database, run_id)
        if stage == "evidence_review":
            output = {
                "hypothesis": previous["technology"],
                "gaps": [previous["market"]["gap"]],
                "verified_interviews": len(previous["signals"]["verified_interviews"]),
            }
        elif stage == "finance":
            output = {"assumptions": inputs, "model": finance_fixture()}
        elif stage == "independent_review":
            output = _review(previous["finance"]["model"])
        elif stage == "publish":
            output = {
                "case": inputs["case"],
                "title": f"DEMO / FIXTURE · {inputs['case']}",
                "fixture": True,
                "recommendation": previous["strategy"]["decision"],
                "gaps": previous["evidence_review"]["gaps"],
                "checks": previous["independent_review"],
                "customer": previous["finance"]["model"]["customer"]["first_year_net_benefit"],
                "currency": "GBP",
                "metric": "first_year_customer_net_benefit",
            }
        else:
            output = case[stage]
        payload = canonical_json(output)

        def save(db, values=(run_id, stage, lease.task_id, payload)):
            db.execute("INSERT INTO fixture_outputs VALUES(?,?,?,?)", values)

        passed = stage != "independent_review" or not output["failures"]
        engine.complete(
            lease,
            summary=f"Fictional case · {stage}",
            status="succeeded" if passed else "failed",
            write_records=save,
            records_hash=sha256(payload).hexdigest(),
        )
    snapshot = engine.snapshot(run_id)
    return {
        "mode": "fixture",
        "run_id": run_id,
        "status": snapshot["status"],
        "sequence": snapshot["sequence"],
        "decision_packet": _records(database, run_id).get("publish"),
        **({"pending_leases": snapshot["pending_leases"]} if "pending_leases" in snapshot else {}),
    }
