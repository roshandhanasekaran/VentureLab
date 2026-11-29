"""Fetch limits, redirect checks and platform blocks. No live network."""

from __future__ import annotations

import socket

import pytest

from venturelab.research.config import ResearchConfig
from venturelab.research.errors import DestinationRejected, ResearchDisabled
from venturelab.research.http import (
    FetchExchange,
    FetchRequest,
    FetchSession,
    GuardedHTTPSConnection,
    UrllibTransport,
)


class FakeTransport:
    def __init__(self) -> None:
        self.routes: dict[str, FetchExchange] = {}
        self.calls: list[str] = []

    def exchange(self, request: FetchRequest) -> FetchExchange:
        self.calls.append(request.url)
        if request.url not in self.routes:
            raise AssertionError(request.url)
        return self.routes[request.url]


def session(transport: FakeTransport, **config) -> FetchSession:
    return FetchSession(
        ResearchConfig(live=True, **config),
        transport=transport,
        resolver=lambda host: ["93.184.216.34"] if host.endswith("example.com") else [],
    )


def test_live_flag_blocks_ordinary_fetches_and_linkedin_stays_blocked():
    transport = FakeTransport()
    closed = FetchSession(
        ResearchConfig(live=False), transport=transport, resolver=lambda host: ["93.184.216.34"]
    )
    with pytest.raises(ResearchDisabled, match="VENTURELAB_RESEARCH_LIVE"):
        closed.open_permitted_url("https://example.com/report")
    blocked = closed.open_permitted_url("https://www.linkedin.com/posts/example")
    assert blocked.access_status == "blocked"
    assert blocked.body == b""
    assert "Curated import" in blocked.reason
    assert transport.calls == []


def test_redirect_to_a_local_address_is_not_followed():
    transport = FakeTransport()
    transport.routes["https://example.com/start"] = FetchExchange(
        302, (("Location", "http://127.0.0.1/secret"),), b"go"
    )
    page = session(transport).open_permitted_url("https://example.com/start")
    assert page.access_status == "blocked"
    assert "non-public" in page.reason
    assert transport.calls == ["https://example.com/start"]


def test_public_redirect_is_followed_within_the_limit():
    transport = FakeTransport()
    transport.routes["https://example.com/start"] = FetchExchange(302, (("Location", "/report"),), b"")
    transport.routes["https://example.com/report"] = FetchExchange(
        200, (("Content-Type", "text/html; charset=utf-8"),), b"<p>Site A reported lower heating demand.</p>"
    )
    page = session(transport, max_redirects=2).open_permitted_url("https://example.com/start")
    assert page.access_status == "accessible"
    assert page.final_url == "https://example.com/report"
    assert b"lower heating demand" in page.body
    assert transport.calls == ["https://example.com/start", "https://example.com/report"]


def test_redirect_limit_page_limit_and_private_dns_make_no_extra_request():
    transport = FakeTransport()
    transport.routes["https://example.com/loop"] = FetchExchange(302, (("Location", "/loop"),), b"")
    limited = session(transport, max_redirects=0).open_permitted_url("https://example.com/loop")
    assert limited.access_status == "blocked"
    assert limited.reason == "redirect limit reached"
    assert transport.calls == ["https://example.com/loop"]

    transport.calls.clear()
    transport.routes["https://example.com/one"] = FetchExchange(200, (), b"one")
    bounded = session(transport, max_pages=1)
    assert bounded.open_permitted_url("https://example.com/one").access_status == "accessible"
    stopped = bounded.open_permitted_url("https://example.com/one")
    assert stopped.access_status == "unavailable"
    assert stopped.reason == "page limit reached"
    assert transport.calls == ["https://example.com/one"]

    transport.calls.clear()
    private = FetchSession(
        ResearchConfig(live=True),
        transport=transport,
        resolver=lambda host: ["10.0.0.8"],
    )
    denied = private.open_permitted_url("https://evil.example/report")
    assert denied.access_status == "blocked"
    assert transport.calls == []


