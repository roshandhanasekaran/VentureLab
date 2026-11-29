from decimal import Decimal

import pytest

from venturelab.benchmarks.crowdfunding import CASE_IDS, run


@pytest.mark.parametrize(
    ("case_id", "goal", "pledged", "surplus", "percent", "backers"),
    [
        ("pebble-time", 500_000, 20_338_986, 19_838_986, "4067.7972", 78_471),
        ("oculus-rift", 250_000, 2_437_429, 2_187_429, "974.9716", 9_522),
        ("exploding-kittens", 10_000, 8_782_571, 8_772_571, "87825.71", 219_382),
        ("peak-design-travel-tripod", 500_000, 12_143_435, 11_643_435, "2428.687", 27_168),
    ],
)
def test_campaign_targets_and_population_reconciliation(case_id, goal, pledged, surplus, percent, backers):
    report = run(case_id)
    by_label = {row["label"]: row for row in report["comparisons"]}
    target = by_label["Funding goal versus final gross pledges"]
    assert (target["basis"], target["status"]) == ("target_outcome", "different")
    assert target["unit"] == "USD" and Decimal(target["calculated"]) == goal
    assert Decimal(target["published"]) == pledged and Decimal(target["delta"]) == -surplus
    assert Decimal(report["derived"]["pledged_percent_of_goal"]) == Decimal(percent)
    assert report["derived"]["pledges_above_goal_usd"] == surplus
    counted = by_label["Backers reconstructed from new and returning groups"]
    assert (counted["basis"], counted["status"]) == ("reconstruction", "exact")
    assert int(counted["calculated"]) == int(counted["published"]) == backers
    cash = by_label["Net cash paid to creator"]
    assert cash["status"] == "unknown" and cash["published"] is None
    (source,) = report["sources"]
    assert source["url"].startswith("https://www.kickstarter.com/projects/")
    assert source["community_url"] == source["url"] + "/community"
    assert source["published"] == report["inputs"]["campaign_start_display"]
    assert source["id"] in target["source_ids"] and source["id"] in counted["source_ids"]


def test_campaigns_have_four_distinct_original_projects():
    assert len(set(CASE_IDS)) == 4
    assert len({run(case_id)["sources"][0]["url"] for case_id in CASE_IDS}) == 4
