"""Cross-component regressions at the durable worker and billing boundaries."""

from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256

import pytest

from venturelab.providers.ledger import (
    BillingConflict,
    BudgetDenied,
    BudgetPolicy,
    CostLedger,
    RequestBound,
    RequestIntent,
)
from venturelab.review.history import RevisionStore
from venturelab.workflow import Workflow


def test_branch_replacement_survives_a_later_review_repair_and_reopen(tmp_path):
    path = tmp_path / "app.db"
    engine = Workflow(path)
    engine.admit("project", "run", sha256(b"fictional brief").hexdigest(), mode="fixture")
    failed_branch = None
    repair_rounds = 0
    completed = []
    while lease := engine.claim("run", "qa-worker"):
        if lease.stage == "market" and failed_branch is None:
            engine.complete(lease, "Partial source", status="partial")
            failed_branch = lease.task_id
            engine.retry("run", failed_branch)
        elif lease.stage == "independent_review" and repair_rounds == 0:
            engine.complete(lease, "Clarify an assumption", decision="repair")
            repair_rounds += 1
        else:
            engine.complete(lease, f"Fixture completed {lease.stage}")
        completed.append(lease.stage)
        engine = Workflow(path)
        assert len(completed) <= 20
    assert failed_branch is not None
    assert repair_rounds == 1
    assert completed.count("technology") == completed.count("signals") == 1
    assert completed.count("market") == completed.count("evidence_review") == 2
    assert completed.count("publish") == 1
    assert engine.snapshot("run")["status"] == "succeeded"


def test_utc_rollover_rechecks_dispatch_budget_and_preserves_historical_holds(tmp_path):
    path = tmp_path / "shared.db"
    now = [datetime(2026, 11, 30, 23, 59, tzinfo=UTC)]
    ledger = CostLedger(path, clock=lambda: now[0])
    ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=200, month_limit_ticks=100))
    engine = Workflow(path)
    versions = RevisionStore(path)
    project, run = "fiction", "run"
    digest = sha256(b"fictional assumptions").hexdigest()
    price = versions.append(project, "price", {"price": "12.00"}, expected_version=0)
    engine.admit(project, run, digest, mode="api")
    task = engine.claim(run, "qa-worker")
    proposed = RequestIntent(
        "one",
        project,
        run,
        task.task_id,
        "op1",
        "example",
        task.input_manifest_hash,
        RequestBound(20, 30, 1, 1),
    )
    billed = replace(proposed, intent_id="two", operation_id="op2")
    pending = replace(proposed, intent_id="three", operation_id="op3")
    ledger.reserve(proposed)
    ledger.begin_dispatch("one")
    ledger.mark_unknown("one")
    ledger.reserve(billed)
    now[0] = datetime(2026, 12, 1, tzinfo=UTC)
    ledger = CostLedger(path, clock=lambda: now[0])
    ledger.reserve(pending)
    ledger.begin_dispatch("three")
    ledger.reconcile("three", actual_ticks=60, provider_request_id="receipt")
    with pytest.raises(BudgetDenied):
        ledger.begin_dispatch("two")
    with pytest.raises(BillingConflict):
        ledger.begin_dispatch("one")
    assert ledger.summary(month="2026-11")["held_ticks"] == 100
    ledger.release("two")
    ledger.reconcile("one", actual_ticks=40)
    assert ledger.summary(month="2026-11")["known_ticks"] == 40
    assert ledger.summary(month="2026-12")["known_ticks"] == 60
    assert CostLedger(path).summary(run_id=run)["held_ticks"] == 0
    assert versions.inspect(project, price)["fresh"]
    assert Workflow(path).snapshot(run)["project_id"] == project
