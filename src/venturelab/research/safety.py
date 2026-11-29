"""Reject local, private and metadata destinations before a connection.

The check covers the URL itself, every redirect and the addresses the name
resolves to. A name that resolves to any non-public address is rejected.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from venturelab.research.errors import DestinationRejected
from venturelab.research.identity import canonical_url

Resolver = Callable[[str], Sequence[str]]

LINKEDIN_BLOCKED_REASON = (
    "LinkedIn is blocked. Approved member or organisation read access is not "
    "available to this connector, and the page was not fetched. Curated import "
    "remains available."
)

_PLATFORM_BLOCKS: tuple[tuple[str, str], ...] = (
    ("linkedin.com", LINKEDIN_BLOCKED_REASON),
    ("lnkd.in", LINKEDIN_BLOCKED_REASON),
    (
        "x.com",
        "X pages are blocked for anonymous fetch. X search is a separate paid tool and was not called.",
    ),
    (
        "twitter.com",
        "X pages are blocked for anonymous fetch. X search is a separate paid tool and was not called.",
    ),
    (
        "reddit.com",
        "Reddit HTML is blocked. Use an approved API credential or a curated import. The page was not fetched.",
    ),
    (
        "youtube.com",
        "YouTube HTML is blocked. Use the Data API adapter. The page was not fetched.",
    ),
    ("youtu.be", "YouTube HTML is blocked. Use the Data API adapter. The page was not fetched."),
)

_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.internal",
}


@dataclass(frozen=True)
class Destination:
    url: str
    scheme: str
    host: str
    port: int
    ip: str
    canonical: str


def blocked_page_reason(url: str) -> str | None:
    """Return a platform block reason without resolving DNS.

    LinkedIn, X, Reddit and YouTube pages are not fetched anonymously. The
    matching adapter or a curated import is the permitted route.
    """
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    return _host_blocked(parts.hostname.lower().rstrip("."))


def _host_blocked(host: str) -> str | None:
    if (
        host in _BLOCKED_HOSTS
        or host.endswith(".local")
        or host.endswith(".internal")
        or host.endswith(".localhost")
    ):
        return "the host is not a public web destination"
    for domain, reason in _PLATFORM_BLOCKS:
        if host == domain or host.endswith("." + domain):
            return reason
    return None


def _ipv4_literal(host: str) -> str | None:
    if host.isdigit():
        number = int(host)
        if 0 <= number <= 0xFFFFFFFF:
            return str(ipaddress.IPv4Address(number))
        raise DestinationRejected(host, "numeric address is outside IPv4")
    labels = host.split(".")
    if len(labels) == 4 and all(label.isascii() and label.isdigit() for label in labels):
        if any(len(label) > 1 and label.startswith("0") for label in labels):
            raise DestinationRejected(host, "ambiguous numeric address")
        try:
            return str(ipaddress.IPv4Address(host))
        except ValueError as exc:
            raise DestinationRejected(host, "invalid numeric address") from exc
    return None


def _literal_ip(host: str) -> str | None:
    if "%" in host:
        raise DestinationRejected(host, "zone identifiers are not permitted")
    dotted = _ipv4_literal(host)
    if dotted is not None:
        return dotted
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def ip_is_public(ip: str) -> bool:
    try:
        parsed = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return bool(parsed.is_global)


def approved_ip(host: str, resolver: Resolver) -> str:
    """Return one public address. Raise before any connection if the name is unsafe."""
    literal = _literal_ip(host)
    candidates = [literal] if literal is not None else list(resolver(host))
    if not candidates:
        raise DestinationRejected(host, "name did not resolve", status="unavailable")
    approved: list[str] = []
    for candidate in candidates:
        if not ip_is_public(candidate):
            raise DestinationRejected(host, "name resolves to a non-public address")
        approved.append(candidate)
    return approved[0]


def socket_resolver(host: str) -> list[str]:
    """Resolve a host with the system resolver. Tests inject their own resolver."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DestinationRejected(host, "name did not resolve", status="unavailable") from exc
    return [info[4][0] for info in infos]


def validate_destination(
    url: str,
    *,
    resolver: Resolver,
    allowed_hosts: frozenset[str] | None = None,
    allow_platform_api: bool = False,
) -> Destination:
    """Validate one absolute http(s) URL, including its resolved address.

    ``allow_platform_api`` is only for a named adapter calling its own API host.
    Ordinary page fetches leave it false so LinkedIn, X, Reddit and YouTube
    pages are not collected as anonymous HTML.
    """
    parts = urlsplit(url.strip())
    displayed = url.strip()
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise DestinationRejected(displayed, "only http and https destinations are permitted")
    if parts.username is not None or parts.password is not None:
        raise DestinationRejected(displayed, "credentials in a URL are not permitted")
    host = parts.hostname.lower().rstrip(".")
    platform = None if allow_platform_api else _host_blocked(host)
    if platform:
        raise DestinationRejected(displayed, platform)
    if (
        allowed_hosts is not None
        and host not in allowed_hosts
        and not any(host == item or host.endswith("." + item) for item in allowed_hosts)
    ):
        raise DestinationRejected(displayed, "host is outside the permitted source list")
    try:
        port = parts.port
    except ValueError as exc:
        raise DestinationRejected(displayed, "invalid port") from exc
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    if not 1 <= port <= 65535:
        raise DestinationRejected(displayed, "invalid port")
    ip = approved_ip(host, resolver)
    return Destination(
        url=displayed,
        scheme=parts.scheme,
        host=host,
        port=port,
        ip=ip,
        canonical=canonical_url(displayed),
    )
