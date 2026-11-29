"""Currency and unit continuity through the registered finance procedure."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from venturelab.skill_tools import execute_skill, run_local_skill, skill_input_example, stage_assignment
from venturelab.skills import SkillRegistry

SKILL_ID = "venturelab-finance"


def test_legacy_inputs_match_explicit_gbp():
    data = skill_input_example(SKILL_ID)
    data.pop("currency")
    result = execute_skill(SKILL_ID, data)
    assert result["currency"] == "GBP"
    assert Decimal(result["customer"]["first_year_net_benefit"]) == 2400
    assert result == execute_skill(SKILL_ID, {**data, "currency": "GBP"})


@pytest.mark.parametrize("currency", ["USD", "EUR"])
def test_registered_skill_uses_one_currency_for_all_models(currency):
    registry = SkillRegistry.load()
    pin = registry.pin(SKILL_ID)
    assert pin.version == "1.1.0"
    data = skill_input_example(SKILL_ID)
    data.update(
        fixture=False,
        commercial_plan={
            "segment": "Offices",
            "channel": "direct",
            "first_year_starts": 6,
            "sale_months": 2,
        },
    )
    gbp = run_local_skill(registry, pin, data)
    actual = run_local_skill(registry, pin, {**data, "currency": currency})
    assert actual["result"]["status"] == "succeeded"
    assert actual["result"]["usage"]["billing_kind"] == "local"
    assert actual["tool_calls"] == ["read_project_sources", "calculate_finance"]
    assert actual["result"]["input_manifest_hash"] != gbp["result"]["input_manifest_hash"]
    output = actual["output"]
    assert output == {**gbp["output"], "currency": currency}
    assert Decimal(output["customer"]["first_year_roi"]) == Decimal(".20")
    assert Decimal(output["vendor_years"][0]["flows"]["operating_result"]) == -33300
    assert Decimal(output["scenarios"]["downside"]["first_year_net_benefit"]) == -4800

    previous = {
        "finance": output,
        "evidence_review": {"checks": []},
        "strategy": {"provisional_route": "direct", "segment": "Offices"},
    }
    for stage in ("funding", "independent_review", "publish"):
        skill_id, payload = stage_assignment(stage, previous)
        previous[stage] = execute_skill(skill_id, payload)
    assert previous["funding"]["currency"] == currency
    assert {c["unit"] for c in previous["independent_review"]["checks"]} == {currency}
    packet = previous["publish"]["decision_packet"]
    assert {f["unit"] for f in packet["figures"]} == {currency}
    previous["funding"]["currency"] = "GBP"
    with pytest.raises(ValueError, match="same reporting currency"):
        stage_assignment("publish", previous)


@pytest.mark.parametrize("currency", ["JPY", "KWD", "CAD", "usd", "", None])
def test_unsupported_reporting_currency_is_rejected(currency):
    with pytest.raises(ValidationError, match="currency"):
        execute_skill(SKILL_ID, {**skill_input_example(SKILL_ID), "currency": currency})


def test_mixed_currency_inputs_and_subcent_amounts_are_rejected():
    data = skill_input_example(SKILL_ID)
    data["currency"] = "USD"
    data["customer"]["currency"] = "EUR"
    with pytest.raises(ValueError, match="Invalid financial input fields"):
        execute_skill(SKILL_ID, data)
    del data["customer"]["currency"]
    data["vendor"]["installation_fee"] = "500.001"
    with pytest.raises(ValueError, match="cent precision"):
        execute_skill(SKILL_ID, data)
