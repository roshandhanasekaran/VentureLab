"""Workflow-owned SQLite schema, independently versioned in a shared database."""

import sqlite3

SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS wf_runs(
    run_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, seed TEXT NOT NULL,
    mode TEXT NOT NULL, max_parallel INTEGER NOT NULL, max_reviews INTEGER NOT NULL,
    control TEXT NOT NULL DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS wf_tasks(
    task_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES wf_runs,
    stage TEXT NOT NULL, round INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
    input_hash TEXT, token TEXT, owner TEXT, expires REAL, attempts INTEGER NOT NULL DEFAULT 0,
    question TEXT, answer TEXT, dispatch_id TEXT UNIQUE, replaced_by TEXT REFERENCES wf_tasks,
    UNIQUE(run_id,stage,round)
);
CREATE INDEX IF NOT EXISTS wf_tasks_queue ON wf_tasks(run_id,status);
CREATE TABLE IF NOT EXISTS wf_edges(
    child TEXT NOT NULL REFERENCES wf_tasks, parent TEXT NOT NULL REFERENCES wf_tasks,
    PRIMARY KEY(child,parent)
);
CREATE TABLE IF NOT EXISTS wf_results(
    task_id TEXT PRIMARY KEY REFERENCES wf_tasks, digest TEXT NOT NULL,
    body TEXT NOT NULL, decision TEXT, producer_token TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wf_events(
    run_id TEXT NOT NULL REFERENCES wf_runs, seq INTEGER NOT NULL, at REAL NOT NULL,
    kind TEXT NOT NULL, task_id TEXT, actor TEXT NOT NULL, PRIMARY KEY(run_id,seq)
);
"""


def initialize(db: sqlite3.Connection) -> None:
    """Install v4, preserving existing graphs and legacy time-based leases."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS wf_version(version INTEGER PRIMARY KEY)")
        versions = [row[0] for row in db.execute("SELECT version FROM wf_version")]
        if versions == [4]:
            return
        if versions not in ([], [1], [2], [3]):
            raise ValueError("unsupported workflow database version")
        for statement in SCHEMA_V2.strip().split(";"):
            if statement.strip():
                db.execute(statement)
        if versions == [1]:
            # Early v1 workspaces can contain tasks completed before producer
            # tokens and event actors were recorded. Preserve what was observed.
            if "actor" not in {row[1] for row in db.execute("PRAGMA table_info(wf_events)")}:
                db.execute("ALTER TABLE wf_events ADD COLUMN actor TEXT NOT NULL DEFAULT 'unknown'")
            if "producer_token" not in {row[1] for row in db.execute("PRAGMA table_info(wf_results)")}:
                db.execute("ALTER TABLE wf_results ADD COLUMN producer_token TEXT")
                db.execute("""UPDATE wf_results SET producer_token=(
                    SELECT dispatch_id FROM wf_tasks WHERE wf_tasks.task_id=wf_results.task_id)""")
            if "replaced_by" not in {row[1] for row in db.execute("PRAGMA table_info(wf_tasks)")}:
                db.execute("ALTER TABLE wf_tasks ADD COLUMN replaced_by TEXT REFERENCES wf_tasks(task_id)")
        if "profile" not in {row[1] for row in db.execute("PRAGMA table_info(wf_runs)")}:
            db.execute("ALTER TABLE wf_runs ADD COLUMN profile TEXT NOT NULL DEFAULT 'core-v1'")
        if "local_owner" not in {row[1] for row in db.execute("PRAGMA table_info(wf_tasks)")}:
            db.execute("ALTER TABLE wf_tasks ADD COLUMN local_owner TEXT")
        if versions:
            db.execute("UPDATE wf_version SET version=4")
        else:
            db.execute("INSERT INTO wf_version VALUES(4)")
