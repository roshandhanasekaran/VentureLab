"""SQLite tables for the local workbench.

PROVISIONAL schema. Codex Astra owns relationship, provenance and consistency
design (VL-001, VL-003). This revision is the smallest set that makes the
first release and the disabled adapters persistent.
"""

from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON


class Base(DeclarativeBase):
    pass


class ProjectRow(Base):
    __tablename__ = "projects"
    __table_args__ = (Index("ix_projects_list", "created_at", "id"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    objective: Mapped[str] = mapped_column(Text, default="")
    geography: Mapped[str] = mapped_column(String(120), default="")
    reporting_currency: Mapped[str] = mapped_column(String(8), default="GBP")
    source_policy_json: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    requirements_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    presented_as_research: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class ProjectRevisionRow(Base):
    __tablename__ = "project_revisions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40))


class SourceRow(Base):
    __tablename__ = "sources"
    __table_args__ = (Index("ix_sources_project", "project_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    publisher: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(300), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    source_type: Mapped[str] = mapped_column(String(40), default="document")
    access_status: Mapped[str] = mapped_column(String(40), default="local")
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    retrieved_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))


class ClaimRow(Base):
    __tablename__ = "claims"
    __table_args__ = (Index("ix_claims_project", "project_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    task_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    assertion: Mapped[str] = mapped_column(Text)
    provenance_kind: Mapped[str] = mapped_column(String(20))
    support_status: Mapped[str] = mapped_column(String(20), default="unreviewed")
    scope: Mapped[str] = mapped_column(Text, default="")
    units: Mapped[str] = mapped_column(String(40), default="")
    caveats: Mapped[str] = mapped_column(Text, default="")
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    presented_as_research: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40))


class ClaimSourceRow(Base):
    __tablename__ = "claim_sources"
    __table_args__ = (UniqueConstraint("claim_id", "source_id"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), index=True)


class RunRow(Base):
    __tablename__ = "runs"
    __table_args__ = (Index("ix_runs_project", "project_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    parent_run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    mode: Mapped[str] = mapped_column(String(20))
    workflow: Mapped[str] = mapped_column(String(80))
    workflow_version: Mapped[str] = mapped_column(String(20), default="1")
    config_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    assumption_version_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    presented_as_research: Mapped[bool] = mapped_column(Boolean, default=False)
    event_seq: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class TaskRow(Base):
    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_run", "run_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    role: Mapped[str] = mapped_column(String(40))
    skill: Mapped[str] = mapped_column(String(80))
    skill_version: Mapped[str] = mapped_column(String(20), default="1.0.0")
    objective: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), index=True)
    input_manifest_hash: Mapped[str] = mapped_column(String(64))
    dependencies_json: Mapped[list] = mapped_column(JSON, default=lambda: [])
    allowed_tools_json: Mapped[list] = mapped_column(JSON, default=lambda: [])
    limits_json: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    dispatch_state: Mapped[str] = mapped_column(String(32), default="none")
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    bundle_json: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class TaskResultRow(Base):
    __tablename__ = "task_results"
    __table_args__ = (Index("ix_task_results_task", "task_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    project_id: Mapped[str] = mapped_column(String(40))
    run_id: Mapped[str] = mapped_column(String(40))
    input_manifest_hash: Mapped[str] = mapped_column(String(64))
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40))


class AssumptionRow(Base):
    __tablename__ = "assumptions"
    __table_args__ = (Index("ix_assumptions_family", "family_id", "version"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    family_id: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    definition: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(40), default="GBP")
    rationale: Mapped[str] = mapped_column(Text, default="")
    owner: Mapped[str] = mapped_column(String(80), default="local-user")
    customer_json: Mapped[dict] = mapped_column(JSON)
    vendor_json: Mapped[dict] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40))


class FindingRow(Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    severity: Mapped[str] = mapped_column(String(20))
    explanation: Mapped[str] = mapped_column(Text)
    reproduction: Mapped[str] = mapped_column(Text, default="")
    responsible_role: Mapped[str] = mapped_column(String(40), default="reviewer")
    status: Mapped[str] = mapped_column(String(20), default="open")
    affected_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    resolved_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40))
    resolved_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class ArtifactRow(Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    kind: Mapped[str] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(120))
    storage_key: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    assumption_version_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="generated")
    freshness: Mapped[str] = mapped_column(String(20), default="fresh")
    validation_status: Mapped[str] = mapped_column(String(20), default="not_run")
    formula_inspection_status: Mapped[str] = mapped_column(String(20), default="not_run")
    recalculation_status: Mapped[str] = mapped_column(String(20), default="not_run")
    pdf_preview_status: Mapped[str] = mapped_column(String(20), default="not_run")
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40))


class ArtifactDependencyRow(Base):
    __tablename__ = "artifact_dependencies"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), index=True)
    dependency_type: Mapped[str] = mapped_column(String(40))
    dependency_id: Mapped[str] = mapped_column(String(40))


class RunEventRow(Base):
    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq"), Index("ix_events_seq", "run_id", "seq"))

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    seq: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(60))
    actor: Mapped[str] = mapped_column(String(80), default="system")
    payload_json: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    created_at: Mapped[str] = mapped_column(String(40))


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status", "status", "created_at"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload_json: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class ProviderRequestRow(Base):
    __tablename__ = "provider_requests"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    task_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(80), default="")
    intent_hash: Mapped[str] = mapped_column(String(64), default="")
    dispatch_state: Mapped[str] = mapped_column(String(32), default="not_sent")
    reserved_usd: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actual_usd: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cost_state: Mapped[str] = mapped_column(String(20), default="none")
    created_at: Mapped[str] = mapped_column(String(40))


class CostReservationRow(Base):
    __tablename__ = "cost_reservations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    provider_request_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    amount_usd: Mapped[str] = mapped_column(String(40))
    state: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[str] = mapped_column(String(40))


class SignalRow(Base):
    __tablename__ = "signals"
    __table_args__ = (Index("ix_signals_origin", "project_id", "independent_origin_id"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    platform: Mapped[str] = mapped_column(String(40))
    permalink: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(200), default="")
    classification: Mapped[str] = mapped_column(String(40))
    independent_origin_id: Mapped[str] = mapped_column(String(120))
    excerpt: Mapped[str] = mapped_column(Text)
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    payload_json: Mapped[dict] = mapped_column(JSON, default=lambda: {})
    created_at: Mapped[str] = mapped_column(String(40))


class OrganisationRow(Base):
    __tablename__ = "organisations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    org_type: Mapped[str] = mapped_column(String(40), default="unknown")
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))


class RelationshipRow(Base):
    __tablename__ = "relationships"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    from_id: Mapped[str] = mapped_column(String(40))
    to_id: Mapped[str] = mapped_column(String(40))
    relationship_type: Mapped[str] = mapped_column(String(60))
    source_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))


class DecisionRow(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    chosen_path: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(80), default="local-user")
    fictional: Mapped[bool] = mapped_column(Boolean, default=False)
    data_class: Mapped[str] = mapped_column(String(20), default="user")
    demo_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))


class PreferenceRow(Base):
    __tablename__ = "preferences"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value_json: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(40))


class IdempotencyRow(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[dict] = mapped_column(JSON)
    status_code: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(String(40))


class LearningNoteRow(Base):
    """Roshan's own explanation. Artifact completion does not set understands."""

    __tablename__ = "learning_notes"

    concept: Mapped[str] = mapped_column(String(200), primary_key=True)
    explanation: Mapped[str] = mapped_column(Text, default="")
    understands: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[str] = mapped_column(String(40))
