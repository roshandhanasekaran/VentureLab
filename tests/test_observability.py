import asyncio
import io
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from venturelab.dispatch import APIDispatch
from venturelab.native_results import StaleResult, import_native_result
from venturelab.observability import OperationalLog
from venturelab.providers import BudgetPolicy, CostLedger, RequestBound, RequestIntent
from venturelab.workflow import Workflow


def lines(stream):
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_local_owner_recovery_is_logged_without_process_identity(tmp_path, monkeypatch):
    from venturelab.workflow import process_owner

    stream = io.StringIO()
    engine = Workflow(tmp_path / "app.sqlite", operations=OperationalLog.to_stream(stream))
    monkeypatch.setattr(process_owner, "current", lambda: "private-kernel-identity")
    monkeypatch.setattr(process_owner, "exited", lambda owner: owner == "private-kernel-identity")
    engine.admit("project", "case", "a" * 64)
    first = engine.claim("case", "initial", local_process=True)
    second = engine.claim("case", "replacement", local_process=True)
    assert second.task_id == first.task_id and second.token != first.token
    (warning,) = [row for row in lines(stream) if row["event"] == "local_owner_exited_queued"]
    assert warning["level"] == "WARNING"
    assert "private-kernel-identity" not in stream.getvalue()


def test_graph_preflight_block_emits_named_warning_without_adapter_error(tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from venturelab.graph_worker import admit_api_graph, run_api_graph

    class UnavailableAdapter:
        def prepare(self, task, pin):
            raise ValueError("private adapter failure details")

    stream = io.StringIO()
    engine = Workflow(tmp_path / "app.sqlite", operations=OperationalLog.to_stream(stream))
    admit_api_graph(engine, "private-project", "private-run", "a" * 64)
    with pytest.raises(RuntimeError, match="Graph step failed"):
        asyncio.run(
            run_api_graph(
                engine, tmp_path / "checkpoints.sqlite", "private-run", adapter=UnavailableAdapter()
            )
        )
    records = lines(stream)
    assert [record["event"] for record in records] == ["admitted", "claimed", "api_preflight_blocked"]
    assert records[-1]["level"] == "WARNING"
    assert records[-1]["stage"] == "intake"
    assert records[-1]["task_ref"] == records[-2]["task_ref"]
    assert records[-1]["sequence"] == engine.snapshot("private-run")["sequence"]
    assert "private" not in stream.getvalue()


def test_native_import_and_quarantine_log_only_successful_commits(tmp_path):
    path = tmp_path / "case.sqlite"
    stream = io.StringIO()
    engine = Workflow(path, operations=OperationalLog.to_stream(stream))
    engine.admit("private-project", "sensitive-run", "a" * 64)
    lease = engine.claim("sensitive-run", "private-employee@example.test")
    dispatch_id = engine.handoff(lease)
    target = dict(project_id=lease.project_id, run_id=lease.run_id, task_id=lease.task_id)
    envelope = {
        **target,
        "schema_version": 1,
        "input_manifest_hash": lease.input_manifest_hash,
        "status": "succeeded",
        "summary": "private source and customer note",
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
    }
    for _ in range(2):
        stale = json.dumps(envelope | {"input_manifest_hash": "d" * 64}).encode()
        with pytest.raises(StaleResult):
            import_native_result(engine, stale, **target, dispatch_id=dispatch_id)
    payload = json.dumps(envelope).encode()
    assert import_native_result(engine, payload, **target, dispatch_id=dispatch_id)
    assert not import_native_result(engine, payload, **target, dispatch_id=dispatch_id)
    records = lines(stream)
    assert [x["event"] for x in records] == [
        "admitted",
        "claimed",
        "waiting_native",
        "native_result_quarantined",
        "result_succeeded",
    ]
    assert records[3]["stream"] == "native_quarantine"
    assert [r["sequence"] for r in records if r["stream"] == "workflow"] == [1, 2, 3, 4]
    assert len({r["run_ref"] for r in records}) == 1
    assert all(re.fullmatch("[a-f0-9]{32}", r["run_ref"]) for r in records)
    for secret in (
        lease.project_id,
        lease.run_id,
        lease.task_id,
        lease.input_manifest_hash,
        lease.owner,
        lease.token,
        dispatch_id,
        envelope["summary"],
        "d" * 64,
    ):
        assert secret not in stream.getvalue()


def test_api_accounting_and_failed_output_are_visible_without_raw_data(tmp_path):
    stream = io.StringIO()
    path = tmp_path / "app.sqlite"
    engine = Workflow(path, operations=OperationalLog.to_stream(stream))
    ledger = CostLedger(path)
    ledger.configure(BudgetPolicy(True, 100, 100))
    gateway = APIDispatch(engine, ledger)
    engine.admit("p", "r", "1" * 64, mode="api")
    lease = engine.claim("r", "private-worker")
    intent = RequestIntent(
        "private-intent", "p", "r", lease.task_id, "op", "my-model", "a" * 64, RequestBound(10, 10, 1, 1)
    )
    gateway.begin(lease, intent)
    gateway.receive("r", lease.task_id, intent.intent_id, {})
    receipt = {
        "id": "private-response",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": "private provider text"}],
            }
        ],
    }
    gateway.receive("r", lease.task_id, intent.intent_id, receipt)
    for _ in range(2):
        gateway.reconcile_cost(
            "r", lease.task_id, intent.intent_id, receipt | {"usage": {"cost_in_usd_ticks": 15}}
        )
    records = lines(stream)
    assert [r["event"] for r in records] == [
        "admitted",
        "claimed",
        "api_dispatch_granted",
        "api_response_unknown",
        "api_terminal_response",
        "result_failed",
        "api_cost_reconciled",
    ]
    assert records[-2]["level"] == "ERROR"
    assert [r["sequence"] for r in records] == list(range(1, 8))
    assert all(r["mode"] == "api" for r in records)
    assert not any(
        text in stream.getvalue()
        for text in ("private-", "my-model", "private provider text", lease.task_id, "cost_in_usd_ticks")
    )


