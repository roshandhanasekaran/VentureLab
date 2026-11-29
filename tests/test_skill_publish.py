"""Publish behaviour: one packet, blocked figures, and draft versus rendered files."""

from decimal import Decimal

from tests.procedure_support import load_script
from venturelab.skill_tools import run_local_skill, skill_input_example
from venturelab.skills import SkillRegistry


def _run(payload):
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-publish")
    return run_local_skill(registry, pin, payload)


def test_a_draft_without_limitations_is_partial():
    data = skill_input_example("venturelab-publish")
    data["limitations"] = []
    result = _run(data)
    assert result["output"]["status"] == "draft"
    assert result["output"]["evidence_outcome"] == "insufficient_evidence"
    assert result["result"]["status"] == "partial"


def test_matching_fixture_is_a_draft_packet_not_a_rendered_file():
    screen = load_script("venturelab-publish", "screen.py")
    executed = _run(skill_input_example("venturelab-publish"))
    output = executed["output"]
    assert executed["result"]["status"] == "succeeded"
    assert output["fixture"] is True and output["status"] == "draft"
    assert output["decision_packet"]["figures"][0]["value"] == "2400"
    assert screen.packet_outcome(output) == "draft"
    assert screen.figure_units(output["decision_packet"]["figures"], "GBP")["outcome"] == "aligned"
    assert screen.loss_called_profit(Decimal("-33300"), output["decision_packet"]["recommendation"]) is False
    assert screen.loss_called_profit(Decimal("-33300"), "The cash increase is profit") is False
    assert screen.loss_called_profit(Decimal("-33300"), "The year produced a cash surplus") is False
    assert screen.loss_called_profit(Decimal("-33300"), "Collections put the vendor in the black") is True
    assert (
        screen.loss_called_profit(
            Decimal("-33300"), "Despite an earlier loss, this period is an operating profit"
        )
        is True
    )
    assert (
        screen.loss_called_profit(Decimal("-33300"), "Gross profit is 14400 beside an operating loss")
        is False
    )
    assert screen.loss_called_profit(Decimal("-33300"), "Operating loss with a cash increase") is False


def test_title_and_current_claim_stay_blocked_when_an_earlier_sentence_denies_profit():
    titled = skill_input_example("venturelab-publish")
    titled["operating_result"] = "-33300"
    titled["title"] = "We achieved operating profit"
    blocked = _run(titled)
    assert blocked["output"]["status"] == "blocked"
    assert blocked["result"]["status"] == "partial"
    split = skill_input_example("venturelab-publish")
    split["operating_result"] = "-33300"
    split["recommendation"] = "Last year was not a profit. We achieved operating profit."
    assert _run(split)["output"]["status"] == "blocked"
    gross = skill_input_example("venturelab-publish")
    gross["operating_result"] = "-33300"
    gross["title"] = "Gross profit"
    gross["recommendation"] = "Gross profit is 14400 beside the operating loss."
    drafted = _run(gross)
    assert drafted["output"]["status"] == "draft"
    assert drafted["result"]["status"] == "succeeded"


def test_operating_profit_is_blocked_and_gross_profit_is_reviewed():
    loss = skill_input_example("venturelab-publish")
    loss["operating_result"] = "-33300"
    loss["recommendation"] = "Despite an earlier loss, the current period is an operating profit."
    blocked = _run(loss)
    assert blocked["output"]["status"] == "blocked"
    assert blocked["output"]["operating_result"] == "-33300"
    assert blocked["result"]["status"] == "partial"
    gross = skill_input_example("venturelab-publish")
    gross["operating_result"] = "-33300"
    gross["recommendation"] = "Gross profit is 14400 beside an operating loss."
    drafted = _run(gross)
    assert drafted["output"]["status"] == "draft"
    assert drafted["result"]["status"] == "succeeded"
    assert drafted["output"]["decision_packet"]["operating_result"] == "-33300"
    assert any("Gross profit" in question for question in drafted["output"]["unresolved_questions"])
    vague = skill_input_example("venturelab-publish")
    vague["operating_result"] = "-33300"
    vague["recommendation"] = "The cash increase is profit."
    reviewed = _run(vague)
    assert reviewed["output"]["status"] == "draft"
    assert any("metric" in question for question in reviewed["output"]["unresolved_questions"])


def test_version_value_and_critical_findings_block_the_packet():
    screen = load_script("venturelab-publish", "screen.py")
    stale = skill_input_example("venturelab-publish")
    stale["figures"][0]["model_version"] = "old"
    blocked = _run(stale)
    assert blocked["result"]["status"] == "partial"
    assert blocked["output"]["status"] == "blocked" and blocked["output"]["decision_packet"] is None
    assert screen.packet_outcome(blocked["output"]) == "blocked"

    wrong = skill_input_example("venturelab-publish")
    wrong["figures"][0]["value"] = "24000"
    assert _run(wrong)["output"]["decision_packet"] is None

    finding = skill_input_example("venturelab-publish")
    finding["critical_findings"] = ["numeric mismatch"]
    assert _run(finding)["output"]["status"] == "blocked"

    units = screen.figure_units(
        [{"name": "Saving", "unit": "kWh", "metric_id": "saving"}],
        "GBP",
    )
    assert units["outcome"] == "blocked" and units["figures"] == ["Saving"]


def test_a_draft_without_figures_or_limitations_is_not_ready():
    screen = load_script("venturelab-publish", "screen.py")
    empty = skill_input_example("venturelab-publish")
    empty["figures"] = []
    output = _run(empty)["output"]
    assert output["status"] == "draft" and output["decision_packet"]["figures"] == []
    assert screen.packet_outcome(output) == "insufficient_evidence"
    bare = skill_input_example("venturelab-publish")
    bare["limitations"] = []
    assert screen.packet_outcome(_run(bare)["output"]) == "insufficient_evidence"
