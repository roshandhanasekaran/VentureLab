"""Atomic admission for one billing account and its local API worker processes.

Only trusted service code may configure caps, price a bounded request, or
reconcile a provider receipt. Native subscription handoffs bypass this ledger.
USD amounts use provider ticks. A month is the UTC month in which dispatch
began. Unknown charges retain their reservation in that month and in the run.
"""

import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from copy import copy
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from venturelab.contracts import ProviderRequest

TICKS_PER_USD = 10_000_000_000
_MAX_INT = 2**63 - 1


class BudgetDenied(RuntimeError):
    """The durable policy has denied admission or dispatch."""


class BillingConflict(ValueError):
    """The request identity, transition, or receipt conflicts with stored state."""


def _integer(value: int, *, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value <= _MAX_INT:
        raise ValueError(f"expected an integer in [{minimum}, {_MAX_INT}]")
    return value


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value):
        raise ValueError("invalid identifier")
    return value


def usd_to_ticks(usd: str | Decimal | int) -> int:
    """Convert an exact nonnegative USD amount, rejecting sub-tick precision."""
    if isinstance(usd, bool) or not isinstance(usd, (str, Decimal, int)):
        raise ValueError("use a decimal string, Decimal or integer for USD")
    try:
        value = Decimal(usd)
    except InvalidOperation as exc:
        raise ValueError("invalid USD amount") from exc
    if not value.is_finite() or value < 0 or value > _MAX_INT:
        raise ValueError("invalid USD amount")
    if value == 0:
        return 0
    # Compare as integer coefficients to avoid the process Decimal precision.
    digits = value.as_tuple()
    exponent = int(digits.exponent) + 10
    significant = list(digits.digits)
    while exponent < 0 and significant[-1] == 0:
        significant.pop()
        exponent += 1
    if exponent < 0 or len(significant) + exponent > 19:
        raise ValueError("USD is outside the supported exact tick range")
    return _integer(int("".join(map(str, significant))) * 10**exponent)


@dataclass(frozen=True)
class BudgetPolicy:
    """Account-wide policy persisted once and read in every write transaction."""

    enabled: bool = False
    run_limit_ticks: int = 0
    month_limit_ticks: int = 0
    max_concurrent: int = 2
    max_calls_per_task: int = 8
    max_attempts: int = 2

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("enabled must be boolean")
        for amount in (self.run_limit_ticks, self.month_limit_ticks):
            _integer(amount)
        for count in (self.max_concurrent, self.max_calls_per_task, self.max_attempts):
            _integer(count, minimum=1)


@dataclass(frozen=True)
class RequestBound:
    """Conservative billable-unit ceilings and rounded-up unit prices in ticks.

    The adapter must enforce these sizes, tool counts, and timeout with its SDK.
    Include reasoning/output and every billable tool loop in the ceilings.
    When those limits cannot be enforced the adapter must decline admission.
    For multiple tool types, use the highest permitted per-call price.
    """

    max_input_tokens: int
    max_output_tokens: int
    input_ticks_per_token: int
    output_ticks_per_token: int
    max_tool_calls: int = 0
    ticks_per_tool_call: int = 0
    timeout_seconds: int = 60

    def __post_init__(self) -> None:
        for value in (self.max_input_tokens, self.max_output_tokens, self.timeout_seconds):
            _integer(value, minimum=1)
        for value in (
            self.input_ticks_per_token,
            self.output_ticks_per_token,
            self.max_tool_calls,
            self.ticks_per_tool_call,
        ):
            _integer(value)
        if self.max_tool_calls and not self.ticks_per_tool_call:
            raise ValueError("enabled tools require a priced upper bound")
        _integer(self.reservation, minimum=1)

    @property
    def reservation(self) -> int:
        return (
            self.max_input_tokens * self.input_ticks_per_token
            + self.max_output_tokens * self.output_ticks_per_token
            + self.max_tool_calls * self.ticks_per_tool_call
        )


