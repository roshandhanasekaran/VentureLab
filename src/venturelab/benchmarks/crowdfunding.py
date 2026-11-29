"""Historical Kickstarter campaign outcomes and separate backer-count reconciliations."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from .comparison import compare


@dataclass(frozen=True)
class Campaign:
    product: str
    creator: str
    path: str
    start: str
    end: str
    goal_usd: int
    pledged_usd: int
    headline_backers: int
    new_backers: int
    returning_backers: int


_CAMPAIGNS = {
    "pebble-time": Campaign(
        "Pebble Time smartwatch",
        "Pebble Technology",
        "getpebble/pebble-time-awesome-smartwatch-no-compromises",
        "2015-02-24",
        "2015-03-28",
        500_000,
        20_338_986,
        78_471,
        35_098,
        43_373,
    ),
    "oculus-rift": Campaign(
        "Oculus Rift development kit",
        "Oculus",
        "1523379957/oculus-rift-step-into-the-game",
        "2012-08-01",
        "2012-09-01",
        250_000,
        2_437_429,
        9_522,
        4_163,
        5_359,
    ),
    "exploding-kittens": Campaign(
        "Exploding Kittens card game",
        "Exploding Kittens",
        "elanlee/exploding-kittens",
        "2015-01-20",
        "2015-02-20",
        10_000,
        8_782_571,
        219_382,
        95_583,
        123_799,
    ),
    "peak-design-travel-tripod": Campaign(
        "Peak Design Travel Tripod",
        "Peak Design",
        "peak-design/travel-tripod-by-peak-design",
        "2019-05-21",
        "2019-07-18",
        500_000,
        12_143_435,
        27_168,
        9_086,
        18_082,
    ),
}
CASE_IDS = tuple(_CAMPAIGNS)


def run(case_id: str) -> dict:
    """Return the original funding target, observed gross pledges and a separate count check."""
    case = _CAMPAIGNS[case_id]
    url = "https://www.kickstarter.com/projects/" + case.path
    source_id = f"{case_id}-kickstarter"
    with localcontext() as ctx:
        ctx.prec = 40
        coverage = Decimal(case.pledged_usd) * 100 / case.goal_usd
    surplus = case.pledged_usd - case.goal_usd
    return {
        "id": case_id,
        "product": case.product,
        "period": f"{case.start} to {case.end} (campaign funding period as displayed)",
        "inputs": {
            "currency": "USD",
            "campaign_start_display": case.start,
            "campaign_end_display": case.end,
            "published_goal_usd": case.goal_usd,
            "final_gross_pledged_usd": case.pledged_usd,
            "headline_backers": case.headline_backers,
            "first_time_kickstarter_backers": case.new_backers,
            "returning_kickstarter_backers": case.returning_backers,
        },
        "sources": [
            {
                "id": source_id,
                "title": f"{case.product} — original campaign and Community tab",
                "publisher": f"{case.creator} on Kickstarter",
                "published": case.start,
                "url": url,
                "community_url": url + "/community",
                "locator": "Campaign: headline, pledged of goal, backers and Funding period. "
                "Community tab: New Backers and Returning Backers.",
                "description": "The publication date is the campaign launch. The campaign and "
                "Community tab are two views of the same platform record.",
            }
        ],
        "comparisons": [
            compare(
                "Funding goal versus final gross pledges",
                case.goal_usd,
                case.pledged_usd,
                "USD",
                basis="target_outcome",
                source_ids=(source_id,),
            ),
            compare(
                "Backers reconstructed from new and returning groups",
                case.new_backers + case.returning_backers,
                case.headline_backers,
                "backers",
                source_ids=(source_id,),
            ),
            compare("Net cash paid to creator", None, None, "USD", source_ids=(source_id,)),
        ],
        "derived": {
            "pledges_above_goal_usd": surplus,
            "pledged_percent_of_goal": format(coverage, "f"),
        },
        "methods": {
            "Target comparison": "The announced funding goal is the baseline; final gross pledges "
            "are the observed outcome. The comparison delta is goal minus pledges.",
            "Funding coverage": "100 × final gross pledges / announced goal. Pledges above goal "
            "are final gross pledges minus announced goal.",
            "Backer count": "Sum the two disjoint platform-history groups from the Community tab "
            "and compare to the separately displayed campaign headline.",
        },
        "limitations": [
            "Net payout is unknown from the cited record. The pledge tally excludes evidence of "
            "actual settlement, platform/processing fees, failed collections and refunds.",
            "The campaign totals cannot establish product units delivered, recognised revenue, "
            "profitability, repeat demand or customer return on investment.",
            "The funding goal is a creator-set threshold. The realised surplus measures campaign "
            "performance against that target, without establishing forecast accuracy.",
            "Kickstarter renders calendar dates in its display timezone. An adjacent end date can "
            "appear in a different locale. Cohort counts describe prior backing on Kickstarter, "
            "including projects by other creators.",
        ],
    }
