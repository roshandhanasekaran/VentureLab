"""Reconstruct field and customer-energy comparisons for the CATALYST Navy retrofit."""

from decimal import Decimal, localcontext

from venturelab.finance.customer import metered_customer_value

from .comparison import compare

_REPORT_ID = "nrel-tp-5500-61072"
_SOURCE_IDS = (_REPORT_ID,)


def run() -> dict:
    """Replay printed measurements and weather-normalised estimates from the March 2014 report."""
    # T11, T14 and T17 contain independently displayed baseline and retrofit
    # annual estimates. T21 reports separate, rounded per-unit dollar results.
    buildings = [
        {
            "site": "BXtra 1235H",
            "units": 9,
            "baseline_kwh": 627061,
            "retrofit_kwh": 530564,
            "published_annual_saving_usd_per_unit": 4557,
            "table": 11,
        },
        {
            "site": "C27",
            "units": 1,
            "baseline_kwh": 23185,
            "retrofit_kwh": 21658,
            "published_annual_saving_usd_per_unit": 649,
            "table": 14,
        },
        {
            "site": "A13",
            "units": 1,
            "baseline_kwh": 38612,
            "retrofit_kwh": 36809,
            "published_annual_saving_usd_per_unit": 766,
            "table": 17,
        },
    ]
    baseline = sum(b["baseline_kwh"] for b in buildings)
    retrofit = sum(b["retrofit_kwh"] for b in buildings)
    installed = 166624
    tariff = Decimal("0.425")
    gross = metered_customer_value(
        baseline_kwh=baseline,
        retrofit_kwh=retrofit,
        tariff_per_kwh=tariff,
        annual_subscription=0,
        annual_maintenance=0,
        installation=installed,
    ).gross_annual_saving
    published_dollars = sum(b["units"] * b["published_annual_saving_usd_per_unit"] for b in buildings)
    # A weighted sum of 11 independently displayed nearest-dollar per-unit
    # amounts has a worst-case display error of ±$5.50 (nine share one row).
    roundoff = Decimal("0.5") * sum(b["units"] for b in buildings)
    with localcontext() as ctx:
        ctx.prec = 48
        base_daily = Decimal(4016) / 35
        post_daily = Decimal(5290) / 52
        daily_difference = base_daily - post_daily
        reduction_pct = 100 * daily_difference / base_daily
        payback = Decimal(installed) / gross
    return {
        "id": "catalyst",
        "product": "Transformative Wave CATALYST rooftop HVAC control retrofit",
        "period": "2013 field demonstration at Joint Base Pearl Harbor-Hickam, Hawaii",
        "inputs": {
            "currency": "USD",
            "normalised_annual_usage_by_building": buildings,
            "electricity_tariff_usd_per_kwh": str(tariff),
            "actual_installed_cost_usd": installed,
            "c27_raw": {
                "period": "2013-07-01 to 2013-11-09",
                "baseline_kwh": 4016,
                "baseline_days": 35,
                "retrofit_kwh": 5290,
                "retrofit_days": 52,
            },
        },
        "sources": [
            {
                "id": _REPORT_ID,
                "title": "RM12-2703 Advanced Rooftop Unit Control Retrofit Kit Field Demonstration",
                "publisher": "National Renewable Energy Laboratory for Naval Facilities Engineering Command",
                "published": "2014-03",
                "url": "https://www.osti.gov/servlets/purl/1127289",
                "sha256": "cf1aeb67a95b44163b94e23196980b0b7a090c1d8d56dac4c2a8d96e1e4da280",
                "locator": "Tables 11, 12, 14, 17 (printed pp. 29, 31, 32, 39); Tables 20–21 (p. 51); Table K-2 (p. 105)",
                "description": "NREL/TP-5500-61072; DOI 10.2172/1127289. Baseline and efficient-mode electricity use, installation and economics.",
            }
        ],
        "methods": {
            "C27 measured daily electricity saving": "Subtract average kWh per retained operating day for the two monitored modes.",
            "C27 measured percentage reduction": "Divide the difference of group means by the baseline group mean.",
            "Annual electricity savings": "Sum baseline minus efficient-mode use across three buildings, then divide kWh by 1000.",
            "Annual gross avoided electricity cost": (
                "Apply the report tariff to the weather-normalised energy difference through the metered customer model. "
                "Compare against 9 × $4,557 + $649 + $766 in Table 21. "
                "Each published per-unit value was rounded to a dollar, giving ±$5.50 on their weighted sum."
            ),
        },
        "comparisons": [
            compare(
                "C27 measured daily electricity saving",
                daily_difference,
                "13",
                "kWh per operating day",
                quantum="1",
                source_ids=_SOURCE_IDS,
            ),
            compare(
                "C27 measured percentage reduction",
                reduction_pct,
                "11",
                "percent",
                quantum="1",
                source_ids=_SOURCE_IDS,
            ),
            compare(
                "Annual electricity savings",
                Decimal(baseline - retrofit) / 1000,
                "100",
                "MWh per year",
                quantum="1",
                source_ids=_SOURCE_IDS,
            ),
            compare(
                "Annual gross avoided electricity cost",
                gross,
                published_dollars,
                "USD per year",
                quantum=str(2 * roundoff),
                source_ids=_SOURCE_IDS,
            ),
        ],
        "context": {
            "baseline_annual_kwh": baseline,
            "retrofit_annual_kwh": retrofit,
            "conditional_gross_energy_only_payback_years": format(payback, ".4f"),
            "published_payback": "in year 5",
            "published_savings_to_investment_ratio": "1.9",
        },
        "limitations": [
            "C27 had different sample sizes, weather and maintenance exclusions across modes. Its efficient-mode days averaged 0.9°F cooler.",
            "Annual usage is NREL's Honolulu typical-weather regression from field monitoring. Gross savings are calculated at the FY2013/FY2014 study tariff.",
            "The gross energy-only payback excludes recurring charges. The paper gives no separate annual monitoring fee. "
            "NREL reports payback in year five and uses a ten-year BLCC analysis with a 3% real discount rate, midyear convention, "
            "zero energy escalation and $14,000 replacement at year 7.5. The benchmark does not reconcile that payback or SIR.",
            "The installed price applies to these eleven retrofits. Baseline usage covers the rooftop equipment. Whole-building bills, current product pricing and other sites require separate evidence.",
        ],
    }