@dataclass(frozen=True)
class RequestIntent:
    """Pinned request and logical operation identity loaded by the task service.

    input_hash covers the exact payload, tool settings and model parameters.
    operation_id identifies one logical call inside a task across its retries.
    Each attempt uses a distinct intent_id.
    """

    intent_id: str
    project_id: str
    run_id: str
    task_id: str
    operation_id: str
    model: str
    input_hash: str
    bound: RequestBound
    attempt: int = 1
    provider: str = "xai"

    def __post_init__(self) -> None:
        for value in (self.intent_id, self.project_id, self.run_id, self.task_id, self.operation_id):
            _identifier(value)
        if not isinstance(self.model, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", self.model
        ):
            raise ValueError("invalid model identifier")
        if self.provider not in {"xai", "typesafe"} or not isinstance(self.bound, RequestBound):
            raise ValueError("expected a priced xAI or TypeSafe request")
        if not isinstance(self.input_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", self.input_hash):
            raise ValueError("input_hash must be a lowercase SHA-256 digest")
        _integer(self.attempt, minimum=1)


_SCHEMA_V1 = (
    """CREATE TABLE IF NOT EXISTS provider_policy (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), body TEXT NOT NULL
)""",
    """CREATE TABLE IF NOT EXISTS provider_requests (
    intent_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, run_id TEXT NOT NULL,
    task_id TEXT NOT NULL, operation_id TEXT NOT NULL, attempt INTEGER NOT NULL,
    spec TEXT NOT NULL, month TEXT NOT NULL, state TEXT NOT NULL,
    reserved_ticks INTEGER NOT NULL CHECK(reserved_ticks>0),
    actual_ticks INTEGER CHECK(actual_ticks>=0), provider_request_id TEXT UNIQUE,
    UNIQUE(task_id, operation_id, attempt)
)""",
    "CREATE INDEX IF NOT EXISTS provider_run ON provider_requests(run_id)",
    "CREATE INDEX IF NOT EXISTS provider_month ON provider_requests(month)",
    "CREATE INDEX IF NOT EXISTS provider_state ON provider_requests(state)",
)


class CostLedger:
    """SQLite-backed guard shared by all workers for the same provider account."""

    def __init__(self, db_path: str | Path, *, clock: Callable[[], datetime] | None = None):
        if str(db_path) in ("", ":memory:"):
            raise ValueError("provide a durable local database path")
        self.path = Path(db_path).resolve()
        self.clock = clock or (lambda: datetime.now(UTC))
        self._bound_db: sqlite3.Connection | None = None
        self._expired = False
        with self._write() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS provider_schema
                          (singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL)""")
            schema = db.execute("SELECT version FROM provider_schema WHERE singleton=1").fetchone()
            if schema is None:
                for statement in _SCHEMA_V1:
                    db.execute(statement)
                db.execute(
                    "INSERT OR IGNORE INTO provider_policy VALUES (1, ?)",
                    (json.dumps(asdict(BudgetPolicy())),),
                )
                db.execute("INSERT INTO provider_schema VALUES (1, 1)")
            elif schema["version"] != 1:
                raise ValueError("unsupported provider ledger schema version")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def in_transaction(self, db: sqlite3.Connection) -> Iterator["CostLedger"]:
        """Bind ledger operations to a caller's BEGIN IMMEDIATE transaction.

        Both components must use the same initialized database file. The caller
        owns rollback/commit and must propagate exceptions requiring rollback.
        The temporary handle expires on scope exit.
        """
        if self._expired or self._bound_db is not None:
            raise ValueError("use an independent ledger to bind a transaction")
        if not db.in_transaction or db.row_factory is not sqlite3.Row:
            raise ValueError("require an active SQLite transaction with sqlite3.Row")
        main = next(row["file"] for row in db.execute("PRAGMA database_list") if row["name"] == "main")
        if not main or not self.path.samefile(main):
            raise ValueError("ledger and transaction must share a database file")
        bound = copy(self)
        bound._bound_db = db
        try:
            yield bound
        finally:
            bound._expired = True

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        if self._expired:
            raise ValueError("bound ledger scope has expired")
        if self._bound_db is not None:
            if not self._bound_db.in_transaction:
                raise ValueError("outer transaction has ended")
            yield self._bound_db
        else:
            with closing(self._connect()) as db:
                yield db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._read() as db:
            if self._bound_db is not None:
                yield db
                return
            db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    def _month(self) -> str:
        now = self.clock()
        if now.utcoffset() is None:
            raise ValueError("clock must be timezone aware")
        return now.astimezone(UTC).strftime("%Y-%m")

    def configure(self, policy: BudgetPolicy) -> None:
        """Replace the trusted policy atomically, preserving previous charges."""
        if not isinstance(policy, BudgetPolicy):
            raise TypeError("expected BudgetPolicy")
        with self._write() as db:
            db.execute("UPDATE provider_policy SET body=? WHERE singleton=1", (json.dumps(asdict(policy)),))

    @staticmethod
    def _policy(db: sqlite3.Connection) -> BudgetPolicy:
        return BudgetPolicy(**json.loads(db.execute("SELECT body FROM provider_policy").fetchone()[0]))

    @staticmethod
    def _row(db: sqlite3.Connection, intent_id: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM provider_requests WHERE intent_id=?", (intent_id,)).fetchone()
        if row is None:
            raise KeyError(intent_id)
        return row

    @staticmethod
    def _check_limits(
        db: sqlite3.Connection, policy: BudgetPolicy, run_id: str, month: str, amount: int, intent_id: str
    ) -> None:
        if not policy.enabled:
            raise BudgetDenied("paid API execution disabled")
        for key, value, limit in (
            ("run_id", run_id, policy.run_limit_ticks),
            ("month", month, policy.month_limit_ticks),
        ):
            rows = db.execute(
                f"""SELECT COALESCE(actual_ticks,reserved_ticks) FROM provider_requests
                                  WHERE {key}=? AND intent_id!=? AND state!='released'""",
                (value, intent_id),
            )
            if sum(row[0] for row in rows) + amount > limit:
                raise BudgetDenied(f"{key} budget exhausted")

    def reserve(self, intent: RequestIntent) -> str:
        """Persist a bounded request and return its current state on exact replay."""
        spec = json.dumps(asdict(intent), sort_keys=True)
        with self._write() as db:
            existing = db.execute(
                "SELECT * FROM provider_requests WHERE intent_id=?", (intent.intent_id,)
            ).fetchone()
            if existing:
                if existing["spec"] != spec:
                    raise BillingConflict("intent ID already binds different request data")
                return existing["state"]
            policy = self._policy(db)
            month = self._month()
            self._check_limits(db, policy, intent.run_id, month, intent.bound.reservation, intent.intent_id)
            owners = db.execute(
                """SELECT project_id, run_id FROM provider_requests
                                   WHERE task_id=? OR run_id=?""",
                (intent.task_id, intent.run_id),
            )
            if any(tuple(row) != (intent.project_id, intent.run_id) for row in owners):
                raise BillingConflict("task or run ownership changed")
            last = db.execute(
                """SELECT spec, state, attempt FROM provider_requests
                                  WHERE task_id=? AND operation_id=? ORDER BY attempt DESC LIMIT 1""",
                (intent.task_id, intent.operation_id),
            ).fetchone()
            if last:
                previous = json.loads(last["spec"])
                previous.update(intent_id=intent.intent_id, attempt=intent.attempt)
                if (
                    previous != asdict(intent)
                    or intent.attempt != last["attempt"] + 1
                    or last["state"] not in ("retryable_rejection", "released")
                ):
                    raise BillingConflict("operation already exists or cannot be retried")
            elif intent.attempt != 1:
                raise BillingConflict("missing prior attempt")
            calls = db.execute(
                "SELECT count(*) FROM provider_requests WHERE task_id=? AND state!='released'",
                (intent.task_id,),
            ).fetchone()[0]
            if intent.attempt > policy.max_attempts or calls >= policy.max_calls_per_task:
                raise BudgetDenied("attempt or task call limit reached")
            db.execute(
                """INSERT INTO provider_requests
                          (intent_id, project_id, run_id, task_id, operation_id, attempt, spec, month,
                           state, reserved_ticks) VALUES (?,?,?,?,?,?,?,?,'reserved',?)""",
                (
                    intent.intent_id,
                    intent.project_id,
                    intent.run_id,
                    intent.task_id,
                    intent.operation_id,
                    intent.attempt,
                    spec,
                    month,
                    intent.bound.reservation,
                ),
            )
            return "reserved"

    def begin_dispatch(self, intent_id: str) -> None:
        """Grant a single caller permission to submit once, before performing I/O.

        A worker recovering a dispatching intent must reconcile it. A resumed
        worker must never submit again on a replay of this call.
        """
        with self._write() as db:
            row = self._row(db, intent_id)
            if row["state"] != "reserved":
                raise BillingConflict("intent already dispatched or closed")
            policy = self._policy(db)
            month = self._month()
            self._check_limits(db, policy, row["run_id"], month, row["reserved_ticks"], intent_id)
            active = db.execute("""SELECT count(*) FROM provider_requests
                                   WHERE state IN ('dispatching','dispatch_unknown')""").fetchone()[0]
            if active >= policy.max_concurrent:
                raise BudgetDenied("provider concurrency limit reached")
            db.execute(
                "UPDATE provider_requests SET state='dispatching',month=? WHERE intent_id=?",
                (month, intent_id),
            )

    def release(self, intent_id: str) -> None:
        """Cancel a reservation before dispatch and release the full hold."""
        with self._write() as db:
            state = self._row(db, intent_id)["state"]
            if state not in ("reserved", "released"):
                raise BillingConflict("cannot release a dispatched intent")
            db.execute("UPDATE provider_requests SET state='released' WHERE intent_id=?", (intent_id,))

    def mark_unknown(self, intent_id: str) -> None:
        """Record ambiguous dispatch, retaining budget and concurrency exposure."""
        with self._write() as db:
            if self._row(db, intent_id)["state"] not in ("dispatching", "dispatch_unknown"):
                raise BillingConflict("expected dispatched intent")
            db.execute(
                "UPDATE provider_requests SET state='dispatch_unknown' WHERE intent_id=?", (intent_id,)
            )

    def acknowledge(self, intent_id: str, provider_request_id: str) -> None:
        """Persist a remote queued/running receipt while reserving the full cost."""
        _identifier(provider_request_id)
        with self._write() as db:
            row = self._row(db, intent_id)
            if row["provider_request_id"] == provider_request_id:
                return
            if row["state"] not in ("dispatching", "dispatch_unknown") or row["provider_request_id"]:
                raise BillingConflict("pending receipt conflicts with existing intent")
            try:
                db.execute(
                    "UPDATE provider_requests SET provider_request_id=? WHERE intent_id=?",
                    (provider_request_id, intent_id),
                )
            except sqlite3.IntegrityError as exc:
                raise BillingConflict("pending receipt belongs to another intent") from exc

    def reject_unbilled(self, intent_id: str, *, retryable: bool) -> None:
        """Record verified non-execution with zero charge after explicit rejection."""
        if type(retryable) is not bool:
            raise ValueError("retryable must be boolean")
        target = "retryable_rejection" if retryable else "final_rejection"
        with self._write() as db:
            if self._row(db, intent_id)["state"] not in ("dispatching", "dispatch_unknown", target):
                raise BillingConflict("conflicting non-execution record")
            db.execute(
                "UPDATE provider_requests SET state=?,actual_ticks=0 WHERE intent_id=?", (target, intent_id)
            )

    def reconcile(
        self, intent_id: str, *, actual_ticks: int | None, provider_request_id: str | None = None
    ) -> None:
        """Record a completed response or receipt including all tool charges.

        A completed response with missing cost frees its concurrency slot and
        retains its monetary hold. Actual charges may exceed the original
        bound and are always accounted for in full.
        """
        if actual_ticks is not None:
            _integer(actual_ticks)
        if provider_request_id is not None:
            _identifier(provider_request_id)
        with self._write() as db:
            row = self._row(db, intent_id)
            if row["state"] not in ("dispatching", "dispatch_unknown", "unknown_cost", "settled"):
                raise BillingConflict("no completed external dispatch to reconcile")
            if row["provider_request_id"] and provider_request_id not in (None, row["provider_request_id"]):
                raise BillingConflict("provider request identity changed")
            if row["state"] == "settled" and actual_ticks != row["actual_ticks"]:
                if (
                    actual_ticks is None
                    and provider_request_id == row["provider_request_id"]
                    and provider_request_id
                ):
                    return  # Redelivery of the original response before billing was known.
                raise BillingConflict("conflicting cost receipt")
            try:
                db.execute(
                    """UPDATE provider_requests SET state=?,actual_ticks=?,
                              provider_request_id=COALESCE(provider_request_id,?) WHERE intent_id=?""",
                    (
                        "unknown_cost" if actual_ticks is None else "settled",
                        actual_ticks,
                        provider_request_id,
                        intent_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise BillingConflict("receipt belongs to a different intent") from exc

    def get(self, intent_id: str) -> dict:
        """Look up persisted state and the original priced request specification."""
        with self._read() as db:
            row = dict(self._row(db, intent_id))
        row["spec"] = json.loads(row["spec"])
        return row

    def record(self, intent_id: str) -> ProviderRequest:
        """Project one trusted row to the versioned API contract with exact USD."""
        row = self.get(intent_id)
        spec = row["spec"]

        def dollars(ticks: int) -> str:
            # String arithmetic is independent of caller Decimal context.
            units, remainder = divmod(ticks, TICKS_PER_USD)
            return f"{units}.{remainder:010d}"

        return ProviderRequest(
            schema_version=1,
            project_id=row["project_id"],
            run_id=row["run_id"],
            task_id=row["task_id"],
            intent_id=row["intent_id"],
            provider=spec["provider"],
            model=spec["model"],
            input_hash=spec["input_hash"],
            dispatch_state=row["state"],
            provider_id=row["provider_request_id"],
            reserved_cost_usd=dollars(row["reserved_ticks"]),
            actual_cost_usd=None if row["actual_ticks"] is None else dollars(row["actual_ticks"]),
        )

    def summary(self, *, run_id: str | None = None, month: str | None = None) -> dict[str, int]:
        """Return known spend, open hold and uncertain charge counts in ticks."""
        if (run_id is None) == (month is None):
            raise ValueError("specify exactly one of run_id or UTC month")
        field, value = ("run_id", run_id) if run_id is not None else ("month", month)
        with self._read() as db:
            rows = db.execute(
                f"""SELECT state, reserved_ticks, actual_ticks FROM provider_requests
                                  WHERE {field}=? AND state!='released'""",
                (value,),
            )
            known = held = uncertain = 0
            for state, reserved, actual in rows:
                if actual is None:
                    held += reserved
                    uncertain += state in ("dispatching", "dispatch_unknown", "unknown_cost")
                else:
                    known += actual
        return {"known_ticks": known, "held_ticks": held, "uncertain_requests": uncertain}
