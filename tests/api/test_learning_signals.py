"""Learning notes, provisional Cambridge map, and signal search gates."""

from __future__ import annotations

import httpx

from venturelab.finance.presentation import DEMO_LABEL


def test_curriculum_limits_stay_empty_and_notes_do_not_auto_master(client) -> None:
    learning = client.get("/api/learning")
    assert learning.status_code == 200
    body = learning.json()
    assert body["entries"]
    assert all(entry["word_limit"] is None for entry in body["entries"])
    assert all(entry["slide_limit"] is None for entry in body["entries"])
    assert all(entry["alignment_status"] == "provisional" for entry in body["entries"])
    assert all(entry["understands"] is False for entry in body["entries"])
    assert body["worked_example"]["demo_label"] == DEMO_LABEL
    assert body["worked_example"]["presented_as_research"] is False
    assert body["worked_example"]["word_limit"] is None
    benefit = body["worked_example"]["first_year_net_benefit_gbp"]
    assert benefit.startswith("2400")
    saved = client.put(
        "/api/learning/Supplemental finance",
        json={"explanation": "Collections are not the same as earned revenue.", "understands": False},
    )
    assert saved.status_code == 200
    assert saved.json()["understands"] is False
    assert saved.json()["mastered_by_artifact"] is False
    again = client.get("/api/learning").json()
    finance = next(entry for entry in again["entries"] if entry["concept"] == "Supplemental finance")
    assert finance["understands"] is False
    assert "Collections" in finance["explanation"]


def test_fixture_signal_is_labelled_and_live_search_does_not_connect(client, monkeypatch) -> None:
    opened: list[str] = []

    class Boom:
        def __init__(self, *args, **kwargs):
            opened.append("client")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            raise AssertionError("live search connected")

    monkeypatch.setattr(httpx, "Client", Boom)
    project = client.post("/api/projects", json={"name": "Signals"}).json()
    refused = client.post(
        f"/api/projects/{project['id']}/signals/search",
        json={"adapter": "hackernews", "query": "controls", "mode": "live"},
    )
    assert refused.status_code == 409
    assert refused.json()["error_code"] == "adapter_disabled"
    assert opened == []
    stored = client.post(
        f"/api/projects/{project['id']}/signals/search",
        json={"adapter": "hackernews", "query": "controls", "mode": "fixture"},
    )
    assert stored.status_code == 200
    signal = stored.json()["signals"][0]
    assert signal["data_class"] == "fixture"
    assert signal["demo_label"] == DEMO_LABEL
    again = client.post(
        f"/api/projects/{project['id']}/signals/search",
        json={"adapter": "hackernews", "query": "controls", "mode": "fixture"},
    )
    assert again.json()["duplicates"] >= 1


def test_opted_in_hacker_news_uses_the_mocked_client(client, settings, monkeypatch) -> None:
    settings.research_live = True
    monkeypatch.setattr("venturelab.research.http_guard.assert_public_url", lambda url: None)

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "hits": [
                    {
                        "objectID": "99",
                        "title": "A mocked public post",
                        "url": "https://example.com/story",
                        "author": "ada",
                    }
                ]
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None, headers=None):
            assert "hn.algolia.com" in url
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    project = client.post("/api/projects", json={"name": "Live gate"}).json()
    response = client.post(
        f"/api/projects/{project['id']}/signals/search",
        json={"adapter": "hackernews", "query": "controls", "mode": "live"},
    )
    assert response.status_code == 200
    signal = response.json()["signals"][0]
    assert signal["data_class"] == "external"
    assert signal["demo_label"] is None
    assert signal["permalink"] == "https://example.com/story"
    assert "mocked" in signal["excerpt"].lower() or signal["excerpt"] == "A mocked public post"
