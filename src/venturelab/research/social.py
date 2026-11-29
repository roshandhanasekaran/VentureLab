"""Social signals from fixtures, curated imports and gated API payloads.

Live parsers do not promote a post to a first-hand account. Reposts and
identical long excerpts share one origin. Likes and views are not stored as
evidence of demand.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from venturelab.contracts import Signal, Source, SourceChunk
from venturelab.contracts.base import SourceRef
from venturelab.research.dedup import DedupItem, deduplicate
from venturelab.research.identity import canonical_url, fingerprint_text, safe_id, sha256_hex
from venturelab.research.store import ResearchStore, write_blob

_CLASSES = {"first_hand", "second_hand", "promotional", "opinion", "repost"}
_SOURCE_TYPES = {
    "x": "x_post",
    "reddit": "reddit_post",
    "linkedin": "linkedin_post",
    "youtube": "youtube_video",
    "hackernews": "hackernews_story",
    "github": "github_issue",
}


@dataclass(frozen=True)
class ParsedPost:
    platform: str
    post_id: str
    url: str
    author: str | None
    context: str | None
    posted_on: date | None
    excerpt: str
    classification: str = "opinion"
    repost_of: str | None = None


def parse_hackernews(payload: dict) -> tuple[ParsedPost, ...]:
    posts = []
    for hit in _list(payload.get("hits")):
        post_id = _text(hit.get("objectID"))
        url = _text(hit.get("url")) or (f"https://news.ycombinator.com/item?id={post_id}" if post_id else "")
        excerpt = _excerpt(_text(hit.get("story_text")) or _text(hit.get("title")))
        if post_id and url and excerpt:
            posts.append(
                ParsedPost(
                    "hackernews",
                    post_id,
                    url,
                    _text(hit.get("author")),
                    None,
                    _date(hit.get("created_at")),
                    excerpt,
                )
            )
    return tuple(posts)


def parse_github(payload: dict) -> tuple[ParsedPost, ...]:
    posts = []
    for item in _list(payload.get("items")):
        post_id = _text(item.get("number")) or _text(item.get("id"))
        url = _text(item.get("html_url"))
        user = item.get("user") if isinstance(item.get("user"), dict) else {}
        excerpt = _excerpt(_text(item.get("body")) or _text(item.get("title")))
        identity = _github_identity(url, post_id)
        if identity and url and excerpt:
            posts.append(
                ParsedPost(
                    "github",
                    identity,
                    url,
                    _text(user.get("login")),
                    None,
                    _date(item.get("created_at")),
                    excerpt,
                )
            )
    return tuple(posts)


def parse_reddit(payload: dict) -> tuple[ParsedPost, ...]:
    posts = []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    for child in _list(data.get("children")):
        item = child.get("data") if isinstance(child, dict) and isinstance(child.get("data"), dict) else child
        if not isinstance(item, dict):
            continue
        post_id = _text(item.get("id"))
        permalink = _text(item.get("permalink"))
        url = _text(item.get("url"))
        if permalink:
            url = "https://www.reddit.com" + permalink if permalink.startswith("/") else permalink
        excerpt = _excerpt(_text(item.get("selftext")) or _text(item.get("title")))
        context = _text(item.get("subreddit"))
        if post_id and url and excerpt:
            posts.append(
                ParsedPost(
                    "reddit",
                    post_id,
                    url,
                    _text(item.get("author")),
                    f"r/{context}" if context else None,
                    _date(item.get("created_utc")),
                    excerpt,
                )
            )
    return tuple(posts)


def parse_youtube(payload: dict) -> tuple[ParsedPost, ...]:
    posts = []
    for item in _list(payload.get("items")):
        identity = item.get("id") if isinstance(item.get("id"), dict) else {}
        post_id = _text(identity.get("videoId")) or _text(item.get("id"))
        snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
        excerpt = _excerpt(_text(snippet.get("description")) or _text(snippet.get("title")))
        if post_id and excerpt:
            posts.append(
                ParsedPost(
                    "youtube",
                    post_id,
                    f"https://www.youtube.com/watch?v={post_id}",
                    _text(snippet.get("channelTitle")),
                    _text(snippet.get("channelTitle")),
                    _date(snippet.get("publishedAt")),
                    excerpt,
                )
            )
    return tuple(posts)


def parse_x_posts(payload: dict) -> tuple[ParsedPost, ...]:
    """Parse a supplied X result. This is not a verified live x_search schema."""
    posts = []
    for item in _list(payload.get("posts")):
        post_id = _text(item.get("id"))
        url = _text(item.get("url"))
        repost_of = _text(item.get("reposted_from"))
        excerpt = _excerpt(_text(item.get("text")))
        if post_id and url and excerpt:
            posts.append(
                ParsedPost(
                    "x",
                    post_id,
                    url,
                    _text(item.get("author")),
                    None,
                    _date(item.get("created_at")),
                    excerpt,
                    "repost" if repost_of else "opinion",
                    repost_of or None,
                )
            )
    return tuple(posts)


PARSERS = {
    "hackernews": parse_hackernews,
    "github": parse_github,
    "reddit": parse_reddit,
    "youtube": parse_youtube,
    "x": parse_x_posts,
}


def import_curated_post(
    store: ResearchStore,
    data_root: Path,
    *,
    project_id: str,
    platform: str,
    url: str,
    excerpt: str,
    hypothesis: str,
    retrieved_at: datetime,
    author: str | None = None,
    context: str | None = None,
    posted_on: date | None = None,
    classification: str = "opinion",
) -> Signal:
    """Record text the user supplied. This does not fetch the platform."""
    if classification not in _CLASSES:
        raise ValueError("classification must describe the supplied post, not a customer interview")
    post = ParsedPost(
        platform,
        safe_id("post-", url)[-12:],
        url,
        author,
        context,
        posted_on,
        excerpt.strip(),
        classification,
    )
    saved = record_posts(
        store,
        data_root,
        project_id=project_id,
        posts=(post,),
        hypothesis=hypothesis,
        retrieved_at=retrieved_at,
        route="curated",
        fictional=False,
    )
    return saved[0]


def record_posts(
    store: ResearchStore,
    data_root: Path,
    *,
    project_id: str,
    posts: tuple[ParsedPost, ...],
    hypothesis: str,
    retrieved_at: datetime,
    route: str,
    fictional: bool,
    retention_days: int = 5,
) -> tuple[Signal, ...]:
    """Store posts after repost and syndication deduplication."""
    if not hypothesis.strip():
        raise ValueError("a hypothesis is required")
    existing_rows = store.list_signals(project_id)
    existing: list[DedupItem] = []
    for row in existing_rows:
        signal = Signal.model_validate_json(row["payload"])
        existing.append(
            DedupItem(
                f"stored-{row['signal_id']}",
                signal.platform,
                row["post_id"],
                None,
                row["canonical_url"],
                signal.independent_origin_id,
                row["content_fingerprint"],
                signal.classification,
                signal.posted_on,
            )
        )
    fresh: list[DedupItem] = []
    paired: list[tuple[str, ParsedPost]] = []
    for index, post in enumerate(posts):
        if post.classification not in _CLASSES:
            raise ValueError("unknown signal classification")
        excerpt = post.excerpt.strip()
        if not excerpt or "://" not in post.url:
            continue
        canonical = canonical_url(post.url)
        fingerprint = None if post.platform == "github" else fingerprint_text(excerpt)
        origin = store.claim_origin(
            project_id, fingerprint, safe_id("origin-", post.repost_of or fingerprint or canonical)
        )
        key = f"new-{index}"
        if any(row["canonical_url"] == canonical for row in existing_rows) or any(
            item.canonical_url == canonical for item in fresh
        ):
            continue
        fresh.append(
            DedupItem(
                key,
                post.platform,
                post.post_id,
                post.repost_of,
                canonical,
                origin,
                fingerprint,
                "repost" if post.repost_of else post.classification,
                post.posted_on,
            )
        )
        paired.append((key, post))
    assignments = {item.key: item for item in deduplicate([*existing, *fresh]).assignments}
    saved: list[Signal] = []
    for key, post in paired:
        assignment = assignments[key]
        if assignment.duplicate and canonical_url(post.url) in {
            item.canonical_url for item in fresh if item.key != key
        }:
            # Same canonical URL as another post in this batch. Keep one row.
            continue
        signal = _save_post(
            store,
            data_root,
            project_id=project_id,
            post=post,
            assignment_origin=assignment.independent_origin_id,
            classification=assignment.classification,
            hypothesis=hypothesis,
            retrieved_at=retrieved_at,
            route=route,
            fictional=fictional,
            canonical=canonical_url(post.url),
            fingerprint=fingerprint_text(post.excerpt) if post.platform != "github" else None,
            retention_days=retention_days,
        )
        if signal is not None:
            saved.append(signal)
    return tuple(saved)


def _save_post(
    store: ResearchStore,
    data_root: Path,
    *,
    project_id: str,
    post: ParsedPost,
    assignment_origin: str,
    classification: str,
    hypothesis: str,
    retrieved_at: datetime,
    route: str,
    fictional: bool,
    canonical: str,
    fingerprint: str | None,
    retention_days: int = 5,
) -> Signal | None:
    signal_id = safe_id("sig-", f"{post.platform}:{post.post_id}:{canonical}")
    if any(row["signal_id"] == signal_id for row in store.list_signals(project_id)):
        return None
    body = post.excerpt.encode()
    digest = sha256_hex(body)
    storage_key = write_blob(data_root, body)
    access = "partial"
    quality = "partial"
    data_label = "curated_unverified" if route == "curated" else ("fixture" if fictional else "real")
    source_type = (
        "curated_import"
        if route == "curated"
        else ("fixture_signal" if fictional else _SOURCE_TYPES[post.platform])
    )
    source_id = safe_id("src-", f"{route}:{canonical}")
    source = Source(
        schema_version=1,
        project_id=project_id,
        source_id=source_id,
        version=1,
        url=post.url,
        original_file_id=safe_id("blob-", digest),
        publisher=post.platform,
        title=post.excerpt[:120],
        published_on=post.posted_on,
        retrieved_at=retrieved_at,
        content_hash=digest,
        source_type=source_type,
        access_status=access,
        permitted_processing=["local"],
        independent_origin_id=assignment_origin,
        data_label=data_label,
    )
    locator = "excerpt"
    chunk = SourceChunk(
        schema_version=1,
        project_id=project_id,
        chunk_id=safe_id("chk-", f"{source_id}:1:{locator}"),
        source=SourceRef(source_id=source_id, version=1, locator=locator),
        text=post.excerpt,
        extraction_quality=quality,
    )
    stored, _chunks = store.save_capture(
        source,
        (chunk,),
        canonical_url=canonical,
        access_reason="curated, unverified; the platform was not fetched"
        if route == "curated"
        else "supplied excerpt; the original page was not opened",
        media_type="text/plain",
        storage_key=storage_key,
    )
    signal = Signal(
        schema_version=1,
        project_id=project_id,
        signal_id=signal_id,
        version=1,
        platform=post.platform,
        original_url=post.url,
        author_or_organisation=post.author,
        professional_context=post.context,
        posted_on=post.posted_on,
        retrieved_at=retrieved_at,
        excerpt_or_paraphrase=post.excerpt,
        classification=classification,
        independent_origin_id=stored.independent_origin_id,
        hypothesis=hypothesis,
        source=SourceRef(source_id=stored.source_id, version=stored.version, locator=locator),
    )
    store.save_signal(
        signal,
        post_id=post.post_id,
        canonical=canonical,
        fingerprint=fingerprint,
        fictional=fictional,
        route=route,
        expires_at=(retrieved_at + timedelta(days=retention_days)).isoformat(),
        data_label=data_label,
    )
    return signal


def _list(value) -> list[dict]:
    if isinstance(value, dict):
        return [value]
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _github_identity(url: str, fallback: str) -> str:
    # github.com/owner/repo/issues/55 -> owner/repo#55
    host_parts = url.split("/")
    if "github.com" in url and len(host_parts) >= 7:
        owner, repo, kind, number = host_parts[3], host_parts[4], host_parts[5], host_parts[6]
        if kind in {"issues", "pull"} and number:
            return f"{owner}/{repo}#{number}"
    return fallback


def _text(value) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _excerpt(value: str) -> str:
    return value[:500]


def _date(value) -> date | None:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, UTC).date()
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
