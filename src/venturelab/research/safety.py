"""Reject local, private and metadata destinations before a connection.

The check covers the URL itself, every redirect and the addresses the name
resolves to. A name that resolves to any non-public address is rejected.
"""

from __future__ import annotations

import ipaddress
import socket
import unicodedata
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
    ("linkedin.cn", LINKEDIN_BLOCKED_REASON),
    ("licdn.com", LINKEDIN_BLOCKED_REASON),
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


def normalize_host(host: str) -> str:
    """Fold IDN, full-width characters and the ideographic full stop before policy checks."""
    text = host.replace("\u3002", ".").replace("\uff0e", ".")
    text = unicodedata.normalize("NFKC", text).strip().lower().rstrip(".")
    if not text:
        raise DestinationRejected(host, "host name is empty")
    try:
        return text.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise DestinationRejected(host, "host name is not valid") from exc


def blocked_page_reason(url: str) -> str | None:
    """Return a platform block reason without resolving DNS.

    LinkedIn, X, Reddit and YouTube pages are not fetched anonymously. The
    matching adapter or a curated import is the permitted route.
    """
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    try:
        host = normalize_host(parts.hostname)
    except DestinationRejected:
        return "host name is not valid"
    return _host_blocked(host)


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
    hexed = _hex_ipv4(host)
    if hexed is not None:
        return hexed
    short = _short_ipv4(host)
    if short is not None:
        return short
    dotted = _ipv4_literal(host)
    if dotted is not None:
        return dotted
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def _hex_ipv4(host: str) -> str | None:
    labels = host.split(".")
    if len(labels) == 1 and labels[0].lower().startswith("0x"):
        try:
            number = int(labels[0], 16)
        except ValueError:
            return None
        if 0 <= number <= 0xFFFFFFFF:
            return str(ipaddress.IPv4Address(number))
    if len(labels) == 4 and all(label.lower().startswith("0x") for label in labels):
        try:
            parts = [int(label, 16) for label in labels]
        except ValueError:
            return None
        if all(0 <= part <= 255 for part in parts):
            return ".".join(str(part) for part in parts)
    return None


def _short_ipv4(host: str) -> str | None:
    labels = host.split(".")
    if len(labels) not in {2, 3} or not all(label.isdigit() for label in labels):
        return None
    numbers = [int(label) for label in labels]
    if len(numbers) == 2 and numbers[0] <= 255 and numbers[1] <= 0xFFFFFF:
        return str(ipaddress.IPv4Address((numbers[0] << 24) | numbers[1]))
    if len(numbers) == 3 and numbers[0] <= 255 and numbers[1] <= 255 and numbers[2] <= 0xFFFF:
        return str(ipaddress.IPv4Address((numbers[0] << 24) | (numbers[1] << 16) | numbers[2]))
    return None


def ip_is_public(ip: str) -> bool:
    try:
        parsed = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(parsed, ipaddress.IPv6Address):
        mapped = parsed.ipv4_mapped
        if mapped is not None:
            parsed = mapped
        elif parsed in ipaddress.ip_network("64:ff9b::/96"):
            parsed = ipaddress.IPv4Address(int(parsed) & 0xFFFFFFFF)
        elif parsed.packed[:12] == b"\x00" * 12:
            parsed = ipaddress.IPv4Address(parsed.packed[12:])
    if parsed.is_multicast or parsed.is_unspecified or parsed.is_loopback or parsed.is_link_local:
        return False
    if parsed.is_private or parsed.is_reserved:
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


def connect_ip(host: str, resolver: Resolver, trusted_hosts: frozenset[str] | None = None) -> str:
    """Return a public address, or loopback for one configured local search host."""
    trusted = {normalize_host(item) for item in trusted_hosts} if trusted_hosts else set()
    if normalize_host(host) in trusted:
        addresses = [item for item in resolver(host) if item]
        if addresses:
            try:
                parsed = ipaddress.ip_address(addresses[0])
            except ValueError:
                parsed = None
            if parsed is not None and parsed.is_loopback:
                return addresses[0]
    return approved_ip(host, resolver)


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
    api_hosts: frozenset[str] | None = None,
    allow_ports: frozenset[int] | None = None,
    trusted_hosts: frozenset[str] | None = None,
) -> Destination:
    """Validate one absolute http(s) URL, including its resolved address.

    ``api_hosts`` skips the anonymous-page block only for those exact hosts.
    A global bypass is not available. Ordinary fetches use ports 80 and 443.
    """
    parts = urlsplit(url.strip())
    displayed = url.strip()
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise DestinationRejected(displayed, "only http and https destinations are permitted")
    if parts.username is not None or parts.password is not None:
        raise DestinationRejected(displayed, "credentials in a URL are not permitted")
    host = normalize_host(parts.hostname)
    permitted_api = {normalize_host(item) for item in api_hosts} if api_hosts else set()
    if host not in permitted_api:
        platform = _host_blocked(host)
        if platform:
            raise DestinationRejected(displayed, platform)
    if allowed_hosts is not None:
        allowed = {normalize_host(item) for item in allowed_hosts}
        if host not in allowed and not any(host == item or host.endswith("." + item) for item in allowed):
            raise DestinationRejected(displayed, "host is outside the permitted source list")
    try:
        port = parts.port
    except ValueError as exc:
        raise DestinationRejected(displayed, "invalid port") from exc
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    permitted_ports = allow_ports or frozenset({80, 443})
    if port not in permitted_ports:
        raise DestinationRejected(displayed, "only ports 80 and 443 are permitted")
    ip = connect_ip(host, resolver, trusted_hosts)
    return Destination(
        url=displayed,
        scheme=parts.scheme,
        host=host,
        port=port,
        ip=ip,
        canonical=canonical_url(displayed),
    )
