from decimal import Decimal

import pytest

from venturelab.skill_tools import (
    STAGE_SKILLS,
    execute_skill,
    fixture_skill_inputs,
    run_fixture_stage,
    run_local_skill,
    skill_grants,
    skill_input_example,
)
from venturelab.skill_tools.gates import is_blocking
from venturelab.skills import SkillRegistry


def test_entire_catalog_is_pinned_executable_and_runs_only_local_grants():
    registry = SkillRegistry.load()
    examples = fixture_skill_inputs()
    assert len(examples) == 12 and set(examples) == {pin.skill_id for pin in registry.pins}
    for pin in registry.pins:
        result = run_local_skill(registry, pin, examples[pin.skill_id])
        assert result["output"]["fixture"] and result["result"]["usage"]["billing_kind"] == "fixture"
        assert result["tool_calls"] == skill_grants(pin.skill_id)
        assert result["content_hash"] == pin.content_hash
        expected = "partial" if is_blocking(result["output"]["evidence_outcome"]) else "succeeded"
        assert result["result"]["status"] == expected


def test_operator_inputs_bind_hash_and_disable_fixture_label():
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-market-sizing")
    data = skill_input_example(pin.skill_id)
    a = run_local_skill(registry, pin, data)
    assert a["output"]["annual_som_run_rate"] == "57600"
    data.pop("fixture")
    data["deployment_capacity"] = 2
    b = run_local_skill(registry, pin, data)
    assert b["output"]["annual_som_run_rate"] == "9600"
    assert b["result"]["usage"] == {"billing_kind": "local", "actual_cost_usd": "0"}
    assert b["result"]["input_manifest_hash"] != a["result"]["input_manifest_hash"]
    assert not b["output"]["fixture"]


def test_curriculum_conflict_and_technical_evidence():
    data = skill_input_example("venturelab-intake")
    data["requirements"].extend(
        {
            "deliverable": "Report",
            "applicability": "cohort",
            "word_limit": n,
            "source": "brief",
            "locator": loc,
        }
        for n, loc in [(1500, "p.1"), (1800, "p.3")]
    )
    result = execute_skill("venturelab-intake", data)["curriculum_map"][0]
    assert result["alignment"] == "conflict" and result["word_limit"] is None
    tech = skill_input_example("venturelab-feasibility")
    assert execute_skill("venturelab-feasibility", tech)["comparable_field_records"] == 0
    tech["trials"][0].update(environment="deployment", baseline="previous season")
    assert execute_skill("venturelab-feasibility", tech)["comparable_field_records"] == 1


def test_reposts_and_simulated_interviews_do_not_inflate_research_counts():
    data = skill_input_example("venturelab-signals")
    out = execute_skill("venturelab-signals", data)
    assert out["capture_count"] == 2 and out["origin_count"] == 1
    data = skill_input_example("venturelab-discovery")
    data["observations"][0]["reference"] = "imagined interview 1"
    assert not execute_skill("venturelab-discovery", data)["documented_interview_references"]
    data["observations"].append(
        {
            "kind": "interview",
            "reference": "notes:7",
            "role": "buyer",
            "insight": "Replaced controls last year",
        }
    )
    assert execute_skill("venturelab-discovery", data)["documented_interview_references"] == ["notes:7"]


def test_ip_and_route_use_actual_records_and_sales_cycle():
    data = skill_input_example("venturelab-ip")
    data["records"].append({**data["records"][0], "jurisdiction": "FR", "reported_status": "grant"})
    out = execute_skill("venturelab-ip", data)
    assert out["grant_records"] == out["application_records"] == 1
    assert out["families"] == out["ownership_to_check"]
    route = skill_input_example("venturelab-strategy")
    route["horizon_months"] = 5
    assert execute_skill("venturelab-strategy", route)["provisional_route"] == "partner"


