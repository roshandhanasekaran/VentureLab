"""Independently priced synthetic requests; no network or provider credentials."""

import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from threading import Barrier

import pytest

from venturelab.providers import (
    BillingConflict,
    BudgetDenied,
    BudgetPolicy,
    CostLedger,
    RequestBound,
    RequestIntent,
    usd_to_ticks,
)


def request(name="i1", *, run="run", task="task", operation="search", attempt=1):
    # Conservative ceiling: 4 input ticks + 10 output ticks + 3 tool ticks.
    return RequestIntent(
        name,
        "project",
        run,
        task,
        operation,
        "fixture-model",
        hashlib.sha256(b"fixture request").hexdigest(),
        RequestBound(2, 5, 2, 2, 1, 3),
        attempt,
    )


def policy(run=100, month=100, **limits):
    return BudgetPolicy(True, run, month, **limits)


def test_disabled_by_default_and_exact_tick_prices(tmp_path):
    ledger = CostLedger(tmp_path / "ledger.sqlite")
    with pytest.raises(BudgetDenied):
        ledger.reserve(request())
    assert usd_to_ticks("0.0000000001") == 1
    assert usd_to_ticks(Decimal("1.0010000000000000000000")) == 10_010_000_000
    for invalid in ["0.00000000001", "Infinity", "-1", True, 0.1, "1e10000"]:
        with pytest.raises(ValueError):
            usd_to_ticks(invalid)
    with pytest.raises(ValueError):
        RequestBound(2, 5, 2, 2, max_tool_calls=1)
    with pytest.raises(ValueError):
        BudgetPolicy(enabled="false")


@pytest.mark.parametrize(("shared_run", "run_cap", "month_cap"), [(True, 20, 100), (False, 100, 20)])
def test_simultaneous_independent_workers_share_caps(tmp_path, shared_run, run_cap, month_cap):
    path = tmp_path / "ledger.sqlite"
    ledger = CostLedger(path)
    ledger.configure(policy(run_cap, month_cap))
    barrier = Barrier(2)

    def admit(index):
        worker = CostLedger(path)
        intent = request(f"i{index}", run="r" if shared_run else f"r{index}", task=f"t{index}")
        barrier.wait(timeout=5)
        try:
            return worker.reserve(intent)
        except BudgetDenied:
            return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(admit, (1, 2))) == ["denied", "reserved"]


