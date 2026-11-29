"""Public-data parsers and consortium records. No live network."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from venturelab.research.catalog import build_request, execute
from venturelab.research.config import ResearchConfig
from venturelab.research.consortium import money_conflict
from venturelab.research.errors import ResearchDisabled
from venturelab.research.http import FetchRequest
from venturelab.research.public_data import (
    ingest_public_payload,
    parse_cordis,
    parse_crossref,
    parse_openalex,
    parse_ukri,
)
from venturelab.research.store import ResearchStore

FIXTURES = Path(__file__).parents[1] / "fixtures" / "research"
RETRIEVED = datetime(2026, 3, 20, tzinfo=UTC)


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_ukri_projects_api_keeps_grant_offer_apart_from_project_cost():
    draft = parse_ukri(
        {
            "project": [
                {
                    "id": "ABC",
                    "title": "Invisible Heating",
                    "abstractText": "A heating trial.",
                    "identifiers": {"identifier": [{"value": "750108", "type": "RCUK"}]},
                    "leadFunder": "Innovate UK",
                    "participantValues": {
                        "participant": [
                            {
                                "organisationName": "Example Ltd",
                                "role": "LEAD_PARTICIPANT",
                                "projectCost": 5000,
                                "grantOffer": 4000,
                            }
                        ]
                    },
                }
            ]
        }
    )[0]
    assert draft.external_id == "750108"
    assert draft.grant_contribution == Decimal("4000")
    assert draft.total_cost == Decimal("5000")
    assert draft.url == "https://gtr.ukri.org/projects/750108"
    assert [item.name for item in draft.organisations] == ["Example Ltd", "Innovate UK"]


def test_ukri_keeps_the_grant_separate_and_drops_people_and_streets(tmp_path):
    draft = parse_ukri(_load("ukri.json"))[0]
    assert draft.grant_contribution == Decimal("250000")
    assert draft.grant_currency == "GBP"
    assert draft.total_cost is None
    assert draft.fund_type == "INCOME_ACTUAL"
    assert draft.start_on == date(2024, 1, 1)
    assert "Should Not Be Stored" not in json.dumps([item.name for item in draft.organisations])
    store = ResearchStore(tmp_path / "research.sqlite")
    stored = ingest_public_payload(
        store,
        tmp_path,
        project_id="project-demo",
        adapter_id="ukri",
        payload=_load("ukri.json"),
        retrieved_at=RETRIEVED,
    )
    assert {item.relationship_type for item in stored[0].relationships} == {
        "coordination",
        "membership",
        "funding",
    }
    assert "buying_intent" not in {item.relationship_type for item in stored[0].relationships}
    row = store.list_consortiums("project-demo")[0]
    assert row["grant_contribution"] == "250000"
    assert row["total_cost"] is None
    source = store.load_source("project-demo", json.loads(row["payload"])["source_id"], 1)
    assert source.source.access_status == "partial"
    assert "original page was not opened" in source.access_reason


def test_cordis_distinguishes_grant_total_and_membership(tmp_path):
    draft = parse_cordis(_load("cordis.json"))[0]
    assert draft.grant_contribution == Decimal("800000")
    assert draft.total_cost == Decimal("1000000")
    assert draft.programme == "HORIZON"
    assert money_conflict("total_cost", Decimal("800000"), draft) == (
        "The amount matches the grant contribution, not the total project cost."
    )
    assert money_conflict("total_cost", Decimal("1000000"), draft) is None
    rendered = json.dumps(
        [
            {"name": item.name, "location": item.location, "identifier": item.public_identifier}
            for item in draft.organisations
        ]
    )
    assert "1 Example Street" not in rendered
    assert "GB000000000" not in rendered
    store = ResearchStore(tmp_path / "research.sqlite")
    stored = ingest_public_payload(
        store,
        tmp_path,
        project_id="project-demo",
        adapter_id="cordis",
        payload=_load("cordis.json"),
        retrieved_at=RETRIEVED,
    )[0]
    assert {item.relationship_type for item in stored.relationships} == {"coordination", "membership"}
    assert all("not buying intent" in item.confidence_rationale for item in stored.relationships)


def test_bibliographic_records_are_metadata_and_requests_stay_gated():
    crossref = parse_crossref(_load("crossref.json"))[0]
    assert crossref["text"] == "The reported saving comes from a simulation, not a deployed estate."
    assert "<jats:p>" not in crossref["text"]
    openalex = parse_openalex(_load("openalex.json"))[0]
    assert openalex["text"] == "The study reports a laboratory measurement."
    assert openalex["published_on"] == date(2024, 5, 4)
    ukri = build_request("ukri", "thermostat", ResearchConfig(live=True))
    assert ukri.url.startswith("https://gtr.ukri.org/gtr/api/projects?")
    assert "/api/content/" not in ukri.url
    cordis = build_request("cordis", "heating", ResearchConfig(live=True))
    assert cordis.url.startswith("https://cordis.europa.eu/search/en?")
    assert "contenttype" in cordis.url
    secret = ResearchConfig(live=True, openalex_api_key="oa-secret")
    openalex_request = build_request("openalex", "heating", secret)
    assert "oa-secret" not in openalex_request.url
    assert dict(openalex_request.headers)["Authorization"] == "Bearer oa-secret"

    class Transport:
        def exchange(self, request: FetchRequest):
            raise AssertionError(request.url)

    with pytest.raises(ResearchDisabled):
        execute(
            "crossref", "heating", ResearchConfig(live=False), Transport(), lambda _host: ["93.184.216.34"]
        )
