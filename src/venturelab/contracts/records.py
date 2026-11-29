"""Versioned records exchanged by the application, research and finance services."""

from datetime import date
from typing import Literal, Self

from pydantic import Field, HttpUrl, JsonValue, model_validator

from .base import (
    Amount,
    Currency,
    DecimalString,
    EntityRef,
    Id,
    ProjectRecord,
    Sha256,
    SourceRef,
    Text,
    Timestamp,
    Verbatim,
    Version,
)

Processing = Literal["local", "native_grok", "xai_api", "typesafe_api"]
Mode = Literal["fixture", "assisted", "native_webhook", "api"]


class Project(ProjectRecord):
    name: Text
    objective: Text
    geography: Text
    reporting_currency: Currency
    source_policy: list[Processing]
    requirements_version: Version
    created_at: Timestamp
    updated_at: Timestamp

    @model_validator(mode="after")
    def ordered_dates(self) -> Self:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at precedes created_at")
        return self


class Run(ProjectRecord):
    run_id: Id
    parent_run_id: Id | None = None
    mode: Mode
    workflow_version: Text
    config_hash: Sha256
    status: Literal[
        "queued",
        "running",
        "waiting_input",
        "waiting_native",
        "waiting_provider",
        "waiting_commit",
        "dispatch_unknown",
        "pausing",
        "paused",
        "succeeded",
        "partial",
        "failed",
        "cancel_requested",
        "cancelled",
    ]
    created_at: Timestamp
    completed_at: Timestamp | None = None
    budget_ledger_id: Id

    @model_validator(mode="after")
    def check_history(self) -> Self:
        if self.parent_run_id == self.run_id:
            raise ValueError("run cannot be its own parent")
        if self.completed_at is not None and self.completed_at < self.created_at:
            raise ValueError("completed_at precedes created_at")
        return self


class Source(ProjectRecord):
    source_id: Id
    version: Version
    url: HttpUrl | None = None
    original_file_id: Id | None = None
    publisher: Text | None = None
    title: Text
    published_on: date | None = None
    retrieved_at: Timestamp
    content_hash: Sha256 | None = None
    source_type: Id
    access_status: Literal["accessible", "partial", "blocked", "unavailable", "deleted"]
    permitted_processing: list[Processing]
    independent_origin_id: Id
    data_label: Literal["real", "fixture", "curated_unverified"] | None = None

    @model_validator(mode="after")
    def check_capture(self) -> Self:
        if self.url is None and self.original_file_id is None:
            raise ValueError("source requires a URL or original file identity")
        if self.access_status in ("accessible", "partial") and self.content_hash is None:
            raise ValueError("captured content requires a checksum")
        return self


class SourceChunk(ProjectRecord):
    chunk_id: Id
    source: SourceRef
    text: Verbatim
    extraction_quality: Literal["complete", "partial", "uncertain"]


class Claim(ProjectRecord):
    claim_id: Id
    version: Version
    assertion: Text
    provenance_kind: Literal["observed", "calculated", "assumed", "inferred"]
    support_status: Literal["unreviewed", "supported", "disputed", "rejected"]
    scope: Text
    unit: Text | None = None
    time_basis: Text | None = None
    citations: list[SourceRef] = Field(default_factory=list)
    caveats: list[Text] = Field(default_factory=list)
    dependencies: list[EntityRef] = Field(default_factory=list)
    reviewer_id: Id | None = None
    review_rationale: Text | None = None

    @model_validator(mode="after")
    def require_review_evidence(self) -> Self:
        if self.support_status != "unreviewed" and not (self.reviewer_id and self.review_rationale):
            raise ValueError("a reviewed claim requires reviewer identity and rationale")
        if self.support_status == "supported" and not (self.citations or self.dependencies):
            raise ValueError("support requires a versioned citation or dependency")
        return self


