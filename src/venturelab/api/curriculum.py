"""Project-scoped learning, curriculum, experiment and appraisal routes."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from venturelab.curriculum import backend
from venturelab.curriculum.learning import AssessmentConfig
from venturelab.documents.store import DocumentStore
from venturelab.errors import AppError
from venturelab.services.operations import get_project
from venturelab.services.project_sources import find_version, passages


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Explanation(Input):
    explanation: str = Field(min_length=1, max_length=25_000)


class Assessment(Input):
    mastered: bool
    rationale: str = Field(min_length=1, max_length=5000)


class Experiment(Input):
    experiment_id: str
    hypothesis: str
    expected_observation: str
    stopping_criterion: str
    owner: str
    fictional: bool = False


class DiscoveryNote(Input):
    kind: Literal["interview", "paid_pilot"]
    title: str = Field(min_length=2, max_length=200)
    recorded_on: date
    notes: str = Field(min_length=8, max_length=100_000)


class Outcome(Input):
    evidence_kind: str
    observation: str
    reference_id: str | None = None
    reference_version: int | None = Field(None, ge=1)
    refutes: bool = False


def curriculum_router(db):
    def project(project_id: str, session=Depends(db)):
        return get_project(session, project_id)

    router = APIRouter(prefix="/api/projects/{project_id}", dependencies=[Depends(project)])

    @router.post("/curriculum/baseline")
    def baseline(project_id: str, request: Request):
        return backend.install_public_curriculum(request.app.state.curriculum, project_id)

    @router.get("/curriculum")
    def curriculum(project_id: str, request: Request, version: int | None = None):
        return backend.read_curriculum(request.app.state.curriculum, project_id, version)

    @router.post("/curriculum/requirements")
    def requirement(project_id: str, request: Request, body: dict):
        expected = body.get("expected_version")
        if type(expected) is not int:
            raise AppError("invalid_version", "Supply the current curriculum version.", 422)
        return backend.add_requirement(
            request.app.state.curriculum, project_id, body, expected_version=expected
        )

    @router.get("/learning/{concept_id}")
    def lesson(project_id: str, concept_id: str, request: Request):
        return backend.read_lesson(request.app.state.curriculum, project_id, concept_id)

    @router.post("/learning/{concept_id}/explanations", status_code=201)
    def explain(project_id: str, concept_id: str, body: Explanation, request: Request):
        return backend.submit_explanation(
            request.app.state.curriculum, project_id, concept_id, body.explanation
        )

    @router.post("/learning/{concept_id}/assessments")
    def assess(project_id: str, concept_id: str, body: Assessment, request: Request):
        actor = request.app.state.settings.assessor_id
        if not actor:
            raise AppError("assessor_unconfigured", "Configure a human assessor on the local host.", 403)
        return backend.submit_assessment(
            request.app.state.curriculum,
            project_id,
            concept_id,
            body.model_dump(),
            config=AssessmentConfig(actor),
        )

    @router.get("/experiments")
    def experiments(project_id: str, request: Request):
        return backend.read_experiments(request.app.state.curriculum, project_id)

    @router.post("/experiments", status_code=201)
    def experiment(project_id: str, body: Experiment, request: Request, owner=Depends(project)):
        payload = body.model_dump()
        payload["fictional"] = owner.fictional or owner.data_class == "fixture" or body.fictional
        return backend.submit_experiment(request.app.state.curriculum, project_id, payload)

    @router.post("/discovery/notes", status_code=201)
    def note(project_id: str, body: DiscoveryNote, request: Request, owner=Depends(project)):
        text = f"{body.title}\nRecorded on {body.recorded_on.isoformat()}\n\n{body.notes}"
        source = DocumentStore(request.app.state.settings.app_db).upload(
            project_id,
            text.encode("utf-8"),
            media_type="text/plain",
            category="customer_interview" if body.kind == "interview" else "paid_pilot",
            fictional=bool(owner.fictional or owner.data_class == "fixture"),
            permitted_processing=["local"],
            filename=body.title,
        )
        return {
            "reference_id": source.document_id,
            "reference_version": source.version,
            "fictional": source.fictional,
        }

    @router.post("/experiments/{experiment_id}/outcomes")
    def outcome(
        project_id: str,
        experiment_id: str,
        body: Outcome,
        request: Request,
        session=Depends(db),
        owner=Depends(project),
    ):
        payload = body.model_dump(exclude={"reference_version"})
        if body.evidence_kind in {"interview", "paid_pilot"}:
            if not body.reference_id or not body.reference_version:
                raise AppError("unverified_source", "Select a source and its version.", 422)
            src = find_version(session, project_id, body.reference_id, body.reference_version)
            kind = "interview_notes" if body.evidence_kind == "interview" else "paid_pilot_contract"
            if (
                src.source_type != kind
                or not passages(session, owner, src, "local")
                or (src.data_label == "fixture" and not (owner.fictional or owner.data_class == "fixture"))
            ):
                raise AppError(
                    "unverified_source",
                    "Select an accessible project source of the matching evidence type.",
                    422,
                )
            payload["reference_id"] = f"{src.source_id}:v{src.version}"
        return backend.submit_outcome(request.app.state.curriculum, project_id, experiment_id, payload)

    @router.post("/funding/scenarios", status_code=201)
    def funding(project_id: str, body: dict, request: Request, owner=Depends(project)):
        from pathlib import Path

        from venturelab.skill_tools.decisions import ReceiptLedger

        ledger_path = request.app.state.settings.receipt_ledger
        ledger = None
        if ledger_path:
            try:
                ledger = ReceiptLedger.model_validate_json(Path(ledger_path).read_bytes())
            except (OSError, ValueError) as exc:
                raise AppError(
                    "invalid_receipt_ledger", "The configured receipt ledger could not be validated.", 409
                ) from exc
        if owner.fictional or owner.data_class == "fixture":
            body = {**body, "fictional": True}
        return backend.submit_funding_scenario(
            request.app.state.curriculum, project_id, body, receipt_ledger=ledger
        )

    @router.post("/finance/appraisal")
    def appraisal(body: dict):
        return backend.appraise(body)

    return router
