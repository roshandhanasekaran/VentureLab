"""Permitted web fetch. Redirects are checked again before they are followed.

The client does not use environment proxies, cookies or browser automation.
Returned bytes stay data: nothing in a page is executed or followed unless the
caller asks to open a link that was actually present.
"""

from __future__ import annotations

import http.client
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol
from urllib.parse import urljoin

from venturelab.research.config import ResearchConfig
from venturelab.research.errors import DestinationRejected, ResearchDisabled
from venturelab.research.identity import canonical_url
from venturelab.research.safety import (
    Resolver,
    blocked_page_reason,
    connect_ip,
    socket_resolver,
    validate_destination,
)

USER_AGENT = "VentureLabResearch/0.1 (+https://github.com/roshandhanasekaran/VentureLab)"
_REDIRECTS = {301, 302, 303, 307, 308}
_ACCEPT = "text/html,application/pdf,text/plain,application/json;q=0.5"


@dataclass(frozen=True)
class FetchRequest:
    method: str
    url: str
    headers: tuple[tuple[str, str], ...] = ()
    body: bytes = b""


@dataclass(frozen=True)
class FetchExchange:
    status: int
    headers: tuple[tuple[str, str], ...] = ()
    body: bytes = b""
    truncated: bool = False


class Transport(Protocol):
    def exchange(self, request: FetchRequest) -> FetchExchange:
        """Perform one request and do not follow redirects."""


@dataclass(frozen=True)
class FetchedPage:
    requested_url: str
    final_url: str | None
    status_code: int | None
    body: bytes
    content_type: str
    access_status: Literal["accessible", "partial", "blocked", "unavailable"]
    reason: str
    hops: tuple[str, ...]
    truncated: bool = False
    depth: int = 0


@dataclass(frozen=True)
class DiscoveryResult:
    question: str
    pages: tuple[FetchedPage, ...]
    gaps: tuple[str, ...]


def _read_limited(response, max_bytes: int) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    remaining = max_bytes + 1
    while remaining > 0:
        block = response.read(min(65536, remaining))
        if not block:
            break
        chunks.append(block)
        remaining -= len(block)
    body = b"".join(chunks)
    if len(body) > max_bytes:
        return body[:max_bytes], True
    return body, False


def _header_items(headers) -> tuple[tuple[str, str], ...]:
    return tuple((str(key), str(value)) for key, value in headers.items())


def _header(headers: Sequence[tuple[str, str]], name: str) -> str | None:
    for key, value in headers:
        if key.lower() == name.lower():
            return value
    return None


class GuardedHTTPConnection(http.client.HTTPConnection):
    """Connect to an address that was checked, and send the original Host header."""

    def __init__(
        self,
        host,
        port=None,
        timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
        *,
        resolver: Resolver,
        trusted_hosts: frozenset[str] = frozenset(),
        **kwargs,
    ):
        super().__init__(host, port, timeout, **kwargs)
        self._resolver = resolver
        self._trusted_hosts = trusted_hosts

    def connect(self) -> None:
        if self._tunnel_host:
            raise DestinationRejected(self.host, "proxy tunnels are not used")
        ip = connect_ip(self.host, self._resolver, self._trusted_hosts)
        checked = ip

        def create(address, timeout, source_address=None):
            return socket.create_connection((checked, address[1]), timeout, source_address)

        self._create_connection = create
        super().connect()


class GuardedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(
        self,
        host,
        port=None,
        timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
        *,
        resolver: Resolver,
        trusted_hosts: frozenset[str] = frozenset(),
        **kwargs,
    ):
        super().__init__(host, port, timeout=timeout, **kwargs)
        self._resolver = resolver
        self._trusted_hosts = trusted_hosts

    def connect(self) -> None:
        if self._tunnel_host:
            raise DestinationRejected(self.host, "proxy tunnels are not used")
        ip = connect_ip(self.host, self._resolver, self._trusted_hosts)
        checked = ip

        def create(address, timeout, source_address=None):
            return socket.create_connection((checked, address[1]), timeout, source_address)

        self._create_connection = create
        http.client.HTTPConnection.connect(self)
        server_hostname = self._tunnel_host or self.host
        self.sock = self._context.wrap_socket(self.sock, server_hostname=server_hostname)


