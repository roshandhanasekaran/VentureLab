"""Offline search merge and the Jev decision table. No network and no API key."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from venturelab.research.config import ResearchConfig
from venturelab.research.http import FetchExchange, FetchRequest
from venturelab.research.retention import purge_expired_social
from venturelab.research.scoring import (
    decide,
    jev_enabled,
    score_offline,
    score_with_transport,
    system_one_request,
)
from venturelab.research.searching import (
    SearchHit,
    merge_hits,
    parse_provider_payload,
    provider_status,
    search,
)
from venturelab.research.social import ParsedPost, record_posts
from venturelab.research.store import ResearchStore

EXCERPT = "Heating demand fell at the January pilot site according to the operator note. "


def test_merge_dedupes_and_records_every_provider():
    merged = merge_hits(
        [
            SearchHit(
                "hackernews", "https://news.example.com/release?utm_source=hn", "Heating release", "one", 2
            ),
            SearchHit("jina_search", "https://news.example.com/release", "Heating release", "one", 1),
            SearchHit("openalex", "https://doi.org/10.1000/example", "A paper", "two", 1),
        ]
    )
    assert merged[0].url == "https://news.example.com/release"
    assert merged[0].providers == ("hackernews", "jina_search")
    assert merged[0].merged_rank == 1
    assert {item.url for item in merged} == {
        "https://news.example.com/release",
        "https://doi.org/10.1000/example",
    }


def test_free_providers_need_the_live_flag_and_keyed_ones_need_a_budget():
    closed = {item.provider_id: item for item in provider_status(ResearchConfig.from_env({}))}
    assert closed["hackernews"].enabled is False
    assert closed["jina_search"].free is True
    live = {
        item.provider_id: item
        for item in provider_status(ResearchConfig.from_env({"VENTURELAB_RESEARCH_LIVE": "true"}))
    }
    assert live["hackernews"].enabled and live["jina_reader"].enabled and live["searxng"].enabled
    assert live["jina_search"].enabled is False
    assert live["brave"].enabled is False
    paid = provider_status(
        ResearchConfig.from_env(
            {
                "VENTURELAB_RESEARCH_LIVE": "true",
                "VENTURELAB_PAID_API_ENABLED": "true",
                "VENTURELAB_SEARCH_RUN_BUDGET_USD": "1",
                "BRAVE_API_KEY": "brave-secret",
            }
        )
    )
    brave = next(item for item in paid if item.provider_id == "brave")
    assert brave.enabled is True
    assert "brave-secret" not in brave.failure_reason
    assert "brave-secret" not in repr(ResearchConfig.from_env({"BRAVE_API_KEY": "brave-secret"}))


def test_offline_truth_table_never_marks_support_and_jev_request_matches_the_schema():
    relevant = score_offline(
        task="heating demand",
        passage="The heating demand fell at the pilot site.",
        url="https://gtr.ukri.org/projects?ref=EX/1",
        providers=("ukri", "openalex"),
    )
    assert relevant.relevance == "relevant"
    assert relevant.source_type == "official_record"
    assert relevant.support_status == "unreviewed"
    assert relevant.prescreen == "candidate"
    assert relevant.providers_to_query == ("ukri", "openalex")
    copy = score_offline(
        task="heating demand",
        passage=EXCERPT,
        url="https://news.example.com/a",
        other_passage=EXCERPT,
    )
    assert copy.repost == "yes"
    assert copy.prescreen == "not_enough"
    assert copy.support_status == "unreviewed"
    missing = score_offline(
        task="heating demand", passage="A note about shipping routes.", url="https://example.com/x"
    )
    assert missing.relevance == "irrelevant"
    config = ResearchConfig.from_env(
        {
            "VENTURELAB_RESEARCH_LIVE": "true",
            "VENTURELAB_PAID_API_ENABLED": "true",
            "VENTURELAB_DECISION_SCORER": "jev",
            "VENTURELAB_SEARCH_RUN_BUDGET_USD": "1",
            "TYPESAFE_API_KEY": "ts-secret",
        }
    )
    assert jev_enabled(config, ("local",)) is False
    assert jev_enabled(config, ("typesafe_api",)) is True
    assert (
        jev_enabled(
            ResearchConfig.from_env(
                {
                    "VENTURELAB_RESEARCH_LIVE": "true",
                    "VENTURELAB_PAID_API_ENABLED": "true",
                    "VENTURELAB_DECISION_SCORER": "jev",
                    "TYPESAFE_API_KEY": "ts-secret",
                }
            ),
            ("typesafe_api",),
        )
        is False
    )
    request = system_one_request(
        config, {"task": "heating", "passage": "demand fell", "url": "https://example.com"}, False
    )
    assert request.url == "https://api.typesafe.ai/v1/systemone"
    assert "ts-secret" not in request.url
    body = json.loads(request.body.decode())
    assert body["model"] == "jev-latest"
    assert len(body["questions"]["source_type"]["criteria"]) <= 255
    assert len(body["questions"]["credibility"]["criteria"]) <= 10
    assert body["questions"]["about_task"]["type"] == "noul"
    assert body["questions"]["source_type"]["type"] == "choice"
    assert body["questions"]["credibility"]["type"] == "score"
    assert "is_repost" not in body["questions"]

    class Transport:
        def exchange(self, sent: FetchRequest) -> FetchExchange:
            assert sent.method == "POST"
            answer = {
                "model": "jev-1.14.0",
                "answers": {
                    "about_task": {"type": "noul", "noul": 0.91},
                    "source_type": {
                        "type": "choice",
                        "choice": "news",
                        "confidence": 0.8,
                        "probabilities": {"news": 0.8, "other": 0.2},
                    },
                    "credibility": {
                        "type": "score",
                        "score": 1.0,
                        "confidence": 0.7,
                        "probabilities": {"0": 0.1, "1": 0.8, "2": 0.1},
                    },
                },
                "usage": {"input_tokens": 1000, "output_tokens": 20},
            }
            return FetchExchange(200, (), json.dumps(answer).encode())

    scored = score_with_transport(
        config,
        task="heating",
        passage="demand fell",
        url="https://example.com/story",
        other_passage=None,
        providers=("hackernews",),
        permitted=("typesafe_api",),
        transport=Transport(),
        resolver=lambda _host: ["93.184.216.34"],
    )
    assert scored.model_id == "jev-1.14.0"
    assert scored.support_status == "unreviewed"
    assert scored.estimated_cost_usd == "0.000042"
    assert decide(scored.judgments, ("hackernews",)).support_status == "unreviewed"


def test_hackernews_story_without_a_url_uses_the_item_page():
    hits = parse_provider_payload(
        "hackernews",
        {"hits": [{"objectID": "39942152", "title": "Ask HN: Heating", "url": None, "story_text": "pipes"}]},
    )
    assert hits[0].url == "https://news.ycombinator.com/item?id=39942152"
    assert hits[0].title == "Ask HN: Heating"


def test_search_stops_at_the_budget_and_does_not_record_the_key():
    class Transport:
        def __init__(self) -> None:
            self.urls: list[str] = []

        def exchange(self, request: FetchRequest) -> FetchExchange:
            self.urls.append(request.url)
            body = {
                "web": {
                    "results": [{"url": "https://example.com/heating", "title": "Heating", "snippet": "x"}]
                }
            }
            return FetchExchange(200, (), json.dumps(body).encode())

    config = ResearchConfig.from_env(
        {
            "VENTURELAB_RESEARCH_LIVE": "true",
            "VENTURELAB_PAID_API_ENABLED": "true",
            "VENTURELAB_SEARCH_RUN_BUDGET_USD": "0.001",
            "BRAVE_API_KEY": "brave-secret",
        }
    )
    transport = Transport()
    _merged, calls = search("heating", config, transport, lambda _host: ["93.184.216.34"])
    brave = next(call for call in calls if call.provider_id == "brave")
    assert brave.error == "search run budget would be exceeded"
    assert all("brave-secret" not in url for url in transport.urls)
    assert "brave-secret" not in json.dumps([call.__dict__ for call in calls])


def test_social_purge_keeps_the_url_and_the_count(tmp_path):
    store = ResearchStore(tmp_path / "research.sqlite")
    when = datetime(2026, 1, 1, tzinfo=UTC)
    record_posts(
        store,
        tmp_path,
        project_id="project-demo",
        posts=(
            ParsedPost(
                "hackernews",
                "1",
                "https://example.com/stories/heating",
                "example-operator",
                "operator",
                None,
                EXCERPT,
            ),
        ),
        hypothesis="Did demand fall?",
        retrieved_at=when,
        route="live",
        fictional=False,
        retention_days=5,
    )
    assert purge_expired_social(store, now=when + timedelta(days=4)) == 0
    assert purge_expired_social(store, now=when + timedelta(days=5)) == 1
    row = store.list_signals("project-demo")[0]
    signal_payload = json.loads(row["payload"])
    assert signal_payload["author_or_organisation"] is None
    assert signal_payload["excerpt_or_paraphrase"] == "Expired social text."
    assert row["canonical_url"] == "https://example.com/stories/heating"
    assert row["data_label"] == "purged"
    counts = store._db.execute("SELECT purged FROM rs_signal_counts").fetchone()
    assert counts["purged"] == 1
    assert purge_expired_social(store, now=when + timedelta(days=9)) == 0
