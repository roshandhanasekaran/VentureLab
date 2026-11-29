"""QA-proposed: tracking-param and unicode dedupe, and no double store of one canonical."""

from __future__ import annotations

import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

from venturelab.research.identity import canonical_url, fingerprint_text
from venturelab.research.social import ParsedPost, record_posts
from venturelab.research.store import ResearchStore

EXCERPT = "University press release: heating demand fell at every trial site in January. "
RETRIEVED = datetime(2026, 11, 29, 2, 0, tzinfo=timezone.utc)


def test_canonical_url_drops_common_click_ids():
    base = "https://news.example.com/release"
    for url in (
        f"{base}?msclkid=abc",
        f"{base}?dclid=1",
        f"{base}?twclid=1",
        f"{base}?igshid=xyz",
        f"{base}?ref=twitter",
        f"{base}?utm_source=tw",
        f"{base}/",
        "https://News.Example.COM/release",
    ):
        assert canonical_url(url) == base


def test_fingerprint_text_normalises_unicode():
    nfc = fingerprint_text("café " + "x" * 40)
    nfd = fingerprint_text(unicodedata.normalize("NFD", "café") + " " + "x" * 40)
    assert nfc is not None and nfc == nfd


def test_record_posts_does_not_store_the_same_canonical_twice(tmp_path: Path):
    store = ResearchStore(tmp_path / "r.sqlite")
    posts = (
        ParsedPost(
            "web",
            "p1",
            "https://news.example.com/release",
            None,
            None,
            date(2026, 1, 15),
            EXCERPT,
            "promotional",
        ),
        ParsedPost(
            "web",
            "p2",
            "https://news.example.com/release?utm_source=x",
            None,
            None,
            date(2026, 1, 15),
            EXCERPT,
            "promotional",
        ),
    )
    record_posts(
        store,
        tmp_path,
        project_id="p",
        posts=posts,
        hypothesis="Did demand fall?",
        retrieved_at=RETRIEVED,
        route="curated",
        fictional=False,
    )
    urls = [row["canonical_url"] for row in store.list_signals("p")]
    assert urls.count("https://news.example.com/release") == 1
    assert len(urls) == 1
