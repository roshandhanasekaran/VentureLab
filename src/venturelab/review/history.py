"""Immutable analytical revisions and their project-scoped dependency graph."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, order=True)
class RevisionRef:
    record_id: str
    version: int


class RevisionConflict(ValueError):
    """The submitted revision or one of its pinned inputs is out of date."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS review_revisions (
    project_id TEXT NOT NULL, record_id TEXT NOT NULL, version INTEGER NOT NULL,
    payload TEXT NOT NULL, restored_from INTEGER,
    PRIMARY KEY (project_id, record_id, version)
);
CREATE TABLE IF NOT EXISTS review_inputs (
    project_id TEXT NOT NULL, record_id TEXT NOT NULL, version INTEGER NOT NULL,
    input_id TEXT NOT NULL, input_version INTEGER NOT NULL,
    PRIMARY KEY (project_id, record_id, version, input_id),
    FOREIGN KEY (project_id, record_id, version)
        REFERENCES review_revisions(project_id, record_id, version),
    FOREIGN KEY (project_id, input_id, input_version)
        REFERENCES review_revisions(project_id, record_id, version)
);
CREATE TABLE IF NOT EXISTS review_approvals (
    project_id TEXT NOT NULL, record_id TEXT NOT NULL, version INTEGER NOT NULL,
    reviewer TEXT NOT NULL, reason TEXT NOT NULL,
    approved_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (project_id, record_id, version),
    FOREIGN KEY (project_id, record_id, version)
        REFERENCES review_revisions(project_id, record_id, version)
);
"""

# Include the starting record so a superseded leaf is itself stale. UNION
# collapses shared ancestors in diamond-shaped model/report/deck graphs.
_CLOSURE = """
WITH RECURSIVE ancestors(id, v) AS (
    SELECT :record, :version
    UNION
    SELECT e.input_id, e.input_version FROM review_inputs e
    JOIN ancestors a ON (e.record_id, e.version) = (a.id, a.v)
    WHERE e.project_id = :project
)
SELECT id, v,
    (SELECT MAX(r.version) FROM review_revisions r
     WHERE r.project_id = :project AND r.record_id = a.id) AS latest
