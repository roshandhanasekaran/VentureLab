from decimal import ROUND_HALF_UP, Decimal, Inexact, localcontext
from fractions import Fraction

import pytest

from venturelab.benchmarks.vehicles import CASE_IDS, run


@pytest.mark.parametrize(
    ("key", "vehicle_id", "city", "highway", "reference"),
    [
        ("toyota-prius-le-2024", 47243, 57, 56, 57),
        ("honda-civic-lx-2024", 47071, 31, 40, 35),
        ("ford-f150-raptor-r-2024", 47617, 10, 15, 12),
        ("mazda-mx5-miata-sport-2024", 47756, 26, 34, 29),
    ],
)
def test_government_labels_and_fuel_consumed_over_100_miles(key, vehicle_id, city, highway, reference):
    case = run(key)
    assert case["id"] == key and key in CASE_IDS
    assert case["period"] == "U.S. model year 2024"
    assert (case["inputs"]["vehicle_id"], case["inputs"]["city_mpg"], case["inputs"]["highway_mpg"]) == (
        vehicle_id,
        city,
        highway,
    )
    [comparison] = case["comparisons"]
    assert comparison["published"] == str(reference)
    assert comparison["calculated"] != comparison["published"]
    assert comparison["status"] == "consistent_with_rounding"
    gallons = Fraction(55, city) + Fraction(45, highway)
    assert abs(Fraction(comparison["calculated"]) * gallons - 100) < Fraction(1, 10**60)
    sources = {source["id"]: source for source in case["sources"]}
    record = sources[f"feg-vehicle-{vehicle_id}"]
    assert record["url"].endswith(f"/ws/rest/vehicle/{vehicle_id}")
    assert "600.210" in sources["epa-combined-rule-2024"]["locator"]
    assert set(comparison["source_ids"]) <= sources.keys()
    assert case["unknowns"][0]["label"] == "Owner annual fuel cost"


def test_civic_reconciliation_requires_display_uncertainty_in_inputs():
    [row] = run("honda-civic-lx-2024")["comparisons"]
    assert Decimal(row["calculated"]).quantize(Decimal(1), rounding=ROUND_HALF_UP) == 34
    low, high = map(Decimal, row["calculated_bounds"])
    assert low < Decimal("34.5") < high
    assert high == 35
    assert row["published"] == "35"
    assert row["status"] == "consistent_with_rounding"


def test_replay_is_independent_of_process_decimal_context():
    result = run("mazda-mx5-miata-sport-2024")
    with localcontext() as context:
        context.prec = 2
        context.traps[Inexact] = True
        assert run("mazda-mx5-miata-sport-2024") == result
