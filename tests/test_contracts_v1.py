import hashlib
import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from venturelab.contracts import (
    Assumption,
    Claim,
    Limits,
    Project,
    ProviderRequest,
    Source,
    SourceChunk,
    TaskEnvelope,
    TaskIdentity,
    TaskResult,
    Usage,
    schema_catalog,
    validate_result_identity,
    validate_task_scope,
)


def fixture_envelopes():
    # A real local-only fixture. Hash the exact bytes that would travel with a task.
    source = b"Fictional energy controls case. Customer savings are assumed.\n"
    manifest = json.dumps({"brief.txt": hashlib.sha256(source).hexdigest()}, sort_keys=True).encode()
    identity = {
        "schema_version": 1,
        "project_id": "case",
        "run_id": "first",
        "task_id": "market",
        "input_manifest_hash": hashlib.sha256(manifest).hexdigest(),
    }
    task = {
        **identity,
        "role": "evidence_analyst",
        "skill": "market-scope",
        "skill_version": "1.0.0",
        "objective": "Identify the buyer unit.",
        "dependencies": ["scope"],
        "allowed_tools": ["read_project_sources"],
        "limits": {"max_opened_pages": 0, "max_model_calls": 0, "max_seconds": 60},
        "required_outputs": ["claims.json"],
        "success_conditions": ["Describe the evidence gap."],
        "status": "queued",
    }
    result = {
        **identity,
        "status": "partial",
        "summary": "The addressable site count is unknown.",
        "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
        "unresolved_questions": ["How many eligible sites exist?"],
    }
    return task, result


def test_task_handoff_round_trip_and_server_grant():
    task_data, result_data = fixture_envelopes()
    task = TaskEnvelope.model_validate_json(json.dumps(task_data))
    result = TaskResult.model_validate_json(json.dumps(result_data))
    assert TaskResult.model_validate_json(result.model_dump_json()) == result
    validate_result_identity(task, result)
    validate_task_scope(task, allowed_tools={"read_project_sources"}, limits=task.limits)
    with pytest.raises(ValueError, match="tool"):
        validate_task_scope(task, allowed_tools=set(), limits=task.limits)
    with pytest.raises(ValueError, match="max_seconds"):
        validate_task_scope(
            task,
            allowed_tools=set(task.allowed_tools),
            limits=Limits(max_opened_pages=0, max_model_calls=0, max_seconds=5),
        )


@pytest.mark.parametrize("key", ["project_id", "run_id", "task_id", "input_manifest_hash"])
def test_result_must_match_saved_identity(key):
    task_data, result_data = fixture_envelopes()
    task = TaskEnvelope.model_validate(task_data)
    saved = TaskIdentity.model_validate(task.model_dump(include=set(TaskIdentity.model_fields)))
    result_data[key] = "0" * 64
    with pytest.raises(ValueError, match=key):
        validate_result_identity(saved, TaskResult.model_validate(result_data))


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", 2),
        ("schema_version", "1"),
        ("schema_version", True),
        ("input_manifest_hash", "legacy-placeholder"),
        ("allowed_tools", ["tool"]),
    ],
)
def test_rejects_unknown_schema_invalid_hash_and_privilege_fields(field, value):
    _, data = fixture_envelopes()
    with pytest.raises(ValidationError):
        TaskResult.model_validate_json(json.dumps({**data, field: value}))


def test_schema_version_must_be_present_and_nested_unknown_fields_fail():
    task, data = fixture_envelopes()
    del data["schema_version"]
    with pytest.raises(ValidationError):
        TaskResult.model_validate(data)
    task["limits"]["budget_override"] = True
    with pytest.raises(ValidationError):
        TaskEnvelope.model_validate(task)


def test_project_timestamp_preserves_utc_instant_and_requires_timezone():
    project = {
        "schema_version": 1,
        "project_id": "p",
        "name": "Controls",
        "objective": "Scope costs",
        "geography": "GB",
        "reporting_currency": "GBP",
        "source_policy": ["local"],
        "requirements_version": 1,
        "created_at": "2026-06-01T09:00:00+01:00",
        "updated_at": "2026-06-01T08:00:00Z",
    }
    loaded = Project.model_validate_json(json.dumps(project))
    assert loaded.created_at == loaded.updated_at
    assert loaded.model_dump(mode="json")["created_at"] == "2026-06-01T08:00:00Z"
    with pytest.raises(ValidationError):
        Project.model_validate_json(json.dumps({**project, "created_at": "2026-06-01T08:00:00"}))


@pytest.mark.parametrize("cost", [0, 0.25, -1.0, "NaN", "-1", "Infinity", "1e9999999", "2_0"])
def test_money_rejects_ambiguous_or_unbounded_numbers(cost):
    with pytest.raises(ValidationError):
        Usage.model_validate_json(json.dumps({"billing_kind": "api", "actual_cost_usd": cost}))