def test_outer_rollback_and_inner_savepoint_rollback_never_emit(tmp_path):
    stream = io.StringIO()
    engine = Workflow(tmp_path / "db", operations=OperationalLog.to_stream(stream))
    engine.admit("p", "r", "1" * 64)
    with pytest.raises(RuntimeError):
        with engine._tx() as db:
            engine._event(db, "r", "claimed")
            raise RuntimeError("sensitive exception")
    with engine._tx() as db:
        engine._event(db, "r", "claimed")
        db.execute("SAVEPOINT inner_stage")
        engine._event(db, "r", "result_failed")
        db.execute("ROLLBACK TO inner_stage")
        db.execute("RELEASE inner_stage")
        engine._event(db, "r", "sensitive-unrecognised-kind")
    assert [x["event"] for x in lines(stream)] == ["admitted", "claimed", "unclassified"]
    assert "sensitive" not in stream.getvalue()


def test_independent_concurrent_writers_correlate_without_duplicates(tmp_path):
    db_path = tmp_path / "shared.db"
    stream = io.StringIO()
    operations = OperationalLog.to_stream(stream, correlation_key=b"1" * 32)
    engine = Workflow(db_path, operations=operations)

    def write(i):
        run = f"private-run-{i}"
        engine.admit("private-project", run, "0" * 64)
        engine.claim(run, "private-worker")

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(write, range(8)))
    events = lines(stream)
    assert len(events) == 16
    assert len({(r["run_ref"], r["sequence"]) for r in events}) == 16
    assert len({r["run_ref"] for r in events}) == 8
    second = io.StringIO()
    Workflow(db_path, operations=OperationalLog.to_stream(second, correlation_key=b"1" * 32)).control(
        "private-run-0", "pause"
    )
    assert lines(second)[0]["run_ref"] in {r["run_ref"] for r in events}
    assert "private-" not in stream.getvalue()


def test_sink_failure_cannot_revert_commit_and_defaults_are_local(tmp_path, capsys):
    class Broken(io.StringIO):
        def write(self, line):
            raise RuntimeError("private sink failure")

    root_handlers = tuple(logging.getLogger().handlers)
    operations = OperationalLog.to_stream(Broken())
    engine = Workflow(tmp_path / "db", operations=operations)
    engine.admit("p", "r", "1" * 64)
    assert operations.emission_failures == 1
    assert Workflow(tmp_path / "db").snapshot("r")["sequence"] == 1
    assert capsys.readouterr().err == ""
    assert tuple(logging.getLogger().handlers) == root_handlers
    with pytest.raises(ValueError):
        OperationalLog.to_stream(correlation_key=b"short")


def test_cli_skill_reports_an_ephemeral_allowlisted_pin(tmp_path):
    stream = io.StringIO()
    operations = OperationalLog.to_stream(stream)
    for outcome in ("success", "partial", "failed"):
        operations.skill_run("venturelab-market-sizing", "a" * 64, outcome)
    records = lines(stream)
    assert [r["outcome"] for r in records] == ["success", "partial", "failed"]
    assert [r["level"] for r in records] == ["INFO", "WARNING", "ERROR"]
    assert all(r["stream"] == "skill" and "sequence" not in r for r in records)
    for args in [
        ("unknown-private-skill", "a" * 64, "success"),
        ("venturelab-intake", "private content", "partial"),
        ("venturelab-finance", "b" * 64, "private failure"),
    ]:
        with pytest.raises(ValueError):
            operations.skill_run(*args)
    assert len(lines(stream)) == 3
    assert "private" not in stream.getvalue()
