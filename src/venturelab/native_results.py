"""Authenticated service boundary for a native Bot's UTF-8 JSON result envelope."""

import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from typing import Callable

from .contracts import TaskResult
from .workflow import Conflict, Workflow

MAX_ENVELOPE_BYTES = 256 * 1024
QUARANTINE_LIMIT_PER_PROJECT = 128


class StaleResult(Conflict):
    """The task expected different inputs. A digest-only audit entry was saved."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON property")
        result[key] = value
    return result


def _parse(payload: bytes) -> TaskResult:
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_ENVELOPE_BYTES:
        raise ValueError("Native result must be a bounded UTF-8 JSON envelope")
    try:
        body = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_object)
        return TaskResult.model_validate(body)
    except (ValueError, RecursionError):
        # Do not echo private user content from validation errors into a trace.
        raise ValueError("Invalid native result envelope") from None


def _quarantine(db, result, digest):
    db.execute("""CREATE TABLE IF NOT EXISTS native_quarantine (
        entry_id INTEGER PRIMARY KEY, project_id TEXT NOT NULL,
        run_id TEXT NOT NULL, task_id TEXT NOT NULL, input_hash TEXT NOT NULL,
        envelope_hash TEXT NOT NULL, received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(project_id, run_id, task_id, envelope_hash)
    )""")
    inserted = db.execute(
        """INSERT OR IGNORE INTO native_quarantine
        (project_id,run_id,task_id,input_hash,envelope_hash) VALUES(?,?,?,?,?)""",
        (result.project_id, result.run_id, result.task_id, result.input_manifest_hash, digest),
    )
    db.execute(
        """DELETE FROM native_quarantine WHERE project_id=? AND entry_id IN (
        SELECT entry_id FROM native_quarantine WHERE project_id=?
        ORDER BY entry_id DESC LIMIT -1 OFFSET ?)""",
        (result.project_id, result.project_id, QUARANTINE_LIMIT_PER_PROJECT),
    )
    return inserted.lastrowid if inserted.rowcount else None


def quarantined_results(engine: Workflow, *, project_id: str, run_id: str, task_id: str) -> list[dict]:
    """List retained stale-input receipts for a task in the authorised project."""
    with closing(sqlite3.connect(engine.path)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='native_quarantine'"
        ).fetchone():
            return []
        return [
            dict(row)
            for row in db.execute(
                """SELECT input_hash, envelope_hash, received_at FROM native_quarantine
            WHERE project_id=? AND run_id=? AND task_id=? ORDER BY entry_id DESC""",
                (project_id, run_id, task_id),
            )
        ]


def import_native_result(
    engine: Workflow,
    payload: bytes,
    *,
    project_id: str,
    run_id: str,
    task_id: str,
    dispatch_id: str,
    decision: str | None = None,
    commit_records: Callable | None = None,
    records_hash: str | None = None,
) -> bool:
    """Import a native result against a dispatch in the authenticated project.

    The service supplies the authorised project ID, expected task and dispatch,
    trusted review decision, and (for referenced records) a validated record
    writer with its manifest digest. Stale inputs produce a bounded digest-only
    receipt while leaving the waiting task available. An identical accepted
    replay returns False. The canonical workflow transaction fences acceptance.
    """
    result = _parse(payload)
    if (
        result.status == "succeeded"
        and not result.claim_ids
        and not result.finding_ids
        and not result.output_artifact_ids
    ):
        question = "A success summary does not attest gate completion without supporting records."
        questions = list(result.unresolved_questions)
        if question not in questions:
            questions.append(question)
        result = result.model_copy(update={"status": "partial", "unresolved_questions": questions})
    if (result.project_id, result.run_id, result.task_id) != (project_id, run_id, task_id):
        raise Conflict("Native result identity differs from the authorised task")
    if result.usage.billing_kind != "native_subscription":
        raise Conflict("Native result requires subscription usage")

    # The project, task and dispatch identities are immutable after handoff.
    # Fence stale receipts against live task state. For a valid result submit()
    # checks the current dispatch again under the canonical result write lock.
    with closing(sqlite3.connect(engine.path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        target = db.execute(
            """SELECT t.input_hash, t.status, t.dispatch_id
            FROM wf_tasks t JOIN wf_runs r ON r.run_id=t.run_id
            WHERE r.project_id=? AND r.run_id=? AND t.task_id=?
              AND r.mode IN ('assisted','native_webhook')""",
            (project_id, run_id, task_id),
        ).fetchone()
        if not target or not dispatch_id or target[2] != dispatch_id:
            raise Conflict("No matching native dispatch in the authorised project")
        stale = target[0] != result.input_manifest_hash
        if stale:
            if target[1] not in ("waiting_native", "dispatch_unknown"):
                raise Conflict("Native dispatch no longer awaits a result")
            receipt = _quarantine(db, result, sha256(payload).hexdigest())
    if stale:
        if receipt is not None and engine.operations:
            engine.operations._quarantined(receipt, run_id, task_id)
        raise StaleResult("Quarantined a result for different input versions")
    return engine.submit(
        run_id,
        task_id,
        result,
        dispatch_id=dispatch_id,
        decision=decision,
        commit_records=commit_records,
        records_hash=records_hash,
    )
