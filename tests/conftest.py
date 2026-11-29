"""API fixtures. Paid APIs stay off and the worker does not run in the background."""

from __future__ import annotations

import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from venturelab.api.app import create_app
from venturelab.settings import Settings

ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture
def settings(tmp_path, monkeypatch) -> Settings:
    # Exercise the portable draft path in ordinary API tests. The Office acceptance
    # test restores the real converter and checks downloaded files through the API.
    monkeypatch.setattr(
        "venturelab.artifacts.office.converter_capability", lambda: {"libreoffice_binary": None}
    )
    monkeypatch.delenv("VENTURELAB_PAID_API_ENABLED", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    data = tmp_path / "data"
    return Settings(
        _env_file=None,
        data_root=str(data),
        app_db=str(data / "venturelab.sqlite"),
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
    with TestClient(application, base_url="http://127.0.0.1") as test_client:
        opened = test_client.get("/api/session", headers={"Origin": ORIGIN})
        assert opened.status_code == 200
        test_client.headers.update({"Origin": ORIGIN})
        yield test_client


def _network_block():
    path = Path(__file__).resolve().parent / "network_block.py"
    spec = importlib.util.spec_from_file_location("venturelab_test_network_block", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("network block helper is missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def block_network(monkeypatch):
    """Refuse socket connections, including direct connect and create_connection."""
    _network_block().install_network_block(monkeypatch)
