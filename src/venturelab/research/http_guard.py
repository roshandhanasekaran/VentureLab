"""Temporary URL check. PR #4 replaces this module.

PROVISIONAL network boundary. Codex Astra owns the trust boundary. See VL-006.

This check does not pin the resolved address, and the caller uses httpx, which
follows HTTP_PROXY and HTTPS_PROXY. PR #4's research/safety.py and
research/http.py are the fetch layer. Do not add another client here.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from venturelab.errors import BlockedUrl

_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.internal",
}


def _ip_is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def assert_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise BlockedUrl(url)
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise BlockedUrl(url)
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        _assert_resolution(host, url)
        return
    if not _ip_is_public(ip):
        raise BlockedUrl(url)


def _assert_resolution(host: str, url: str) -> None:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise BlockedUrl(url) from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not _ip_is_public(ip):
            raise BlockedUrl(url)


def next_hop_is_public(location: str | None) -> None:
    if not location:
        raise BlockedUrl("<missing redirect>")
    assert_public_url(location)