def test_money_preserves_provider_ticks_and_unknown_native_cost():
    usage = Usage.model_validate_json('{"billing_kind":"api","actual_cost_usd":"0.0000000001"}')
    assert usage.actual_cost_usd == Decimal("0.0000000001")
    assert usage.model_dump(mode="json")["actual_cost_usd"] == "0.0000000001"
    with pytest.raises(ValidationError):
        Usage(billing_kind="native_subscription", actual_cost_usd="0")


def test_source_chunk_preserves_passage_bytes_for_hashing():
    source_ref = {"source_id": "s", "version": 1, "locator": "p. 2"}
    passage = "   load kWh\n      25  \n"
    chunk = SourceChunk(
        schema_version=1,
        project_id="p",
        chunk_id="ch-2",
        source=source_ref,
        text=passage,
        extraction_quality="complete",
    )
    assert chunk.text == passage


def test_provider_request_distinguishes_rejection_from_unknown_usage():
    base = {
        "schema_version": 1,
        "project_id": "p",
        "run_id": "r",
        "task_id": "t",
        "intent_id": "i",
        "provider": "xai",
        "model": "test",
        "input_hash": "0" * 64,
        "reserved_cost_usd": "0.01",
    }
    for state in ("dispatch_unknown", "unknown_cost"):
        assert ProviderRequest(**base, dispatch_state=state, actual_cost_usd=None).actual_cost_usd is None
        with pytest.raises(ValidationError):
            ProviderRequest(**base, dispatch_state=state, actual_cost_usd="0")
    for state in ("retryable_rejection", "final_rejection"):
        assert ProviderRequest(**base, dispatch_state=state, actual_cost_usd="0").actual_cost_usd == 0
        with pytest.raises(ValidationError):
            ProviderRequest(**base, dispatch_state=state, actual_cost_usd="0.01")


def test_local_unbilled_execution_is_distinct_from_fictional_fixture_data():
    assert Usage(billing_kind="local", actual_cost_usd="0").actual_cost_usd == 0
    for cost in (None, "0.01"):
        with pytest.raises(ValidationError):
            Usage(billing_kind="local", actual_cost_usd=cost)


def test_assumed_expression_remains_assumed_after_review():
    claim = {
        "schema_version": 1,
        "project_id": "p",
        "claim_id": "savings",
        "version": 1,
        "assertion": "The scenario assumes 20% reduction.",
        "provenance_kind": "assumed",
        "support_status": "supported",
        "scope": "Fictional scenario",
    }
    with pytest.raises(ValidationError):
        Claim.model_validate(claim)
    claim.update(reviewer_id="reviewer", review_rationale="Matches the pinned assumption.")
    with pytest.raises(ValidationError):
        Claim.model_validate(claim)
    claim["dependencies"] = [{"record_type": "assumption", "record_id": "percent", "version": 1}]
    assert Claim.model_validate(claim).provenance_kind == "assumed"


def test_fraction_assumption_rejects_percent_as_integer():
    assumption = {
        "schema_version": 1,
        "project_id": "p",
        "assumption_id": "reduction",
        "version": 1,
        "definition": "Bill saving",
        "unit": "fraction",
        "scenario_values": {"base": "0.20"},
        "evidence": [],
        "owner": "finance",
        "rationale": "Scenario input",
        "validation_plan": "Measure pilot savings.",
    }
    assert Assumption.model_validate(assumption).scenario_values["base"] == Decimal("0.20")
    with pytest.raises(ValidationError):
        Assumption.model_validate({**assumption, "scenario_values": {"base": "20"}})


def test_source_rights_and_checksums():
    source = {
        "schema_version": 1,
        "project_id": "p",
        "source_id": "course",
        "version": 1,
        "original_file_id": "uploaded",
        "title": "Course pack",
        "retrieved_at": "2026-06-01T00:00:00Z",
        "source_type": "document",
        "access_status": "blocked",
        "permitted_processing": ["local"],
        "independent_origin_id": "course-author",
    }
    assert Source.model_validate_json(json.dumps(source)).content_hash is None
    for changes in (
        {"permitted_processing": ["arbitrary_destination"]},
        {"access_status": "accessible"},
    ):
        with pytest.raises(ValidationError):
            Source.model_validate_json(json.dumps({**source, **changes}))


def test_schema_catalog_can_be_consumed_per_document():
    catalog = schema_catalog()
    assert set(catalog) == {
        "Project",
        "Run",
        "TaskEnvelope",
        "TaskResult",
        "Source",
        "SourceChunk",
        "Claim",
        "Assumption",
        "Signal",
        "Organisation",
        "Relationship",
        "Decision",
        "Finding",
        "Artifact",
        "RunEvent",
        "ProviderRequest",
    }
    for schema in catalog.values():
        assert schema["additionalProperties"] is False
        assert schema["properties"]["schema_version"]["const"] == 1
        assert "schema_version" in schema["required"]
        assert schema["$schema"].endswith("2020-12/schema")