def test_ambiguous_dispatch_holds_money_and_blocks_redelivery(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = CostLedger(path)
    ledger.configure(policy(max_concurrent=1))
    intent = request()
    assert ledger.reserve(intent) == "reserved"
    ledger.begin_dispatch(intent.intent_id)
    restart = CostLedger(path)
    assert restart.reserve(intent) == "dispatching"
    with pytest.raises(BillingConflict):
        restart.begin_dispatch(intent.intent_id)
    restart.mark_unknown(intent.intent_id)
    restart.reserve(request("i2", operation="followup"))
    assert restart.summary(run_id="run") == {"held_ticks": 34, "known_ticks": 0, "uncertain_requests": 1}
    with pytest.raises(BudgetDenied):
        restart.begin_dispatch("i2")
    with pytest.raises(BillingConflict):
        restart.release("i1")
    with pytest.raises(BillingConflict):
        restart.reserve(replace(intent, intent_id="retry", attempt=2))
    restart.reconcile("i1", actual_ticks=None, provider_request_id="first")
    restart.begin_dispatch("i2")
    restart.reconcile("i1", actual_ticks=12)
    restart.reconcile("i1", actual_ticks=12)  # Idempotent lookup/import of the same invoice.
    with pytest.raises(BillingConflict):
        restart.reconcile("i1", actual_ticks=11)
    with pytest.raises(BillingConflict):
        restart.reconcile("i2", actual_ticks=12, provider_request_id="first")
    restart.reconcile("i2", actual_ticks=4, provider_request_id="second")
    assert restart.summary(run_id="run") == {"held_ticks": 0, "known_ticks": 16, "uncertain_requests": 0}


def test_failed_pre_dispatch_release_and_confirmed_retry_accounting(tmp_path):
    ledger = CostLedger(tmp_path / "ledger.sqlite")
    ledger.configure(policy(max_calls_per_task=2, max_attempts=2))
    intent = request()
    ledger.reserve(intent)
    with pytest.raises(BillingConflict):
        ledger.reserve(replace(intent, input_hash="a" * 64))
    ledger.begin_dispatch("i1")
    ledger.reject_unbilled("i1", retryable=True)
    retry = replace(intent, intent_id="retry", attempt=2)
    ledger.reserve(retry)
    ledger.begin_dispatch("retry")
    ledger.reject_unbilled("retry", retryable=True)
    with pytest.raises(BudgetDenied):
        ledger.reserve(replace(retry, intent_id="third", attempt=3))
    with pytest.raises(BudgetDenied):
        ledger.reserve(request("another", operation="second"))
    release = request("release", task="newtask")
    ledger.reserve(release)
    ledger.release("release")
    ledger.release("release")
    with pytest.raises(BillingConflict):
        ledger.begin_dispatch("release")
    assert ledger.summary(run_id="run")["held_ticks"] == 0


def test_permanent_rejection_and_ownership(tmp_path):
    ledger = CostLedger(tmp_path / "ledger.sqlite")
    ledger.configure(policy())
    intent = request()
    ledger.reserve(intent)
    for wrong in (
        replace(intent, project_id="wrong", task_id="new", intent_id="n2"),
        replace(intent, run_id="wrong", intent_id="n3"),
    ):
        with pytest.raises(BillingConflict):
            ledger.reserve(wrong)
    ledger.begin_dispatch("i1")
    ledger.reject_unbilled("i1", retryable=False)
    with pytest.raises(BillingConflict):
        ledger.reserve(replace(intent, intent_id="retry", attempt=2))


def test_dispatch_rechecks_month_limit_and_disabled_switch(tmp_path):
    now = [datetime(2027, 1, 31, 23, 59, tzinfo=UTC)]
    ledger = CostLedger(tmp_path / "ledger.sqlite", clock=lambda: now[0])
    ledger.configure(policy(month=20))
    ledger.reserve(request())
    now[0] = datetime(2027, 2, 1, tzinfo=UTC)
    ledger.reserve(request("other", run="r2", task="t2"))
    with pytest.raises(BudgetDenied):
        ledger.begin_dispatch("i1")
    ledger.release("other")
    ledger.configure(BudgetPolicy())
    with pytest.raises(BudgetDenied):
        ledger.begin_dispatch("i1")
    ledger.configure(policy(month=20))
    ledger.begin_dispatch("i1")
    assert ledger.summary(month="2027-01")["held_ticks"] == 0
    assert ledger.summary(month="2027-02")["held_ticks"] == 17
    # A real overcharge is recorded in full and blocks subsequent admissions.
    ledger.reconcile("i1", actual_ticks=24)
    assert ledger.summary(month="2027-02")["known_ticks"] == 24
    with pytest.raises(BudgetDenied):
        ledger.reserve(request("new", operation="second"))


def test_wire_projection_for_every_state(tmp_path):
    ledger = CostLedger(tmp_path / "ledger.sqlite")
    ledger.configure(policy())
    first = request()
    ledger.reserve(first)

    def check(intent_id, state, usd=None):
        payload = ledger.record(intent_id).model_dump(mode="json")
        assert (payload["dispatch_state"], payload["actual_cost_usd"]) == (state, usd)
        assert payload["reserved_cost_usd"] == "0.0000000017"
        assert payload["input_hash"] == first.input_hash

    check("i1", "reserved")
    ledger.release("i1")
    check("i1", "released")
    for index, retryable in enumerate([True, False]):
        key = f"rejected-{index}"
        ledger.reserve(request(key, task=key))
        ledger.begin_dispatch(key)
        ledger.reject_unbilled(key, retryable=retryable)
        check(key, "retryable_rejection" if retryable else "final_rejection", "0.0000000000")
    ledger.reserve(request("second", task="second"))
    ledger.begin_dispatch("second")
    check("second", "dispatching")
    ledger.mark_unknown("second")
    check("second", "dispatch_unknown")
    ledger.reconcile("second", actual_ticks=None, provider_request_id="xAI-42")
    check("second", "unknown_cost")
    ledger.reconcile("second", actual_ticks=3)
    check("second", "settled", "0.0000000003")


def test_caller_transaction_owns_commit_rollback_and_bound_handle_lifetime(tmp_path):
    path = tmp_path / "app.sqlite"
    ledger = CostLedger(path)
    ledger.configure(policy())
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        with ledger.in_transaction(db) as bound:
            bound.reserve(request())
            bound.begin_dispatch("i1")
            assert bound.get("i1")["state"] == "dispatching"
        db.rollback()
        with pytest.raises(KeyError):
            ledger.get("i1")
        db.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError):
            bound.reserve(request())
        with ledger.in_transaction(db) as bound:
            bound.reserve(request())
        db.commit()
        assert ledger.get("i1")["state"] == "reserved"
    with closing(sqlite3.connect(tmp_path / "other.sqlite")) as other:
        other.row_factory = sqlite3.Row
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError), ledger.in_transaction(other):
            pass
