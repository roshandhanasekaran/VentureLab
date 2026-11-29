"""Market-sizing behaviour: bottom-up SOM, headline rejection, and source gaps."""

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, skill_input_example


def test_lowercase_currency_does_not_size_a_market():
    data = skill_input_example("venturelab-market-sizing")
    data["currency"] = "gbp"
    with pytest.raises(ValueError):
        execute_skill("venturelab-market-sizing", data)


def test_fixture_som_is_deployment_bound_and_not_a_sourced_market():
    screen = load_script("venturelab-market-sizing", "size.py")
    data = skill_input_example("venturelab-market-sizing")
    output = execute_skill("venturelab-market-sizing", data)
    explained = screen.explain(data)
    assert output["fixture"] is True
    assert output["annual_tam"] == "4800000"
    assert output["annual_sam"] == "1920000"
    assert output["annual_som_run_rate"] == "57600"
    assert output["obtainable_units"] == 12
    assert output["scope"]["year"] == 2026
    assert explained["som_limit"] == "deployment_capacity"
    assert explained["lead_constraints"] == ["sales_capacity"]
    assert explained["obtainable_units"] == 12
    assert format(explained["annual_som_run_rate"], "f") == output["annual_som_run_rate"]
    assert screen.input_status(data)["outcome"] == "insufficient_evidence"
    assert screen.alternatives_outcome(output["alternatives"]) == "recorded"


def test_binding_constraint_moves_from_deployment_to_conversion_and_lead_pool():
    screen = load_script("venturelab-market-sizing", "size.py")
    converted = skill_input_example("venturelab-market-sizing")
    converted["deployment_capacity"] = 100
    output = execute_skill("venturelab-market-sizing", converted)
    explained = screen.explain(converted)
    assert output["obtainable_units"] == 22
    assert output["annual_som_run_rate"] == "105600"
    assert explained["som_limit"] == "whole_wins_after_conversion"

    leads = skill_input_example("venturelab-market-sizing")
    leads.update(conversion="1", deployment_capacity=1000, channel_reach=120, sales_capacity=90)
    output = execute_skill("venturelab-market-sizing", leads)
    explained = screen.explain(leads)
    assert output["obtainable_units"] == 90
    assert explained["som_limit"] == "lead_pool"
    assert explained["lead_constraints"] == ["sales_capacity"]


def test_invalid_counts_old_years_and_headline_shares_do_not_invent_a_market():
    screen = load_script("venturelab-market-sizing", "size.py")
    dated = skill_input_example("venturelab-market-sizing")
    dated["year"] = 2019
    output = execute_skill("venturelab-market-sizing", dated)
    assert output["scope"]["year"] == 2019
    assert screen.explain(dated)["year"] == 2019

    oversized = skill_input_example("venturelab-market-sizing")
    oversized["serviceable_units"] = 5000
    with pytest.raises(ValueError):
        execute_skill("venturelab-market-sizing", oversized)
    percent = skill_input_example("venturelab-market-sizing")
    percent["conversion"] = "20"
    with pytest.raises(ValueError):
        execute_skill("venturelab-market-sizing", percent)

    sites = screen.dedupe_sites(
        [
            {"site_id": "hq"},
            {"site_id": "hq"},
            {"site_id": "annex"},
        ]
    )
    assert sites["unique_sites"] == 2 and sites["duplicate_ids"] == ["hq"]
    assert screen.dedupe_sites([{"site_id": ""}])["unique_sites"] is None

    mismatch = screen.reconcile_top_down(
        bottom_up={
            "geography": "UK",
            "year": 2026,
            "buying_unit": "site",
            "currency": "GBP",
            "amount": "1920000",
        },
        top_down={
            "geography": "UK",
            "year": 2019,
            "buying_unit": "site",
            "currency": "GBP",
            "amount": "9000000000",
        },
    )
    assert mismatch["outcome"] == "unreconciled" and mismatch["reconciled_amount"] is None
    missing = screen.reconcile_top_down(
        bottom_up={"geography": "UK", "year": 2026, "buying_unit": "site", "currency": "GBP"},
        top_down={"geography": "UK", "year": 2026, "buying_unit": "site", "currency": "GBP", "amount": None},
    )
    assert missing["outcome"] == "insufficient_evidence"
    blank = skill_input_example("venturelab-market-sizing")
    blank["alternatives"] = []
    assert execute_skill("venturelab-market-sizing", blank)["annual_som_run_rate"] == "57600"
    assert screen.alternatives_outcome([]) == "insufficient_evidence"


def test_same_scenario_values_do_not_create_a_spread_and_assumptions_can_be_labelled():
    screen = load_script("venturelab-market-sizing", "size.py")
    base = skill_input_example("venturelab-market-sizing")
    clone = skill_input_example("venturelab-market-sizing")
    assert (
        execute_skill("venturelab-market-sizing", base)["annual_som_run_rate"]
        == execute_skill("venturelab-market-sizing", clone)["annual_som_run_rate"]
    )
    labelled = dict(base)
    labelled["input_sources"] = {
        name: "assumption:building-controls-v1"
        for name in (
            "total_units",
            "serviceable_units",
            "channel_reach",
            "sales_capacity",
            "deployment_capacity",
            "annual_price",
            "conversion",
        )
    }
    status = screen.input_status(labelled)
    assert status == {"outcome": "traceable", "missing": []}
    labelled["input_sources"]["annual_price"] = "memory"
    assert "annual_price" in screen.input_status(labelled)["missing"]
    labelled["input_sources"]["annual_price"] = "source:"
    assert screen.input_status(labelled)["outcome"] == "insufficient_evidence"
    conditional = execute_skill("venturelab-market-sizing", labelled)
    assert conditional["annual_som_run_rate"] == "57600"
    assert conditional["evidence_outcome"] == "insufficient_evidence"
    assert conditional["unresolved_questions"]


def test_one_unrelated_source_does_not_clear_the_other_market_inputs():
    labelled = skill_input_example("venturelab-market-sizing")
    labelled["input_sources"] = {"note": "source:unrelated-brochure"}
    labelled["alternatives"] = ["Manual heating schedules"]
    output = execute_skill("venturelab-market-sizing", labelled)
    assert output["annual_som_run_rate"] == "57600"
    assert output["evidence_outcome"] == "insufficient_evidence"
    assert "total_units" in " ".join(output["unresolved_questions"])
    assert "annual_price" in " ".join(output["unresolved_questions"])
    assert "conversion" in " ".join(output["unresolved_questions"])


def test_helper_floor_matches_market_size_below_a_rounded_integer():
    from decimal import localcontext

    screen = load_script("venturelab-market-sizing", "size.py")
    payload = skill_input_example("venturelab-market-sizing")
    payload.update(
        channel_reach=10,
        sales_capacity=10,
        serviceable_units=10,
        deployment_capacity=100,
        conversion="0.29999999999999999999999999999",
    )
    with localcontext() as ctx:
        ctx.prec = 8
        explained = screen.explain(payload)
    assert explained["obtainable_units"] == 2