def test_metadata_url_and_unobserved_link_are_rejected():
    transport = FakeTransport()
    page = session(transport).open_permitted_url("http://169.254.169.254/latest/meta-data")
    assert page.access_status == "blocked"
    assert transport.calls == []
    missed = session(transport).open_observed_link(
        "https://example.com/report",
        ["https://example.com/method"],
        "http://169.254.169.254/latest/meta-data",
        depth=1,
    )
    assert missed.reason == "link was not observed on the fetched page"
    assert transport.calls == []


def test_login_status_discards_the_body_and_truncation_is_partial():
    transport = FakeTransport()
    transport.routes["https://example.com/login"] = FetchExchange(403, (), b"<p>secret wall</p>")
    transport.routes["https://example.com/big"] = FetchExchange(
        200, (("Content-Type", "text/plain"),), b"abcdef"
    )
    client = session(transport, max_bytes=4)
    denied = client.open_permitted_url("https://example.com/login")
    assert denied.access_status == "blocked" and denied.body == b""
    partial = client.open_permitted_url("https://example.com/big")
    assert partial.access_status == "partial" and partial.body == b"abcd"
    transport.routes["https://example.com/bin"] = FetchExchange(
        200, (("Content-Type", "application/octet-stream"),), b"\x7fELF"
    )
    dropped = client.download_permitted_document("https://example.com/bin")
    assert dropped.access_status == "unavailable" and dropped.body == b""


def test_search_requires_a_question_and_reports_a_missing_provider():
    transport = FakeTransport()
    client = session(transport)
    with pytest.raises(ValueError):
        client.search_public_web("  ", ["https://example.com"])
    empty = client.search_public_web("Where is the original report?", [])
    assert "no web-search provider" in empty.gaps[0]
    assert transport.calls == []
    with pytest.raises(ResearchDisabled):
        FetchSession(ResearchConfig(live=False)).search_public_web("Where?", ["https://example.com"])


def test_guarded_connection_uses_only_the_approved_address(monkeypatch):
    seen: list[tuple] = []

    def fake_create(address, timeout=None, source_address=None):
        seen.append(address)
        raise TimeoutError("stop before tls")

    monkeypatch.setattr(socket, "create_connection", fake_create)
    connection = GuardedHTTPSConnection(
        "example.com", 443, timeout=1, resolver=lambda host: ["93.184.216.34"]
    )
    with pytest.raises(TimeoutError):
        connection.connect()
    assert seen == [("93.184.216.34", 443)]
    seen.clear()
    refused = GuardedHTTPSConnection("evil.example", 443, timeout=1, resolver=lambda host: ["127.0.0.1"])
    with pytest.raises(DestinationRejected):
        refused.connect()
    assert seen == []


def test_urllib_transport_returns_redirects_and_has_no_proxy_handler():
    class FakeResponse:
        status = 302
        headers = {"Location": "http://127.0.0.1/secret"}

        def read(self, _n=-1):
            return b""

        def close(self):
            return None

        def getcode(self):
            return 302

    class FakeOpener:
        def open(self, request, timeout=None):
            self.request = request
            self.timeout = timeout
            return FakeResponse()

    transport = UrllibTransport(timeout=3, max_bytes=20, resolver=lambda host: ["93.184.216.34"])
    opener = FakeOpener()
    transport._opener = lambda: opener
    exchange = transport.exchange(FetchRequest("GET", "https://example.com/start"))
    assert exchange.status == 302
    assert exchange.headers[0][1] == "http://127.0.0.1/secret"
    assert opener.timeout == 3
    real = UrllibTransport(timeout=1, max_bytes=20, resolver=lambda host: ["93.184.216.34"])._opener()
    assert all(handler.__class__.__name__ != "ProxyHandler" for handler in real.handlers)
