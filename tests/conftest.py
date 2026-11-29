"""API fixtures. Paid APIs stay off and the worker does not run in the background."""

from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from venturelab.api.app import create_app
from venturelab.settings import Settings

ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture
def settings(tmp_path, monkeypatch) -> Settings:
    monkeypatch.delenv("VENTURELAB_PAID_API_ENABLED", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    data = tmp_path / "data"
    return Settings(
        _env_file=None,
        data_root=str(data),
        app_db=str(data / "venturelab.sqlite"),
        checkpoint_db=str(data / "checkpoints.sqlite"),
        session_secret_file=str(data / "session.secret"),
        embedded_worker=False,
        paid_api_enabled=False,
        api_run_budget_usd=Decimal("0"),
        api_month_budget_usd=Decimal("0"),
        research_live=False,
        bind_host="127.0.0.1",
        fixture_mode=False,
        allow_non_loopback=False,
        xai_api_key="",
        grok_routine_webhook_secret="",
    )


@pytest.fixture
def client(settings: Settings):
    application = create_app(settings)
    with TestClient(application) as test_client:
        opened = test_client.get("/api/session", headers={"Origin": ORIGIN})
        assert opened.status_code == 200
        test_client.headers.update({"Origin": ORIGIN})
        yield test_client
