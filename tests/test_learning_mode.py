"""A lesson explains the method before asking for a decision. Reports do not master it."""

from decimal import Decimal

from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.learning import attach_artifact, lesson, record_assessment, record_explanation
from venturelab.skill_tools import execute_skill

PARTS = ["method", "evidence", "calculation", "main_uncertainty", "defend_prompt"]


def _store(tmp_path):
    store = CurriculumStore(tmp_path / "learning.sqlite")
    store.install_public_baseline("project-a")
    return store


def test_finance_lesson_ends_with_the_defend_prompt_and_the_fixture(tmp_path):
    view = lesson(_store(tmp_path), "project-a", "supplemental-finance")
    assert [item["part"] for item in view["parts"]] == PARTS
    calculation = view["parts"][2]["value"]
    assert calculation["fictional"] is True
    assert calculation["presented_as_research"] is False
    result = calculation["result"]
    assert Decimal(result["first_year_net_benefit"]) == Decimal(2400)
    assert Decimal(result["first_year_roi"]) == Decimal("0.20")
    assert Decimal(result["addressable_spend"]) == Decimal(72000)
    assert Decimal(result["gross_annual_saving"]) == Decimal(14400)
    assert Decimal(result["recurring_annual_net_saving"]) == Decimal(8400)
    assert Decimal(calculation["result"]["simple_payback_months"]).quantize(Decimal("1e-9")) == Decimal(
        "8.571428571"
    )
    procedure = execute_skill(
        "venturelab-learning",
        {"fixture": True, "concept": "roi", "annual_cost": "12000", "annual_benefit": "14400"},
    )
    assert view["parts"][4]["text"] == procedure["question"]
    assert view["mastery_status"] == "not_started"
    assert view["mastered_by_artifact"] is False
    assert view["workflow"]["skill_id"] == "venturelab-finance"
    plain = lesson(_store(tmp_path), "project-a", "intellectual-property")
    assert plain["parts"][2]["value"]["kind"] == "none"
    assert plain["parts"][2]["value"]["result"] is None


def test_report_and_explanation_do_not_master_a_topic(tmp_path):
    store = _store(tmp_path)
    for kind in ("report", "deck", "video", "workbook", "script"):
        view = attach_artifact(store, "project-a", "opportunity-evaluation", f"artifact-{kind}", kind)
        assert view["mastery_status"] == "not_started"
        assert view["mastered_by_artifact"] is False
    explained = record_explanation(
        store,
        "project-a",
        "opportunity-evaluation",
        "I mastered this because the report is finished.",
    )
    assert explained["mastery_status"] == "explanation_recorded"
    assert explained["explanations"][0]["body"].startswith("I mastered this")
    again = attach_artifact(store, "project-a", "opportunity-evaluation", "artifact-report-2", "report")
    assert again["mastery_status"] == "explanation_recorded"
    mastered = record_assessment(
        store,
        "project-a",
        "opportunity-evaluation",
        actor="roshan",
        mastered=True,
        rationale="The explanation names the missing customer count and how it changes the segment.",
    )
    assert mastered["mastery_status"] == "mastered"
    untouched = attach_artifact(store, "project-a", "opportunity-evaluation", "artifact-report-3", "report")
    assert untouched["mastery_status"] == "mastered"
    cleared = record_assessment(
        store,
        "project-a",
        "opportunity-evaluation",
        actor="roshan",
        mastered=False,
        rationale="The explanation does not yet say which assumption reverses the decision.",
    )
    assert cleared["mastery_status"] == "explanation_recorded"
    team = lesson(store, "project-a", "team-dynamics")
    assert team["team"]["supplied"] is False
    assert team["team"]["responsibilities"] == []
    assert team["team"]["decision_log"] == []
