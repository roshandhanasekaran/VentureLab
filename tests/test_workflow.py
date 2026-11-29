import hashlib
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context

import pytest

from venturelab.workflow import Conflict, Workflow

ROOT = hashlib.sha256(b"fictional project brief").hexdigest()


@pytest.fixture
def engine(tmp_path):
    worker = Workflow(tmp_path / "app.sqlite")
    worker.admit("project", "run", ROOT, "fixture")
    return worker


def take(engine, stage):
    lease = engine.claim("run", "test-worker")
    assert lease is not None and lease.stage == stage
    return lease


def finish(engine, stage, **kwargs):
    lease = take(engine, stage)
    engine.complete(lease, f"{stage} fixture", **kwargs)
    return lease


def answer_packet(lease, **overrides):
    packet = {
        "project_id": lease.project_id,
        "run_id": lease.run_id,
        "task_id": lease.task_id,
        "schema_version": 1,
        "input_manifest_hash": lease.input_manifest_hash,
        "status": "succeeded",
        "summary": "Attached fixture",
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
    }
    return {**packet, **overrides}


def test_failed_branch_retry_rejoins_and_review_can_request_repair(engine):
    finish(engine, "intake")
    finish(engine, "scope")
    technology, market, signals = [take(engine, s) for s in ("technology", "market", "signals")]
    engine.complete(signals, "documented signals")
    engine.complete(market, "explicit collection gap", status="partial")
    assert engine.claim("run", "spare") is None
    engine.complete(technology, "documented technical constraints")
    assert engine.snapshot("run")["status"] == "partial"
    replacement = engine.retry("run", market.task_id)
    assert finish(engine, "market").task_id == replacement
    assert engine.result("run", market.task_id)["status"] == "partial"
    for s in ("evidence_review", "strategy", "finance"):
        finish(engine, s)
    finish(engine, "independent_review", decision="repair")
    finish(engine, "repair")
    for s in ("evidence_review", "strategy", "finance", "independent_review", "publish"):
        finish(engine, s)
    assert engine.snapshot("run")["status"] == "succeeded"
    assert engine.claim("run", "spare") is None


def test_parallel_claimers_and_deterministic_manifest(engine):
    finish(engine, "intake")
    finish(engine, "scope")
    with ThreadPoolExecutor(8) as pool:
        leases = list(pool.map(lambda i: engine.claim("run", str(i)), range(8)))
    granted = [x for x in leases if x]
    assert {x.stage for x in granted} == {"technology", "market", "signals"}
    assert len(granted) == 3
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda x: engine.complete(x, "facts for " + x.stage), granted))
    next_lease = take(engine, "evidence_review")
    manifest = engine.input_manifest("run", next_lease.task_id)
    assert hashlib.sha256(manifest).hexdigest() == next_lease.input_manifest_hash
    deps = json.loads(manifest)["dependencies"]
    assert [d["stage"] for d in deps] == [x.stage for x in sorted(granted, key=lambda x: x.task_id)]
    assert len({d["digest"] for d in deps}) == 3


def test_duplicate_replay_conflict_rollback_and_history_cursor(engine):
    cursor = engine.snapshot("run")["sequence"]
    lease = take(engine, "intake")

    def fail(db):
        db.execute("CREATE TABLE wf_test_rollback (i INT)")
        raise RuntimeError("injected interruption")

    with pytest.raises(RuntimeError):
        engine.complete(lease, "intake", write_records=fail, records_hash="b" * 64)
    with sqlite3.connect(engine.path) as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='wf_test_rollback'").fetchone()
    assert engine.complete(lease, "intake")
    assert engine.complete(lease, "intake") is False
    with pytest.raises(Conflict):
        engine.complete(lease, "different")
    history = engine.events("run", cursor)
    assert [r["kind"] for r in history] == ["claimed", "result_succeeded"]
    assert engine.events("run", history[0]["seq"], 1) == history[1:]
    assert engine.events("run", engine.snapshot("run")["sequence"]) == []


def test_human_interrupt_and_pause_across_restart(engine):
    lease = take(engine, "intake")
    engine.wait_for_input(lease, "Which sites count?")
    assert engine.snapshot("run")["status"] == "waiting_input"
    assert engine.claim("run", "worker") is None
    resumed = Workflow(engine.path)
    resumed.answer("run", lease.task_id, "UK hospitals")
    updated = take(resumed, "intake")
    assert updated.input_manifest_hash != lease.input_manifest_hash
    assert (
        json.loads(engine.input_manifest("run", lease.task_id))["human_input"][0]["answer"] == "UK hospitals"
    )
    with pytest.raises((ValueError, Conflict)):
        engine.complete(lease, "stale answer")
    engine.control("run", "pause")
    assert engine.snapshot("run")["status"] == "pausing"
    engine.complete(updated, "accepted current input")
    assert engine.snapshot("run")["status"] == "paused"
    assert engine.claim("run", "worker") is None
    engine.control("run", "resume")
    finish(engine, "scope")


