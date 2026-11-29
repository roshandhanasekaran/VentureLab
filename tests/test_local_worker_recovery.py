"""Recover only locally provable, pre-dispatch work while its long lease is still valid."""

import asyncio
import errno
import os
import signal
import sqlite3
import time
from contextlib import closing, contextmanager
from multiprocessing import get_context
from unittest.mock import patch

import pytest

from venturelab.demo import run_demo
from venturelab.dispatch import APIDispatch
from venturelab.providers import BudgetPolicy, CostLedger, RequestBound, RequestIntent
from venturelab.workflow import Conflict, Workflow, process_owner


def _graph_worker(path, checkpoints, pipe):
    from venturelab.graph_worker import run_graph_fixture

    claim = Workflow.claim
    complete = Workflow.complete

    def long_claim(engine, *args, **kwargs):
        return claim(engine, *args, **kwargs, lease_seconds=3600)

    def block_before_scope_commit(engine, lease, **kwargs):
        if lease.stage == "scope":
            pipe.send(lease)
            pipe.recv()
        return complete(engine, lease, **kwargs)

    with (
        patch.object(Workflow, "claim", long_claim),
        patch.object(Workflow, "complete", block_before_scope_commit),
    ):
        asyncio.run(run_graph_fixture(path, checkpoints, "long-lease"))


def _api_worker(path, pipe):
    engine = Workflow(path, clock=lambda: 1000)
    ledger = CostLedger(path)
    engine.admit("project", "run", "1" * 64, mode="api")
    ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=100, month_limit_ticks=100))
    lease = engine.claim("run", "api-worker", lease_seconds=3600, local_process=True)
    intent = RequestIntent(
        intent_id="paid-1",
        project_id=lease.project_id,
        run_id=lease.run_id,
        task_id=lease.task_id,
        operation_id="answer",
        model="test-model",
        input_hash=lease.input_manifest_hash,
        bound=RequestBound(
            max_input_tokens=10, max_output_tokens=10, input_ticks_per_token=1, output_ticks_per_token=1
        ),
    )
    APIDispatch(engine, ledger).begin(lease, intent)
    pipe.send(lease)  # Commit-before-send ambiguity; the replacement must reconcile.
    pipe.recv()


@contextmanager
def _held_worker(target, *args):
    if not process_owner.current():
        pytest.skip("Linux process identity is unavailable")
    context = get_context("spawn")
    reader, writer = context.Pipe()
    with closing(reader), closing(writer):
        child = context.Process(target=target, args=(*args, writer))
        child.start()
        try:
            assert reader.poll(30), "worker did not reach durable lease boundary"
            yield child, reader.recv()
        finally:
            if child.is_alive():
                child.kill()
            child.join(10)
            child.close()


def _kill(child):
    child.kill()
    child.join(10)
    assert child.exitcode == -signal.SIGKILL


def test_graph_recovers_killed_worker_before_one_hour_lease_expires(tmp_path, monkeypatch):
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from venturelab.graph_worker import run_graph_fixture

    path, checkpoints = tmp_path / "work.sqlite", tmp_path / "cursor.sqlite"
    with _held_worker(_graph_worker, path, checkpoints) as (child, lease):
        engine = Workflow(path)
        before = engine.snapshot("long-lease")
        with closing(sqlite3.connect(checkpoints)) as db:
            checkpoints_before = db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()
            live_report = asyncio.run(run_graph_fixture(path, checkpoints, "long-lease"))
            assert db.execute("SELECT COUNT(*) FROM checkpoints").fetchone() == checkpoints_before
        assert live_report["status"] == "running" and live_report["pending_leases"]
        [deadline] = before["pending_leases"]["next_deadlines"]
        assert deadline["stage"] == "scope" and deadline["retry_after_seconds"] > 3500
        assert engine.claim("long-lease", "replacement", local_process=True) is None
        with pytest.raises(Conflict, match="lease lost"):
            engine.heartbeat(lease)
        assert engine.snapshot("long-lease")["sequence"] == before["sequence"]
        intake = before["tasks"][0]["task_id"]
        original_result = engine.result("long-lease", intake)
        _kill(child)
        assert time.time() < deadline["retry_at_unix"]
        with monkeypatch.context() as restricted:
            restricted.setattr(process_owner, "_scope", lambda: None)
            # A replacement in another namespace can't prove this exit.
            unresolved = asyncio.run(run_graph_fixture(path, checkpoints, "long-lease"))
        assert unresolved["pending_leases"]["next_deadlines"][0]["stage"] == "scope"
        assert unresolved["sequence"] == before["sequence"]
        with closing(sqlite3.connect(checkpoints)) as db:
            assert db.execute("SELECT COUNT(*) FROM checkpoints").fetchone() == checkpoints_before
        result = asyncio.run(run_graph_fixture(path, checkpoints, "long-lease"))
    assert result["status"] == "succeeded" and "pending_leases" not in result
    assert time.time() < deadline["retry_at_unix"]
    assert engine.result("long-lease", intake) == original_result
    assert {r["stage"]: r["attempts"] for r in result["tasks"]} == {
        r["stage"]: 2 if r["stage"] == "scope" else 1 for r in result["tasks"]
    }
    assert [
        e["task_id"] for e in engine.events("long-lease") if e["kind"] == "local_owner_exited_queued"
    ] == [lease.task_id]
    assert asyncio.run(run_graph_fixture(path, checkpoints, "long-lease")) == result


