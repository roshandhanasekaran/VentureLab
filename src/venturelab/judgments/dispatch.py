"""Local receipts on the same SQLite transaction as their provider reservation."""

import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager

from pydantic import TypeAdapter

from venturelab.providers.ledger import BudgetDenied, BudgetPolicy, CostLedger, RequestBound, RequestIntent

from .config import PINNED_MODEL, TICKS_PER_INPUT_TOKEN
from .models import JudgmentResult

_RECEIPT = TypeAdapter(JudgmentResult)


def identity(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


@contextmanager
def transaction(ledger: CostLedger) -> Iterator[tuple[sqlite3.Connection, CostLedger]]:
    with closing(sqlite3.connect(ledger.path, timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS jev_receipts_v1 (
                intent_id TEXT PRIMARY KEY REFERENCES provider_requests(intent_id), outcome TEXT NOT NULL
            )"""
        )
        with ledger.in_transaction(db) as bound:
            yield db, bound


def read_receipt(db: sqlite3.Connection, intent_id: str) -> JudgmentResult | None:
    row = db.execute("SELECT outcome FROM jev_receipts_v1 WHERE intent_id=?", (intent_id,)).fetchone()
    return None if row is None else _RECEIPT.validate_json(row["outcome"])


def write_receipt(db: sqlite3.Connection, intent_id: str, result: JudgmentResult) -> None:
    db.execute(
        "INSERT INTO jev_receipts_v1(intent_id,outcome) VALUES (?,?)",
        (intent_id, _RECEIPT.dump_json(result).decode()),
    )


def _legacy_dispatch(db: sqlite3.Connection, project: str, run: str, task: str, digest: str) -> bool:
    # Before v1 a random ID made it impossible to distinguish otherwise identical calls.
    # Preserve their original exposure; a new identity must not silently dispatch a duplicate.
    return (
        db.execute(
            """SELECT 1 FROM provider_requests WHERE project_id=? AND run_id=? AND task_id=?
           AND json_extract(spec,'$.input_hash')=? AND json_extract(spec,'$.provider')='typesafe'
           AND state NOT IN ('released','final_rejection','retryable_rejection') LIMIT 1""",
            (project, run, task, digest),
        ).fetchone()
        is not None
    )


def grant(
    ledger: CostLedger,
    intent_id: str,
    *,
    project_id: str,
    run_id: str,
    task_id: str,
    scoped_task: str,
    digest: str,
    has_key: bool,
    token_ceiling: Callable[[], int | None] | None,
    policy: BudgetPolicy,
    timeout_seconds: int,
) -> JudgmentResult | str | None:
    """Return the saved outcome, a refusal reason, or a committed grant for exactly one submission."""
    try:
        with transaction(ledger) as (db, bound):
            cached = read_receipt(db, intent_id)
            if cached is not None:
                return cached
            existing = db.execute(
                "SELECT 1 FROM provider_requests WHERE intent_id=?", (intent_id,)
            ).fetchone()
            if existing or _legacy_dispatch(db, project_id, run_id, task_id, digest):
                return "dispatch_unresolved"
            if not has_key:
                return "missing_api_key"
            tokens = token_ceiling() if callable(token_ceiling) else None
            if type(tokens) is not int or not 1 <= tokens <= (2**63 - 1) // TICKS_PER_INPUT_TOKEN:
                return "unbounded_provider_cost"
            # A historical charge above its promised ceiling disproves this
            # transport's limit. Preserve the actual charge and deny future grants.
            if db.execute(
                "SELECT 1 FROM provider_requests WHERE actual_ticks>reserved_ticks LIMIT 1"
            ).fetchone():
                return "provider_bound_exceeded"
            bound.configure(policy)
            intent = RequestIntent(
                intent_id=intent_id,
                project_id=project_id,
                run_id=run_id,
                task_id=scoped_task,
                operation_id=intent_id,
                model=PINNED_MODEL,
                input_hash=digest,
                provider="typesafe",
                bound=RequestBound(
                    max_input_tokens=tokens,
                    max_output_tokens=1,
                    input_ticks_per_token=TICKS_PER_INPUT_TOKEN,
                    output_ticks_per_token=0,
                    timeout_seconds=timeout_seconds,
                ),
            )
            bound.reserve(intent)
            bound.begin_dispatch(intent_id)
    except BudgetDenied:
        # A failed grant rolls back its reservation. A future pre-dispatch
        # attempt can try the same identity if the limits then permit it.
        return "budget"
    return None
