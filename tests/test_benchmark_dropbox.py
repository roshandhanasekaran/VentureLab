"""Public FY2024 Dropbox results and rounding-sensitive denominator checks."""

import json
from decimal import Decimal

from venturelab.benchmarks.dropbox import run


def test_dropbox_reports_company_wide_filing_and_full_unit_reconciliations():
    case = run()
    assert case["id"] == "dropbox"
    assert "2024-12-31" in case["period"]
    (source,) = case["sources"]
    assert source["published"] == "2025-02-21"
    assert source["url"].endswith("/000146762325000011/dbx-20241231.htm")
    assert "p. 74" in source["locator"] and "52–53" in source["locator"]
    assert json.loads(json.dumps(case))["inputs"]["closing_paying_units_2024_12_31"] == 18_220_000

    values = {row["label"]: row for row in case["comparisons"]}
    assert set(values) == {"Gross profit", "Operating income", "Gross margin", "Annual ARPU"}
    # Independent expectations come directly from Item 8, FY2024 column.
    for label, expected in (("Gross profit", 2_103_100_000), ("Operating income", 486_200_000)):
        row = values[label]
        assert row["unit"] == "USD"
        assert Decimal(row["calculated"]) == Decimal(row["published"]) == expected
        assert row["status"] == "exact"
    margin = values["Gross margin"]
    assert Decimal(margin["published"]) == 83
    assert Decimal("82.5327") < Decimal(margin["calculated"]) < Decimal("82.5328")
    assert margin["status"] == "consistent_with_rounding"


def test_dropbox_arpu_uses_midpoint_and_reported_precision():
    case = run()
    arpu = next(row for row in case["comparisons"] if row["label"] == "Annual ARPU")
    assert Decimal(arpu["published"]) == Decimal("140.23")
    assert Decimal("140.2421574") < Decimal(arpu["calculated"]) < Decimal("140.2421575")
    assert Decimal(arpu["calculated"]).quantize(Decimal("0.01")) == Decimal("140.24")
    assert arpu["status"] == "consistent_with_rounding"

    # Filing rounds revenue to USD 100k and each endpoint of the average to 10k users.
    # Even if each input is at its rounding extreme, an ending-users-only calculation
    # cannot explain the issuer's published ARPU.
    lower = Decimal(2_548_150_000) / Decimal(18_175_000)
    upper = Decimal(2_548_250_000) / Decimal(18_165_000)
    wrong_upper = Decimal(2_548_250_000) / Decimal(18_215_000)
    assert lower <= Decimal(arpu["published"]) <= upper
    assert wrong_upper < Decimal(arpu["published"]) - Decimal("0.005")
