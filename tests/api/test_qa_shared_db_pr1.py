"""Shared-database and migration-chain guards for parallel PRs (QA proposal)."""

from __future__ import annotations

import re
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient

from venturelab.api.app import create_app
from venturelab.workflow.engine import Workflow

MIGRATIONS = Path(__file__).resolve().parents[2] / "src/venturelab/storage/migrations"


def _script() -> ScriptDirectory:
    config = Config(str(MIGRATIONS / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS))
    return ScriptDirectory.from_config(config)


def test_migration_chain_has_exactly_one_head() -> None:
    # Two PRs that each add a revision on the same parent produce two heads and
    # `upgrade head` then fails at app startup.
    assert len(_script().get_heads()) == 1, _script().get_heads()


def test_migrations_do_not_build_schema_from_the_live_orm() -> None:
    # Base.metadata.create_all inside a revision creates the *current* models.
    # A later column added to an existing table is never migrated onto an existing DB.
    offenders = [
        path.name
        for path in (MIGRATIONS / "versions").glob("*.py")
        if re.search(r"metadata\.create_all", path.read_text())
    ]
    assert offenders == [], offenders


def test_dashboard_run_and_core_workflow_agree_on_one_run_id(settings) -> None:
    origin = {"Origin": "http://127.0.0.1:5173"}
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        client.get("/api/session", headers=origin)
        client.headers.update(origin)
        seeded = client.post("/api/demo/seed").json()
        dashboard = client.get(f"/api/runs/{seeded['run_id']}").json()
    core = Workflow(settings.app_db).snapshot(seeded["run_id"])
    assert core["status"] == dashboard["status"], (core["status"], dashboard["status"])
