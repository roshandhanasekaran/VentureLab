from datetime import date

import pytest

from venturelab.benchmarks.baselines import apple_holdout


@pytest.mark.parametrize(
    ("case_id", "frozen", "actual", "error"),
    [
        ("apple-iphone", 200_583, 201_183, -600),
        ("apple-mac", 29_357, 29_984, -627),
        ("apple-ipad", 28_300, 26_694, 1_606),
        ("apple-ipod", 4_411, 2_286, 2_125),
    ],
)
def test_prior_public_filing_forecast_is_frozen_before_actual(case_id, frozen, actual, error):
    case = apple_holdout(case_id, actual)
    forecast = case["forecast"]
    assert forecast["input_sales_usd_millions"] == forecast["forecast_sales_usd_millions"] == frozen
    row = case["comparison"]
    assert (row["basis"], row["unit"], row["status"]) == ("prior_year_baseline", "USD million", "different")
    assert row["calculated"] == str(frozen) and row["published"] == str(actual)
    assert row["delta"] == str(error)
    cutoff = date.fromisoformat(forecast["input_cutoff"])
    assert (
        date.fromisoformat(forecast["input_period_end"])
        < cutoff
        < date.fromisoformat(forecast["target_period_end"])
    )
    assert date.fromisoformat(forecast["target_period_end"]) < date.fromisoformat(
        forecast["issuer_results_announced"]
    )
    assert forecast["issuer_results_announced"] < forecast["actual_release_date"]
    assert case["source"]["published"] == forecast["input_cutoff"]
    assert row["source_ids"] == [
        case["source"]["id"],
        f"apple-fy{forecast['target_period_end'][:4]}-sales-note",
    ]
    assert case["source"]["url"].endswith(
        "000119312513416534/R32.htm" if case_id == "apple-ipod" else "000032019323000106/R25.htm"
    )

    # A different held-out outcome changes only the scoring side of the comparison.
    altered = apple_holdout(case_id, actual + 123)
    assert altered["forecast"] == forecast
    assert altered["source"] == case["source"]
    assert altered["comparison"]["calculated"] == row["calculated"]
    assert altered["comparison"]["delta"] == str(error - 123)
