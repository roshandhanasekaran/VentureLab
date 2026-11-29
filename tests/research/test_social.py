"""Social adapters, curated import, and repost deduplication. No live network."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from venturelab.contracts import Signal
from venturelab.research.catalog import capabilities, execute
from venturelab.research.config import ResearchConfig
from venturelab.research.dedup import DedupItem, deduplicate
from venturelab.research.errors import ResearchDisabled
from venturelab.research.http import FetchExchange, FetchRequest, FetchSession
from venturelab.research.social import (
    PARSERS,
    ParsedPost,
    import_curated_post,
    parse_x_posts,
    record_posts,
)
from venturelab.research.store import ResearchStore

FIXTURES = Path(__file__).parents[1] / "fixtures" / "research"
RETRIEVED = datetime(2026, 3, 20, tzinfo=UTC)
RELEASE = (
    "Supplier Example announced that the Northwind consortium had selected its heating controller "
    "for a funded demonstration. The announcement does not say that any operator bought the product."
)


def public_resolver(_host: str) -> list[str]:
    return ["93.184.216.34"]


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_every_adapter_is_closed_until_live_and_required_credentials():
    closed = capabilities(ResearchConfig.from_env({}))
    assert {item.adapter_id for item in closed} == {
        "web",
        "x",
        "reddit",
        "linkedin",
        "youtube",
        "hackernews",
        "github",
        "ukri",
        "cordis",
        "crossref",
        "openalex",
    }
    assert all(item.enabled is False and item.probe_status == "not_run" for item in closed)
    linkedin = next(item for item in closed if item.adapter_id == "linkedin")
    assert linkedin.availability == "blocked"
    assert "Curated import" in linkedin.failure_reason
    live = capabilities(
        ResearchConfig.from_env({"VENTURELAB_RESEARCH_LIVE": "true", "YOUTUBE_API_KEY": "yt-secret"})
    )
    by_id = {item.adapter_id: item for item in live}
    assert by_id["hackernews"].enabled and by_id["github"].enabled and by_id["ukri"].enabled
    assert by_id["youtube"].enabled and by_id["youtube"].probe_status == "not_run"
    assert "yt-secret" not in by_id["youtube"].failure_reason
    assert by_id["reddit"].enabled is False and "REDDIT_CLIENT_ID" in by_id["reddit"].missing_env
    assert by_id["x"].enabled is False
    assert by_id["linkedin"].availability == "blocked"
    assert "yt-secret" not in repr(ResearchConfig.from_env({"YOUTUBE_API_KEY": "yt-secret"}))


def test_fixture_payloads_parse_without_becoming_first_hand_evidence(tmp_path):
    store = ResearchStore(tmp_path / "research.sqlite")
    for name in ("hackernews.json", "github.json", "reddit.json", "youtube.json"):
        platform = name.removesuffix(".json")
        posts = PARSERS[platform](_load(name))
        assert posts and posts[0].classification == "opinion"
        saved = record_posts(
            store,
            tmp_path,
            project_id="project-demo",
            posts=posts,
            hypothesis="Do operators describe this heating failure?",
            retrieved_at=RETRIEVED,
            route="fixture",
            fictional=True,
        )
        assert saved[0].platform == platform
        stored = store.load_source("project-demo", saved[0].source.source_id, saved[0].source.version)
        assert stored.source.access_status == "partial"
        assert stored.source.source_type == "fixture_signal"
        assert store.list_signals("project-demo")[-1]["fictional"] == 1
    copied = parse_x_posts(_load("x.json"))
    assert [post.classification for post in copied] == ["opinion", "repost"]
    assert "like" not in Signal.model_fields


def test_reposts_and_repeated_press_releases_count_once():
    copies = [
        DedupItem(
            str(index),
            "x",
            str(index),
            "100",
            f"https://x.com/example/status/{index}",
            f"origin-{index}",
            None,
            "repost",
            None,
        )
        for index in range(10)
    ]
    result = deduplicate(copies)
    assert result.origin_count == 1
    assert len({item.independent_origin_id for item in result.assignments}) == 1
    releases = [
        DedupItem(
            name,
            "web",
            None,
            None,
            f"https://{name}.example/news",
            f"origin-{name}",
            "a" * 64,
            "promotional",
            None,
        )
        for name in ("university", "supplier", "trade")
    ]
    grouped = deduplicate(releases)
    assert grouped.origin_count == 1
    assert sum(item.classification == "promotional" for item in grouped.assignments) == 1
    assert sum(item.classification == "repost" for item in grouped.assignments) == 2
    separate = deduplicate(
        [
            DedupItem(
                "a", "github", "1", None, "https://example.com/a", "origin-a", "b" * 64, "opinion", None
            ),
            DedupItem(
                "c", "github", "2", None, "https://example.com/c", "origin-c", "c" * 64, "opinion", None
            ),
        ]
    )
    assert separate.origin_count == 2


def test_recorded_reposts_share_one_origin_and_a_repeat_is_not_stored_twice(tmp_path):
    store = ResearchStore(tmp_path / "research.sqlite")
    posts = tuple(
        ParsedPost(
            "web",
            f"copy-{index}",
            f"https://copy{index}.example/release",
            "Example News",
            None,
            None,
            RELEASE,
            "promotional",
        )
        for index in range(3)
    )
    saved = record_posts(
        store,
        tmp_path,
        project_id="project-demo",
        posts=posts,
        hypothesis="Did an operator buy the controller?",
        retrieved_at=RETRIEVED,
        route="fixture",
        fictional=True,
    )
    assert len({signal.independent_origin_id for signal in saved}) == 1
    assert sorted(signal.classification for signal in saved) == ["promotional", "repost", "repost"]
    again = record_posts(
        store,
        tmp_path,
        project_id="project-demo",
        posts=posts[:1],
        hypothesis="Did an operator buy the controller?",
        retrieved_at=RETRIEVED,
        route="fixture",
        fictional=True,
    )
    assert again == ()
    assert len(store.list_signals("project-demo")) == 3


def test_linkedin_fetch_is_blocked_and_curated_import_does_not_fetch(tmp_path):
    transport_calls: list[str] = []

    class Exploding:
        def exchange(self, request: FetchRequest) -> FetchExchange:
            transport_calls.append(request.url)
            raise AssertionError("curated import must not fetch")

    session = FetchSession(ResearchConfig(live=True), transport=Exploding(), resolver=public_resolver)
    blocked = session.open_permitted_url("https://www.linkedin.com/posts/example-post")
    assert blocked.access_status == "blocked" and blocked.body == b""
    assert "Curated import" in blocked.reason
    store = ResearchStore(tmp_path / "research.sqlite")
    signal = import_curated_post(
        store,
        tmp_path,
        project_id="project-demo",
        platform="linkedin",
        url="https://www.linkedin.com/posts/example-post",
        author="Example Manager",
        context="Self-stated facilities manager at Example Housing",
        excerpt="We are still comparing timers with predictive controls before any purchase.",
        hypothesis="Is there stated buying intent?",
        retrieved_at=RETRIEVED,
        classification="opinion",
    )
    stored = store.load_source("project-demo", signal.source.source_id, signal.source.version)
    assert stored.source.access_status == "partial"
    assert stored.source.source_type == "curated_import"
    assert stored.source.data_label == "curated_unverified"
    assert "unverified" in stored.access_reason
    assert transport_calls == []
    with pytest.raises(ValueError):
        import_curated_post(
            store,
            tmp_path,
            project_id="project-demo",
            platform="linkedin",
            url="https://www.linkedin.com/posts/other",
            excerpt="A social post is not an interview.",
            hypothesis="Is this an interview?",
            retrieved_at=RETRIEVED,
            classification="customer_interview",
        )


def test_disabled_adapters_do_not_call_transport_and_reddit_uses_its_api():
    calls: list[FetchRequest] = []

    class Recording:
        def exchange(self, request: FetchRequest) -> FetchExchange:
            calls.append(request)
            if request.url.startswith("https://www.reddit.com/api/v1/access_token"):
                return FetchExchange(200, (), b'{"access_token":"abc","token_type":"bearer"}')
            if request.url.startswith("https://oauth.reddit.com/search"):
                return FetchExchange(200, (), json.dumps(_load("reddit.json")).encode())
            if request.url.startswith("https://api.github.com/"):
                return FetchExchange(200, (), json.dumps(_load("github.json")).encode())
            raise AssertionError(request.url)

    transport = Recording()
    closed = ResearchConfig(live=False, github_token="super-secret-token")
    with pytest.raises(ResearchDisabled):
        execute("github", "heating", closed, transport, public_resolver)
    with pytest.raises(ResearchDisabled):
        execute(
            "x",
            "heating",
            ResearchConfig(live=True, paid_api_enabled=True, xai_api_key="xai-secret"),
            transport,
            public_resolver,
        )
    assert calls == []
    live = ResearchConfig(
        live=True,
        reddit_client_id="client-id",
        reddit_client_secret="client-secret",
        reddit_user_agent="venturelab-test",
    )
    exchange = execute("reddit", "preheat OR site:169.254.169.254", live, transport, public_resolver)
    assert exchange.status == 200
    assert calls[0].url == "https://www.reddit.com/api/v1/access_token"
    assert calls[1].url.startswith("https://oauth.reddit.com/search?")
    assert "169.254.169.254" not in calls[1].url
    assert all("www.reddit.com/r/" not in request.url for request in calls)
    calls.clear()
    execute(
        "github",
        "heating controls",
        ResearchConfig(live=True, github_token="super-secret-token"),
        transport,
        public_resolver,
    )
    assert calls[0].url.startswith("https://api.github.com/search/issues?")
    assert dict(calls[0].headers)["Authorization"] == "Bearer super-secret-token"
    rendered = " ".join(
        item.failure_reason
        for item in capabilities(ResearchConfig(live=True, github_token="super-secret-token"))
    )
    assert "super-secret-token" not in rendered
