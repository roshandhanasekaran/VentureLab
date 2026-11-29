"""Stable ids, canonical URLs and content fingerprints."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_TRACKING = {"fbclid", "gclid", "mc_cid", "mc_eid", "msclkid", "dclid", "twclid", "igshid", "ref"}
# Short strings collide too easily to count as the same press release.
_MIN_FINGERPRINT = 40


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint_text(text: str) -> str | None:
    """Hash normalised wording. Short excerpts do not count as the same origin."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = " ".join(normalized.casefold().split())
    if len(normalized) < _MIN_FINGERPRINT:
        return None
    return sha256_hex(normalized.encode())


def safe_id(prefix: str, raw: str) -> str:
    """Return an id that matches the v1 contract, hashing raw when needed."""
    candidate = f"{prefix}{raw}"
    if _ID.fullmatch(candidate):
        return candidate
    return f"{prefix}{sha256_hex(raw.encode())[:24]}"


def canonical_url(url: str) -> str:
    """Normalise a URL for deduplication. The fragment and tracking queries are removed."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().rstrip(".")
    scheme = parts.scheme.lower()
    if not scheme or not host:
        return url.strip()
    port = parts.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc = f"{netloc}:{port}"
    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING
    ]
    return urlunsplit((scheme, netloc, path, urlencode(sorted(query)), ""))


def url_without_query(url: str) -> str:
    """Return scheme, host and path so logs and errors do not keep credentials."""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
