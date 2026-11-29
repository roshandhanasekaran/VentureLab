"""Trusted origin grouping for social posts. Not loaded from a skill bundle."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_BLOCKED = frozenset({"blocked", "unavailable", "deleted"})
_TRACKING = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
        "igshid",
        "ref",
        "ref_src",
        "_ga",
    }
)
_PURCHASE_DOCUMENTS = frozenset({"purchase_order", "paid_invoice", "paid_pilot_contract"})
_INTENT_ONLY = frozenset({"invitation_to_tender", "tender", "rfp", "invitation"})


def canonical_link(link: str) -> str:
    """Drop tracking parameters and ignore case in the scheme, host, and path."""
    parts = urlsplit(link.strip())
    if not parts.scheme and not parts.netloc:
        return " ".join(link.strip().casefold().split())
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.casefold() not in _TRACKING
    ]
    query.sort()
    path = parts.path.casefold()
    if path != "/":
        path = path.rstrip("/")
    return urlunsplit((parts.scheme.casefold(), parts.netloc.casefold(), path, urlencode(query), ""))


def _find(parent: dict[str, str], key: str) -> str:
    parent.setdefault(key, key)
    while parent[key] != key:
        parent[key] = parent[parent[key]]
        key = parent[key]
    return key


def _union(parent: dict[str, str], left: str, right: str) -> None:
    parent[_find(parent, left)] = _find(parent, right)


def _url_key(post: dict) -> str | None:
    for field in ("link", "canonical_url"):
        value = post.get(field)
        if isinstance(value, str) and value.strip():
            return "url:" + canonical_link(value)
    return None


def _keys(post: dict) -> list[str]:
    keys = []
    origin = post.get("origin")
    if isinstance(origin, str) and origin.strip():
        keys.append("origin:" + origin.strip().casefold())
    upstream = post.get("upstream_origin")
    if isinstance(upstream, str) and upstream.strip():
        keys.append("upstream:" + upstream.strip().casefold())
    fingerprint = post.get("content_fingerprint")
    if isinstance(fingerprint, str) and fingerprint.strip():
        keys.append("fingerprint:" + fingerprint.strip().casefold())
    if post.get("kind") != "repost":
        url = _url_key(post)
        if url:
            keys.append(url)
    return keys


def independent_origins(posts: list[dict]) -> dict:
    """Count origins. Reposts with no upstream identity stay unresolved, not extra origins."""
    if not posts:
        return {"outcome": "insufficient_evidence", "origin_count": 0, "capture_count": 0, "blocked": 0}
    parent: dict[str, str] = {}
    blocked = 0
    readable: list[dict] = []
    for post in posts:
        if post.get("access_status") in _BLOCKED:
            blocked += 1
            continue
        if not _keys(post) and post.get("kind") != "repost":
            return {
                "outcome": "insufficient_evidence",
                "origin_count": None,
                "capture_count": len(posts),
                "blocked": blocked,
            }
        readable.append(post)
    if not readable:
        return {
            "outcome": "insufficient_evidence",
            "origin_count": 0,
            "capture_count": len(posts),
            "blocked": blocked,
        }
    if all(post.get("kind") == "repost" for post in readable) and not any(
        isinstance(post.get("upstream_origin"), str) and post["upstream_origin"].strip() for post in readable
    ):
        return {
            "outcome": "insufficient_evidence",
            "origin_count": None,
            "capture_count": len(posts),
            "blocked": blocked,
            "reason": "Reposts have no upstream identity. Wrapper URLs are not separate origins.",
        }
    substantive_origins = {
        post["origin"].strip().casefold()
        for post in readable
        if post.get("kind") != "repost" and isinstance(post.get("origin"), str) and post["origin"].strip()
    }
    substantive_urls = {
        key
        for post in readable
        if post.get("kind") != "repost"
        for key in _keys(post)
        if key.startswith("url:")
    }
    roots: list[str] = []
    for post in readable:
        keys = _keys(post)
        if post.get("kind") == "repost":
            linked = isinstance(post.get("upstream_origin"), str) and bool(post["upstream_origin"].strip())
            linked = linked or (
                isinstance(post.get("content_fingerprint"), str) and bool(post["content_fingerprint"].strip())
            )
            shares_origin = (
                isinstance(post.get("origin"), str)
                and post["origin"].strip().casefold() in substantive_origins
            )
            shares_url = _url_key(post) in substantive_urls
            if not linked and not shares_origin and not shares_url:
                return {
                    "outcome": "insufficient_evidence",
                    "origin_count": None,
                    "capture_count": len(posts),
                    "blocked": blocked,
                    "reason": "A repost needs an upstream id, the original's origin, or the original URL.",
                }
            if shares_url:
                url = _url_key(post)
                if url and keys:
                    _union(parent, keys[0], url)
        if not keys:
            return {
                "outcome": "insufficient_evidence",
                "origin_count": None,
                "capture_count": len(posts),
                "blocked": blocked,
            }
        for key in keys[1:]:
            _union(parent, keys[0], key)
        roots.append(keys[0])
    return {
        "outcome": "counted",
        "origin_count": len({_find(parent, root) for root in roots}),
        "capture_count": len(posts),
        "blocked": blocked,
    }


def purchase_is_completed(record: dict) -> bool:
    """An invitation or buying intent is not a purchase."""
    kind = str(record.get("procurement_kind") or record.get("document_kind") or "").casefold()
    if kind in _INTENT_ONLY:
        return False
    return record.get("procurement_evidence") in _PURCHASE_DOCUMENTS
