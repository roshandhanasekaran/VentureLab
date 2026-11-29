"""Offline search merge and the Jev decision table. No network and no API key."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from venturelab.research.config import ResearchConfig
from venturelab.research.http import FetchExchange, FetchRequest
from venturelab.research.retention import purge_expired_social
from venturelab.research.scoring import TriageJudgments, decide_triage, score_offline, triage_passage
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


def _judgments(**overrides) -> TriageJudgments:
    values = {
        "relevant": 0.9,
        "has_injection": 0.05,
        "source_kind": "government_or_regulator",
        "source_kind_top": 0.9,
        "source_kind_fits": 0.91,
        "checkability": 2.0,
        "is_snippet_only": 0.1,
        "status": "ok",
    }
    values.update(overrides)
    return TriageJudgments(**values)


def test_offline_scorer_is_unscreened_and_the_truth_table_never_marks_support():
    offline = score_offline(url="https://gtr.ukri.org/projects/EX1", providers=("ukri", "openalex"))
    assert offline.action == "unscreened"
    assert offline.label == "unscreened"
    assert offline.source_type == "official_record"
    assert offline.support_status == "unreviewed"
    assert offline.providers_to_query == ("ukri", "openalex")
    queued = decide_triage(_judgments(), url="https://example.com/story", providers=("openalex",))
    assert queued.action == "queue"
    assert queued.suggested_source_type == "government_or_regulator"
    assert queued.source_type == "news"
    assert queued.support_status == "unreviewed"
    unsettled = decide_triage(
        _judgments(relevant=0.5), url="https://example.com/story", providers=("openalex",)
    )
    assert unsettled.action == "keep_unsettled"
    assert unsettled.label == "unsettled relevance"
    screened = decide_triage(
        _judgments(relevant=0.1), url="https://example.com/story", providers=("openalex",)
    )
    assert screened.action == "screen_out"
    assert screened.providers_to_query == ()
    injected = decide_triage(
        _judgments(has_injection=0.5), url="https://gtr.ukri.org/projects/EX1", providers=("ukri",)
    )
    assert injected.action == "injection_only"
    assert injected.source_type == "official_record"
    assert injected.providers_to_query == ()
    failed = decide_triage(
        _judgments(status="error", relevant=None, has_injection=None),
        url="https://example.com/story",
        providers=("openalex",),
    )
    assert failed.action == "unscreened"
    assert failed.action != "screen_out"
    weak_fit = decide_triage(_judgments(source_kind_top=0.6), url="https://example.com/story", providers=())
    assert weak_fit.suggested_source_type is None


def test_jev_without_the_shared_module_stays_offline_and_a_stub_is_not_a_client():
    config = ResearchConfig.from_env({"VENTURELAB_DECISION_SCORER": "jev", "TYPESAFE_API_KEY": "ts-secret"})
    decision = triage_passage(
        config,
        task="heating demand",
        passage="demand fell",
        url="https://example.com/story",
        providers=("hackernews",),
        permitted=("typesafe",),
    )
    assert decision.action == "unscreened"
    assert decision.backend == "offline"
    assert "ts-secret" not in repr(decision)

    class Result:
        def __init__(self) -> None:
            self.status = "ok"
            self.answers = {
                "relevant": {"noul": 0.91},
                "has_injection": {"noul": 0.04},
                "source_kind": {"choice": "news_report", "probabilities": {"news_report": 0.88}},
                "source_kind_fits": {"noul": 0.9},
                "checkability": {"score": 2.1},
                "is_snippet_only": {"noul": 0.2},
            }

    calls = []

    def judge(entity_ref: str, state: dict, question_set: str) -> Result:
        calls.append((entity_ref, state, question_set))
        return Result()

    scored = triage_passage(
        config,
        task="heating demand",
        passage="demand fell",
        url="https://example.com/story",
        providers=("hackernews",),
        permitted=("typesafe",),
        judge=judge,
    )
    assert calls[0][2] == "research_triage"
    assert calls[0][1]["url_host"] == "example.com"
    assert scored.action == "queue"
    assert scored.suggested_source_type == "news_report"
    assert scored.support_status == "unreviewed"
    refused = triage_passage(
        config,
        task="heating demand",
        passage="demand fell",
        url="https://example.com/story",
        permitted=("local",),
        judge=judge,
    )
    assert refused.action == "unscreened"
    assert len(calls) == 1

    def broken(entity_ref: str, state: dict, question_set: str) -> Result:
        raise RuntimeError("shared judge failed")

    errored = triage_passage(
        config,
        task="heating demand",
        passage="demand fell",
        url="https://example.com/story",
        permitted=("typesafe",),
        judge=broken,
    )
    assert errored.action == "unscreened"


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
