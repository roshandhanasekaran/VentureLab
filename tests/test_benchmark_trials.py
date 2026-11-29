import json
from copy import deepcopy
from decimal import Decimal

import pytest

from venturelab.benchmarks import catalyst, dropbox, nintendo, trials
from venturelab.skills import SkillRegistry


@pytest.fixture
def registry():
    return SkillRegistry.load()


def test_trials_execute_registered_skills_and_financial_cores(registry):
    rows = trials.run_trials([dropbox.run(), nintendo.run(), catalyst.run()], registry)
    assert len(rows) == 8
    assert all(row["status"] == "passed" for row in rows)
    assert all(row["reason"] and row["failure_action"] and row["source_ids"] for row in rows)
    assert json.loads(json.dumps(rows)) == rows
    reviews = [r for r in rows if r.get("skill_pin", {}).get("skill_id") == "venturelab-review"]
    assert len(reviews) == 3
    assert all(
        r["skill_pin"]["content_hash"] == registry.pin("venturelab-review").content_hash for r in reviews
    )
    assert all("review_evidence" in r["tools"] for r in reviews)
    assert all(r["synthetic_validation"] and r["observed"]["decision"] == "repair" for r in reviews)
    offset = next(r for r in reviews if "Offsetting" in r["label"])
    assert Decimal(offset["checks"][0]["actual"]) == Decimal(offset["checks"][0]["expected"])
    assert offset["observed"]["finding_reasons"] == ["claim missing citation"]
    unknown = next(r for r in rows if "unknown" in r["label"])
    assert unknown["observed"]["reference"] is None and unknown["observed"]["delta"] is None
    discovery = next(r for r in rows if "discovery gaps" in r["label"])
    assert not discovery["observed"]["interview_refs"]
    assert discovery["observed"]["missing_roles"] == ["approver", "buyer", "gatekeeper", "user"]


def test_withheld_kpi_cannot_leak_into_subscription_input(registry, monkeypatch):
    case = dropbox.run()
    original = trials.subscription_kpis
    calls = []

    def capture(**features):
        calls.append(features.copy())
        return original(**features)

    monkeypatch.setattr(trials, "subscription_kpis", capture)
    first = trials.run_trials([case], registry)[0]
    edited = deepcopy(case)
    target = next(r for r in edited["comparisons"] if r["label"] == "Annual ARPU")
    target["published"] = "999.99"
    target["calculated"] = "888.88"
    second = trials.run_trials([edited], registry)[0]
    assert first["status"] == "passed" and second["status"] == "failed"
    assert first["comparison"]["calculated"] == second["comparison"]["calculated"]
    assert calls[0] == calls[2]
    assert set(calls[0]) == {
        "currency",
        "annual_revenue",
        "annual_cost_of_revenue",
        "opening_paying_units",
        "closing_paying_units",
    }
    assert Decimal(calls[1]["annual_revenue"]) - Decimal(calls[0]["annual_revenue"]) == 1_000_000


def test_held_back_metered_dollars_only_affect_scoring(registry):
    case = catalyst.run()
    original = trials.run_trials([case], registry)[0]
    case["inputs"]["normalised_annual_usage_by_building"][0]["published_annual_saving_usd_per_unit"] += 10_000
    changed = trials.run_trials([case], registry)[0]
    assert original["status"] == "passed" and changed["status"] == "failed"
    assert changed["comparison"]["calculated"] == original["comparison"]["calculated"]


def test_forecast_trial_detects_future_leakage_and_changed_actual(registry):
    case = nintendo.run()
    case["inputs"]["information_cutoff"] = case["outcome"]["public_launch_date"]
    case["outcome"]["reported_units"] = 3_000_000
    checked = trials.run_trials([case], registry)[0]
    assert checked["status"] == "failed"
    assert checked["comparison"]["calculated"] == "2000000"
    assert checked["observed"] == {"prelaunch": False, "underforecast_units": "1000000"}
