"""Learning notes, provisional Cambridge map, and signal search gates."""

from __future__ import annotations

import httpx

from venturelab.finance.presentation import DEMO_LABEL


def test_learning_catalog_does_not_grant_mastery(client) -> None:
    learning = client.get("/api/learning")
    assert learning.status_code == 200
    body = learning.json()
    assert body["demo_label"] == DEMO_LABEL
    assert body["presented_as_research"] is False
    assert body["understands_accepted"] is False
    assert "understands" not in body
    assert {item["concept_id"] for item in body["concepts"]} >= {
        "entrepreneurship",
        "team-dynamics",
        "supplemental-finance",
    }
    refused = client.put(
        "/api/learning/prepaid_service",
        json={"explanation": "Collections are not the same as earned revenue.", "understands": True},
    )
    assert refused.status_code in {404, 405}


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
    import json

    from venturelab.research.http import FetchExchange

    class FakeTransport:
        def __init__(self, **kwargs):
            assert kwargs["max_bytes"] <= 2_000_000

        def exchange(self, request):
            assert request.url.startswith("https://hn.algolia.com/api/v1/search?")
            return FetchExchange(
                200,
                (("Content-Type", "application/json"),),
                json.dumps(
                    {
                        "hits": [
                            {
                                "objectID": "99",
                                "title": "A mocked public post",
                                "url": "https://example.com/story",
                                "author": "ada",
                            }
                        ]
                    }
                ).encode(),
            )

    monkeypatch.setattr("venturelab.research.adapters.socket_resolver", lambda host: ["8.8.8.8"])
    monkeypatch.setattr("venturelab.research.adapters.UrllibTransport", FakeTransport)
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


def test_portal_search_uses_the_execution_catalog_with_credentials(client, settings, monkeypatch):
    settings.research_live = True
    settings.paid_api_enabled = True
    settings.github_token = ""
    settings.openalex_api_key = ""
    settings.crossref_mailto = ""
    settings.xai_api_key = "unused-x-credential"
    settings.linkedin_access_token = "unused-linkedin-credential"
    from decimal import Decimal

    settings.api_run_budget_usd = Decimal("1")

    def no_transport(**kwargs):
        raise AssertionError("An unsupported action constructed a transport")

    monkeypatch.setattr("venturelab.research.adapters.UrllibTransport", no_transport)
    project = client.post("/api/projects", json={"name": "Capabilities"}).json()["id"]
    body = client.get("/api/capabilities").json()
    by_id = {r["id"]: r for r in body["research_adapters"]}
    for name in ("linkedin", "x", "web"):
        report = by_id[name]
        assert not report["enabled"] and report["failure_reason"]
        assert report["probe_status"] == "not_run"
        response = client.post(
            f"/api/projects/{project}/signals/search", json={"adapter": name, "query": "test", "mode": "live"}
        )
        assert response.status_code == 409 and report["failure_reason"] in response.json()["message"]
    assert by_id["linkedin"]["auth_present"] and by_id["x"]["auth_present"]
    for name in ("openalex", "github", "hackernews", "crossref"):
        assert by_id[name]["enabled"] and not by_id[name]["auth_required"] and not by_id[name]["auth_present"]
    settings.openalex_api_key = "unused-openalex-credential"
    body = client.get("/api/capabilities").json()
    openalex = next(row for row in body["research_adapters"] if row["id"] == "openalex")
    assert openalex["auth_present"] and openalex["optional_auth_present"] and openalex["enabled"]
    assert "unused-" not in str(body)
