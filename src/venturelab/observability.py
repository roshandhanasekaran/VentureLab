"""Opt-in local operational logs derived from committed workflow transitions.

SQLite history is authoritative. Process loss after commit or an unavailable
handler can omit a line. Consumers can order each run by sequence; concurrent
transactions may reach the stream in a different order. No SDK tracing,
environment telemetry, root handler configuration or network transport is used.
"""

import hmac
import json
import logging
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from typing import TextIO

_PROCESS_KEY = secrets.token_bytes(32)
_KINDS = frozenset(
    {
        "admitted",
        "claimed",
        "result_succeeded",
        "result_partial",
        "result_failed",
        "waiting_native",
        "dispatch_unknown",
        "dispatch_acknowledged",
        "api_dispatch_granted",
        "api_dispatch_acknowledged",
        "api_terminal_response",
        "api_response_unknown",
        "api_preflight_blocked",
        "api_cost_reconciled",
        "human_input_requested",
        "human_input_received",
        "review_budget_exhausted",
        "branch_retried",
        "paused",
        "active",
        "cancel_requested",
        "cancel_confirmed",
        "lease_expired_cancelled",
        "lease_expired_queued",
        "lease_expired_failed",
        "local_owner_exited_cancelled",
        "local_owner_exited_queued",
        "local_owner_exited_failed",
        "native_result_quarantined",
    }
)
_WARNINGS = {
    "result_partial",
    "dispatch_unknown",
    "api_response_unknown",
    "api_preflight_blocked",
    "review_budget_exhausted",
    "lease_expired_queued",
    "local_owner_exited_queued",
    "native_result_quarantined",
}
_ERRORS = {"result_failed", "lease_expired_failed", "local_owner_exited_failed"}
_MODES = {"fixture", "api", "assisted", "native_webhook"}
_STAGES = {
    "intake",
    "scope",
    "ip",
    "discovery",
    "funding",
    "learning",
    "technology",
    "market",
    "signals",
    "evidence_review",
    "strategy",
    "finance",
    "independent_review",
    "repair",
    "publish",
}


@dataclass(frozen=True)
class _Event:
    stream: str
    sequence: int
    kind: str
    run: str
    task: str | None
    mode: str | None
    stage: str | None


class _StreamHandler(logging.StreamHandler):
    def handleError(self, record):
        # StreamHandler normally prints exceptions to stderr in development;
        # a caller-supplied sink error may itself contain private information.
        raise OSError("operational stream unavailable") from None


class OperationalLog:
    """Publish allowlisted JSON to a caller's logger or an isolated local stream.

    With the default key, references correlate inside this process. Supply the
    same private 32-byte random key to installations requiring stable correlation
    across restarts. Logger handlers and any forwarding are controlled by the
    caller. Workflow events describe committed changes. Standalone skill events
    describe the end of a local invocation and have no database sequence.
    """

    def __init__(self, logger: logging.Logger, *, correlation_key: bytes | None = None):
        key = _PROCESS_KEY if correlation_key is None else correlation_key
        if not isinstance(key, bytes) or len(key) < 32:
            raise ValueError("correlation_key requires at least 32 bytes")
        self._key = key
        self._logger = logger
        self._lock = Lock()
        self._emission_failures = 0

    @classmethod
    def to_stream(cls, stream: TextIO | None = None, *, correlation_key: bytes | None = None):
        """Emit one JSON object per line, to stderr by default."""
        logger = logging.Logger("venturelab.operations", logging.INFO)
        logger.propagate = False
        logger.addHandler(_StreamHandler(stream))
        return cls(logger, correlation_key=correlation_key)

    @property
    def emission_failures(self) -> int:
        """Count local collection or handler errors without exposing exceptions."""
        with self._lock:
            return self._emission_failures

    def _failed(self):
        with self._lock:
            self._emission_failures += 1

    def _watermark(self, db: sqlite3.Connection) -> int | None:
        # Called after BEGIN IMMEDIATE. Concurrent writers cannot interleave.
        try:
            return db.execute("SELECT COALESCE(MAX(rowid),0) FROM wf_events").fetchone()[0]
        except sqlite3.Error:
            self._failed()
            return None

    def _collect(self, db: sqlite3.Connection, after: int | None) -> list[_Event]:
        if after is None:
            return []
        try:
            rows = db.execute(
                """
                SELECT e.seq,e.kind,e.run_id,e.task_id,r.mode,t.stage
                FROM wf_events e JOIN wf_runs r ON r.run_id=e.run_id
                LEFT JOIN wf_tasks t ON t.task_id=e.task_id
                WHERE e.rowid>? ORDER BY e.rowid""",
                (after,),
            )
            return [_Event("workflow", *row) for row in rows]
        except sqlite3.Error:
            self._failed()
            return []

    def _reference(self, domain: str, value: str) -> str:
        return hmac.digest(self._key, (domain + "\0" + value).encode(), "sha256").hex()[:32]

    def _publish(self, level, fields) -> None:
        line = {
            "schema_version": 1,
            "emitted_at": datetime.now(UTC).isoformat(),
            "level": logging.getLevelName(level),
            **fields,
        }
        self._logger.log(level, json.dumps(line, separators=(",", ":")))

    def skill_run(self, skill_id: str, content_hash: str, outcome: str) -> None:
        """Report a standalone invocation with its trusted installed pin and outcome.

        This event is ephemeral. Graph execution uses committed workflow stage
        events and their per-run sequence instead.
        """
        from venturelab.skills import CATALOG_SKILL_IDS

        if (
            not isinstance(skill_id, str)
            or skill_id not in CATALOG_SKILL_IDS
            or not isinstance(content_hash, str)
            or not re.fullmatch("[a-f0-9]{64}", content_hash)
            or not isinstance(outcome, str)
            or outcome not in {"success", "partial", "failed"}
        ):
            raise ValueError("invalid skill event metadata")
        level = {"success": logging.INFO, "partial": logging.WARNING, "failed": logging.ERROR}[outcome]
        try:
            self._publish(
                level,
                {
                    "stream": "skill",
                    "event": "skill_run",
                    "skill_id": skill_id,
                    "content_hash": content_hash,
                    "outcome": outcome,
                },
            )
        except Exception:
            self._failed()

    def _emit(self, event: _Event) -> None:
        try:
            if (
                type(event.sequence) is not int
                or event.sequence < 1
                or event.stream not in {"workflow", "native_quarantine"}
            ):
                self._failed()
                return
            kind = event.kind if event.kind in _KINDS else "unclassified"
            level = (
                logging.ERROR if kind in _ERRORS else logging.WARNING if kind in _WARNINGS else logging.INFO
            )
            line = {
                "stream": event.stream,
                "event": kind,
                "sequence": event.sequence,
                "run_ref": self._reference("run", event.run),
            }
            if event.task:
                line["task_ref"] = self._reference("task", event.task)
            if event.mode in _MODES:
                line["mode"] = event.mode
            if event.stage in _STAGES:
                line["stage"] = event.stage
            self._publish(level, line)
        except Exception:
            # A sink failure after commit must not imply business-operation failure.
            self._failed()

    def _quarantined(self, entry_id: int, run_id: str, task_id: str) -> None:
        self._emit(
            _Event("native_quarantine", entry_id, "native_result_quarantined", run_id, task_id, None, None)
        )
