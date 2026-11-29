"""The proposed handlers return curriculum, retrieval, and appraisal results."""

from decimal import Decimal

import pytest

from venturelab.curriculum import CurriculumStore
from venturelab.curriculum.backend import (
    ApiError,
    add_requirement,
    appraise,
    evaluate_retrieval,
    install_public_curriculum,
    submit_artifact,
)
from venturelab.documents import DocumentStore


def test_handlers_keep_public_limits_empty_and_round_dcf(tmp_path, block_network):
    assert block_network is None
    curriculum = CurriculumStore(tmp_path / "curriculum.sqlite")
    baseline = install_public_curriculum(curriculum, "project-a")
    assert baseline["version"] == 1
    assert all(item["word_limit"] is None for item in baseline["requirements"])
    with pytest.raises(ApiError) as caught:
        add_requirement(
            curriculum,
            "project-a",
            {
                "requirement_id": "req-practice-report",
                "deliverable": "practice commercial note",
                "workflow_id": "venturelab-publish",
                "basis": "practice",
                "source_id": "user-practice",
                "locator": "user-selected practice requirement",
                "word_limit": 500,
                "permitted_processing": ["local"],
                "alignment_status": "confirmed",
            },
            expected_version=1,
        )
    assert caught.value.code == "invalid_requirement"
    assert caught.value.body()["retryable"] is False
    viewed = submit_artifact(curriculum, "project-a", "entrepreneurship", "report-1", "report")
    assert viewed["mastery_status"] == "not_started"
    appraisal = appraise(
        {
            "method": "dcf",
            "currency": "GBP",
            "period": "year",
            "discount_rate_per_period": "0.1",
            "cash_flow_basis": "equity",
            "time_zero_investment": "1000",
            "period_end_cash_flows": ["500", "500", "500"],
            "terminal": {"kind": "none"},
            "minor_unit": "0.01",
        }
    )
    assert Decimal(appraisal["npv"]) == Decimal("243.43")
    assert Decimal(appraisal["npv_rounded"]) == Decimal("243.43")
    assert Decimal(appraisal["npv_exact"]) != Decimal(appraisal["npv_rounded"])
    assert appraisal["assumptions"]
    ambiguous = appraise(
        {
            "method": "irr",
            "time_zero_investment": "100",
            "period_end_cash_flows": ["300", "-200"],
        }
    )
    assert ambiguous["status"] == "ambiguous"
    documents = DocumentStore(tmp_path / "documents.sqlite")
    report = evaluate_retrieval(documents, "project-fixture")
    scored = [item for item in report["questions"] if item["scored"]]
    assert report["fictional"] is True
    assert report["demo_label"] == "DEMO / FIXTURE"
    assert {item["recall"] for item in scored} == {"1"}
    assert {item["reciprocal_rank"] for item in scored} == {"1"}
    remote = next(item for item in report["questions"] if item["question_id"] == "q-installation-remote")
    assert remote["allowed_from_annotated_document"] == []
