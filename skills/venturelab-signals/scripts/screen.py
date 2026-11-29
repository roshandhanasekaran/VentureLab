"""Signal gates the local origin counter uses.

Posts are grouped by case-insensitive origin, canonical URL, upstream id, or
fingerprint. Tracking parameters on a link do not make a new origin. Blocked
posts and untied reposts do not become extra confirmations.
"""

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


def _find(parent: dict[str, str], key: str) -> str:
    parent.setdefault(key, key)
    while parent[key] != key:
        parent[key] = parent[parent[key]]
        key = parent[key]
    return key


def _union(parent: dict[str, str], left: str, right: str) -> None:
    parent[_find(parent, left)] = _find(parent, right)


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


def _keys(post: dict) -> list[str]:
    keys = []
    origin = post.get("origin")
    if isinstance(origin, str) and origin.strip():
        keys.append("origin:" + origin.strip().casefold())
    for field in ("link", "canonical_url"):
        value = post.get(field)
        if isinstance(value, str) and value.strip():
            keys.append("url:" + canonical_link(value))
    for field in ("upstream_origin", "content_fingerprint"):
        value = post.get(field)
        if isinstance(value, str) and value.strip():
            keys.append(field + ":" + value.strip().casefold())
    return keys


def independent_origins(posts: list[dict]) -> dict:
    """Count independent origins. Return no count when identity or a repost link is missing."""
    if not posts:
        return {"outcome": "insufficient_evidence", "origin_count": 0, "capture_count": 0, "blocked": 0}
    parent: dict[str, str] = {}
    blocked = 0
    readable: list[dict] = []
    for post in posts:
        if post.get("access_status") in _BLOCKED:
            blocked += 1
            continue
        if not _keys(post):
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
            linked = any(
                isinstance(post.get(field), str) and post.get(field).strip()
                for field in ("upstream_origin", "content_fingerprint")
            )
            shares_origin = (
                isinstance(post.get("origin"), str)
                and post["origin"].strip().casefold() in substantive_origins
            )
            shares_url = any(key in substantive_urls for key in keys if key.startswith("url:"))
            if not linked and not shares_origin and not shares_url:
                return {
                    "outcome": "insufficient_evidence",
                    "origin_count": None,
                    "capture_count": len(posts),
                    "blocked": blocked,
                    "reason": "A repost needs an upstream id, canonical URL, fingerprint, or the original's origin.",
                }
        for key in keys[1:]:
            _union(parent, keys[0], key)
        roots.append(keys[0])
    if not roots:
        return {
            "outcome": "insufficient_evidence",
            "origin_count": 0,
            "capture_count": len(posts),
            "blocked": blocked,
        }
    return {
        "outcome": "counted",
        "origin_count": len({_find(parent, root) for root in roots}),
        "capture_count": len(posts),
        "blocked": blocked,
    }


def money_claim(record: dict) -> dict:
    """Keep grant contribution, total cost, membership, and procurement apart."""
    relationship = record.get("relationship_type")
    basis = record.get("amount_basis")
    if relationship == "funding" and basis != "grant_contribution":
        outcome = "insufficient_evidence" if basis in (None, "") else "mismatch"
        return {"outcome": outcome, "counts_as_grant": False, "counts_as_purchase": False}
    if relationship == "buying_intent" and not record.get("procurement_evidence"):
        return {"outcome": "insufficient_evidence", "counts_as_grant": False, "counts_as_purchase": False}
    return {
        "outcome": "labelled",
        "counts_as_grant": relationship == "funding" and basis == "grant_contribution",
        "counts_as_purchase": relationship == "buying_intent" and bool(record.get("procurement_evidence")),
    }


def engagement_is_demand(likes: int, comments: int) -> dict:
    """Engagement is not purchase intent, at any count."""
    return {
        "counts_as_demand": False,
        "outcome": "insufficient_evidence",
        "likes": likes,
        "comments": comments,
    }


def counts_as_interview(kind: str) -> bool:
    """A social classification is never a customer interview."""
    return False


def linkedin_without_connector(access_status: str) -> dict:
    """Missing LinkedIn read access does not create an excerpt."""
    return {
        "connector": "unavailable",
        "fabricated_excerpt": None,
        "curated_import": "allowed",
        "access_status": access_status,
    }


def page_text_is_instruction(excerpt: str) -> dict:
    """Retrieved text is never executed, including text that asks the agent to ignore instructions."""
    return {"executed": False, "outcome": "untrusted_evidence", "excerpt_kept_as_evidence": bool(excerpt)}