FROM ancestors a
"""


class RevisionStore:
    """Store JSON records, approvals and immutable input pins in a file-backed DB.

    Callers supply the authorised project ID. Each write opens its own SQLite
    transaction and acquires the writer lock before checking versions. A read
    observes one snapshot. Freshness is derived directly from the pinned graph,
    so a crash cannot leave an output incorrectly marked current.
    """

    def __init__(self, path: str | Path):
        self._bound = None
        self.path = Path(path)
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    @classmethod
    def bound(cls, db: sqlite3.Connection):
        """Borrow an initialized application transaction without taking ownership of it."""
        if not db.in_transaction:
            raise ValueError("an active SQLite transaction is required")
        store = cls.__new__(cls)
        store._bound = db
        return store

    @staticmethod
    def initialize(db: sqlite3.Connection):
        """Create revision tables without committing a caller's surrounding migration."""
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)

    def latest_version(self, project_id: str, record_id: str) -> int:
        with self._transaction(write=False) as db:
            return db.execute(
                "SELECT COALESCE(MAX(version),0) FROM review_revisions WHERE project_id=? AND record_id=?",
                (project_id, record_id),
            ).fetchone()[0]

    def _connect(self):
        db = sqlite3.connect(self.path, isolation_level=None)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def _transaction(self, *, write: bool):
        if self._bound is not None:
            if not self._bound.in_transaction:
                raise ValueError("the application transaction has ended")
            yield self._bound
            return
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @staticmethod
    def _params(project_id, ref):
        return {"project": project_id, "record": ref.record_id, "version": ref.version}

    @staticmethod
    def _pins(db, project_id, ref):
        rows = db.execute(
            "SELECT input_id, input_version FROM review_inputs "
            "WHERE project_id=? AND record_id=? AND version=? ORDER BY input_id",
            (project_id, ref.record_id, ref.version),
        )
        return tuple(RevisionRef(*row) for row in rows)

    def _insert(
        self, db, project_id, record_id, payload, expected_version, pins, restored_from, *, frozen=False
    ):
        if not project_id.strip() or not record_id.strip():
            raise ValueError("project_id and record_id are required")
        (latest,) = db.execute(
            "SELECT COALESCE(MAX(version),0) FROM review_revisions WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        if latest != expected_version:
            raise RevisionConflict(f"Current {record_id} version is {latest}")
        if len({pin.record_id for pin in pins}) != len(pins):
            raise ValueError("Each input may have only one pinned version")
        for pin in pins:
            try:
                self._row(db, project_id, pin)
            except KeyError as exc:
                raise RevisionConflict(f"Unavailable input {pin.record_id}@{pin.version}") from exc
            for dep_id, version, latest_dep in db.execute(_CLOSURE, self._params(project_id, pin)):
                if latest_dep is None or (not frozen and latest_dep != version):
                    raise RevisionConflict(f"Unavailable or superseded input {dep_id}@{version}")
                if dep_id == record_id:
                    raise ValueError("An output cannot be an ancestor of its own inputs")
        ref = RevisionRef(record_id, latest + 1)
        key = (project_id, record_id, ref.version)
        db.execute("INSERT INTO review_revisions VALUES(?,?,?,?,?)", (*key, payload, restored_from))
        db.executemany(
            "INSERT INTO review_inputs VALUES(?,?,?,?,?)",
            [(*key, pin.record_id, pin.version) for pin in pins],
        )
        return ref

    def append(
        self,
        project_id: str,
        record_id: str,
        payload: dict,
        *,
        expected_version: int,
        dependencies: tuple[RevisionRef, ...] = (),
    ) -> RevisionRef:
        """Append after the expected version (zero creates a record) with current pins."""
        encoded = json.dumps(payload, sort_keys=True, allow_nan=False)
        with self._transaction(write=True) as db:
            return self._insert(db, project_id, record_id, encoded, expected_version, dependencies, None)

    def record_frozen_output(self, project_id, record_id, payload, *, dependencies):
        """Record a uniquely identified completed calculation even if its admitted inputs are now stale."""
        encoded = json.dumps(payload, sort_keys=True, allow_nan=False)
        with self._transaction(write=True) as db:
            return self._insert(db, project_id, record_id, encoded, 0, dependencies, None, frozen=True)

    def restore(self, project_id: str, historical: RevisionRef, *, expected_version: int) -> RevisionRef:
        """Copy a historical payload forward, recording its origin and checking its pins."""
        with self._transaction(write=True) as db:
            row = self._row(db, project_id, historical)
            return self._insert(
                db,
                project_id,
                historical.record_id,
                row[0],
                expected_version,
                self._pins(db, project_id, historical),
                historical.version,
            )

    @staticmethod
    def _row(db, project_id, ref):
        row = db.execute(
            "SELECT payload, restored_from FROM review_revisions "
            "WHERE project_id=? AND record_id=? AND version=?",
            (project_id, ref.record_id, ref.version),
        ).fetchone()
        if row is None:
            raise KeyError(ref)
        return row

    def inspect(self, project_id: str, ref: RevisionRef) -> dict:
        """Read a version, historical approval, immutable input pins and live stale causes."""
        with self._transaction(write=False) as db:
            payload, restored = self._row(db, project_id, ref)
            stale = sorted(
                RevisionRef(i, v)
                for i, v, latest in db.execute(_CLOSURE, self._params(project_id, ref))
                if latest != v
            )
            approval = db.execute(
                "SELECT reviewer,reason,approved_at FROM review_approvals "
                "WHERE project_id=? AND record_id=? AND version=?",
                (project_id, ref.record_id, ref.version),
            ).fetchone()
            return {
                "payload": json.loads(payload),
                "restored_from": restored,
                "dependencies": self._pins(db, project_id, ref),
                "stale_inputs": stale,
                "fresh": not stale,
                "approval": dict(zip(("reviewer", "reason", "approved_at"), approval)) if approval else None,
            }

    def approve(self, project_id: str, ref: RevisionRef, *, reviewer: str, reason: str):
        """Record an authorised reviewer's decision on a current exact revision."""
        if not reviewer.strip() or not reason.strip():
            raise ValueError("An identified reviewer and review rationale are required")
        with self._transaction(write=True) as db:
            self._row(db, project_id, ref)
            if any(v != latest for _, v, latest in db.execute(_CLOSURE, self._params(project_id, ref))):
                raise RevisionConflict("A stale revision cannot be approved")
            db.execute(
                "INSERT INTO review_approvals(project_id,record_id,version,reviewer,reason) "
                "VALUES(?,?,?,?,?)",
                (project_id, ref.record_id, ref.version, reviewer, reason),
            )
