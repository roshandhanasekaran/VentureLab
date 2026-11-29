"""Astra's ledger and the dashboard schema can share one SQLite file."""

from __future__ import annotations

import hashlib
import sqlite3

import pytest

from venturelab.providers.ledger import BudgetDenied, CostLedger, RequestBound, RequestIntent
from venturelab.settings import Settings
from venturelab.storage.db import make_engine, session_factory, upgrade_database
from venturelab.storage.orm import ProviderRequestRow
from venturelab.util import utcnow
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
        settings = _settings(path)
        _open_both(path, settings, app_first=app_first)
        connection = sqlite3.connect(path)
        connection.execute("SELECT month, reserved_ticks FROM provider_requests")
        connection.execute("SELECT intent_hash, dispatch_state FROM app_provider_requests")
        connection.execute("SELECT run_id FROM wf_runs")
        connection.close()
        ledger = CostLedger(path)
        ledger.summary(month="2026-11")
        intent = RequestIntent(
            f"intent-{app_first}",
            "project",
            "run",
            "task",
            "operation",
            "fixture-model",
            hashlib.sha256(b"fixture request").hexdigest(),
            RequestBound(2, 5, 2, 2),
        )
        with pytest.raises(BudgetDenied, match="disabled"):
            ledger.reserve(intent)
        session = session_factory(make_engine(settings))()
        session.add(
            ProviderRequestRow(
                id=f"preq-{app_first}",
                task_id=None,
                run_id=None,
                provider="import",
                model="",
                intent_hash="a" * 64,
                dispatch_state="imported",
                reserved_usd=None,
                actual_usd=None,
                cost_state="unmetered",
                created_at=utcnow(),
            )
        )
        session.commit()
        stored = session.get(ProviderRequestRow, f"preq-{app_first}")
        assert stored is not None
        assert stored.intent_hash == "a" * 64
        session.close()


def test_old_provider_requests_table_without_month_does_not_block_the_ledger(tmp_path) -> None:
    path = tmp_path / "old.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE provider_requests (id TEXT PRIMARY KEY, note TEXT)")
    connection.execute("INSERT INTO provider_requests (id, note) VALUES ('old', 'dashboard usage')")
    connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
    connection.execute("INSERT INTO alembic_version (version_num) VALUES ('0003')")
    connection.commit()
    connection.close()
    settings = _settings(path)
    upgrade_database(settings)
    summary = CostLedger(path).summary(month="2026-11")
    assert summary["known_ticks"] == 0
    kept = sqlite3.connect(path).execute("SELECT note FROM dashboard_provider_requests_legacy").fetchone()
    assert kept[0] == "dashboard usage"
    ledger = sqlite3.connect(path).execute("SELECT month FROM provider_requests").fetchall()
    assert ledger == []
