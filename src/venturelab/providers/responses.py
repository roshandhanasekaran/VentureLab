"""Normalize a trusted xAI Responses API reply before the task commit boundary.

The adapter supplies its decoded response object, stable local intent ID and
server-loaded task identity. The remote text is untrusted input. For v1 the
supported output is one completed assistant message containing a TaskResult
JSON object. Accounting applies even if the task result is unusable.
"""

import json
from dataclasses import dataclass
from typing import Literal

from venturelab.contracts import TaskIdentity, TaskResult, Usage, validate_result_identity

from .ledger import BillingConflict, CostLedger


@dataclass(frozen=True)
class ResponseOutcome:
    """Only accepted results are candidates for the canonical task commit."""

    status: Literal[
        "accepted",
        "pending",
        "incomplete",
        "failed",
        "cancelled",
        "refused",
        "unsupported_output",
        "invalid_output",
        "unknown_response",
    ]
    result: TaskResult | None = None


def _unique_object(pairs: list[tuple]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = value
    return obj


def accept_response(
    ledger: CostLedger, intent_id: str, task: TaskIdentity, response: dict, *, mode: str
) -> ResponseOutcome:
    """Account for a provider reply and validate its output against the assigned task.

    Supply a decoded body from the trusted transport associated with intent_id.
    Pass a model_dump(mode="json") from the SDK when using SDK objects.
    mode comes from the persisted run. A terminal response settles before
    content validation. Missing or invalid cost retains the full reservation.
    An unknown envelope leaves the intent available for explicit reconciliation.
    An accepted result still requires the workflow's transactional commit checks.
    """
    row = ledger.get(intent_id)
    if any(row[key] != getattr(task, key) for key in ("task_id", "run_id", "project_id")):
        raise BillingConflict("intent and assigned task have different owners")
    if row["state"] not in ("dispatching", "dispatch_unknown", "unknown_cost", "settled"):
        raise BillingConflict("intent has no dispatched request to account for")
    provider_id = response.get("id") if isinstance(response, dict) else None
    if not isinstance(provider_id, str) or not provider_id:
        if row["state"] == "dispatching":
            ledger.mark_unknown(intent_id)
        return ResponseOutcome("unknown_response")
    state = response.get("status")
    if state in ("in_progress", "queued"):
        ledger.acknowledge(intent_id, provider_id)
        return ResponseOutcome("pending")
    if state not in ("completed", "incomplete", "failed", "cancelled"):
        if row["state"] == "dispatching":
            ledger.mark_unknown(intent_id)
        return ResponseOutcome("unknown_response")

    usage = response.get("usage")
    ticks = usage.get("cost_in_usd_ticks") if isinstance(usage, dict) else None
    if type(ticks) is not int or not 0 <= ticks <= 2**63 - 1:
        ticks = None
    ledger.reconcile(intent_id, actual_ticks=ticks, provider_request_id=provider_id)
    if state != "completed":
        return ResponseOutcome(state)
    if mode != "api":
        return ResponseOutcome("invalid_output")

    items = response.get("output")
    if not isinstance(items, list) or not items:
        return ResponseOutcome("invalid_output")
    messages = []
    for item in items:
        if not isinstance(item, dict):
            return ResponseOutcome("invalid_output")
        if item.get("type") == "reasoning":
            continue
        if item.get("type") != "message":
            # Function calls and provider tool output require dedicated adapters.
            return ResponseOutcome("unsupported_output")
        messages.append(item)
    if len(messages) != 1:
        return ResponseOutcome("invalid_output")
    message = messages[0]
    if message.get("role") != "assistant" or message.get("status") != "completed":
        return ResponseOutcome("invalid_output")
    content = message.get("content")
    if not isinstance(content, list) or not content:
        return ResponseOutcome("invalid_output")
    fragments = []
    length = 0
    for part in content:
        if not isinstance(part, dict):
            return ResponseOutcome("invalid_output")
        if part.get("type") == "refusal":
            return ResponseOutcome("refused")
        if part.get("type") != "output_text":
            return ResponseOutcome("unsupported_output")
        fragment = part.get("text")
        if not isinstance(fragment, str):
            return ResponseOutcome("invalid_output")
        length += len(fragment)
        if length > 1_000_000:
            return ResponseOutcome("invalid_output")
        fragments.append(fragment)
    try:
        obj = json.loads("".join(fragments), object_pairs_hook=_unique_object)
        result = TaskResult.model_validate(obj)
        validate_result_identity(task, result)
    except (ValueError, RecursionError):
        return ResponseOutcome("invalid_output")
    if result.usage.billing_kind != "api":
        return ResponseOutcome("invalid_output")
    # Tie the immutable task result to the measurement in this reply. A later
    # invoice updates the ledger and must not change the hash on reply replay.
    measured = None if ticks is None else ledger.record(intent_id).actual_cost_usd
    verified = result.model_copy(update={"usage": Usage(billing_kind="api", actual_cost_usd=measured)})
    return ResponseOutcome("accepted", verified)
