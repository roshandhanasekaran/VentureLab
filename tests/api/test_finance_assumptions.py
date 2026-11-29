"""New and historical inputs must match the financial projection users actually receive."""

import hashlib
import io
import json
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import insert

from venturelab.api.app import create_app
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.fixture_case import CUSTOMER, VENDOR
from venturelab.storage import db as storage
from venturelab.storage.orm import ArtifactRow, AssumptionRow, ProjectRow


def _project(client):
    project = client.post("/api/projects", json={"name": "Annual contract", "fictional": True}).json()
    return "/api/projects/" + project["id"]


@pytest.mark.parametrize(
    ("group", "key", "value"),
    [
        ("vendor", "monthly_earn_gbp", "399.99"),
        ("vendor", "term_months", 18),
        ("customer", "currency", "USD"),
        ("vendor", "currency", "EUR"),
        ("customer", "annual_subscription_gbp", "-20"),
        ("vendor", "prepaid_subscription_gbp", "4800.001"),
        ("vendor", "monthly_earn_gbp", "NaN"),
    ],
)
def test_contradictory_assumptions_rejected_before_creating_version(client, group, key, value):
    prefix = _project(client)
    body = {"customer": dict(CUSTOMER), "vendor": dict(VENDOR)}
    body[group][key] = value
    rejected = client.post(prefix + "/assumptions", json=body)
    assert rejected.status_code == 422, rejected.text
    assert client.get(prefix + "/assumptions").json() == {"assumptions": []}


def test_missing_monthly_is_derived_and_residual_pennies_are_recognized(client):
    prefix = _project(client)
    terms = {**VENDOR, "prepaid_subscription_gbp": "100.02", "new_sites_per_month": 1, "horizon_months": 2}
    del terms["monthly_earn_gbp"]
    saved = client.post(prefix + "/assumptions", json={"customer": CUSTOMER, "vendor": terms})
    assert saved.status_code == 201, saved.text
    assert saved.json()["vendor"]["monthly_earn_gbp"] == "8.34"
    assert saved.json()["calculation_validation"] == {"status": "ready", "reason": None}
    result = client.post(prefix + "/finance/calculate", json={})
    assert result.status_code == 200, result.text
    rows = result.json()["model"]["vendor_months"]
    assert [Decimal(m["subscription_revenue_gbp"]) for m in rows] == [Decimal("8.34"), Decimal("16.67")]


