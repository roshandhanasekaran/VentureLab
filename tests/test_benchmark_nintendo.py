from datetime import date
from decimal import Decimal

from venturelab.benchmarks import nintendo


def test_nintendo_forecast_predates_launch_and_scoring_uses_matching_shipments():
    case = nintendo.run()
    inputs, actual = case["inputs"], case["outcome"]
    assert date.fromisoformat(inputs["forecast_announced"]) <= date.fromisoformat(
        inputs["information_cutoff"]
    )
    assert date.fromisoformat(inputs["information_cutoff"]) < date.fromisoformat("2017-03-01")
    assert actual["public_launch_date"] == "2017-03-03"
    assert actual["shipment_window_end"] == "2017-03-31"
    assert actual["published"] > actual["shipment_window_end"]
    assert inputs["forecast_units"] == 2_000_000
    assert actual["reported_units"] == 2_740_000
    assert Decimal(actual["reported_millions"]) * 1_000_000 == actual["reported_units"]
    assert inputs["forecast_source_id"] != actual["source_id"]
    assert {s["id"] for s in case["sources"]} == {inputs["forecast_source_id"], actual["source_id"]}
    assert case["forecast_error"] == {
        "actual_minus_forecast_units": 740_000,
        "actual_above_forecast_percent_of_forecast": "37.00",
        "absolute_error_percent_of_actual": "27.01",
    }
    comparison = case["comparisons"][0]
    assert comparison["basis"] == "issuer_forecast"
    assert comparison["status"] == "different"
    assert comparison["delta"] == "-740000"
    assert comparison["published_quantum"] == "10000"


def test_outcome_perturbation_leaves_original_forecast_frozen(monkeypatch):
    frozen = nintendo.run()["inputs"]
    monkeypatch.setattr(nintendo, "_REPORTED_SHIPMENTS", 1_600_000)
    changed = nintendo.run()
    assert changed["inputs"] == frozen
    assert changed["forecast_error"] == {
        "actual_minus_forecast_units": -400_000,
        "actual_above_forecast_percent_of_forecast": "-20.00",
        "absolute_error_percent_of_actual": "25.00",
    }
