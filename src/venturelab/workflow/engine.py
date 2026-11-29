"""A small durable dependency graph. Each mutation has one SQLite transaction."""

import hashlib
import json
import math
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path

from venturelab.contracts import TaskIdentity, TaskResult, validate_result_identity
from venturelab.observability import OperationalLog

from . import process_owner
from .schema import initialize


class Conflict(ValueError):
    """The requested transition is incompatible with the current durable state."""


@dataclass(frozen=True)
class Lease:
    project_id: str
    run_id: str
    task_id: str
    stage: str
    input_manifest_hash: str
    token: str
    owner: str


BRANCHES = ("technology", "market", "signals")
DOWNSTREAM = ("evidence_review", "strategy", "finance", "independent_review")
PROFILES = {
    "core-v1": (BRANCHES, DOWNSTREAM),
    "branch-test-v1": (("ok-branch", "bad-branch"), ("join",)),
    "commercial-v1": (
        (*BRANCHES, "ip"),
        ("evidence_review", "discovery", "strategy", "finance", "funding", "independent_review"),
    ),
}
EXTERNAL = ("dispatch_unknown", "waiting_native", "waiting_provider", "waiting_commit")
_ENDED_TRANSACTION = object()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _stage_id(run, stage, round_number):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, _json(["venturelab/v1", run, stage, round_number])))


def _positive_integer(value, maximum):
    return type(value) is int and 0 < value <= maximum


