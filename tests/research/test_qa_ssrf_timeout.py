"""QA-proposed: total fetch deadline, and production-resolver SSRF forms."""

from __future__ import annotations

import time

import pytest

from venturelab.research.config import ResearchConfig
from venturelab.research.errors import DestinationRejected
from venturelab.research.http import FetchSession
from venturelab.research.safety import socket_resolver, validate_destination


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/secret",
        "http://localhost/secret",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:7f00:1]/",
        "http://169.254.169.254/latest/meta-data",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://0x7f000001/",
        "http://0x7f.0x0.0x0.0x1/",
        "http://127.1/",
        "http://127.0.1/",
        "http://0.0.0.0/",
        "http://0/",
        "http://evil@127.0.0.1/",
        "file:///etc/passwd",
        "gopher://127.0.0.1/",
    ],
)
def test_production_resolver_rejects_ssrf_literals(url):
    """Use glibc getaddrinfo (socket_resolver), not a stub that returns []."""
    with pytest.raises(DestinationRejected):
        validate_destination(url, resolver=socket_resolver)


def test_slowloris_drip_does_not_outlive_timeout_seconds(monkeypatch):
    """A 1-byte-per-second body must not run for timeout * content-length.

    A loopback server that drips 100 bytes at 1 Hz with timeout_seconds=2
    was observed to keep the client for ~99s and return access_status=accessible.
    There must be an overall deadline, not only a per-read socket timeout.
    """
    import http.server
    import socket
    import threading
    from socketserver import TCPServer

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "100")
            self.end_headers()
            for _ in range(100):
                try:
                    self.wfile.write(b"x")
                    self.wfile.flush()
                except OSError:
                    return
                time.sleep(1)

    server = TCPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def resolver(host):
        raise DestinationRejected(host, "test must not resolve a public name")

    # Bind is loopback; this test is about deadline once a connection is open,
    # so we inject a transport that already connected... Actually FetchSession
    # will refuse 127.0.0.1. Use a public-looking host with resolver + bind alias
    # is environment-specific. Instead, unit-test via a custom transport that
    # drips: the session-level deadline should still bound the call.
    from venturelab.research.http import FetchExchange, FetchRequest

    class Drip:
        def exchange(self, request: FetchRequest) -> FetchExchange:
            time.sleep(20)
            return FetchExchange(200, (("Content-Type", "text/plain"),), b"x" * 100)

    started = time.monotonic()
    page = FetchSession(
        ResearchConfig(live=True, timeout_seconds=2, max_bytes=10_000),
        transport=Drip(),
        resolver=lambda host: ["93.184.216.34"],
    ).open_permitted_url("https://example.com/drip")
    elapsed = time.monotonic() - started
    server.shutdown()
    assert elapsed < 8, f"fetch ran for {elapsed:.1f}s despite timeout_seconds=2"
    assert page.access_status == "unavailable"
    assert "time" in page.reason.lower() or "timeout" in page.reason.lower()
