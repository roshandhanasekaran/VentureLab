"""Reconstruct consolidated FY2024 Dropbox subscription and operating metrics."""

from decimal import Decimal, localcontext

from venturelab.finance import subscription_kpis

from .comparison import compare

_SOURCE_ID = "dropbox-fy2024-10k"
_FILING = "https://www.sec.gov/Archives/edgar/data/1467623/000146762325000011/dbx-20241231.htm"
_MILLION = Decimal(1_000_000)


def run() -> dict:
    """Compare independent calculations with the reported annual results in the 10-K."""
    # Source presentation: money in USD millions to one decimal, users in millions to two.
    revenue_m = Decimal("2548.2")
    cost_m = Decimal("445.1")
    operating_expenses_m = Decimal("1616.9")
    opening_users_m = Decimal("18.12")
    closing_users_m = Decimal("18.22")
    revenue = revenue_m * _MILLION
    cost = cost_m * _MILLION
    operating_expenses = operating_expenses_m * _MILLION
    opening_users = int(opening_users_m * _MILLION)
    closing_users = int(closing_users_m * _MILLION)
    kpis = subscription_kpis(
        currency="USD",
        annual_revenue=revenue,
        annual_cost_of_revenue=cost,
        opening_paying_units=opening_users,
        closing_paying_units=closing_users,
    )

    # Both endpoints of the user average are rounded to 0.01m, so the average
    # also has a worst-case half-step of 0.005m. Bounds use the opposite ratio
    # endpoints and come entirely from input display resolution.
    with localcontext() as ctx:
        ctx.prec = 50
        money_half_step = Decimal("0.05") * _MILLION
        users_half_step = Decimal("0.005") * _MILLION
        arpu_bounds = (
            (revenue - money_half_step) / (kpis.average_paying_units + users_half_step),
            (revenue + money_half_step) / (kpis.average_paying_units - users_half_step),
        )
        gross_margin_percent = kpis.gross_margin * 100

    source_ids = (_SOURCE_ID,)
    return {
        "id": "dropbox",
        "product": "Dropbox subscription platform (consolidated company)",
        "period": "Fiscal year ended 2024-12-31",
        "inputs": {
            "currency": "USD",
            "annual_revenue_usd": str(int(revenue)),
            "annual_cost_of_revenue_usd": str(int(cost)),
            "annual_operating_expenses_usd": str(int(operating_expenses)),
            "opening_paying_units_2023_12_31": opening_users,
            "closing_paying_units_2024_12_31": closing_users,
            "displayed_millions": {
                "revenue_usd": str(revenue_m),
                "cost_of_revenue_usd": str(cost_m),
                "operating_expenses_usd": str(operating_expenses_m),
                "opening_paying_users": str(opening_users_m),
                "closing_paying_users": str(closing_users_m),
            },
            "display_step_usd": 100_000,
            "display_step_paying_units": 10_000,
        },
        "sources": [
            {
                "id": _SOURCE_ID,
                "title": "Dropbox, Inc. FY2024 Form 10-K",
                "publisher": "Dropbox, Inc. (filed with the U.S. Securities and Exchange Commission)",
                "published": "2025-02-21",
                "url": _FILING,
                "locator": (
                    "Item 7, pp. 52–53, Paying users and Average revenue per paying user; "
                    "p. 59, Cost of revenue, gross profit, and gross margin; "
                    "Item 8, p. 74, Consolidated Statements of Operations, FY2024 column."
                ),
                "description": "Dropbox's annual filing reports the operating inputs, KPI definitions and comparisons.",
            }
        ],
        "methods": {
            "Gross profit": "Full-year GAAP revenue less cost of revenue, in USD.",
            "Operating income": "Reconstructed gross profit less total annual operating expenses, in USD.",
            "Gross margin": "Reconstructed gross profit divided by revenue, expressed as a percentage.",
            "Annual ARPU": (
                "Full-year revenue divided by the arithmetic mean of opening and closing paying units "
                f"({kpis.average_paying_units:,.0f} using the displayed counts). The annual filing "
                "reports ARPU to cents. The comparison also accounts for the precision of revenue and counts."
            ),
        },
        "comparisons": [
            compare(
                "Gross profit", kpis.gross_profit, Decimal("2103.1") * _MILLION, "USD", source_ids=source_ids
            ),
            compare(
                "Operating income",
                kpis.gross_profit - operating_expenses,
                Decimal("486.2") * _MILLION,
                "USD",
                source_ids=source_ids,
            ),
            compare(
                "Gross margin", gross_margin_percent, "83", "percent", quantum="1", source_ids=source_ids
            ),
            compare(
                "Annual ARPU",
                kpis.annual_arpu,
                "140.23",
                "USD per paying user-year",
                quantum="0.01",
                input_bounds=arpu_bounds,
                source_ids=source_ids,
            ),
        ],
        "limitations": [
            "All values pertain to consolidated Dropbox, including acquired offerings. The user metric "
            "can count multiple paid licenses per person and counts customers for certain transactional products.",
            "Opening and closing user counts are published to 0.01 million and annual revenue to "
            "USD 0.1 million. ARPU can only be reconstructed to a range around the point estimate.",
            "These results reconcile historical accounts. Customer savings, renewal rates, monthly "
            "cohorts and future demand would each need additional evidence.",
        ],
    }