def test_finance_funding_review_publication_and_learning_gates():
    finance = execute_skill("venturelab-finance", skill_input_example("venturelab-finance"))
    assert Decimal(finance["customer"]["first_year_roi"]) == Decimal(".20")
    assert Decimal(finance["vendor_years"][0]["flows"]["operating_result"]) == -33300
    assert len(finance["vendor_months"]) == 24
    assert Decimal(finance["scenarios"]["downside"]["first_year_net_benefit"]) == -4800
    funding = execute_skill("venturelab-funding", skill_input_example("venturelab-funding"))
    assert Decimal(funding["capital_to_maintain_buffer"]) == 9000
    assert Decimal(funding["unverified_committed"]) == 1000
    data = skill_input_example("venturelab-review")
    data["checks"][0]["actual"] = "24000"
    out = execute_skill("venturelab-review", data)
    assert out["decision"] == "repair"
    assert out["findings"][0]["severity"] == "critical"
    publish = skill_input_example("venturelab-publish")
    publish["figures"][0]["model_version"] = "old"
    report = execute_skill("venturelab-publish", publish)
    assert report["status"] == "blocked" and report["decision_packet"] is None
    publish["figures"][0].update(model_version=publish["model_version"], value="24000")
    assert execute_skill("venturelab-publish", publish)["status"] == "blocked"
    disputed = skill_input_example("venturelab-review")
    disputed["assertions"] = [
        {"assertion": "All sites saved 20%", "provenance": "observed", "locator": "p.1"}
    ]
    assert execute_skill("venturelab-review", disputed)["decision"] == "repair"
    lesson = skill_input_example("venturelab-learning")
    lesson["explanation"] = "Cash arrives before the monthly service."
    learning = execute_skill("venturelab-learning", lesson)
    assert Decimal(learning["first_month_cash_receipts"]) == 24000
    assert Decimal(learning["first_month_service_revenue"]) == 2000
    assert learning["progress"] == "awaiting_review"


def test_full_graph_assignments_consume_prior_outputs_and_use_all_skill_ids():
    stages = [
        "intake",
        "scope",
        "technology",
        "ip",
        "market",
        "signals",
        "evidence_review",
        "discovery",
        "strategy",
        "finance",
        "funding",
        "independent_review",
        "learning",
        "publish",
    ]
    previous = {}
    for stage in stages:
        previous[stage] = run_fixture_stage(stage, previous)
        if stage == "strategy":
            previous[stage]["segment"] = "Operator-selected schools"
    assert set(STAGE_SKILLS[s] for s in stages) == {
        s.removeprefix("venturelab-") for s in fixture_skill_inputs()
    }
    assert previous["independent_review"]["decision"] == "accept"
    commercial = previous["finance"]["commercial_forecast"]
    assert commercial["plan"]["segment"] == "Operator-selected schools"
    assert sum(p["flows"]["starts"] for p in commercial["months"]) == 12
    assert Decimal(previous["finance"]["vendor_years"][0]["closing"]["active_sites"]) == 60
    assert previous["funding"]["receipt_basis"] == "scenario"
    assert previous["funding"]["schedule"][-1]["closing_cash"] == commercial["months"][-1]["closing"]["cash"]
    assert previous["learning"]["progress"] == "awaiting_explanation"
    assert "Operator-selected schools" in previous["publish"]["decision_packet"]["recommendation"]
    finance = previous["finance"]
    finance["customer"]["first_year_net_benefit"] = "9999"
    previous["independent_review"] = run_fixture_stage("independent_review", previous)
    assert previous["independent_review"]["decision"] == "repair"
    assert run_fixture_stage("publish", previous)["status"] == "blocked"


def test_tool_bounds_and_wire_validation():
    data = skill_input_example("venturelab-review")
    with pytest.raises(ValueError):
        execute_skill("venturelab-review", {**data, "unexpected": True})
    data["checks"][0]["actual"] = "NaN"
    with pytest.raises(ValueError):
        execute_skill("venturelab-review", data)
    with pytest.raises(ValueError, match="256 KiB"):
        execute_skill("venturelab-intake", {"project": "x" * (256 * 1024)})
