"""HTTP status checks for the curriculum handlers. Skipped when FastAPI is absent."""

import base64

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from venturelab.curriculum.http_app import create_app
from venturelab.curriculum.store import CurriculumStore
from venturelab.documents.store import DocumentStore


def test_curriculum_and_document_handlers_over_http(tmp_path):
    app = create_app(CurriculumStore(tmp_path / "c.sqlite"), DocumentStore(tmp_path / "d.sqlite"))
    client = TestClient(app)
    created = client.post("/api/projects/project-a/curriculum/baseline")
    assert created.status_code == 200
    assert created.json()["requirements"][0]["word_limit"] is None
    current = client.get("/api/projects/project-a/curriculum")
    assert current.status_code == 200
    missing = client.get("/api/projects/project-a/curriculum", params={"version": 9})
    assert missing.status_code == 404
    rejected = client.post(
        "/api/projects/project-a/finance/appraisal",
        json={
            "method": "dcf",
            "currency": "GBP",
            "period": "year",
            "discount_rate_per_period": "20",
            "cash_flow_basis": "firm",
            "time_zero_investment": "1000",
            "period_end_cash_flows": ["400", "400", "400"],
            "terminal": {"kind": "none"},
        },
    )
    assert rejected.status_code == 400
    nul = client.post(
        "/api/projects/project-a/documents",
        json={
            "content_base64": base64.b64encode(b"costs\x00").decode(),
            "media_type": "text/plain",
            "category": "working_assumptions",
            "fictional": True,
            "permitted_processing": ["local"],
        },
    )
    assert nul.status_code == 400
