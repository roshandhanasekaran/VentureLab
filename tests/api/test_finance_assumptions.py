"""New and historical inputs must match the financial projection users actually receive."""

import json
import sqlite3
from decimal import Decimal

import pytest

from venturelab.fixture_case import CUSTOMER, VENDOR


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


def test_historical_invalid_version_is_readable_and_cannot_be_reinterpreted(client, settings):
    prefix = _project(client)
    original = client.post(prefix + "/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR}).json()
    previous = client.post(prefix + "/finance/calculate", json={}).json()
    workbook = next(a for a in previous["artifacts"] if a["kind"] == "workbook")
    original_download = client.get(workbook["download_path"]).content
    # Emulate a version admitted by a prior release that accepted conflicting terms.
    with sqlite3.connect(settings.app_db) as db:
        db.execute(
            "UPDATE assumptions SET vendor_json=? WHERE id=?",
            (json.dumps({**original["vendor"], "term_months": 6}), original["id"]),
        )
    frozen = client.get(prefix + "/assumptions").json()["assumptions"][0]
    assert frozen["vendor"]["term_months"] == 6
    assert frozen["calculation_validation"]["status"] == "correction_required"
    assert "term_months" in frozen["calculation_validation"]["reason"]
    for endpoint, body in (
        ("/finance/calculate", {"assumption_version_id": original["id"]}),
        ("/runs", {"mode": "fixture", "workflow": "example"}),
    ):
        response = client.post(prefix + endpoint, json=body)
        assert response.status_code == 422, response.text
        assert response.json()["error_code"] == "invalid_finance_assumptions"
    corrected = client.post(prefix + "/assumptions", json={"customer": CUSTOMER, "vendor": VENDOR}).json()
    assert corrected["id"] != original["id"] and corrected["version"] == 2
    assert client.post(prefix + "/finance/calculate", json={}).status_code == 200
    assert client.get(workbook["download_path"]).content == original_download
    old = client.get(prefix + "/assumptions").json()["assumptions"]
    assert next(a for a in old if a["id"] == original["id"])["vendor"]["term_months"] == 6
