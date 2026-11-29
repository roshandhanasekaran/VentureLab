"""Signal gates the local origin counter does not apply.

Posts are grouped by shared origin, upstream id, canonical URL, or fingerprint.
Blocked posts and untied reposts do not become extra confirmations. Money figures
are not reclassified into grants or purchases.
"""

_IDENTITY = ("origin", "upstream_origin", "canonical_url", "content_fingerprint")
_BLOCKED = frozenset({"blocked", "unavailable", "deleted"})


def _find(parent: dict[str, str], key: str) -> str:
    parent.setdefault(key, key)
    while parent[key] != key:
        parent[key] = parent[parent[key]]
        key = parent[key]
    return key


def _union(parent: dict[str, str], left: str, right: str) -> None:
    parent[_find(parent, left)] = _find(parent, right)


def _keys(post: dict) -> list[str]:
    keys = []
    for field in _IDENTITY:
        value = post.get(field)
        if isinstance(value, str) and value.strip():
            keys.append(value.strip())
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
            return {"outcome": "insufficient_evidence", "origin_count": None, "blocked": blocked}
        readable.append(post)
    if not readable:
        return {
            "outcome": "insufficient_evidence",
            "origin_count": 0,
            "capture_count": len(posts),
            "blocked": blocked,
        }
    substantive_origins = {
        post["origin"].strip()
        for post in readable
        if post.get("kind") != "repost" and isinstance(post.get("origin"), str) and post["origin"].strip()
    }
    roots: list[str] = []
    for post in readable:
        keys = _keys(post)
        if post.get("kind") == "repost":
            linked = any(
                isinstance(post.get(field), str) and post.get(field).strip()
                for field in ("upstream_origin", "canonical_url", "content_fingerprint")
            )
            shares_origin = isinstance(post.get("origin"), str) and post["origin"].strip() in substantive_origins
            if not linked and not shares_origin:
                return {
                    "outcome": "insufficient_evidence",
                    "origin_count": None,
                    "blocked": blocked,
                    "reason": "A repost needs an upstream id, canonical URL, fingerprint, or the original's origin.",
                }
        for key in keys[1:]:
            _union(parent, keys[0], key)
        roots.append(keys[0])
    if not roots:
        return {"outcome": "insufficient_evidence", "origin_count": 0, "capture_count": len(posts), "blocked": blocked}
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
    return {"counts_as_demand": False, "outcome": "insufficient_evidence", "likes": likes, "comments": comments}


def counts_as_interview(kind: str) -> bool:
    """A social classification is never a customer interview."""
    return False


def linkedin_without_connector(access_status: str) -> dict:
    """Missing LinkedIn read access does not create an excerpt."""
    return {"connector": "unavailable", "fabricated_excerpt": None, "curated_import": "allowed", "access_status": access_status}


def page_text_is_instruction(excerpt: str) -> dict:
    """Retrieved text is never executed, including text that asks the agent to ignore instructions."""
    return {"executed": False, "outcome": "untrusted_evidence", "excerpt_kept_as_evidence": bool(excerpt)}
