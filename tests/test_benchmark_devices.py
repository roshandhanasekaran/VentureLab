from decimal import ROUND_HALF_UP, Decimal

import pytest

from venturelab.benchmarks import devices


@pytest.mark.parametrize(
    "case_id,prior,current,reference,raw_growth",
    [
        ("apple-iphone", 200_583, 201_183, 0, "0.2991"),
        ("apple-mac", 29_357, 29_984, 2, "2.1358"),
        ("apple-ipad", 28_300, 26_694, -6, "-5.6749"),
        ("apple-ipod", 4_411, 2_286, -48, "-48.1750"),
    ],
)
def test_reported_device_revenue_changes(case_id, prior, current, reference, raw_growth):
    case = devices.run(case_id)
    assert case["fixture"] is False
    assert case["inputs"]["previous_net_sales_usd_millions"] == prior
    assert case["inputs"]["current_net_sales_usd_millions"] == current
    comparison = case["comparisons"][0]
    assert Decimal(comparison["published"]) == reference
    assert Decimal(comparison["calculated"]).quantize(Decimal(".0001")) == Decimal(raw_growth)
    assert comparison["status"] == "consistent_with_rounding"
    assert comparison["unit"] == "percent"
    assert set(comparison["source_ids"]) == {s["id"] for s in case["sources"]}
    assert all(s["url"].startswith("https://www.sec.gov/Archives/") and s["locator"] for s in case["sources"])


def test_ipod_unit_sales_and_net_sales_are_separate_disclosures():
    case = devices.run("apple-ipod")
    assert case["inputs"]["previous_unit_sales_thousands"] == 26_379
    assert case["inputs"]["current_unit_sales_thousands"] == 14_377
    volume = case["comparisons"][1]
    assert volume["label"] == "Year-over-year unit sales change"
    change = Decimal(volume["calculated"])
    assert Decimal("-45.499") < change < Decimal("-45.498")
    assert change.quantize(Decimal(1), rounding=ROUND_HALF_UP) == Decimal(volume["published"]) == -45
    assert volume["status"] == "consistent_with_rounding"
