"""Append-only judgment log. Rows store probabilities and hashes, never source text."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .models import AnswerView, ChoiceView, NoulView, ScoreView

_SCHEMA = """
CREATE TABLE IF NOT EXISTS judgments (
    judgment_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    entity_ref TEXT NOT NULL,
    question_set_pin TEXT NOT NULL,
    question_id TEXT NOT NULL,
    model TEXT,
    request_id TEXT,
    input_hash TEXT NOT NULL,
    answers_json TEXT NOT NULL,
    latency_ms INTEGER,
    input_tokens INTEGER,
    cost_usd TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('ok', 'error', 'skipped_disabled', 'skipped_permission', 'skipped_budget')
    ),
    reason TEXT NOT NULL,
    demo INTEGER NOT NULL CHECK (demo IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS judgments_run ON judgments(run_id, created_at);
CREATE TRIGGER IF NOT EXISTS judgments_no_update
BEFORE UPDATE ON judgments
BEGIN
    SELECT RAISE(ABORT, 'judgment log is append-only');
END;
CREATE TRIGGER IF NOT EXISTS judgments_no_delete
BEFORE DELETE ON judgments
BEGIN
    SELECT RAISE(ABORT, 'judgment log is append-only');
END;
"""


def answers_json(answers: Mapping[str, AnswerView]) -> str:
    payload: dict[str, dict[str, object]] = {}
    for question_id, answer in answers.items():
        if isinstance(answer, NoulView):
            payload[question_id] = {"noul": f"{answer.probability:.6f}"}
        elif isinstance(answer, ChoiceView):
            payload[question_id] = {
                "choice": answer.choice,
                "probabilities": {
                    name: f"{probability:.6f}" for name, probability in answer.probabilities.items()
                },
            }
        elif isinstance(answer, ScoreView):
            payload[question_id] = {
                "score": f"{answer.score:.6f}",
                "probabilities": {
                    str(level): f"{probability:.6f}" for level, probability in answer.probabilities.items()
                },
            }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class LogRow:
    judgment_id: str
    project_id: str
    run_id: str
    entity_ref: str
    question_set_pin: str
    question_id: str
    model: str | None
    request_id: str | None
    input_hash: str
    answers: Mapping[str, AnswerView]
    latency_ms: int | None
    input_tokens: int | None
    cost_usd: str | None
    status: str
    reason: str
    demo: bool


class JudgmentLog:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if not self.path.name or str(self.path) in {"", ":memory:"}:
            raise ValueError("provide a durable judgment log path")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    def append(self, rows: Sequence[LogRow]) -> None:
        if not rows:
            return
        created = datetime.now(UTC).isoformat()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            db.executemany(
                """INSERT INTO judgments (
                    judgment_id, project_id, run_id, entity_ref, question_set_pin, question_id,
                    model, request_id, input_hash, answers_json, latency_ms, input_tokens,
                    cost_usd, status, reason, demo, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(judgment_id) DO NOTHING""",
                [
                    (
                        row.judgment_id,
                        row.project_id,
                        row.run_id,
                        row.entity_ref,
                        row.question_set_pin,
                        row.question_id,
                        row.model,
                        row.request_id,
                        row.input_hash,
                        answers_json(row.answers),
                        row.latency_ms,
                        row.input_tokens,
                        row.cost_usd,
                        row.status,
                        row.reason,
                        1 if row.demo else 0,
                        created,
                    )
                    for row in rows
                ],
            )
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def for_run(self, run_id: str) -> list[dict[str, object]]:
        with self._connect() as db:
            found = db.execute(
                """SELECT judgment_id, project_id, run_id, entity_ref, question_set_pin, question_id,
                          model, request_id, input_hash, answers_json, latency_ms, input_tokens,
                          cost_usd, status, reason, demo, created_at
                   FROM judgments WHERE run_id=? ORDER BY created_at, judgment_id""",
                (run_id,),
            ).fetchall()
        return [dict(row) for row in found]