def _crash_after_claim(path):
    engine = Workflow(path, clock=lambda: 100.0)
    assert engine.claim("run", "doomed", lease_seconds=5).stage == "scope"
    os._exit(19)


def test_process_death_and_lease_fencing(engine):
    finish(engine, "intake")
    crashed = get_context("spawn").Process(target=_crash_after_claim, args=(engine.path,))
    crashed.start()
    crashed.join(10)
    assert crashed.exitcode == 19
    now = [106.0]
    resumed = Workflow(engine.path, clock=lambda: now[0])
    scope = resumed.claim("run", "live", lease_seconds=10)
    assert scope.stage == "scope"
    now[0] += 9
    resumed.heartbeat(scope, lease_seconds=10)
    now[0] += 9
    resumed.complete(scope, "scope")
    old = resumed.claim("run", "old-worker", lease_seconds=1)
    now[0] += 1
    current = resumed.claim("run", "new-worker")
    assert current.task_id == old.task_id and current.token != old.token
    with pytest.raises(Conflict):
        resumed.complete(old, "too late")
    assert resumed.complete(current, "new fence accepted")
    assert len([e for e in resumed.events("run") if e["kind"] == "result_succeeded"]) == 3


def test_review_budget_exhaustion_is_partial(tmp_path):
    engine = Workflow(tmp_path / "app.sqlite")
    engine.admit("p", "run", ROOT, "fixture", max_reviews=0)
    while (lease := engine.claim("run", "worker")) is not None:
        decision = "repair" if lease.stage == "independent_review" else None
        engine.complete(lease, "fixture", decision=decision)
    snap = engine.snapshot("run")
    assert snap["status"] == "partial"
    assert "publish" not in [t["stage"] for t in snap["tasks"]]
    assert engine.events("run")[-1]["kind"] == "review_budget_exhausted"


def test_webhook_timeout_reconciliation_and_cancel(tmp_path):
    now = [1.0]
    engine = Workflow(tmp_path / "app.sqlite", clock=lambda: now[0])
    engine.admit("project", "run", ROOT, "native_webhook")
    lease = take(engine, "intake")
    dispatch = engine.handoff(lease)
    now[0] += 86400
    assert engine.claim("run", "other") is None
    assert engine.snapshot("run")["tasks"][0]["status"] == "dispatch_unknown"
    engine.control("run", "cancel")
    assert engine.snapshot("run")["status"] == "cancel_requested"
    engine.acknowledge("run", lease.task_id, dispatch)
    assert engine.snapshot("run")["status"] == "cancel_requested"
    with pytest.raises(Conflict):
        engine.confirm_cancel("run", lease.task_id, dispatch_id="bogus")
    engine.confirm_cancel("run", lease.task_id, dispatch_id=dispatch)
    assert engine.snapshot("run")["status"] == "cancelled"


def test_native_import_rejects_wrong_identity_usage_and_conflicting_result(tmp_path):
    engine = Workflow(tmp_path / "app.sqlite")
    engine.admit("project", "run", ROOT)
    lease = take(engine, "intake")
    dispatch = engine.handoff(lease)
    packet = answer_packet(lease)

    def submit(value):
        return engine.submit("run", lease.task_id, value, dispatch_id=dispatch)

    for field, val in [
        ("run_id", "other"),
        ("schema_version", 2),
        ("project_id", "another"),
        ("input_manifest_hash", "b" * 64),
        ("task_id", "wrong"),
    ]:
        with pytest.raises(ValueError):
            submit({**packet, field: val})
    with pytest.raises(Conflict):
        submit(answer_packet(lease, usage={"billing_kind": "fixture", "actual_cost_usd": "0"}))
    with pytest.raises(Conflict):
        engine.submit("run", lease.task_id, packet, dispatch_id="wrong")
    assert submit(packet)
    assert submit(packet) is False
    with pytest.raises(Conflict):
        submit(answer_packet(lease, summary="mismatch"))


def test_admission_is_idempotent_and_respects_contract_identifiers(engine):
    before = engine.snapshot("run")
    engine.admit("project", "run", ROOT, "fixture")
    assert before == engine.snapshot("run")
    with pytest.raises(Conflict):
        engine.admit("project", "run", "f" * 64, "fixture")
    with pytest.raises(ValueError):
        engine.admit("contains spaces", "other", ROOT, "fixture")


def test_concurrent_initialization(tmp_path):
    path = tmp_path / "new.sqlite"

    def initialize(i):
        Workflow(path).admit("project", "run", ROOT, "fixture")

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(initialize, range(8)))
    assert Workflow(path).snapshot("run")["sequence"] == 1
