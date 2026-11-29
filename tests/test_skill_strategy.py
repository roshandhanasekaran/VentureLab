"""Strategy behaviour: capacity ranking, positioning, and assumption-only routes."""

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, skill_input_example


def _route(channel, buyers, conversion, limit, months):
    return {
        "channel": channel,
        "qualified_buyers": buyers,
        "conversion": conversion,
        "deployment_limit": limit,
        "sale_months": months,
    }


def test_no_route_inside_the_horizon_is_a_partial_result():
    from venturelab.skill_tools import run_local_skill
    from venturelab.skills import SkillRegistry

    registry = SkillRegistry.load()
    data = skill_input_example("venturelab-strategy")
    data["horizon_months"] = 4
    result = run_local_skill(registry, registry.pin("venturelab-strategy"), data)
    assert result["output"]["provisional_route"] is None
    assert result["output"]["evidence_outcome"] == "insufficient_evidence"
    assert result["result"]["status"] == "partial"


def test_fixture_ranks_direct_above_partner_and_stays_an_assumption():
    screen = load_script("venturelab-strategy", "screen.py")
    data = skill_input_example("venturelab-strategy")
    output = execute_skill("venturelab-strategy", data)
    assert output["fixture"] is True
    assert output["provisional_route"] == "direct"
    assert [route["starts"] for route in output["routes"]] == [12, 7]
    assert output["routes"][0]["channel"] == "direct"
    label = screen.route_label(output, competitor_count=0, workaround="Manual heating schedules")
    assert label["decision_status"] == "assumption_only"
    assert screen.positioning(segment=output["segment"], alternative=None, proof_ids=[])["statement"] is None
    linked = screen.positioning(
        segment="UK facilities teams",
        alternative="Manual heating schedules",
        proof_ids=["assumption:building-controls-v1"],
    )
    assert linked["outcome"] == "draft" and "share" not in linked["statement"]
    assert screen.partner_fit("partner", None)["outcome"] == "insufficient_evidence"
    assert (
        screen.pricing_experiment(price=None, success_criterion="one paid site", owner="analyst")["price"]
        is None
    )
    assert screen.framework_note("SWOT", informs_decision=False)["used"] is False
    assert screen.framework_note("SWOT", informs_decision=True)["support_status"] == "unreviewed"


def test_horizon_whole_buyers_and_ties_follow_the_local_rank():
    screen = load_script("venturelab-strategy", "screen.py")
    short = skill_input_example("venturelab-strategy")
    short["horizon_months"] = 5
    assert execute_skill("venturelab-strategy", short)["provisional_route"] == "partner"

    outside = skill_input_example("venturelab-strategy")
    outside["horizon_months"] = 4
    missed = execute_skill("venturelab-strategy", outside)
    assert missed["provisional_route"] is None
    assert screen.route_label(missed, competitor_count=2, workaround="manual")["route"] is None

    fraction = skill_input_example("venturelab-strategy")
    fraction["routes"] = [_route("direct", 1, "0.9", 10, 1)]
    assert execute_skill("venturelab-strategy", fraction)["routes"][0]["starts"] == 0

    tied = skill_input_example("venturelab-strategy")
    tied["routes"] = [_route("zeta", 10, "0.50", 10, 4), _route("alpha", 10, "0.50", 10, 4)]
    assert execute_skill("venturelab-strategy", tied)["provisional_route"] == "alpha"
    faster = skill_input_example("venturelab-strategy")
    faster["routes"] = [_route("alpha", 10, "0.50", 10, 6), _route("zeta", 10, "0.50", 10, 3)]
    assert execute_skill("venturelab-strategy", faster)["provisional_route"] == "zeta"

    capped = skill_input_example("venturelab-strategy")
    capped["routes"] = [_route("direct", 90, "1", 12, 6)]
    direct = execute_skill("venturelab-strategy", capped)
    assert direct["routes"][0]["starts"] == 12
    evidenced = screen.route_label(direct, competitor_count=1, workaround="manual schedules")
    assert evidenced["decision_status"] == "evidence_linked"


def test_invalid_conversion_and_empty_routes_fail_closed():
    invalid = skill_input_example("venturelab-strategy")
    invalid["routes"][0]["conversion"] = "1.5"
    with pytest.raises(ValueError):
        execute_skill("venturelab-strategy", invalid)
    empty = skill_input_example("venturelab-strategy")
    empty["routes"] = []
    with pytest.raises(ValueError):
        execute_skill("venturelab-strategy", empty)
