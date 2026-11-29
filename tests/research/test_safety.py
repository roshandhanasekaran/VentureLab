"""Destination checks for the research fetcher."""

from __future__ import annotations

import pytest

from venturelab.research.config import ResearchConfig
from venturelab.research.errors import DestinationRejected
from venturelab.research.identity import canonical_url, fingerprint_text
from venturelab.research.safety import validate_destination

PUBLIC = {"example.com": ["93.184.216.34"], "cdn.example.com": ["93.184.216.34"]}


def resolve(mapping):
    def resolver(host):
        if host not in mapping:
            raise DestinationRejected(host, "name did not resolve", status="unavailable")
        return mapping[host]

    return resolver


def test_public_https_destination_is_accepted():
    destination = validate_destination("https://example.com/report", resolver=resolve(PUBLIC))
    assert destination.ip == "93.184.216.34"
    assert destination.canonical == "https://example.com/report"


def test_private_literal_and_metadata_addresses_are_rejected():
    for url in (
        "http://127.0.0.1/secret",
        "http://10.1.2.3/",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://2130706433/",
        "http://127.000.000.001/",
        "http://localhost/admin",
        "http://metadata.google.internal/",
        "file:///etc/passwd",
        "https://user:secret@example.com/report",
    ):
        with pytest.raises(DestinationRejected):
            validate_destination(url, resolver=resolve(PUBLIC))


def test_name_that_resolves_to_a_private_address_is_rejected():
    with pytest.raises(DestinationRejected, match="non-public"):
        validate_destination(
            "https://evil.example/report",
            resolver=resolve({"evil.example": ["93.184.216.34", "10.0.0.8"]}),
        )


def test_unresolved_name_is_unavailable_and_platform_pages_are_blocked():
    missing = validate_destination
    with pytest.raises(DestinationRejected) as unresolved:
        missing("https://missing.example/", resolver=resolve({}))
    assert unresolved.value.status == "unavailable"
    with pytest.raises(DestinationRejected) as linkedin:
        missing("https://www.linkedin.com/posts/example", resolver=resolve({}))
    assert "Curated import" in linkedin.value.reason
    assert linkedin.value.status == "blocked"


def test_allowlist_and_canonical_fingerprint_rules():
    with pytest.raises(DestinationRejected, match="permitted source"):
        validate_destination(
            "https://other.example/",
            resolver=resolve({"other.example": ["93.184.216.34"]}),
            allowed_hosts=frozenset({"example.com"}),
        )
    assert (
        canonical_url("https://example.com/a/?utm_source=x&b=2&a=1#frag") == "https://example.com/a?a=1&b=2"
    )
    assert fingerprint_text("short") is None
    assert fingerprint_text("  Same   Release  " + "x" * 30) == fingerprint_text("same release " + "x" * 30)


def test_config_defaults_are_closed_and_secrets_are_not_in_repr():
    config = ResearchConfig.from_env({})
    assert config.live is False
    assert config.paid_api_enabled is False
    assert config.max_pages == 15
    loaded = ResearchConfig.from_env(
        {
            "VENTURELAB_RESEARCH_LIVE": "true",
            "GITHUB_TOKEN": "super-secret-token",
            "VENTURELAB_MAX_SOURCE_PAGES_PER_TASK": "4",
        }
    )
    assert loaded.live is True
    assert loaded.max_pages == 4
    assert "super-secret-token" not in repr(loaded)
    with pytest.raises(ValueError):
        ResearchConfig.from_env({"VENTURELAB_MAX_RESPONSE_BYTES": "0"})


def test_only_a_configured_loopback_search_host_is_trusted():
    def loopback(host):
        return ["127.0.0.1"]

    accepted = validate_destination(
        "http://127.0.0.1:8088/search",
        resolver=loopback,
        allow_ports=frozenset({8088}),
        trusted_hosts=frozenset({"127.0.0.1"}),
    )
    assert accepted.ip == "127.0.0.1"
    with pytest.raises(DestinationRejected):
        validate_destination(
            "http://127.0.0.1:8088/search",
            resolver=loopback,
            allow_ports=frozenset({8088}),
        )
    with pytest.raises(DestinationRejected):
        validate_destination(
            "http://10.0.0.5/search",
            resolver=lambda host: ["10.0.0.5"],
            trusted_hosts=frozenset({"10.0.0.5"}),
        )
