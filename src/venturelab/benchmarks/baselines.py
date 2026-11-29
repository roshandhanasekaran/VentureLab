"""Score an Apple product-sales baseline frozen from the earlier public filing."""

from dataclasses import dataclass

from .comparison import compare


@dataclass(frozen=True)
class Vintage:
    year: int
    fiscal_end: str
    filed: str
    accession: str
    table: str
    locator: str
    target_end: str
    results_announced: str
    actual_filed: str
    results_url: str


_FY2023 = Vintage(
    2023,
    "2023-09-30",
    "2023-11-03",
    "000032019323000106",
    "R25.htm",
    "Revenue (Tables), Net Sales Disaggregated by Significant Products and Services",
    "2024-09-28",
    "2024-10-31",
    "2024-11-01",
    "https://www.apple.com/newsroom/2024/10/apple-reports-fourth-quarter-results/",
)
_FY2013 = Vintage(
    2013,
    "2013-09-28",
    "2013-10-30",
    "000119312513416534",
    "R32.htm",
    "Segment Information and Geographic Data (Tables), Net Sales by Product",
    "2014-09-27",
    "2014-10-20",
    "2014-10-27",
    "https://www.apple.com/uk/newsroom/2014/10/20Apple-Reports-Fourth-Quarter-Results/",
)

# Values transcribed from the named source vintages, in full USD millions.
# This registry has no target-year observations or estimates fitted to them.
_PRIOR_SALES = {
    "apple-iphone": ("iPhone", _FY2023, 200_583),
    "apple-mac": ("Mac", _FY2023, 29_357),
    "apple-ipad": ("iPad", _FY2023, 28_300),
    "apple-ipod": ("iPod", _FY2013, 4_411),
}


def apple_holdout(case_id: str, actual_sales_millions: int) -> dict:
    """Score a fixed prior-year forecast using a later filing's annual net sales.

    The baseline is a retrospective temporal holdout. At the simulated cutoff
    only the preceding full-year 10-K is used. Midyear observations are excluded.
    """
    product, vintage, previous_sales = _PRIOR_SALES[case_id]
    year = vintage.year
    source_id = f"apple-fy{year}-prior-sales"
    source_root = f"https://www.sec.gov/Archives/edgar/data/320193/{vintage.accession}/"
    source = {
        "id": source_id,
        "title": f"Apple FY{year} Form 10-K, annual net sales by product",
        "publisher": "Apple Inc. (filed with the U.S. SEC)",
        "published": vintage.filed,
        "url": source_root + vintage.table,
        "locator": f"{vintage.locator}, {product} row, FY{year} column (USD millions).",
        "description": "Original prior-year filing available at the simulated forecast cutoff.",
    }
    forecast = {
        "input_cutoff": vintage.filed,
        "input_period_end": vintage.fiscal_end,
        "input_source_id": source_id,
        "input_sales_usd_millions": previous_sales,
        "forecast_sales_usd_millions": previous_sales,
        "target_period_end": vintage.target_end,
        "issuer_results_announced": vintage.results_announced,
        "issuer_results_announcement_url": vintage.results_url,
        "actual_release_date": vintage.actual_filed,
        "actual_release_basis": "Publication of the target-year 10-K used for scoring.",
        "rule": "Carry the previous fiscal year's reported net sales forward unchanged.",
        "scope": (
            "Annual consolidated product-category sales in USD millions. "
            "FY2023 had 53 weeks and FY2024 had 52. This simple rule applies no calendar adjustment."
            if year == 2023
            else "Annual iPod category net sales in USD millions. Both fiscal years had 52 weeks. "
            "The original FY2013 iPod amount agrees with the FY2014 filing's FY2013 comparative."
        ),
        "study_design": "Retrospective holdout against a fixed persistence rule, independent of issuer guidance.",
    }
    comparison = compare(
        "Prior-year baseline versus actual net sales",
        previous_sales,
        actual_sales_millions,
        "USD million",
        basis="prior_year_baseline",
        source_ids=(source_id, f"apple-fy{year + 1}-sales-note"),
    )
    return {"forecast": forecast, "source": source, "comparison": comparison}
