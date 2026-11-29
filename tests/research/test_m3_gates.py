"""Milestone 3 gates from the implementation plan. No live network."""

from __future__ import annotations

from datetime import UTC, datetime

from venturelab.research.capture import capture_fetched
from venturelab.research.citations import link_claim, open_claim_source
from venturelab.research.config import ResearchConfig
from venturelab.research.dedup import DedupItem, deduplicate
from venturelab.research.http import FetchedPage, FetchExchange, FetchRequest, FetchSession
from venturelab.research.pipeline import adjudicate_stored, conclude, validation_questions
from venturelab.research.social import ParsedPost, import_curated_post, record_posts
from venturelab.research.store import ResearchStore
from venturelab.review import PassageReview, review_digest

RETRIEVED = datetime(2026, 4, 1, tzinfo=UTC)
HTML = b"""<html><head><title>Heating trial</title></head>
<body><h1>Results</h1>
<p>Site A reported lower heating demand during the January pilot.</p>
</body></html>"""
RELEASE = (
    "Supplier Example announced that one demonstration site would try its heating controller. "
    "The release does not report a purchase."
)


def _resolver(_host: str) -> list[str]:
    return ["93.184.216.34"]


def test_accessible_source_opens_from_its_claim_and_stays_unreviewed_without_a_review(tmp_path):
    store = ResearchStore(tmp_path / "research.sqlite")
    captured = capture_fetched(
        store,
        tmp_path,
        project_id="project-demo",
        fetched=FetchedPage(
            "https://example.com/report",
            "https://example.com/report",
            200,
            HTML,
            "text/html",
            "accessible",
            "fetched",
            ("https://example.com/report",),
        ),
        retrieved_at=RETRIEVED,
    )
    passage = next(chunk for chunk in captured.chunks if "lower heating demand" in chunk.text)
    claim = link_claim(
        store,
        project_id="project-demo",
        claim_id="claim-site-a",
        assertion="Site A reported lower heating demand during the January pilot.",
        scope="January pilot, site A",
        source=captured.source,
        locator=passage.source.locator,
        time_basis="January pilot",
    )
    opened = open_claim_source(store, claim)[0]
    assert opened.access_status == "accessible"
    assert opened.url == "https://example.com/report"
    assert opened.passage == passage.text
    decision = adjudicate_stored(store, claim, reviews=[], author_id="analyst")
    assert decision.status == "unreviewed"
    outcome = conclude("Did site A report lower heating demand?", [decision])
    assert outcome.evidence_outcome == "insufficient_evidence"
    assert outcome.support_status == "unreviewed"
    assert store.load_claim("project-demo", claim.claim_id, 1).support_status == "unreviewed"
    reloaded = store.load_source("project-demo", captured.source.source_id, captured.source.version).source
    reloaded_passage = store.load_chunk(
        "project-demo", captured.source.source_id, captured.source.version, passage.source.locator
    )
    reviewed = adjudicate_stored(
        store,
        claim,
        reviews=[
            PassageReview(
                review_digest(claim, reloaded, reloaded_passage),
                "reviewer",
                "supports",
                "The passage states that report for site A in the January pilot.",
            )
        ],
        author_id="analyst",
    )
    assert reviewed.status == "supported"
    assert store.load_claim("project-demo", claim.claim_id, 1).support_status == "unreviewed"


def test_blocked_linkedin_is_visible_and_curated_import_is_separate(tmp_path):
    calls: list[str] = []

    class Transport:
        def exchange(self, request: FetchRequest) -> FetchExchange:
            calls.append(request.url)
            raise AssertionError(request.url)

    blocked = FetchSession(
        ResearchConfig(live=False), transport=Transport(), resolver=_resolver
    ).open_permitted_url("https://www.linkedin.com/posts/example-post")
    assert blocked.access_status == "blocked" and blocked.body == b""
    assert "blocked" in blocked.reason.lower()
    assert "Curated import" in blocked.reason
    assert calls == []
    store = ResearchStore(tmp_path / "research.sqlite")
    signal = import_curated_post(
        store,
        tmp_path,
        project_id="project-demo",
        platform="linkedin",
        url="https://www.linkedin.com/posts/example-post",
        excerpt="Example Housing says it is still comparing options and has not bought a controller.",
        hypothesis="Is there evidence of a purchase?",
        retrieved_at=RETRIEVED,
    )
    assert signal.classification == "opinion"
    assert store.load_source(
        "project-demo", signal.source.source_id, signal.source.version
    ).source.source_type == ("curated_import")


def test_reposts_and_copied_releases_have_one_origin():
    reposts = deduplicate(
        [
            DedupItem(
                str(index),
                "x",
                str(index),
                "original",
                f"https://x.com/example/status/{index}",
                f"origin-{index}",
                None,
                "repost",
                None,
            )
            for index in range(10)
        ]
    )
    assert reposts.origin_count == 1
    releases = deduplicate(
        [
            DedupItem(
                name,
                "web",
                None,
                None,
                f"https://{name}.example/release",
                f"origin-{name}",
                "ab" * 32,
                "promotional",
                None,
            )
            for name in ("one", "two", "three")
        ]
    )
    assert releases.origin_count == 1


def test_insufficient_evidence_remains_possible(tmp_path):
    store = ResearchStore(tmp_path / "research.sqlite")
    saved = record_posts(
        store,
        tmp_path,
        project_id="project-demo",
        posts=(
            ParsedPost(
                "hackernews",
                "101",
                "https://example.com/stories/heating-controls",
                "example-operator",
                None,
                None,
                RELEASE,
            ),
        ),
        hypothesis="Is there market demand?",
        retrieved_at=RETRIEVED,
        route="fixture",
        fictional=True,
    )
    signal = saved[0]
    source = store.load_source("project-demo", signal.source.source_id, signal.source.version).source
    chunk = store.load_chunk(
        "project-demo", signal.source.source_id, signal.source.version, signal.source.locator
    )
    claim = link_claim(
        store,
        project_id="project-demo",
        claim_id="claim-demand",
        assertion="Operators across the market are buying predictive heating controls.",
        scope="UK facilities buyers, 2026",
        source=source,
        locator=signal.source.locator,
    )
    decision = adjudicate_stored(
        store,
        claim,
        reviews=[
            PassageReview(
                review_digest(claim, source, chunk),
                "reviewer",
                "insufficient",
                "One fictional excerpt does not show market purchasing.",
            )
        ],
        author_id="analyst",
    )
    assert decision.status == "unreviewed"
    outcome = conclude("Are operators buying the controller?", [decision])
    assert outcome.evidence_outcome == "insufficient_evidence"
    assert outcome.support_status == "unreviewed"
    assert outcome.status == "partial"
    assert store.load_claim("project-demo", "claim-demand", 1).support_status == "unreviewed"
    assert validation_questions(accessible_sources=0, signals=saved, consortiums=1)[0].startswith(
        "Which permitted"
    )
