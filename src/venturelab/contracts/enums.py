"""PROVISIONAL enumerations. Codex Astra owns the vocabulary. See VL-001."""

from enum import StrEnum


class DataClass(StrEnum):
    user = "user"
    fixture = "fixture"


class ExecutionMode(StrEnum):
    assisted = "assisted"
    webhook = "webhook"
    api = "api"
    fixture = "fixture"


class ProvenanceKind(StrEnum):
    observed = "observed"
    calculated = "calculated"
    assumed = "assumed"
    inferred = "inferred"


class SupportStatus(StrEnum):
    unreviewed = "unreviewed"
    supported = "supported"
    disputed = "disputed"
    rejected = "rejected"


class TaskStatus(StrEnum):
    queued = "queued"
    running = "running"
    waiting_input = "waiting_input"
    waiting_native = "waiting_native"
    dispatch_unknown = "dispatch_unknown"
    succeeded = "succeeded"
    partial = "partial"
    failed = "failed"
    cancel_requested = "cancel_requested"
    cancelled = "cancelled"
    blocked = "blocked"


class PaybackStatus(StrEnum):
    achieved = "achieved"
    no_payback = "no_payback"


class Freshness(StrEnum):
    fresh = "fresh"
    stale = "stale"


class ValidationStatus(StrEnum):
    not_run = "not_run"
    passed = "passed"
    failed = "failed"


class BillingKind(StrEnum):
    api_known = "api_known"
    api_estimated = "api_estimated"
    api_unknown = "api_unknown"
    native_subscription = "native_subscription"
    fixture = "fixture"
    none = "none"
