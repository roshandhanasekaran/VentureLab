"""Year-end cash alone cannot detect early recognition of prepaid subscriptions."""

from decimal import Decimal

from venturelab.skill_tools import run_fixture_stage


def test_commercial_pipeline_books_service_in_its_delivery_period():
    prior = {}
    for stage in ("intake", "scope", "market", "strategy", "finance"):
        prior[stage] = run_fixture_stage(stage, prior)
    months = prior["finance"]["commercial_forecast"]["months"]
    first_year = months[:12]
    assert [row["flows"]["starts"] for row in first_year] == [0, 0, 0, 0, 0, 1, 2, 2, 1, 2, 2, 2]

    def total(rows, field):
        return sum(Decimal(row["flows"][field]) for row in rows)

    for rows, site_months, starts, receipts, operating_result, cash in (
        (first_year, 45, 12, 57_600, -132_750, 6_850),
        (months[12:], 144, 0, 57_600, -96_480, -89_630),
    ):
        assert total(rows, "subscription_revenue") == 400 * site_months
        assert total(rows, "subscription_receipts") == receipts
        assert total(rows, "installation_revenue") == 6_000 * starts
        assert Decimal(rows[-1]["closing"]["deferred_revenue"]) == 39_600
        assert (
            Decimal(rows[-1]["closing"]["equity"]) - Decimal(rows[0]["opening"]["equity"]) == operating_result
        )
        assert Decimal(rows[-1]["closing"]["cash"]) == cash
