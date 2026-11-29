"""A lesson explains the method before asking for a decision. Reports do not master it."""

from decimal import Decimal

import pytest

from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.backend import ApiError, submit_assessment
from venturelab.curriculum.learning import (
    AssessmentConfig,
    attach_artifact,
    lesson,
    record_assessment,
    record_explanation,
)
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
    assert calculation["demo_label"] == "DEMO / FIXTURE"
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
    assert plain["parts"][2]["value"]["demo_label"] is None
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
        mastered=True,
        rationale="The explanation names the missing customer count and how it changes the segment.",
        config=AssessmentConfig("roshan"),
    )
    assert mastered["mastery_status"] == "mastered"
    assert mastered["assessor"] == "roshan"
    untouched = attach_artifact(store, "project-a", "opportunity-evaluation", "artifact-report-3", "report")
    assert untouched["mastery_status"] == "mastered"
    cleared = record_assessment(
        store,
        "project-a",
        "opportunity-evaluation",
        mastered=False,
        rationale="The explanation does not yet say which assumption reverses the decision.",
        config=AssessmentConfig("roshan"),
    )
    assert cleared["mastery_status"] == "explanation_recorded"
    team = lesson(store, "project-a", "team-dynamics")
    assert team["team"]["supplied"] is False
    assert team["team"]["responsibilities"] == []
    assert team["team"]["decision_log"] == []


def test_lesson_read_does_not_open_a_write_transaction(tmp_path, monkeypatch):
    store = _store(tmp_path)
    writes = []
    original = store._transaction

    def watch(*, write):
        writes.append(write)
        return original(write=write)

    monkeypatch.setattr(store, "_transaction", watch)
    lesson(store, "project-a", "entrepreneurship")
    assert writes
    assert True not in writes


def test_mastery_needs_an_attempt_and_refuses_automated_actors(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(ValueError, match="learner attempt"):
        record_assessment(
            store,
            "project-a",
            "entrepreneurship",
            mastered=True,
            rationale="No learner explanation has been stored.",
            config=AssessmentConfig("local-assessor"),
        )
    record_explanation(
        store,
        "project-a",
        "entrepreneurship",
        "The public theme does not state a word limit, so I cannot treat the report as complete.",
    )
    for actor in ("automated-report-pipeline", "report-writer", "Weekly-Report"):
        with pytest.raises(ValueError, match="automated or report"):
            record_assessment(
                store,
                "project-a",
                "entrepreneurship",
                mastered=True,
                rationale="The learner named the missing limit and what would change the decision.",
                config=AssessmentConfig(actor),
            )
    refused = submit_assessment(
        store,
        "project-a",
        "entrepreneurship",
        {
            "actor": "automated-report-pipeline",
            "mastered": True,
            "rationale": "The learner named the missing limit and what would change the decision.",
        },
        config=AssessmentConfig("roshan"),
    )
    assert refused["mastery_status"] == "mastered"
    assert refused["assessor"] == "roshan"
    with pytest.raises(ApiError, match="learner attempt"):
        submit_assessment(
            store,
            "project-a",
            "team-dynamics",
            {
                "actor": "automated-report-pipeline",
                "mastered": True,
                "rationale": "Pipeline marked this mastered.",
            },
        )
