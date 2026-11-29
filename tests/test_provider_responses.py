"""Offline xAI Responses wire fixtures spanning accounting and result validation."""

import json

import pytest

from venturelab.contracts import TaskIdentity
from venturelab.providers import (
    BillingConflict,
    BudgetPolicy,
    CostLedger,
    RequestBound,
    RequestIntent,
    accept_response,
)


@pytest.fixture
def dispatched(tmp_path):
    ledger = CostLedger(tmp_path / "test.sqlite")
    ledger.configure(BudgetPolicy(True, 100, 100))
    ledger.reserve(
        RequestIntent(
            "i1", "project", "run", "task", "op", "fixture-model", "1" * 64, RequestBound(10, 10, 1, 1)
        )
    )
    ledger.begin_dispatch("i1")
    task = TaskIdentity(
        schema_version=1, project_id="project", run_id="run", task_id="task", input_manifest_hash="2" * 64
    )
    return ledger, task


def completed(task):
    body = {
        **task.model_dump(mode="json"),
        "status": "succeeded",
        "summary": "Synthetic analysis",
        "usage": {"billing_kind": "api", "actual_cost_usd": "99"},
    }
    return {
        "id": "resp_1",
        "status": "completed",
        "usage": {"cost_in_usd_ticks": 11},
        "output": [
            {"type": "reasoning", "summary": []},
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": json.dumps(body)}],
            },
        ],
    }


def test_valid_response_uses_provider_receipt_and_trusted_identity(dispatched):
    ledger, task = dispatched
    response = completed(task)
    outcome = accept_response(ledger, "i1", task, response, mode="api")
    assert outcome.status == "accepted"
    assert outcome.result.usage.model_dump(mode="json")["actual_cost_usd"] == "0.0000000011"
    assert outcome.result.summary == "Synthetic analysis"
    assert ledger.record("i1").provider_id == "resp_1"
    assert accept_response(ledger, "i1", task, response, mode="api") == outcome
    assert ledger.summary(run_id="run")["known_ticks"] == 11


@pytest.mark.parametrize(
    ("variant", "expected"),
    [
        ("refusal", "refused"),
        ("broken_json", "invalid_output"),
        ("wrong_task", "invalid_output"),
        ("wrong_manifest", "invalid_output"),
        ("wrong_billing", "invalid_output"),
        ("foreign_field", "invalid_output"),
        ("function_call", "unsupported_output"),
        ("web_search_call", "unsupported_output"),
        ("wrong_mode", "invalid_output"),
        ("incomplete", "incomplete"),
        ("failed", "failed"),
        ("cancelled", "cancelled"),
    ],
)
def test_paid_response_with_unusable_content_still_accounts(dispatched, variant, expected):
    ledger, task = dispatched
    response = completed(task)
    parts = response["output"][1]["content"]
    data = json.loads(parts[0]["text"])
    mode = "api"
    if variant == "refusal":
        parts[:] = [{"type": "refusal", "refusal": "Synthetic refusal"}]
    elif variant == "broken_json":
        parts[0]["text"] = "incomplete JSON"
    elif variant in {"wrong_task", "wrong_manifest", "wrong_billing", "foreign_field"}:
        if variant == "wrong_task":
            data["task_id"] = "another"
        elif variant == "wrong_manifest":
            data["input_manifest_hash"] = "f" * 64
        elif variant == "wrong_billing":
            data["usage"] = {"billing_kind": "fixture", "actual_cost_usd": None}
        else:
            data["new_model_field"] = True
        parts[0]["text"] = json.dumps(data)
    elif variant in {"function_call", "web_search_call"}:
        response["output"].append({"type": variant, "name": "unsupported", "arguments": "{}"})
    elif variant == "wrong_mode":
        mode = "assisted"
    else:
        response["status"] = variant
    outcome = accept_response(ledger, "i1", task, response, mode=mode)
    assert (outcome.status, outcome.result) == (expected, None)
    assert ledger.summary(run_id="run") == {"known_ticks": 11, "held_ticks": 0, "uncertain_requests": 0}


def test_pending_and_delayed_invoice_preserve_state_and_reservation(dispatched):
    ledger, task = dispatched
    response = completed(task)
    pending = {"id": "resp_1", "status": "in_progress", "output": []}
    assert accept_response(ledger, "i1", task, pending, mode="api").status == "pending"
    assert ledger.record("i1").provider_id == "resp_1"
    response.pop("usage")
    result = accept_response(ledger, "i1", task, response, mode="api")
    assert result.result.usage.actual_cost_usd is None
    assert ledger.summary(run_id="run")["held_ticks"] == 20
    ledger.reconcile("i1", actual_ticks=12, provider_request_id="resp_1")
    duplicate = accept_response(ledger, "i1", task, response, mode="api")
    assert duplicate == result
    assert ledger.summary(run_id="run")["known_ticks"] == 12


def test_misattributed_or_unknown_envelope_keeps_reservation(dispatched):
    ledger, task = dispatched
    other = task.model_copy(update={"project_id": "other"})
    with pytest.raises(BillingConflict):
        accept_response(ledger, "i1", other, completed(other), mode="api")
    assert ledger.record("i1").dispatch_state == "dispatching"
    assert accept_response(ledger, "i1", task, {}, mode="api").status == "unknown_response"
    assert ledger.record("i1").dispatch_state == "dispatch_unknown"
    assert ledger.summary(run_id="run")["held_ticks"] == 20
