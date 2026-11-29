"""Initial local schema. Explicit SQL, not a live ORM create_all.

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_SQL = """
CREATE TABLE app_provider_requests (
	id VARCHAR(40) NOT NULL, 
	task_id VARCHAR(40), 
	run_id VARCHAR(40), 
	provider VARCHAR(40) NOT NULL, 
	model VARCHAR(80) NOT NULL, 
	intent_hash VARCHAR(64) NOT NULL, 
	dispatch_state VARCHAR(32) NOT NULL, 
	reserved_usd VARCHAR(40), 
	actual_usd VARCHAR(40), 
	cost_state VARCHAR(20) NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_app_provider_requests_task_id ON app_provider_requests (task_id);
CREATE TABLE idempotency_keys (
	"key" VARCHAR(120) NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	response_json JSON NOT NULL, 
	status_code INTEGER NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY ("key")
);
CREATE TABLE jobs (
	id VARCHAR(40) NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	payload_json JSON NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	run_id VARCHAR(40), 
	task_id VARCHAR(40), 
	lease_owner VARCHAR(80), 
	lease_expires_at VARCHAR(40), 
	attempts INTEGER NOT NULL, 
	last_error TEXT, 
	created_at VARCHAR(40) NOT NULL, 
	updated_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_jobs_status ON jobs (status, created_at);
CREATE TABLE preferences (
	"key" VARCHAR(80) NOT NULL, 
	value_json JSON NOT NULL, 
	updated_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY ("key")
);
CREATE TABLE projects (
	id VARCHAR(40) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	objective TEXT NOT NULL, 
	geography VARCHAR(120) NOT NULL, 
	reporting_currency VARCHAR(8) NOT NULL, 
	source_policy_json JSON NOT NULL, 
	requirements_version VARCHAR(40), 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	presented_as_research BOOLEAN NOT NULL, 
	archived BOOLEAN NOT NULL, 
	version INTEGER NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	updated_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_projects_list ON projects (created_at, id);
CREATE TABLE artifacts (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	run_id VARCHAR(40), 
	kind VARCHAR(40) NOT NULL, 
	filename VARCHAR(200) NOT NULL, 
	mime VARCHAR(120) NOT NULL, 
	storage_key TEXT NOT NULL, 
	content_hash VARCHAR(64) NOT NULL, 
	assumption_version_id VARCHAR(40), 
	review_status VARCHAR(20) NOT NULL, 
	freshness VARCHAR(20) NOT NULL, 
	validation_status VARCHAR(20) NOT NULL, 
	formula_inspection_status VARCHAR(20) NOT NULL, 
	recalculation_status VARCHAR(20) NOT NULL, 
	pdf_preview_status VARCHAR(20) NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_artifacts_project_id ON artifacts (project_id);
CREATE TABLE assumptions (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	family_id VARCHAR(40) NOT NULL, 
	version INTEGER NOT NULL, 
	definition TEXT NOT NULL, 
	unit VARCHAR(40) NOT NULL, 
	rationale TEXT NOT NULL, 
	owner VARCHAR(80) NOT NULL, 
	customer_json JSON NOT NULL, 
	vendor_json JSON NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_assumptions_family ON assumptions (family_id, version);
CREATE INDEX ix_assumptions_project_id ON assumptions (project_id);
CREATE TABLE claims (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	run_id VARCHAR(40), 
	task_id VARCHAR(40), 
	assertion TEXT NOT NULL, 
	provenance_kind VARCHAR(20) NOT NULL, 
	support_status VARCHAR(20) NOT NULL, 
	scope TEXT NOT NULL, 
	units VARCHAR(40) NOT NULL, 
	caveats TEXT NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	presented_as_research BOOLEAN NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_claims_project ON claims (project_id, created_at);
CREATE INDEX ix_claims_run_id ON claims (run_id);
CREATE TABLE decisions (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	run_id VARCHAR(40), 
	title VARCHAR(200) NOT NULL, 
	chosen_path TEXT NOT NULL, 
	reasoning TEXT NOT NULL, 
	actor VARCHAR(80) NOT NULL, 
	fictional BOOLEAN NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_decisions_project_id ON decisions (project_id);
CREATE TABLE findings (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	run_id VARCHAR(40), 
	severity VARCHAR(20) NOT NULL, 
	explanation TEXT NOT NULL, 
	reproduction TEXT NOT NULL, 
	responsible_role VARCHAR(40) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	affected_version VARCHAR(40), 
	resolution TEXT, 
	resolved_by VARCHAR(80), 
	resolved_reason TEXT, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	resolved_at VARCHAR(40), 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_findings_project_id ON findings (project_id);
CREATE TABLE organisations (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	org_type VARCHAR(40) NOT NULL, 
	fictional BOOLEAN NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_organisations_project_id ON organisations (project_id);
CREATE TABLE project_revisions (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	version INTEGER NOT NULL, 
	snapshot_json JSON NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_project_revisions_project_id ON project_revisions (project_id);
CREATE TABLE relationships (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	from_id VARCHAR(40) NOT NULL, 
	to_id VARCHAR(40) NOT NULL, 
	relationship_type VARCHAR(60) NOT NULL, 
	source_id VARCHAR(40), 
	note TEXT NOT NULL, 
	fictional BOOLEAN NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_relationships_project_id ON relationships (project_id);
CREATE TABLE runs (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	parent_run_id VARCHAR(40), 
	mode VARCHAR(20) NOT NULL, 
	workflow VARCHAR(80) NOT NULL, 
	workflow_version VARCHAR(20) NOT NULL, 
	config_hash VARCHAR(64) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	assumption_version_id VARCHAR(40), 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	presented_as_research BOOLEAN NOT NULL, 
	event_seq INTEGER NOT NULL, 
	summary TEXT NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	updated_at VARCHAR(40) NOT NULL, 
	finished_at VARCHAR(40), 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_runs_project ON runs (project_id, created_at);
CREATE INDEX ix_runs_status ON runs (status);
CREATE TABLE signals (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	platform VARCHAR(40) NOT NULL, 
	permalink TEXT NOT NULL, 
	author VARCHAR(200) NOT NULL, 
	classification VARCHAR(40) NOT NULL, 
	independent_origin_id VARCHAR(120) NOT NULL, 
	excerpt TEXT NOT NULL, 
	fictional BOOLEAN NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	payload_json JSON NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_signals_origin ON signals (project_id, independent_origin_id);
CREATE TABLE sources (
	id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	publisher VARCHAR(200) NOT NULL, 
	url TEXT, 
	storage_key TEXT, 
	original_filename VARCHAR(300), 
	content_hash VARCHAR(64) NOT NULL, 
	source_type VARCHAR(40) NOT NULL, 
	access_status VARCHAR(40) NOT NULL, 
	extracted_text TEXT NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	published_at VARCHAR(40), 
	retrieved_at VARCHAR(40), 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_sources_project_id ON sources (project_id);
CREATE INDEX ix_sources_project ON sources (project_id, created_at);
CREATE TABLE artifact_dependencies (
	id VARCHAR(40) NOT NULL, 
	artifact_id VARCHAR(40) NOT NULL, 
	dependency_type VARCHAR(40) NOT NULL, 
	dependency_id VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(artifact_id) REFERENCES artifacts (id)
);
CREATE INDEX ix_artifact_dependencies_artifact_id ON artifact_dependencies (artifact_id);
CREATE TABLE claim_sources (
	id VARCHAR(40) NOT NULL, 
	claim_id VARCHAR(40) NOT NULL, 
	source_id VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (claim_id, source_id), 
	FOREIGN KEY(claim_id) REFERENCES claims (id), 
	FOREIGN KEY(source_id) REFERENCES sources (id)
);
CREATE INDEX ix_claim_sources_claim_id ON claim_sources (claim_id);
CREATE INDEX ix_claim_sources_source_id ON claim_sources (source_id);
CREATE TABLE run_events (
	id VARCHAR(40) NOT NULL, 
	run_id VARCHAR(40) NOT NULL, 
	seq INTEGER NOT NULL, 
	event_type VARCHAR(60) NOT NULL, 
	actor VARCHAR(80) NOT NULL, 
	payload_json JSON NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (run_id, seq), 
	FOREIGN KEY(run_id) REFERENCES runs (id)
);
CREATE INDEX ix_events_seq ON run_events (run_id, seq);
CREATE TABLE tasks (
	id VARCHAR(40) NOT NULL, 
	run_id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	role VARCHAR(40) NOT NULL, 
	skill VARCHAR(80) NOT NULL, 
	skill_version VARCHAR(20) NOT NULL, 
	objective TEXT NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	input_manifest_hash VARCHAR(64) NOT NULL, 
	dependencies_json JSON NOT NULL, 
	allowed_tools_json JSON NOT NULL, 
	limits_json JSON NOT NULL, 
	dispatch_state VARCHAR(32) NOT NULL, 
	data_class VARCHAR(20) NOT NULL, 
	demo_label VARCHAR(40), 
	fictional BOOLEAN NOT NULL, 
	bundle_json JSON NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	updated_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES runs (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
CREATE INDEX ix_tasks_status ON tasks (status);
CREATE INDEX ix_tasks_run ON tasks (run_id, created_at);
CREATE TABLE task_results (
	id VARCHAR(40) NOT NULL, 
	task_id VARCHAR(40) NOT NULL, 
	project_id VARCHAR(40) NOT NULL, 
	run_id VARCHAR(40) NOT NULL, 
	input_manifest_hash VARCHAR(64) NOT NULL, 
	payload_hash VARCHAR(64) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	summary TEXT NOT NULL, 
	payload_json JSON NOT NULL, 
	created_at VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(task_id) REFERENCES tasks (id)
);
CREATE INDEX ix_task_results_task ON task_results (task_id, created_at);
CREATE VIRTUAL TABLE IF NOT EXISTS source_fts USING fts5(source_id UNINDEXED, title, body);
"""


def upgrade() -> None:
    connection = op.get_bind().connection.driver_connection
    connection.executescript(_SQL)


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("DROP TABLE IF EXISTS source_fts")
    for name in (
        "task_results",
        "tasks",
        "run_events",
        "claim_sources",
        "artifact_dependencies",
        "sources",
        "signals",
        "runs",
        "relationships",
        "project_revisions",
        "organisations",
        "findings",
        "decisions",
        "claims",
        "assumptions",
        "artifacts",
        "projects",
        "preferences",
        "jobs",
        "idempotency_keys",
        "app_provider_requests",
    ):
        bind.exec_driver_sql(f"DROP TABLE IF EXISTS {name}")
