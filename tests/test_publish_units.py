"""Check published values against the pinned model's units through the registered skill."""

import pytest

from venturelab.skill_tools import run_local_skill, skill_input_example, stage_assignment
from venturelab.skills import SkillRegistry


def publish(payload):
    registry = SkillRegistry.load()
    return run_local_skill(registry, registry.pin("venturelab-publish"), payload)


@pytest.mark.parametrize("fixture", [True, False])
def test_packet_keeps_its_fixture_label_when_detached_from_the_run(fixture):
    payload = skill_input_example("venturelab-publish") | {"fixture": fixture, "title": "Controls case"}
    packet = publish(payload)["output"]["decision_packet"]
    assert packet["fixture"] is fixture
    assert packet["title"] == ("DEMO / FIXTURE · Controls case" if fixture else "Controls case")


@pytest.mark.parametrize("wrong_unit", ["USD", "GBP million", "USD million"])
def test_matching_value_with_wrong_currency_or_scale_blocks_packet(wrong_unit):
    payload = skill_input_example("venturelab-publish")
    payload["figures"][0]["unit"] = wrong_unit
    run = publish(payload)
    assert run["result"]["status"] == "partial"
    result = run["output"]
    assert result["status"] == "blocked" and result["decision_packet"] is None
    assert result["unit_check"]["mismatched_metric_ids"] == ["customer_year_one_net"]
    assert any(
        "model unit 'GBP'" in issue and repr(wrong_unit) in issue for issue in result["blocking_issues"]
    )


def test_unit_map_is_derived_from_model_and_pinned_to_its_version():
    # Change one source value and switch currencies away from the default fixture.
    previous = {
        "finance": {
            "currency": "EUR",
            "customer": {"first_year_net_benefit": "12.50"},
            "assumptions_version": "eur-model-v4",
        },
        "funding": {"currency": "EUR", "capital_to_maintain_buffer": "300.25"},
        "independent_review": {"findings": []},
        "strategy": {"provisional_route": "partner", "segment": "Hospitals"},
    }
    _, payload = stage_assignment("publish", previous)
    assert payload["model_units"] == {"customer_year_one_net": "EUR", "buffer_gap": "EUR"}
    run = publish(payload)
    packet = run["output"]["decision_packet"]
    assert run["skill_version"] == "1.1.0"
    assert packet["model_version"] == "eur-model-v4"
    assert packet["unit_check"]["status"] == "verified"
    assert {f["metric_id"]: (f["unit"], f["value"]) for f in packet["figures"]} == {
        "customer_year_one_net": ("EUR", "12.50"),
        "buffer_gap": ("EUR", "300.25"),
    }
    payload["figures"][0]["model_version"] = "eur-model-v3"
    assert publish(payload)["output"]["decision_packet"] is None


def test_absent_legacy_unit_map_retains_explicitly_unverified_draft():
    payload = skill_input_example("venturelab-publish")
    del payload["model_units"]
    output = publish(payload)["output"]
    assert output["status"] == "draft"
    assert output["decision_packet"]["unit_check"] == output["unit_check"]
    assert output["unit_check"]["status"] == "unverified"
    assert output["unit_check"]["unverified_metric_ids"] == ["customer_year_one_net"]


def test_different_metrics_in_same_packet_can_have_different_units():
    payload = skill_input_example("venturelab-publish")
    payload["model_metrics"]["roi"] = "0.20"
    payload["model_units"]["roi"] = "fraction"
    payload["figures"].append(
        {
            "metric_id": "roi",
            "name": "First-year ROI",
            "value": "0.20",
            "unit": "fraction",
            "model_version": payload["model_version"],
        }
    )
    assert publish(payload)["output"]["unit_check"]["status"] == "verified"
    payload["figures"][1]["unit"] = "percent"
    assert publish(payload)["output"]["unit_check"]["mismatched_metric_ids"] == ["roi"]


def test_partial_new_unit_map_cannot_inherit_legacy_treatment():
    payload = skill_input_example("venturelab-publish")
    payload["model_units"] = {}
    output = publish(payload)["output"]
    assert output["status"] == "blocked" and output["decision_packet"] is None
    assert output["unit_check"]["unverified_metric_ids"] == ["customer_year_one_net"]