def test_killed_api_worker_with_durable_grant_never_gets_second_dispatch(tmp_path):
    path = tmp_path / "api.sqlite"
    with _held_worker(_api_worker, path) as (child, lease):
        _kill(child)
    for now in (1000, 10000):
        engine = Workflow(path, clock=lambda now=now: now)
        ledger = CostLedger(path)
        assert engine.claim("run", "replacement", lease_seconds=3600, local_process=True) is None
        snapshot = engine.snapshot("run")
        assert snapshot["status"] == "dispatch_unknown" and "pending_leases" not in snapshot
        assert APIDispatch(engine, ledger).recover("run", lease.task_id)["state"] == "dispatching"
        assert ledger.summary(run_id="run")["held_ticks"] == 20


def test_v3_lease_preserved_during_migration_and_reported_by_fixture_cli(tmp_path):
    path = tmp_path / "legacy.sqlite"
    # Seed the public fixture using the older metadata-free claim convention.
    claim = Workflow.claim
    with (
        patch.object(
            Workflow,
            "claim",
            lambda engine, run, worker, **kw: claim(engine, run, worker, lease_seconds=3600),
        ),
        patch.object(Workflow, "complete", side_effect=RuntimeError("stop")),
    ):
        with pytest.raises(RuntimeError, match="stop"):
            run_demo(path, "legacy")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("ALTER TABLE wf_tasks DROP COLUMN local_owner")
        db.execute("UPDATE wf_version SET version=3")
        expiry = db.execute("SELECT expires FROM wf_tasks WHERE status='running'").fetchone()[0]
    run = run_demo(path, "legacy")
    assert run["status"] == "running" and run["decision_packet"] is None
    detail = run["pending_leases"]["next_deadlines"]
    assert len(detail) == 1
    assert detail[0].keys() == {"stage", "retry_at_unix", "retry_after_seconds"}
    assert detail[0]["stage"] == "intake" and detail[0]["retry_at_unix"] == expiry
    engine = Workflow(path, clock=lambda: expiry - 1)
    assert engine.claim("legacy", "new-worker", local_process=True) is None
    assert engine.snapshot("legacy")["sequence"] == run["sequence"]
    assert engine.snapshot("legacy")["pending_leases"]["next_deadlines"][0]["retry_after_seconds"] == 1
    engine.control("legacy", "pause")
    pausing = engine.snapshot("legacy")
    assert (
        pausing["status"] == "pausing" and pausing["pending_leases"]["next_deadlines"][0]["stage"] == "intake"
    )
    engine.control("legacy", "resume")
    replacement = Workflow(path, clock=lambda: expiry).claim("legacy", "new-worker", local_process=True)
    assert replacement.stage == "intake"
    assert engine.events("legacy")[-2]["kind"] == "lease_expired_queued"


def test_local_pid_reuse_and_unverifiable_scopes(monkeypatch):
    # Exercise matching, distinct and unavailable time namespaces even on
    # kernels which do not expose /proc/self/ns/time.
    monkeypatch.setattr(process_owner, "_time_scope", lambda: "4:100")
    owner = process_owner.current()
    if not owner:
        pytest.skip("Linux process identity is unavailable")
    assert not process_owner.exited(owner)
    scope, pid, ticks = owner.rsplit(":", 2)
    assert int(pid) == os.getpid()
    assert process_owner.exited(f"{scope}:{pid}:{int(ticks) + 1}")
    assert not process_owner.exited(f"different-boot:{scope}:{pid}:{ticks}")
    monkeypatch.setattr(process_owner, "_time_scope", lambda: "4:200")
    assert not process_owner.exited(f"{scope}:{pid}:{int(ticks) + 1}")
    monkeypatch.setattr(process_owner, "_time_scope", lambda: "?")
    assert not process_owner.exited(f"{scope}:{pid}:{int(ticks) + 1}")
    unknown_scope = scope.split("@")[0] + "@?"
    assert not process_owner.exited(f"{unknown_scope}:{pid}:{int(ticks) + 1}")
    monkeypatch.setattr(process_owner, "_scope", lambda: None)
    assert not process_owner.exited(owner)
    assert process_owner.current() is None


def test_procfs_in_ancestor_namespace_cannot_witness_exit(monkeypatch):
    # The same numerical PID in two nested namespaces must not fool the probe.
    pid = str(os.getpid()).encode()
    monkeypatch.setattr(
        process_owner.Path, "read_bytes", lambda path: b"NSpid:\t" + pid + b"\t" + pid + b"\n"
    )
    assert process_owner.current() is None


def test_older_kernel_and_unreadable_stat_do_not_reclaim_live_pid(monkeypatch):
    monkeypatch.setattr(process_owner, "_time_scope", lambda: "4:100")
    owner = process_owner.current()
    if not owner:
        pytest.skip("Linux process identity is unavailable")

    def unavailable(pid):
        raise OSError(errno.ENOSYS, "no pidfd syscall")

    monkeypatch.setattr(os, "pidfd_open", unavailable, raising=False)
    assert not process_owner.exited(owner)

    def unreadable(pid):
        raise ProcessLookupError("thread stat unavailable")

    monkeypatch.setattr(process_owner, "_start_ticks", unreadable)
    assert not process_owner.exited(owner)
