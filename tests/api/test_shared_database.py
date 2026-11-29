"""Astra's ledger and the dashboard schema can share one SQLite file."""

from __future__ import annotations

import sqlite3

from venturelab.providers.ledger import CostLedger
from venturelab.settings import Settings
from venturelab.storage.db import upgrade_database
from venturelab.workflow.engine import Workflow


def _settings(path) -> Settings:
    return Settings(
        _env_file=None,
        app_db=str(path),
        data_root=str(path.parent),
        session_secret_file=str(path.parent / "session.secret"),
        embedded_worker=False,
    )


def _open_both(path, settings: Settings, *, app_first: bool) -> None:
    def app() -> None:
        upgrade_database(settings)

    def core() -> None:
        CostLedger(path)
        Workflow(path)

    if app_first:
        app()
        core()
    else:
        core()
        app()


def test_app_schema_and_core_schema_share_one_file_in_both_orders(tmp_path) -> None:
    for app_first in (True, False):
        path = tmp_path / ("app-first.sqlite" if app_first else "core-first.sqlite")
        _open_both(path, _settings(path), app_first=app_first)
        connection = sqlite3.connect(path)
        connection.execute("SELECT month FROM provider_requests")
        connection.execute("SELECT id FROM app_provider_requests")
        connection.execute("SELECT run_id FROM wf_runs")
        connection.close()
        CostLedger(path).summary(month="2026-11")