class Assumption(ProjectRecord):
    assumption_id: Id
    version: Version
    definition: Text
    unit: Text
    scenario_values: dict[Id, DecimalString] = Field(min_length=1)
    evidence: list[SourceRef]
    owner: Id
    rationale: Text
    validation_plan: Text

    @model_validator(mode="after")
    def validate_unit(self) -> Self:
        if self.unit == "fraction" and any(value < 0 or value > 1 for value in self.scenario_values.values()):
            raise ValueError("fraction values must be between zero and one")
        return self


class Signal(ProjectRecord):
    signal_id: Id
    version: Version
    platform: Text
    original_url: HttpUrl
    author_or_organisation: Text | None = None
    professional_context: Text | None = None
    posted_on: date | None = None
    retrieved_at: Timestamp
    excerpt_or_paraphrase: Text
    classification: Literal["first_hand", "second_hand", "promotional", "opinion", "repost"]
    independent_origin_id: Id
    hypothesis: Text
    source: SourceRef


class Organisation(ProjectRecord):
    organisation_id: Id
    version: Version
    name: Text
    public_identifier: Text | None = None
    organisation_type: Text
    location: Text | None = None
    sources: list[SourceRef] = Field(min_length=1)


class Relationship(ProjectRecord):
    relationship_id: Id
    version: Version
    from_id: Id
    to_id: Id
    relationship_type: Literal[
        "membership",
        "coordination",
        "funding",
        "technical_collaboration",
        "buying_intent",
    ]
    start_on: date | None = None
    end_on: date | None = None
    sources: list[SourceRef] = Field(min_length=1)
    confidence_rationale: Text

    @model_validator(mode="after")
    def check_interval(self) -> Self:
        if self.start_on and self.end_on and self.end_on < self.start_on:
            raise ValueError("relationship ends before it begins")
        return self


class Decision(ProjectRecord):
    decision_id: Id
    version: Version
    alternatives: list[Text] = Field(min_length=1)
    criteria: list[Text] = Field(min_length=1)
    chosen_path: Text
    reasoning_summary: Text
    evidence: list[EntityRef]
    sensitivity: Text
    decision_actor: Id

    @model_validator(mode="after")
    def check_choice(self) -> Self:
        if self.chosen_path not in self.alternatives:
            raise ValueError("chosen_path must identify a considered alternative")
        return self


class Finding(ProjectRecord):
    finding_id: Id
    version: Version
    severity: Literal["info", "low", "medium", "high", "critical"]
    affected: EntityRef
    explanation: Text
    reproduction: Text
    responsible_role: Id
    resolution: Text | None = None


class Artifact(ProjectRecord):
    artifact_id: Id
    version: Version
    mime_type: Text
    content_hash: Sha256
    inputs: list[EntityRef]
    code_version: Text
    prompt_version: Text | None = None
    model_version: Text | None = None
    review_status: Literal["draft", "reviewed", "rejected"]
    freshness_status: Literal["current", "stale"]


class RunEvent(ProjectRecord):
    run_id: Id
    sequence: Version
    timestamp: Timestamp
    event_type: Id
    actor: Id
    # Only populate from an application-authored event projection.
    payload: dict[Id, JsonValue]


class ProviderRequest(ProjectRecord):
    intent_id: Id
    run_id: Id
    task_id: Id
    provider: Id
    model: Text
    input_hash: Sha256
    dispatch_state: Literal[
        "reserved",
        "dispatching",
        "dispatch_unknown",
        "unknown_cost",
        "settled",
        "retryable_rejection",
        "final_rejection",
        "released",
    ]
    provider_id: Text | None = None
    reserved_cost_usd: Amount
    actual_cost_usd: Amount | None

    @model_validator(mode="after")
    def check_settlement(self) -> Self:
        if self.dispatch_state in ("retryable_rejection", "final_rejection"):
            if self.actual_cost_usd != 0:
                raise ValueError("verified unbilled rejection must have zero charge")
        elif (self.dispatch_state == "settled") != (self.actual_cost_usd is not None):
            raise ValueError("only a settled request or unbilled rejection has a known cost")
        return self
