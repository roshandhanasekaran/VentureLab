"""Apple product-line sales growth reconstructed from two consecutive fiscal years."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from .comparison import compare


@dataclass(frozen=True)
class Filing:
    year: int
    previous_end: str
    current_end: str
    filed: str
    directory: str
    form: str
    revenue_table: str
    comparison_locator: str
    fiscal_calendar: str


FY2024 = Filing(
    2024,
    "2023-09-30",
    "2024-09-28",
    "2024-11-01",
    "000032019324000123",
    "aapl-20240928.htm",
    "R26.htm",
    "Item 7, p. 23, Products and Services Performance",
    "FY2024 spans 52 weeks and FY2023 spans 53. The reported comparison uses each full fiscal year.",
)
FY2014 = Filing(
    2014,
    "2013-09-28",
    "2014-09-27",
    "2014-10-27",
    "000119312514383437",
    "d783162d10k.htm",
    "R32.htm",
    "Item 7, p. 27, Sales Data, Net Sales by Product and Unit Sales by Product",
    "FY2014 and FY2013 both span 52 weeks.",
)


@dataclass(frozen=True)
class Series:
    previous: int
    current: int
    reported_change_pct: int


@dataclass(frozen=True)
class DeviceCase:
    product: str
    filing: Filing
    net_sales_usd_millions: Series
    units_thousands: Series | None = None


CASES = {
    "apple-iphone": DeviceCase("iPhone", FY2024, Series(200_583, 201_183, 0)),
    "apple-mac": DeviceCase("Mac", FY2024, Series(29_357, 29_984, 2)),
    "apple-ipad": DeviceCase("iPad", FY2024, Series(28_300, 26_694, -6)),
    "apple-ipod": DeviceCase("iPod", FY2014, Series(4_411, 2_286, -48), Series(26_379, 14_377, -45)),
}


def _growth(label: str, series: Series, source_ids: tuple[str, ...]) -> dict:
    with localcontext() as context:
        context.prec = 50
        change_pct = Decimal(series.current - series.previous) * 100 / series.previous
        return compare(
            label, change_pct, str(series.reported_change_pct), "percent", quantum="1", source_ids=source_ids
        )


def run(case_id: str) -> dict:
    case = CASES[case_id]
    filing = case.filing
    prefix = f"apple-fy{filing.year}"
    input_id, comparison_id = f"{prefix}-sales-note", f"{prefix}-10k"
    source_root = f"https://www.sec.gov/Archives/edgar/data/320193/{filing.directory}/"
    source = {"publisher": "Apple Inc. (filed with the U.S. SEC)", "published": filing.filed}
    inputs = {
        "currency": "USD",
        "previous_period_end": filing.previous_end,
        "current_period_end": filing.current_end,
        "previous_net_sales_usd_millions": case.net_sales_usd_millions.previous,
        "current_net_sales_usd_millions": case.net_sales_usd_millions.current,
    }
    label = "Year-over-year net sales change"
    method = "Subtract the prior-year amount from the current-year amount, then divide by the prior-year amount and multiply by 100."
    methods = {label: method}
    comparisons = [_growth(label, case.net_sales_usd_millions, (input_id, comparison_id))]
    limitations = [
        filing.fiscal_calendar,
        "The reported rows aggregate models across the product line. These historical changes alone cannot establish demand for a new product.",
    ]
    if case.units_thousands is not None:
        units = case.units_thousands
        inputs.update(
            previous_unit_sales_thousands=units.previous, current_unit_sales_thousands=units.current
        )
        label = "Year-over-year unit sales change"
        methods[label] = (
            "Apply the same growth calculation to the two annual device counts, reported in thousands."
        )
        comparisons.append(_growth(label, units, (comparison_id,)))
    if case.product == "iPhone":
        methods["Year-over-year net sales change"] += (
            " Apple's change column displays a dash at whole-percent precision. Its accompanying narrative describes relatively flat sales."
        )
    return {
        "id": case_id,
        "product": f"Apple {case.product}",
        "fixture": False,
        "period": f"Fiscal year ended {filing.current_end} versus {filing.previous_end}",
        "inputs": inputs,
        "sources": [
            {
                **source,
                "id": input_id,
                "title": f"Apple FY{filing.year} Form 10-K, product net sales",
                "url": source_root + filing.revenue_table,
                "locator": f"{case.product} net sales row, FY{filing.year} and FY{filing.year - 1} columns (USD millions).",
                "description": "Financial statement disclosure supplies both annual sales amounts.",
            },
            {
                **source,
                "id": comparison_id,
                "title": f"Apple FY{filing.year} Form 10-K, management discussion",
                "url": source_root + filing.form,
                "locator": f"{filing.comparison_locator}, {case.product} row, FY{filing.year} Change column.",
                "description": "Management separately reports the percentage change rounded to whole percent.",
            },
        ],
        "methods": methods,
        "comparisons": comparisons,
        "limitations": limitations,
    }
