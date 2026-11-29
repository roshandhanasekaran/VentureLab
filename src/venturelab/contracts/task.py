"""Portable task and result envelopes used by native, fixture and API workers."""

from typing import Literal, Self

from pydantic import Field, model_validator

from .base import Amount, Id, ProjectRecord, Sha256, StrictModel, Text


class TaskIdentity(ProjectRecord):
    run_id: Id
    task_id: Id
    input_manifest_hash: Sha256


class Limits(StrictModel):
    max_opened_pages: int = Field(ge=0)
    max_model_calls: int = Field(ge=0)
    max_seconds: int = Field(gt=0)


class TaskEnvelope(TaskIdentity):
    role: Id
    skill: Id
    skill_version: Text
    objective: Text
    dependencies: list[Id]
    allowed_tools: list[Id]
    limits: Limits
    required_outputs: list[Text]
    success_conditions: list[Text] = Field(min_length=1)
    owner: Id | None = None
    status: Literal[
        "queued",
        "running",
        "waiting_input",
        "waiting_native",
        "waiting_provider",
        "waiting_commit",
        "dispatch_unknown",
        "succeeded",
        "partial",
        "failed",
        "cancel_requested",
        "cancelled",
    ]

    @model_validator(mode="after")
    def unique_scope(self) -> Self:
        if self.task_id in self.dependencies:
            raise ValueError("task cannot depend on itself")
        for items in (self.dependencies, self.allowed_tools, self.required_outputs):
            if len(set(items)) != len(items):
                raise ValueError("duplicate dependency, tool or output")
        return self


class Usage(StrictModel):
    billing_kind: Literal["native_subscription", "api", "fixture", "local"]
    actual_cost_usd: Amount | None

    @model_validator(mode="after")
    def check_billing(self) -> Self:
        if self.billing_kind == "native_subscription" and self.actual_cost_usd is not None:
            raise ValueError("native subscription usage has no API charge measurement")
        if self.billing_kind == "fixture" and self.actual_cost_usd not in (None, 0):
            raise ValueError("fixture execution cannot accrue charges")
        if self.billing_kind == "local" and self.actual_cost_usd != 0:
            raise ValueError("deterministic local execution has zero provider charges")
        return self


class TaskResult(TaskIdentity):
    status: Literal["succeeded", "partial", "failed"]
    summary: Text
    output_artifact_ids: list[Id] = Field(default_factory=list)
    claim_ids: list[Id] = Field(default_factory=list)
    finding_ids: list[Id] = Field(default_factory=list)
    unresolved_questions: list[Text] = Field(default_factory=list)
    usage: Usage


def validate_result_identity(expected: TaskIdentity, result: TaskResult) -> None:
    """Compare against the server's recorded task inside the accepting transaction."""
    for field in (
        "schema_version",
        "project_id",
        "run_id",
        "task_id",
        "input_manifest_hash",
    ):
        if getattr(expected, field) != getattr(result, field):
            raise ValueError(f"result differs from assigned task in {field}")


def validate_task_scope(task: TaskEnvelope, *, allowed_tools: set[str], limits: Limits) -> None:
    """Reject an imported grant that exceeds the server's tools or execution budget."""
    if set(task.allowed_tools) - allowed_tools:
        raise ValueError("task requests a tool outside its grant")
    for field in Limits.model_fields:
        if getattr(task.limits, field) > getattr(limits, field):
            raise ValueError(f"task exceeds grant for {field}")
