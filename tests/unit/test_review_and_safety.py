"""Evidence rules, URL blocking, adapter gates and default safety settings."""

from decimal import Decimal

import pytest

from venturelab.appkit.rules import (
    grant_used_as_total_cost,
    independent_origin_count,
    reject_if_fixture_presented_as_research,
    reject_interview_classification,
    scope_date_mismatch,
)
from venturelab.errors import AdapterDisabled, BlockedUrl, FixtureResearchRejected
from venturelab.research.adapters import ADAPTERS, all_capabilities
from venturelab.research.http_guard import assert_public_url
from venturelab.settings import Settings


def test_defaults_are_zero_paid_and_loopback() -> None:
    settings = Settings(_env_file=None)
    assert settings.paid_api_enabled is False
    assert settings.api_run_budget_usd == Decimal("0")
    assert settings.api_month_budget_usd == Decimal("0")
    assert settings.bind_host == "127.0.0.1"
    assert settings.research_live is False
    settings.assert_safe_bind()


def test_non_loopback_bind_is_refused() -> None:
    settings = Settings(_env_file=None, bind_host="0.0.0.0")
    with pytest.raises(ValueError):
        settings.assert_safe_bind()


def test_fixture_cannot_be_supported_research() -> None:
    with pytest.raises(FixtureResearchRejected):
        reject_if_fixture_presented_as_research(
            data_class="fixture",
            fictional=True,
            support_status="supported",
            presented_as_research=False,
        )


def test_private_urls_are_blocked() -> None:
    for url in (
        "http://127.0.0.1/latest",
        "http://169.254.169.254/latest/meta-data",
        "http://10.1.2.3/secret",
        "http://localhost/admin",
        "file:///etc/passwd",
    ):
        with pytest.raises(BlockedUrl):
            assert_public_url(url)


def test_reposts_count_as_one_origin() -> None:
    assert independent_origin_count(["origin-a", "origin-a", "origin-a"]) == 1


def test_complaint_is_not_an_interview() -> None:
    with pytest.raises(Exception) as caught:
        reject_interview_classification("customer_interview")
    assert "customer interview" in str(caught.value).lower()


def test_grant_is_not_total_cost() -> None:
    assert grant_used_as_total_cost("total_project_cost", "grant_contribution")
    assert scope_date_mismatch(2019, 2024)


def test_adapters_are_disabled_without_credentials() -> None:
    settings = Settings(_env_file=None, research_live=False, paid_api_enabled=False)
    capabilities = all_capabilities(settings)
    assert {item["id"] for item in capabilities} >= {
        "x",
        "reddit",
        "linkedin",
        "youtube",
        "hackernews",
        "github",
        "ukri",
        "cordis",
        "crossref",
        "openalex",
        "web",
    }
    assert all(item["enabled"] is False for item in capabilities)
    assert all(item["fixture_available"] is True for item in capabilities)
    for adapter in ADAPTERS:
        with pytest.raises(AdapterDisabled):
            adapter.live_search(settings, "building controls", project_id="disabled-project", fictional=False)
        signal = adapter.fixture_signals("building controls")[0]
        assert signal["data_class"] == "fixture"
        assert signal["fictional"] is True
        assert signal["presented_as_research"] is False


def test_redirect_to_local_network_is_blocked(monkeypatch) -> None:
    def fake_resolution(_host, _port, *args, **kwargs):
        return [(None, None, None, None, ("127.0.0.1", 0))]

    monkeypatch.setattr("venturelab.research.http_guard.socket.getaddrinfo", fake_resolution)
    with pytest.raises(BlockedUrl):
        assert_public_url("https://example.test/page")
