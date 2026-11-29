"""Replay a published Nintendo Switch launch shipment forecast against its later outcome."""

from decimal import Decimal, localcontext

from .comparison import compare

_FORECAST_ID = "nintendo-fy2017-interim-qa"
_OUTCOME_ID = "nintendo-fy2017-results-briefing"
_FORECAST_UNITS = 2_000_000
_REPORTED_SHIPMENTS = 2_740_000
_LABEL = "Launch-month hardware shipments"


def run() -> dict:
    """Freeze the issuer's forecast before scoring the separately sourced outcome."""
    forecast = Decimal(_FORECAST_UNITS)
    actual = Decimal(_REPORTED_SHIPMENTS)
    excess = actual - forecast
    with localcontext() as context:
        context.prec = 32
        beat_percent = (100 * excess / forecast).quantize(Decimal("0.01"))
        absolute_percent_error = (100 * abs(excess) / actual).quantize(Decimal("0.01"))
    return {
        "id": "nintendo",
        "product": "Nintendo Switch launch hardware, worldwide",
        "period": "March 2017 launch shipments through 2017-03-31",
        "inputs": {
            "forecast_source_id": _FORECAST_ID,
            "forecast_announced": "2016-10-27",
            "information_cutoff": "2016-11-01",
            "forecast_units": _FORECAST_UNITS,
            "target_at_cutoff": "Worldwide hardware shipments in the March 2017 launch month, through fiscal year-end.",
        },
        "outcome": {
            "source_id": _OUTCOME_ID,
            "public_launch_date": "2017-03-03",
            "shipment_window_end": "2017-03-31",
            "published": "2017-04-28",
            "reported_millions": "2.74",
            "reported_units": _REPORTED_SHIPMENTS,
        },
        "sources": [
            {
                "id": _FORECAST_ID,
                "title": "Semi-Annual Financial Results Briefing for Fiscal Year Ending March 2017, Q & A Summary",
                "publisher": "Nintendo Co., Ltd.",
                "published": "2016-10-27",
                "english_update": "2016-11-01",
                "url": "https://www.nintendo.co.jp/ir/pdf/2016/161028e.pdf",
                "locator": "Page 5, Q12 and president Tatsumi Kimishima's A12.",
                "sha256": "af8823360df140c9e6b0d73d1a89c1249c469077bbe461fb918bb119253d2a02",
                "description": "The prelaunch briefing sets a two-million-unit hardware shipment forecast "
                "and identifies March as the sole shipping month in that fiscal year.",
            },
            {
                "id": _OUTCOME_ID,
                "title": "Financial Results Briefing for Fiscal Year Ending March 2017, Presentation Material",
                "publisher": "Nintendo Co., Ltd.",
                "published": "2017-04-28",
                "url": "https://www.nintendo.co.jp/ir/pdf/2017/170428_2e.pdf",
                "locator": "Page 2, opening Nintendo Switch slide and speaker notes.",
                "sha256": "829cb3d3abf490e4409bf3ca4b9d635bf61b9655010129c2886277c4b57c3634",
                "description": "Nintendo dates the launch to March 3 and reports 2.74 million hardware units "
                "shipped through March. The adjacent slide reports a separate US retail measure.",
            },
        ],
        "methods": {
            _LABEL: "Use the prelaunch issuer point forecast unchanged. Compare it with the later "
            "worldwide hardware shipment disclosure at the issuer's reported precision.",
        },
        "comparisons": [
            compare(
                _LABEL,
                forecast,
                actual,
                "hardware units",
                basis="issuer_forecast",
                quantum="10000",
                source_ids=(_FORECAST_ID, _OUTCOME_ID),
            )
        ],
        "forecast_error": {
            "actual_minus_forecast_units": int(excess),
            "actual_above_forecast_percent_of_forecast": str(beat_percent),
            "absolute_error_percent_of_actual": str(absolute_percent_error),
        },
        "limitations": [
            "This is a retrospective evaluation of one public issuer forecast. It measures the size of "
            "Nintendo's forecast error and provides a check on VentureLab's scoring.",
            "The outcome measures global channel shipments. Retail sell-through, geographic subsets, "
            "software units and lifetime shipments after March fall outside this comparison.",
            "Nintendo reports the outcome in millions to two decimal places. The unit conversion "
            "preserves that published precision.",
        ],
    }