class _GuardedHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, resolver: Resolver, trusted_hosts: frozenset[str]) -> None:
        super().__init__()
        self._resolver = resolver
        self._trusted_hosts = trusted_hosts

    def http_open(self, req):
        resolver = self._resolver
        trusted = self._trusted_hosts
        return self.do_open(
            lambda host, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, **kwargs: GuardedHTTPConnection(
                host, timeout=timeout, resolver=resolver, trusted_hosts=trusted, **kwargs
            ),
            req,
        )


class _GuardedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, resolver: Resolver, trusted_hosts: frozenset[str]) -> None:
        super().__init__()
        self._resolver = resolver
        self._trusted_hosts = trusted_hosts

    def https_open(self, req):
        resolver = self._resolver
        trusted = self._trusted_hosts
        return self.do_open(
            lambda host, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, **kwargs: GuardedHTTPSConnection(
                host, timeout=timeout, resolver=resolver, trusted_hosts=trusted, **kwargs
            ),
            req,
        )


class UrllibTransport:
    """Stdlib transport. It does not follow redirects and it does not use proxies."""

    def __init__(
        self,
        *,
        timeout: float,
        max_bytes: int,
        resolver: Resolver | None = None,
        trusted_hosts: frozenset[str] = frozenset(),
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.resolver = resolver or socket_resolver
        self.trusted_hosts = trusted_hosts

    def _opener(self) -> urllib.request.OpenerDirector:
        opener = urllib.request.OpenerDirector()
        opener.addheaders = []
        opener.add_handler(_GuardedHTTPHandler(self.resolver, self.trusted_hosts))
        opener.add_handler(_GuardedHTTPSHandler(self.resolver, self.trusted_hosts))
        return opener

    def exchange(self, request: FetchRequest) -> FetchExchange:
        if request.method not in {"GET", "POST"}:
            raise ValueError("only GET and POST are available to research adapters")
        urllib_request = urllib.request.Request(
            request.url,
            data=request.body or None,
            headers=dict(request.headers),
            method=request.method,
        )
        try:
            response = self._opener().open(urllib_request, timeout=self.timeout)
        except urllib.error.URLError as exc:
            raise OSError("request failed") from exc
        try:
            body, truncated = _read_limited(response, self.max_bytes)
            status = int(getattr(response, "status", 0) or response.getcode())
            headers = _header_items(response.headers)
        finally:
            response.close()
        return FetchExchange(status, headers, body, truncated)


class PageBudget:
    """Shared page cap so several sessions in one run cannot each open the full allowance."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.opened = 0

    def allow(self) -> bool:
        if self.opened >= self.limit:
            return False
        self.opened += 1
        return True


def _closed(url: str, status: str, reason: str, hops: tuple[str, ...], *, depth: int = 0) -> FetchedPage:
    access = status if status in {"blocked", "unavailable", "partial"} else "blocked"
    return FetchedPage(url, None, None, b"", "", access, reason, hops, False, depth)


class FetchSession:
    """Open a bounded number of permitted URLs for one task."""

    def __init__(
        self,
        config: ResearchConfig,
        *,
        transport: Transport | None = None,
        resolver: Resolver | None = None,
        allowed_hosts: frozenset[str] | None = None,
    ) -> None:
        self.config = config
        self.resolver = resolver or socket_resolver
        self.allowed_hosts = allowed_hosts
        self.transport = transport
        self.budget = PageBudget(min(config.max_pages, config.max_run_pages))
        self._depth_by_url: dict[str, int] = {}

    @property
    def page_limit(self) -> int:
        return self.budget.limit

    @property
    def opened(self) -> int:
        return self.budget.opened

    def share_budget(self, budget: PageBudget) -> None:
        self.budget = budget

    def _request_headers(self) -> tuple[tuple[str, str], ...]:
        return (("User-Agent", USER_AGENT), ("Accept", _ACCEPT))

    def _transport(self) -> Transport:
        if self.transport is None:
            self.transport = UrllibTransport(
                timeout=self.config.timeout_seconds,
                max_bytes=self.config.max_bytes,
                resolver=self.resolver,
            )
        return self.transport

    def open_permitted_url(self, url: str, *, depth: int = 0) -> FetchedPage:
        """Fetch one seed URL. ``depth`` from the caller is ignored; seeds start at zero."""
        del depth
        return self._open(url, depth=0)

    def _open(self, url: str, *, depth: int) -> FetchedPage:
        """Fetch one URL, or record why it was not fetched."""
        try:
            blocked = blocked_page_reason(url)
        except (ValueError, UnicodeError):
            return _closed(url, "blocked", "destination was rejected", (url,), depth=depth)
        if blocked:
            return _closed(url, "blocked", blocked, (url,), depth=depth)
        if not self.config.live:
            raise ResearchDisabled("web", "VENTURELAB_RESEARCH_LIVE is false")
        if depth > self.config.max_depth:
            return _closed(url, "unavailable", "link depth limit reached", (url,), depth=depth)
        current = url.strip()
        hops: list[str] = []
        followed = 0
        while True:
            try:
                destination = validate_destination(
                    current, resolver=self.resolver, allowed_hosts=self.allowed_hosts
                )
            except DestinationRejected as exc:
                access = exc.status if exc.status in {"blocked", "unavailable"} else "blocked"
                return _closed(url, access, exc.reason, tuple([*hops, current]), depth=depth)
            except (ValueError, UnicodeError, http.client.HTTPException):
                return _closed(
                    url, "blocked", "destination was rejected", tuple([*hops, current]), depth=depth
                )
            if not self.budget.allow():
                return _closed(url, "unavailable", "page limit reached", tuple([*hops, current]), depth=depth)
            hops.append(destination.url)
            outcome = self._exchange(FetchRequest("GET", destination.url, self._request_headers()))
            if isinstance(outcome, FetchedPage):
                return outcome
            if not isinstance(outcome, FetchExchange):
                reason = "request timed out" if outcome == "timeout" else "request failed"
                access = "unavailable"
                if isinstance(outcome, DestinationRejected):
                    access = outcome.status if outcome.status in {"blocked", "unavailable"} else "blocked"
                    reason = outcome.reason
                return _closed(url, access, reason, tuple(hops), depth=depth)
            exchange = outcome
            if exchange.status in _REDIRECTS:
                followed += 1
                location = _header(exchange.headers, "location")
                if not location:
                    return _closed(url, "blocked", "redirect had no destination", tuple(hops), depth=depth)
                if followed > self.config.max_redirects:
                    return _closed(url, "blocked", "redirect limit reached", tuple(hops), depth=depth)
                try:
                    current = urljoin(destination.url, location.strip())
                except (ValueError, UnicodeError):
                    return _closed(url, "blocked", "destination was rejected", tuple(hops), depth=depth)
                continue
            page = _interpret(url, destination.url, exchange, tuple(hops), self.config.max_bytes, depth)
            self._depth_by_url[canonical_url(page.final_url or url)] = depth
            return page

    def _exchange(self, request: FetchRequest) -> FetchExchange | FetchedPage | DestinationRejected | str:
        """Run one request under the overall deadline. A slow body cannot reset it."""
        holder: dict[str, object] = {}

        def run() -> None:
            try:
                holder["value"] = self._transport().exchange(request)
            except DestinationRejected as exc:
                holder["rejected"] = exc
            except (
                TimeoutError,
                OSError,
                ValueError,
                UnicodeError,
                http.client.HTTPException,
                urllib.error.HTTPError,
            ):
                holder["failed"] = True

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(self.config.timeout_seconds)
        if thread.is_alive():
            return "timeout"
        if "rejected" in holder:
            rejected = holder["rejected"]
            return rejected if isinstance(rejected, DestinationRejected) else "failed"
        if "value" in holder and isinstance(holder["value"], FetchExchange):
            return holder["value"]
        return "failed"

    def open_observed_link(
        self, parent_url: str, observed_hrefs: Sequence[str], href: str, *, depth: int = 0
    ) -> FetchedPage:
        """Open a link present on the parent. Caller-supplied depth is not used."""
        del depth
        try:
            absolute = urljoin(parent_url, href)
            observed = {urljoin(parent_url, item) for item in observed_hrefs}
        except (ValueError, UnicodeError):
            return _closed(href, "blocked", "destination was rejected", ())
        if absolute not in observed:
            return _closed(href, "blocked", "link was not observed on the fetched page", ())
        parent_depth = self._depth_by_url.get(canonical_url(parent_url), 0)
        return self._open(absolute, depth=parent_depth + 1)

    def search_public_web(self, question: str, seeds: Sequence[str]) -> DiscoveryResult:
        """Open permitted seeds. There is no separate web-search provider."""
        if not question.strip():
            raise ValueError("a research question is required")
        if not self.config.live:
            raise ResearchDisabled("web", "VENTURELAB_RESEARCH_LIVE is false")
        if not seeds:
            return DiscoveryResult(
                question.strip(),
                (),
                ("No permitted seed URL was supplied, and no web-search provider is configured.",),
            )
        pages = tuple(self.open_permitted_url(seed) for seed in seeds)
        return DiscoveryResult(question.strip(), pages, ())

    def download_permitted_document(self, url: str) -> FetchedPage:
        """Fetch a document and drop unexpected executable or binary types."""
        page = self.open_permitted_url(url)
        if page.access_status not in {"accessible", "partial"} or not page.body:
            return page
        media = page.content_type.split(";", 1)[0].strip().lower()
        allowed = media in {
            "text/html",
            "application/xhtml+xml",
            "text/plain",
            "application/pdf",
            "application/json",
        }
        sniffed = page.body.startswith(b"%PDF") or page.body.lstrip().startswith(b"<")
        if allowed or sniffed:
            return page
        return FetchedPage(
            page.requested_url,
            page.final_url,
            page.status_code,
            b"",
            page.content_type,
            "unavailable",
            "unexpected file type was not stored",
            page.hops,
            page.truncated,
        )


def _interpret(
    requested: str,
    final: str,
    exchange: FetchExchange,
    hops: tuple[str, ...],
    max_bytes: int,
    depth: int,
) -> FetchedPage:
    content_type = _header(exchange.headers, "content-type") or ""
    encoding = (_header(exchange.headers, "content-encoding") or "").lower()
    if any(token in encoding for token in ("gzip", "deflate", "br")):
        return FetchedPage(
            requested,
            final,
            exchange.status,
            b"",
            content_type,
            "unavailable",
            "compressed body was not requested",
            hops,
            False,
            depth,
        )
    truncated = exchange.truncated or len(exchange.body) > max_bytes
    body = exchange.body[:max_bytes]
    status = exchange.status
    if status in {401, 403}:
        return FetchedPage(
            requested, final, status, b"", content_type, "blocked", f"HTTP {status}", hops, False, depth
        )
    if status == 429:
        return FetchedPage(
            requested, final, status, b"", content_type, "unavailable", "rate limited", hops, False, depth
        )
    if status in {404, 410}:
        return FetchedPage(
            requested, final, status, b"", content_type, "unavailable", f"HTTP {status}", hops, False, depth
        )
    if status not in {200, 203}:
        return FetchedPage(
            requested, final, status, b"", content_type, "unavailable", f"HTTP {status}", hops, False, depth
        )
    if truncated:
        return FetchedPage(
            requested,
            final,
            status,
            body,
            content_type,
            "partial",
            "response truncated at the size limit",
            hops,
            True,
            depth,
        )
    if not body:
        return FetchedPage(
            requested, final, status, b"", content_type, "partial", "empty response", hops, False, depth
        )
    return FetchedPage(
        requested, final, status, body, content_type, "accessible", "fetched", hops, False, depth
    )