def test_historical_invalid_version_is_readable_and_cannot_be_reinterpreted(settings):
    # Reproduce a genuine pre-revision workspace; app startup performs the 0007 backfill.
    original_id = "legacy-assumption"
    pid = "legacy-project"
    now = "2025-04-01T00:00:00+00:00"
    prefix = "/api/projects/" + pid
    database = Path(settings.app_db)
    database.parent.mkdir(exist_ok=True)
    ini = Path(storage.__file__).parent / "migrations" / "alembic.ini"
    config = Config(str(ini))
    config.set_main_option("script_location", str(ini.parent))
    config.set_main_option("sqlalchemy.url", storage.sqlite_url(database))
    command.upgrade(config, "0006")
    original_download = b'{"historical":true}'
    key = "projects/legacy-project/artifacts/legacy/model_results.json"
    path = Path(settings.data_root) / key
    path.parent.mkdir(parents=True)
    path.write_bytes(original_download)
    engine = storage.make_engine(settings)
    with engine.begin() as db:
        db.execute(
            insert(ProjectRow).values(id=pid, name="Legacy user portfolio", created_at=now, updated_at=now)
        )
        db.execute(
            insert(AssumptionRow).values(
                id=original_id,
                project_id=pid,
                family_id="legacy-family",
                version=1,
                definition="Original contract",
                customer_json={**CUSTOMER, "fictional": False},
                vendor_json={**VENDOR, "fictional": True, "term_months": 6},
                created_at=now,
            )
        )
        db.execute(
            insert(ArtifactRow).values(
                id="legacy-file",
                project_id=pid,
                assumption_version_id=original_id,
                kind="model_results",
                filename="model_results.json",
                mime="application/json",
                storage_key=key,
                content_hash=hashlib.sha256(original_download).hexdigest(),
                created_at=now,
            )
        )
    engine.dispose()
    with TestClient(
        create_app(settings), base_url="http://127.0.0.1", headers={"Origin": "http://127.0.0.1:5173"}
    ) as client:
        client.get("/api/session").raise_for_status()
        frozen = client.get(prefix + "/assumptions").json()["assumptions"][0]
        assert frozen["fictional"] and frozen["demo_label"] == DEMO_LABEL
        assert frozen["vendor"]["term_months"] == 6
        assert frozen["calculation_validation"]["status"] == "correction_required"
        assert "term_months" in frozen["calculation_validation"]["reason"]
        for endpoint, body in (
            ("/finance/calculate", {"assumption_version_id": original_id}),
            ("/runs", {"mode": "fixture", "workflow": "example"}),
        ):
            response = client.post(prefix + endpoint, json=body)
            assert response.status_code == 422, response.text
            assert response.json()["error_code"] == "invalid_finance_assumptions"
        corrected = client.post(prefix + "/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR}).json()
        assert corrected["id"] != original_id and corrected["version"] == 2
        assert client.post(prefix + "/finance/calculate", json={}).status_code == 200
        legacy = client.get("/api/artifacts/legacy-file").json()
        assert legacy["fictional"] and legacy["provenance_warning"]
        download = client.get("/api/artifacts/legacy-file/download")
        assert download.content == original_download
        assert download.headers["X-VentureLab-Provenance-Warning"] == legacy["provenance_warning"]
        old = client.get(prefix + "/assumptions").json()["assumptions"]
        assert next(a for a in old if a["id"] == original_id)["vendor"]["term_months"] == 6


@pytest.mark.parametrize("customer_fixture,vendor_fixture", [(False, True), (True, False), (False, False)])
def test_conditional_inputs_propagate_to_files_and_history(client, customer_fixture, vendor_fixture):
    project = client.post(
        "/api/projects",
        json={
            "name": "User portfolio",
            "fictional": False,
        },
    ).json()
    prefix = "/api/projects/" + project["id"]
    expected = customer_fixture or vendor_fixture
    saved = client.post(
        prefix + "/assumptions",
        json={
            "customer": {**CUSTOMER, "fictional": customer_fixture},
            "vendor": {**VENDOR, "fictional": vendor_fixture},
        },
    ).json()
    result = client.post(prefix + "/finance/calculate", json={}).raise_for_status().json()
    history = client.get("/api/history", params={"project_id": project["id"]}).json()["runs"][0]
    for item in [saved, result["model"], result["run"], history, *result["artifacts"]]:
        assert item["fictional"] is expected
        assert item["demo_label"] == (DEMO_LABEL if expected else None)
    by_kind = {a["kind"]: a for a in result["artifacts"]}
    assert client.get(by_kind["model_results"]["download_path"]).json()["fictional"] is expected
    for kind in ("report", "deck"):
        preview = client.get("/api/artifacts/" + by_kind[kind]["id"] + "/preview").json()
        assert (DEMO_LABEL in preview["text"]) is expected
    assert client.get(prefix).json()["project"]["fictional"] is False
    client.put(
        prefix + "/research/policy", json={"destinations": ["local", "native_grok"]}
    ).raise_for_status()
    assisted = client.post(prefix + "/runs", json={"mode": "assisted"}).raise_for_status().json()
    assert assisted["fictional"] is expected
    assert all(t["fictional"] is expected for t in assisted["tasks"])
    first = next(t for t in assisted["tasks"] if t["stage"] == "intake")
    handoff = client.get("/api/tasks/" + first["id"] + "/export").raise_for_status()
    with zipfile.ZipFile(io.BytesIO(handoff.content)) as archive:
        labels = json.loads(archive.read("classification.json"))
    assert labels["fictional"] is expected
    assert labels["presented_as_research"] is False