class Workflow:
    """The database is authoritative. A fresh instance may service any operation.

    Callers establish project authorization before using these trusted methods.
    Result attachments, if present, need a transactional record writer supplied
    by the application. No network or paid operation is performed here.
    """

    def __init__(self, db_path, *, clock=time.time, operations: OperationalLog | None = None):
        self.path = Path(db_path)
        self.clock = clock
        self.operations = operations
        self._bound = None
        db = self._connect()
        try:
            # An initial WAL transition can return BUSY immediately despite busy_timeout.
            deadline = time.monotonic() + 10
            while True:
                try:
                    db.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError as exc:
                    code = getattr(exc, "sqlite_errorcode", 0)
                    if (
                        code & 255 not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
                        or time.monotonic() >= deadline
                    ):
                        raise
                    time.sleep(0.01)
            initialize(db)
        finally:
            db.close()

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @classmethod
    @contextmanager
    def in_transaction(cls, path, db):
        """Participate in a caller-owned, initialized SQLite write transaction."""
        if not db.in_transaction:
            raise ValueError("an existing SQLite transaction is required")
        main = next((row[2] for row in db.execute("PRAGMA database_list") if row[1] == "main"), "")
        if not main or not Path(main).samefile(path):
            raise ValueError("workflow and transaction use different databases")
        bound = cls.__new__(cls)
        bound.path, bound.clock, bound.operations, bound._bound = Path(path), time.time, None, db
        previous_factory = db.row_factory
        db.row_factory = sqlite3.Row
        try:
            yield bound
        finally:
            bound._bound = _ENDED_TRANSACTION
            db.row_factory = previous_factory

    @contextmanager
    def _tx(self, *, write=True):
        if self._bound is not None:
            if self._bound is _ENDED_TRANSACTION or not self._bound.in_transaction:
                raise RuntimeError("outer transaction has ended")
            yield self._bound
            return
        db = self._connect()
        operations = self.operations if write else None
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            mark = operations._watermark(db) if operations else None
            yield db
            events = operations._collect(db, mark) if operations else ()
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
        for event in events:
            operations._emit(event)

    def _event(self, db, run, kind, task=None, actor="coordinator"):
        db.execute(
            "INSERT INTO wf_events SELECT ?, COALESCE(MAX(seq),0)+1, ?, ?, ?, ? FROM wf_events WHERE run_id=?",
            (run, self.clock(), kind, task, actor, run),
        )

    def _add(self, db, run, stage, round_number, parents=()):
        task_id = _stage_id(run, stage, round_number)
        db.execute(
            "INSERT INTO wf_tasks(task_id,run_id,stage,round) VALUES(?,?,?,?)",
            (task_id, run, stage, round_number),
        )
        db.executemany("INSERT INTO wf_edges VALUES(?,?)", [(task_id, parent) for parent in parents])
        return task_id

    def _tail(self, db, run, round_number, parents, profile):
        for stage in PROFILES[profile][1]:
            task_id = self._add(db, run, stage, round_number, parents)
            parents = [task_id]

    def admit(
        self,
        project_id,
        run_id,
        input_manifest_hash,
        mode="assisted",
        *,
        max_parallel=3,
        max_reviews=2,
        profile="core-v1",
    ):
        if not all(
            isinstance(x, str) and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", x)
            for x in (project_id, run_id)
        ):
            raise ValueError("invalid project or run identity")
        if not re.fullmatch("[a-f0-9]{64}", input_manifest_hash):
            raise ValueError("expected a SHA-256 input digest")
        if mode not in {"fixture", "assisted", "native_webhook", "api"}:
            raise ValueError("unknown execution mode")
        if (
            not _positive_integer(max_parallel, 3)
            or type(max_reviews) is not int
            or not 0 <= max_reviews <= 20
        ):
            raise ValueError("invalid parallelism or repair budget")
        if profile not in PROFILES:
            raise ValueError("Unknown workflow profile")
        settings = (project_id, input_manifest_hash, mode, max_parallel, max_reviews, profile)
        with self._tx() as db:
            old = db.execute(
                "SELECT project_id,seed,mode,max_parallel,max_reviews,profile FROM wf_runs WHERE run_id=?",
                (run_id,),
            ).fetchone()
            if old:
                if tuple(old) != settings:
                    raise Conflict("run ID already has different pinned inputs")
                return
            db.execute(
                "INSERT INTO wf_runs(run_id,project_id,seed,mode,max_parallel,max_reviews,profile) VALUES(?,?,?,?,?,?,?)",
                (run_id, *settings),
            )
            parents = []
            if profile != "branch-test-v1":
                intake = self._add(db, run_id, "intake", 0)
                parents = [self._add(db, run_id, "scope", 0, [intake])]
            branches = [self._add(db, run_id, stage, 0, parents) for stage in PROFILES[profile][0]]
            self._tail(db, run_id, 0, branches, profile)
            self._event(db, run_id, "admitted")

    @staticmethod
    def _run(db, run):
        row = db.execute("SELECT * FROM wf_runs WHERE run_id=?", (run,)).fetchone()
        if not row:
            raise KeyError(run)
        return row

    @staticmethod
    def _task(db, run, task):
        row = db.execute("SELECT * FROM wf_tasks WHERE run_id=? AND task_id=?", (run, task)).fetchone()
        if not row:
            raise KeyError(task)
        return row

    @staticmethod
    def _manifest(db, run, task):
        deps = db.execute(
            """SELECT p.task_id,p.stage,r.digest FROM wf_edges e JOIN wf_tasks p ON p.task_id=e.parent
               JOIN wf_results r ON r.task_id=p.task_id WHERE e.child=? ORDER BY p.task_id""",
            (task["task_id"],),
        )
        return {
            "schema_version": 1,
            "root_hash": run["seed"],
            "task_id": task["task_id"],
            "dependencies": [dict(d) for d in deps],
            "human_input": json.loads(task["answer"] or "[]"),
        }

    def input_manifest(self, run_id, task_id):
        """Return canonical UTF-8 JSON bytes whose digest is in the claimed envelope."""
        with self._tx(write=False) as db:
            run = self._run(db, run_id)
            task = self._task(db, run_id, task_id)
            manifest = self._manifest(db, run, task)
            if _digest(manifest) != task["input_hash"]:
                raise Conflict("task does not have a pinned manifest")
            return _json(manifest).encode()

    def _recover(self, db, run):
        rows = db.execute(
            """SELECT task_id,attempts,expires,local_owner FROM wf_tasks
               WHERE run_id=? AND status='running' AND dispatch_id IS NULL""",
            (run["run_id"],),
        ).fetchall()
        for row in rows:
            expired = row["expires"] is not None and row["expires"] <= self.clock()
            if not expired and not process_owner.exited(row["local_owner"]):
                continue
            if run["control"] == "cancel_requested":
                state = "cancelled"
            else:
                state = "failed" if row["attempts"] >= 3 else "queued"
            db.execute(
                "UPDATE wf_tasks SET status=?,token=NULL,owner=NULL,expires=NULL,local_owner=NULL WHERE task_id=?",
                (state, row["task_id"]),
            )
            reason = "lease_expired_" if expired else "local_owner_exited_"
            self._event(db, run["run_id"], reason + state, row["task_id"])

    @staticmethod
    def _ttl(value):
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= 86400:
            raise ValueError("lease duration must be positive and at most one day")

    @staticmethod
    def _next_task(db, run_id):
        return db.execute(
            """SELECT t.* FROM wf_tasks t WHERE t.run_id=? AND t.status='queued' AND NOT EXISTS(
                SELECT 1 FROM wf_edges e JOIN wf_tasks p ON p.task_id=e.parent
                WHERE e.child=t.task_id AND p.status<>'succeeded') ORDER BY t.rowid LIMIT 1""",
            (run_id,),
        ).fetchone()

    def claim(self, run_id, worker, *, lease_seconds=60, local_process=False):
        """Lease a ready stage. Opt in to local ownership only for work executed in this process."""
        self._ttl(lease_seconds)
        if type(local_process) is not bool:
            raise ValueError("local_process must be boolean")
        if not isinstance(worker, str) or not worker.strip():
            raise ValueError("worker identity required")
        with self._tx() as db:
            run = self._run(db, run_id)
            self._recover(db, run)
            if run["control"] != "active":
                return None
            occupied = db.execute(
                "SELECT COUNT(*) FROM wf_tasks WHERE run_id=? AND status IN ('running','waiting_native','waiting_provider','dispatch_unknown')",
                (run_id,),
            ).fetchone()[0]
            if occupied >= run["max_parallel"]:
                return None
            task = self._next_task(db, run_id)
            if task is None:
                return None
            digest = _digest(self._manifest(db, run, task))
            token = uuid.uuid4().hex
            db.execute(
                """UPDATE wf_tasks SET status='running',input_hash=?,token=?,owner=?,expires=?,
                          attempts=attempts+1,local_owner=? WHERE task_id=?""",
                (
                    digest,
                    token,
                    worker,
                    self.clock() + lease_seconds,
                    process_owner.current() if local_process else None,
                    task["task_id"],
                ),
            )
            self._event(db, run_id, "claimed", task["task_id"], worker)
            return Lease(run["project_id"], run_id, task["task_id"], task["stage"], digest, token, worker)

    def _fence(self, db, lease):
        row = self._task(db, lease.run_id, lease.task_id)
        if (
            row["status"] != "running"
            or row["token"] != lease.token
            or row["expires"] <= self.clock()
            or row["input_hash"] != lease.input_manifest_hash
            or row["owner"] != lease.owner
            or (row["local_owner"] is not None and row["local_owner"] != process_owner.current())
        ):
            raise Conflict("lease lost or expired")
        return row

    def heartbeat(self, lease, *, lease_seconds=60):
        self._ttl(lease_seconds)
        with self._tx() as db:
            self._fence(db, lease)
            if self._run(db, lease.run_id)["control"] == "cancel_requested":
                raise Conflict("run cancellation requested")
            db.execute(
                "UPDATE wf_tasks SET expires=? WHERE task_id=?", (self.clock() + lease_seconds, lease.task_id)
            )

    def wait_for_input(self, lease, question):
        if not isinstance(question, str) or not question.strip():
            raise ValueError("human question required")
        with self._tx() as db:
            self._fence(db, lease)
            if self._run(db, lease.run_id)["control"] == "cancel_requested":
                raise Conflict("run cancellation requested")
            db.execute(
                "UPDATE wf_tasks SET status='waiting_input',question=?,token=NULL,expires=NULL WHERE task_id=?",
                (question, lease.task_id),
            )
            self._event(db, lease.run_id, "human_input_requested", lease.task_id, lease.owner)

    def answer(self, run_id, task_id, answer):
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("human answer required")
        with self._tx() as db:
            task = self._task(db, run_id, task_id)
            if task["status"] != "waiting_input":
                raise Conflict("task is not awaiting input")
            history = json.loads(task["answer"] or "[]")
            history.append({"question": task["question"], "answer": answer})
            db.execute(
                """UPDATE wf_tasks SET status='queued',question=NULL,answer=?,attempts=0,input_hash=NULL
                          WHERE task_id=?""",
                (_json(history), task_id),
            )
            self._event(db, run_id, "human_input_received", task_id, "human")

    def handoff(self, lease):
        """Commit dispatch intent before network I/O. Unknown intents never auto-retry."""
        with self._tx() as db:
            self._fence(db, lease)
            run = self._run(db, lease.run_id)
            if run["control"] != "active" or run["mode"] not in ("assisted", "native_webhook"):
                raise Conflict("external handoff unavailable")
            status = "waiting_native" if run["mode"] == "assisted" else "dispatch_unknown"
            dispatch = uuid.uuid4().hex
            db.execute(
                "UPDATE wf_tasks SET status=?,dispatch_id=?,token=NULL,expires=NULL WHERE task_id=?",
                (status, dispatch, lease.task_id),
            )
            self._event(db, lease.run_id, status, lease.task_id, lease.owner)
            return dispatch

    def acknowledge(self, run_id, task_id, dispatch_id):
        with self._tx() as db:
            task = self._task(db, run_id, task_id)
            if self._run(db, run_id)["mode"] not in ("assisted", "native_webhook"):
                raise Conflict("native acknowledgement requires a native mode")
            if not dispatch_id or task["dispatch_id"] != dispatch_id or task["status"] not in EXTERNAL:
                raise Conflict("unknown dispatch")
            if task["status"] == "dispatch_unknown":
                db.execute("UPDATE wf_tasks SET status='waiting_native' WHERE task_id=?", (task_id,))
                self._event(db, run_id, "dispatch_acknowledged", task_id)

    def complete(
        self,
        lease,
        summary,
        *,
        status="succeeded",
        decision=None,
        unresolved_questions=None,
        write_records=None,
        records_hash=None,
    ):
        """Complete a deterministic fixture task. Other executors submit their observed usage."""
        with self._tx(write=False) as db:
            if self._run(db, lease.run_id)["mode"] != "fixture":
                raise Conflict("use submit with the executor's result")
        if unresolved_questions is None:
            unresolved_questions = [summary] if status == "partial" else []
        result = TaskResult.model_validate(
            {
                "schema_version": 1,
                "project_id": lease.project_id,
                "run_id": lease.run_id,
                "task_id": lease.task_id,
                "input_manifest_hash": lease.input_manifest_hash,
                "status": status,
                "summary": summary,
                "usage": {"billing_kind": "fixture", "actual_cost_usd": "0"},
                "unresolved_questions": unresolved_questions,
            }
        )
        if lease.stage == "independent_review" and status == "succeeded" and decision is None:
            decision = "accept"
        return self.submit(
            lease.run_id,
            lease.task_id,
            result,
            lease=lease,
            decision=decision,
            commit_records=(lambda db, _: write_records(db)) if write_records is not None else None,
            records_hash=records_hash,
        )

    def submit(
        self,
        run_id,
        task_id,
        result,
        *,
        lease=None,
        dispatch_id=None,
        decision=None,
        commit_records=None,
        records_hash=None,
    ):
        """Accept validated outputs and append an event atomically. Return False for exact replay.

        commit_records is a trusted application function invoked with (connection, result).
        records_hash must be the server-computed digest of its immutable records manifest.
        Verify ownership and exact versions of every output reference inside that function.
        """
        return self._submit(
            run_id,
            task_id,
            result,
            lease=lease,
            dispatch_id=dispatch_id,
            decision=decision,
            commit_records=commit_records,
            records_hash=records_hash,
        )

    def _submit(
        self,
        run_id,
        task_id,
        result,
        *,
        lease=None,
        dispatch_id=None,
        decision=None,
        commit_records=None,
        records_hash=None,
        api_db=None,
    ):
        result = TaskResult.model_validate(result)
        if commit_records is not None or records_hash is not None:
            if (
                not callable(commit_records)
                or not isinstance(records_hash, str)
                or not re.fullmatch("[a-f0-9]{64}", records_hash)
            ):
                raise ValueError("record writer and SHA-256 manifest digest required together")
        if (result.claim_ids or result.finding_ids or result.output_artifact_ids) and commit_records is None:
            raise ValueError("a record writer must validate and persist referenced outputs")
        value = result.model_dump(mode="json")
        digest = _digest([value, decision, records_hash])
        with self._tx() if api_db is None else nullcontext(api_db) as db:
            run = self._run(db, run_id)
            task = self._task(db, run_id, task_id)
            if (run["mode"] == "api") != (api_db is not None):
                raise Conflict("API results require a reconciled provider dispatch")
            if not task["input_hash"]:
                raise Conflict("task has no frozen inputs")
            expected = TaskIdentity(
                schema_version=1,
                project_id=run["project_id"],
                run_id=run_id,
                task_id=task_id,
                input_manifest_hash=task["input_hash"],
            )
            validate_result_identity(expected, result)
            expected_billing = {
                "assisted": "native_subscription",
                "native_webhook": "native_subscription",
                "api": "api",
                "fixture": "fixture",
            }[run["mode"]]
            if result.usage.billing_kind != expected_billing:
                raise Conflict("result billing kind differs from the assigned execution mode")
            producer_token = lease.token if lease is not None else dispatch_id
            existing = db.execute(
                "SELECT digest,producer_token FROM wf_results WHERE task_id=?", (task_id,)
            ).fetchone()
            if existing:
                if (
                    not producer_token
                    or existing["producer_token"] != producer_token
                    or existing["digest"] != digest
                ):
                    raise Conflict("conflicting duplicate result")
                return False
            if lease is not None:
                if (lease.run_id, lease.task_id) != (run_id, task_id):
                    raise Conflict("lease belongs to another task")
                self._fence(db, lease)
            elif task["status"] not in EXTERNAL or not dispatch_id or task["dispatch_id"] != dispatch_id:
                raise Conflict("expected current lease or pending dispatch")
            review = task["stage"] == "independent_review" and value["status"] == "succeeded"
            if (review and decision not in ("accept", "repair")) or (not review and decision is not None):
                raise ValueError("only successful independent review has an accept or repair decision")
            if commit_records:
                commit_records(db, result)
            db.execute(
                "INSERT INTO wf_results VALUES(?,?,?,?,?)",
                (task_id, digest, _json(value), decision, producer_token),
            )
            db.execute(
                "UPDATE wf_tasks SET status=?,token=NULL,expires=NULL WHERE task_id=?",
                (value["status"], task_id),
            )
            self._event(
                db, run_id, "result_" + value["status"], task_id, lease.owner if lease else run["mode"]
            )
            if review and run["control"] != "cancel_requested":
                round_number = task["round"]
                if decision == "accept":
                    parent = task_id
                    if run["profile"] == "commercial-v1":
                        parent = self._add(db, run_id, "learning", round_number, [task_id])
                    self._add(db, run_id, "publish", round_number, [parent])
                elif round_number < run["max_reviews"]:
                    repair = self._add(db, run_id, "repair", round_number + 1, [task_id])
                    parents = [
                        r[0]
                        for r in db.execute(
                            "SELECT parent FROM wf_edges WHERE child=? ORDER BY parent",
                            (_stage_id(run_id, "evidence_review", 0),),
                        )
                    ]
                    self._tail(db, run_id, round_number + 1, [*parents, repair], run["profile"])
                else:
                    db.execute("UPDATE wf_runs SET control='review_exhausted' WHERE run_id=?", (run_id,))
                    self._event(db, run_id, "review_budget_exhausted", task_id)
            return True

    @staticmethod
    def can_retry(run, task):
        return (
            run["control"] == "active"
            and task["status"] in ("partial", "failed")
            and not task["replaced_by"]
            and task["stage"] in PROFILES[run["profile"]][0]
            and task["round"] < 2
        )

    def abandon_fixture_attempt(self, lease):
        """Release retryable local work after its transaction rolled back, bounded by attempts."""
        with self._tx() as db:
            run = self._run(db, lease.run_id)
            task = self._fence(db, lease)
            if run["mode"] != "fixture" or task["dispatch_id"]:
                raise Conflict("only a local fixture may release an uncommitted attempt")
            state = (
                "cancelled"
                if run["control"] == "cancel_requested"
                else ("queued" if task["attempts"] < 3 else "failed")
            )
            db.execute(
                "UPDATE wf_tasks SET status=?,token=NULL,expires=NULL,owner=NULL,local_owner=NULL WHERE task_id=?",
                (state, lease.task_id),
            )
            self._event(db, lease.run_id, "local_execution_" + state, lease.task_id, lease.owner)

    def retry(self, run_id, task_id):
        """Retry an isolated branch while preserving its accepted failure and siblings."""
        with self._tx() as db:
            task = self._task(db, run_id, task_id)
            if not self.can_retry(self._run(db, run_id), task):
                raise Conflict("task cannot be retried")
            attempt = task["round"] + 1
            parents = [r[0] for r in db.execute("SELECT parent FROM wf_edges WHERE child=?", (task_id,))]
            replacement = self._add(db, run_id, task["stage"], attempt, parents)
            db.execute("UPDATE wf_edges SET parent=? WHERE parent=?", (replacement, task_id))
            db.execute("UPDATE wf_tasks SET replaced_by=? WHERE task_id=?", (replacement, task_id))
            self._event(db, run_id, "branch_retried", replacement)
            return replacement

    def control(self, run_id, action):
        with self._tx() as db:
            run = self._run(db, run_id)
            if self._snapshot(db, run)["status"] in {"succeeded", "cancelled"}:
                raise Conflict("run is terminal")
            if action == "pause" and run["control"] == "active":
                state = "paused"
            elif action == "resume" and run["control"] == "paused":
                state = "active"
            elif action == "cancel" and run["control"] in ("active", "paused"):
                state = "cancel_requested"
                db.execute(
                    "UPDATE wf_tasks SET status='cancelled' WHERE run_id=? AND status IN ('queued','waiting_input')",
                    (run_id,),
                )
            else:
                raise Conflict("invalid run control transition")
            db.execute("UPDATE wf_runs SET control=? WHERE run_id=?", (state, run_id))
            self._event(db, run_id, state)

    def confirm_cancel(self, run_id, task_id, *, lease=None, dispatch_id=None):
        """Record cooperative local stop or adapter-confirmed remote cancellation."""
        with self._tx() as db:
            run = self._run(db, run_id)
            task = self._task(db, run_id, task_id)
            if run["control"] != "cancel_requested":
                raise Conflict("no pending cancellation")
            if run["mode"] == "api" and dispatch_id:
                raise Conflict("reconcile remote API cancellations from the provider response")
            if lease is not None:
                if (lease.run_id, lease.task_id) != (run_id, task_id):
                    raise Conflict("lease does not match task")
                self._fence(db, lease)
            elif not dispatch_id or task["dispatch_id"] != dispatch_id or task["status"] not in EXTERNAL:
                raise Conflict("expected current lease or pending dispatch")
            db.execute(
                "UPDATE wf_tasks SET status='cancelled',token=NULL,expires=NULL WHERE task_id=?", (task_id,)
            )
            self._event(db, run_id, "cancel_confirmed", task_id)

    @staticmethod
    def _snapshot(db, run):
        tasks = [
            dict(r)
            for r in db.execute(
                """SELECT task_id,stage,round,status,input_hash,attempts,question,replaced_by
                        FROM wf_tasks WHERE run_id=? ORDER BY rowid""",
                (run["run_id"],),
            )
        ]
        seq = db.execute("SELECT MAX(seq) FROM wf_events WHERE run_id=?", (run["run_id"],)).fetchone()[0]
        states = {t["status"] for t in tasks if t["replaced_by"] is None}
        running = bool(states.intersection({"running", *EXTERNAL}))
        if run["control"] == "cancel_requested":
            status = "cancel_requested" if running else "cancelled"
        elif run["control"] == "review_exhausted":
            status = "partial"
        elif run["control"] == "paused":
            status = "pausing" if running else "paused"
        elif any(
            t["stage"] == ("join" if run["profile"] == "branch-test-v1" else "publish")
            and t["status"] == "succeeded"
            for t in tasks
        ):
            status = "succeeded"
        elif "running" in states:
            status = "running"
        elif "dispatch_unknown" in states:
            status = "dispatch_unknown"
        elif "waiting_native" in states:
            status = "waiting_native"
        elif "waiting_provider" in states:
            status = "waiting_provider"
        elif "waiting_commit" in states:
            status = "waiting_commit"
        elif Workflow._next_task(db, run["run_id"]):
            status = "queued"
        elif "failed" in states or "partial" in states:
            status = "partial"
        elif "waiting_input" in states:
            status = "waiting_input"
        else:
            status = "queued"
        return {
            "run_id": run["run_id"],
            "project_id": run["project_id"],
            "mode": run["mode"],
            "profile": run["profile"],
            "status": status,
            "tasks": tasks,
            "sequence": seq,
        }

    def snapshot(self, run_id):
        with self._tx(write=False) as db:
            run = self._run(db, run_id)
            snapshot = self._snapshot(db, run)
            states = {task["status"] for task in snapshot["tasks"]}
            if snapshot["status"] not in {"running", "pausing", "cancel_requested"} or states.intersection(
                (*EXTERNAL, "waiting_input")
            ):
                return snapshot
            leases = db.execute(
                """SELECT stage,expires,local_owner FROM wf_tasks WHERE run_id=? AND status='running'
                   AND dispatch_id IS NULL ORDER BY expires,stage LIMIT 5""",
                (run_id,),
            ).fetchall()
            now = self.clock()
            if (
                leases
                and all(
                    r["expires"] is not None
                    and r["expires"] > now
                    and not process_owner.exited(r["local_owner"])
                    for r in leases
                )
                and (
                    run["control"] != "active"
                    or len(leases) >= run["max_parallel"]
                    or not self._next_task(db, run_id)
                )
            ):
                snapshot["pending_leases"] = {
                    "reason": "An unexpired lease holds this work. Retry at its deadline, or sooner if the local worker's exit can be verified.",
                    "next_deadlines": [
                        {
                            "stage": row["stage"],
                            "retry_at_unix": row["expires"],
                            "retry_after_seconds": math.ceil(row["expires"] - now),
                        }
                        for row in leases
                    ],
                }
            return snapshot

    def result(self, run_id, task_id):
        """Read a committed immutable result, including failures from superseded branches."""
        with self._tx(write=False) as db:
            self._task(db, run_id, task_id)
            row = db.execute("SELECT body FROM wf_results WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                raise KeyError("no accepted result for task")
            return json.loads(row[0])

    def events(self, run_id, after_seq=0, limit=100):
        if type(after_seq) is not int or after_seq < 0 or not _positive_integer(limit, 500):
            raise ValueError("invalid event cursor or limit")
        with self._tx(write=False) as db:
            self._run(db, run_id)
            return [
                dict(r)
                for r in db.execute(
                    "SELECT seq,at,kind,task_id,actor FROM wf_events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                    (run_id, after_seq, limit),
                )
            ]
