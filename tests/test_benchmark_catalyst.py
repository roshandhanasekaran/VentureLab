from decimal import Decimal

from venturelab.benchmarks.catalyst import run


def test_navy_measurements_and_weather_normalised_dollars():
    case = run()
    rows = {row["label"]: row for row in case["comparisons"]}
    assert case["context"]["baseline_annual_kwh"] == 688858
    assert case["context"]["retrofit_annual_kwh"] == 589031
    daily = rows["C27 measured daily electricity saving"]
    assert Decimal("13.01") < Decimal(daily["calculated"]) < Decimal("13.02")
    assert Decimal(daily["published"]) == 13
    assert Decimal(rows["Annual electricity savings"]["calculated"]) == Decimal("99.827")
    money = rows["Annual gross avoided electricity cost"]
    assert Decimal(money["calculated"]) == Decimal("42426.48")
    assert Decimal(money["published"]) == Decimal("42428")
    assert all(row["status"] == "consistent_with_rounding" for row in rows.values())
    assert case["context"]["published_payback"] == "in year 5"
    assert Decimal(case["context"]["conditional_gross_energy_only_payback_years"]) == Decimal("3.9274")
