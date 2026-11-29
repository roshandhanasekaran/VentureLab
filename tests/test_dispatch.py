"""Exercise paid dispatch without configuring or invoking any network transport."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from threading import Barrier

import pytest

from venturelab.dispatch import APIDispatch
from venturelab.providers import (
    BudgetDenied,
    BudgetPolicy,
    CostLedger,
    RequestBound,
    RequestIntent,
)
from venturelab.workflow import Workflow


def prepare(path, *, enabled=True, mode="api"):
    workflow = Workflow(path)
    ledger = CostLedger(path)
    if enabled:
        ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=100, month_limit_ticks=100))
    workflow.admit("project", "run", "1" * 64, mode=mode)
    lease = workflow.claim("run", "worker")
    intent = RequestIntent(
        intent_id="intent-1",
        project_id=lease.project_id,
        run_id=lease.run_id,
        task_id=lease.task_id,
        operation_id="answer",
        model="offline-test",
        input_hash=lease.input_manifest_hash,
        bound=RequestBound(
            max_input_tokens=10,
            max_output_tokens=10,
            input_ticks_per_token=1,
            output_ticks_per_token=1,
        ),
    )
    return workflow, ledger, APIDispatch(workflow, ledger), lease, intent


def test_simultaneous_grants_then_read_only_recovery(tmp_path):
    path = tmp_path / "concurrent.sqlite"
    workflow, ledger, first, lease, intent = prepare(path)
    second = APIDispatch(Workflow(path), CostLedger(path))
    ready = Barrier(2)

    def begin(dispatch):
        ready.wait(timeout=10)
        try:
            return dispatch.begin(lease, intent)
        except ValueError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        grants = list(pool.map(begin, (first, second)))
    assert len([grant for grant in grants if isinstance(grant, str) and grant]) == 1
    assert ledger.summary(run_id="run")["held_ticks"] == 20
    events = workflow.events("run")

    # Both original workers lose their replies; a fresh process opens the data.
    restarted = APIDispatch(Workflow(path), CostLedger(path))
    saved = restarted.recover("run", lease.task_id)
    assert saved["intent_id"] == intent.intent_id
    assert saved["state"] == "dispatching"
    assert saved["workflow_status"] == "dispatch_unknown"
    assert restarted.recover("run", lease.task_id) == saved
    assert workflow.events("run") == events
    assert workflow.claim("run", "replacement") is None
    with pytest.raises(ValueError):
        restarted.begin(lease, intent)


def test_denial_leaves_no_partial_grant_and_same_task_can_retry(tmp_path):
    workflow, ledger, dispatch, lease, intent = prepare(tmp_path / "limits.sqlite", enabled=False)
    events = workflow.events("run")
    with pytest.raises(BudgetDenied):
        dispatch.begin(lease, intent)
    with pytest.raises(KeyError):
        ledger.get(intent.intent_id)
    assert workflow.events("run") == events
    assert workflow.snapshot("run")["status"] == "running"
    ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=100, month_limit_ticks=100))
    assert dispatch.begin(lease, intent)


@pytest.mark.parametrize("field", ["project_id", "run_id", "task_id"])
def test_wrong_intent_owner_cannot_spend_or_change_task(tmp_path, field):
    workflow, ledger, dispatch, lease, intent = prepare(tmp_path / "scope.sqlite")
    with pytest.raises((ValueError, KeyError)):
        dispatch.begin(lease, replace(intent, **{field: "other"}))
    with pytest.raises(KeyError):
        ledger.get(intent.intent_id)
    assert workflow.snapshot("run")["status"] == "running"


@pytest.mark.parametrize("mode", ["assisted", "fixture", "native_webhook"])
def test_api_dispatch_rejects_other_execution_modes(tmp_path, mode):
    workflow, ledger, dispatch, lease, intent = prepare(tmp_path / "mode.sqlite", mode=mode)
    with pytest.raises(ValueError):
        dispatch.begin(lease, intent)
    with pytest.raises(KeyError):
        ledger.get(intent.intent_id)
    assert workflow.snapshot("run")["status"] == "running"


def test_different_databases_cannot_grant_dispatch(tmp_path):
    with pytest.raises(ValueError):
        APIDispatch(
            Workflow(tmp_path / "workflow.sqlite"),
            CostLedger(tmp_path / "ledger.sqlite"),
        )


def test_last_dispatch_slot_denial_rolls_back_new_intent(tmp_path):
    workflow, ledger, dispatch, first, intent = prepare(tmp_path / "last-slot.sqlite")
    ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=100, month_limit_ticks=100, max_concurrent=1))
    dispatch.begin(first, intent)
    workflow.admit("project", "run2", "a" * 64, mode="api")
    second = workflow.claim("run2", "second-worker")
    queued = replace(
        intent,
        intent_id="intent-2",
        task_id=second.task_id,
        run_id="run2",
        input_hash=second.input_manifest_hash,
    )
    with pytest.raises(BudgetDenied):
        dispatch.begin(second, queued)
    assert workflow.snapshot("run2")["status"] == "running"
    with pytest.raises(KeyError):
        ledger.get("intent-2")
    assert ledger.summary(run_id="run2")["held_ticks"] == 0
    dispatch.receive("run", first.task_id, intent.intent_id, response_for(first))
    assert dispatch.begin(second, queued)


def test_pending_response_then_completion_with_unknown_bill(tmp_path):
    workflow, ledger, dispatch, lease, intent = prepare(tmp_path / "pending.sqlite")
    dispatch.begin(lease, intent)
    pending = {"id": "resp-demo", "status": "queued"}
    assert dispatch.receive("run", lease.task_id, intent.intent_id, pending).status == "pending"
    assert workflow.snapshot("run")["status"] == "waiting_provider"
    assert workflow.claim("run", "next") is None
    completed = response_for(lease)
    completed.pop("usage")
    assert dispatch.receive("run", lease.task_id, intent.intent_id, completed).status == "accepted"
    assert workflow.result("run", lease.task_id)["usage"]["actual_cost_usd"] is None
    assert ledger.record(intent.intent_id).dispatch_state == "unknown_cost"
    assert ledger.summary(run_id="run")["held_ticks"] == 20
    assert workflow.claim("run", "next").stage == "scope"


def response_for(lease):
    result = {
        "schema_version": 1,
        "project_id": lease.project_id,
        "run_id": lease.run_id,
        "task_id": lease.task_id,
        "input_manifest_hash": lease.input_manifest_hash,
        "status": "succeeded",
        "summary": "Supplier scope captured.",
        "usage": {"billing_kind": "api", "actual_cost_usd": "75000.50"},
    }
    return {
        "id": "resp-demo",
        "status": "completed",
        "usage": {"cost_in_usd_ticks": 7},
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": json.dumps(result)}],
            }
        ],
    }


def test_measured_receipt_and_workflow_commit_survive_restart_and_replay(tmp_path):
    path = tmp_path / "reply.sqlite"
    workflow, ledger, dispatch, lease, intent = prepare(path)
    dispatch.begin(lease, intent)
    wire = response_for(lease)
    outcome = dispatch.receive("run", lease.task_id, intent.intent_id, wire)
    assert outcome.status == "accepted"
    assert outcome.result.usage.actual_cost_usd == Decimal("0.0000000007")
    result = Workflow(path).result("run", lease.task_id)
    assert result["summary"] == "Supplier scope captured."
    assert result["usage"]["actual_cost_usd"] == "0.0000000007"
    events = workflow.events("run")
    restarted = APIDispatch(Workflow(path), CostLedger(path))
    assert restarted.receive("run", lease.task_id, intent.intent_id, wire) == outcome
    assert workflow.events("run") == events
    assert ledger.summary(run_id="run")["known_ticks"] == 7
    assert ledger.summary(run_id="run")["held_ticks"] == 0
    assert workflow.claim("run", "next").stage == "scope"


def test_unknown_transport_then_terminal_failure(tmp_path):
    workflow, ledger, dispatch, lease, intent = prepare(tmp_path / "unknown.sqlite")
    dispatch.begin(lease, intent)
    outcome = dispatch.receive("run", lease.task_id, intent.intent_id, {})
    assert outcome.status == "unknown_response"
    assert ledger.summary(run_id="run")["held_ticks"] == 20
    assert ledger.record(intent.intent_id).actual_cost_usd is None
    assert workflow.snapshot("run")["status"] == "dispatch_unknown"
    assert workflow.claim("run", "next") is None
    failure = {"id": "resp-demo", "status": "failed", "usage": {"cost_in_usd_ticks": 2}}
    assert dispatch.receive("run", lease.task_id, intent.intent_id, failure).status == "failed"
    assert ledger.summary(run_id="run")["held_ticks"] == 0
    assert ledger.summary(run_id="run")["known_ticks"] == 2
    assert workflow.result("run", lease.task_id)["status"] == "failed"


def test_receipt_for_other_run_cannot_settle_either_intent(tmp_path):
    workflow, ledger, dispatch, first, intent = prepare(tmp_path / "wrong-reply.sqlite")
    dispatch.begin(first, intent)
    workflow.admit("other-project", "other-run", "b" * 64, mode="api")
    second = workflow.claim("other-run", "worker-2")
    other = replace(
        intent,
        project_id=second.project_id,
        run_id=second.run_id,
        task_id=second.task_id,
        intent_id="other",
        input_hash=second.input_manifest_hash,
    )
    dispatch.begin(second, other)
    with pytest.raises((ValueError, KeyError)):
        dispatch.receive(second.run_id, second.task_id, intent.intent_id, response_for(second))
    for lease in (first, second):
        accounting = ledger.summary(run_id=lease.run_id)
        assert accounting["held_ticks"] == 20
        assert accounting["known_ticks"] == 0
        assert workflow.snapshot(lease.run_id)["status"] == "dispatch_unknown"


def test_terminal_receipt_survives_record_commit_failure(tmp_path):
    path = tmp_path / "record-failure.sqlite"
    workflow, ledger, dispatch, lease, intent = prepare(path)
    dispatch.begin(lease, intent)
    wire = response_for(lease)
    text_part = wire["output"][0]["content"][0]
    body = json.loads(text_part["text"])
    body["claim_ids"] = ["claim-example"]
    text_part["text"] = json.dumps(body)

    def save_record(db, verified):
        db.execute("CREATE TABLE probe_claims (id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO probe_claims VALUES (?)", (verified.claim_ids[0],))

    def interrupted(db, verified):
        save_record(db, verified)
        raise RuntimeError("interrupted claim storage")

    with pytest.raises(RuntimeError, match="interrupted claim storage"):
        dispatch.receive(
            "run", lease.task_id, intent.intent_id, wire, commit_records=interrupted, records_hash="c" * 64
        )
    restarted = APIDispatch(Workflow(path), CostLedger(path))
    checkpoint = restarted.recover("run", lease.task_id)
    assert checkpoint["state"] == "settled"
    assert checkpoint["result_pending"] is True
    assert checkpoint["workflow_status"] == "waiting_commit"
    assert ledger.summary(run_id="run")["known_ticks"] == 7
    with pytest.raises(KeyError):
        workflow.result("run", lease.task_id)
    assert restarted.apply_pending(
        "run", lease.task_id, intent.intent_id, commit_records=save_record, records_hash="c" * 64
    )
    assert restarted.recover("run", lease.task_id)["result_pending"] is False
    assert workflow.result("run", lease.task_id)["claim_ids"] == ["claim-example"]
    assert ledger.summary(run_id="run")["known_ticks"] == 7


def test_late_provider_receipt_updates_ledger_preserving_historical_result(tmp_path):
    workflow, ledger, dispatch, lease, intent = prepare(tmp_path / "late-cost.sqlite")
    dispatch.begin(lease, intent)
    original = response_for(lease)
    original.pop("usage")
    dispatch.receive("run", lease.task_id, intent.intent_id, original)
    receipt = {"id": "wrong-id", "usage": {"cost_in_usd_ticks": 3}}
    with pytest.raises(ValueError):
        dispatch.reconcile_cost("run", lease.task_id, intent.intent_id, receipt)
    assert ledger.summary(run_id="run")["held_ticks"] == 20
    receipt["id"] = original["id"]
    dispatch.reconcile_cost("run", lease.task_id, intent.intent_id, receipt)
    dispatch.reconcile_cost("run", lease.task_id, intent.intent_id, receipt)
    assert ledger.summary(run_id="run")["known_ticks"] == 3
    assert ledger.summary(run_id="run")["held_ticks"] == 0
    assert workflow.result("run", lease.task_id)["usage"]["actual_cost_usd"] is None


def test_standalone_workflow_path_cannot_bypass_api_accounting(tmp_path):
    workflow, ledger, dispatch, lease, intent = prepare(tmp_path / "mode-guard.sqlite")
    body = json.loads(response_for(lease)["output"][0]["content"][0]["text"])
    with pytest.raises(ValueError):
        workflow.handoff(lease)
    with pytest.raises(ValueError):
        workflow.submit("run", lease.task_id, body, lease=lease)
    grant = dispatch.begin(lease, intent)
    with pytest.raises(ValueError):
        workflow.submit("run", lease.task_id, body, dispatch_id=grant)
    assert ledger.summary(run_id="run")["held_ticks"] == 20
    with pytest.raises(KeyError):
        workflow.result("run", lease.task_id)
