"""Small HTTP adapter for the curriculum and document handlers.

This is not the dashboard service. It exists so the handlers can be tested over
HTTP without editing the FastAPI application owned by the other milestone.
"""

from fastapi import FastAPI, HTTPException

from venturelab.documents.store import DocumentStore

from .backend import (
    ApiError,
    add_requirement,
    appraise,
    install_public_curriculum,
    query_documents,
    read_curriculum,
    upload_document,
)
from .store import CurriculumStore

_STATUS = {
    "not_found": 404,
    "version_conflict": 409,
    "constraint_conflict": 409,
}


def create_app(curriculum: CurriculumStore, documents: DocumentStore) -> FastAPI:
    app = FastAPI()

    @app.get("/api/projects/{project_id}/curriculum")
    def get_curriculum(project_id: str, version: int | None = None):
        return _respond(lambda: read_curriculum(curriculum, project_id, version))

    @app.post("/api/projects/{project_id}/curriculum/baseline")
    def post_baseline(project_id: str):
        return install_public_curriculum(curriculum, project_id)

    @app.post("/api/projects/{project_id}/curriculum/requirements")
    def post_requirement(project_id: str, body: dict):
        expected = body.get("expected_version")
        if type(expected) is not int:
            raise HTTPException(
                status_code=400,
                detail={
                    "error_code": "invalid_requirement",
                    "message": "expected_version is required",
                    "retryable": False,
                    "resource": project_id,
                },
            )
        return _respond(lambda: add_requirement(curriculum, project_id, body, expected_version=expected))

    @app.post("/api/projects/{project_id}/documents")
    def post_document(project_id: str, body: dict):
        raw = body.get("content_base64")
        if not isinstance(raw, str):
            raise HTTPException(
                status_code=400,
                detail={
                    "error_code": "invalid_document",
                    "message": "content_base64 is required",
                    "retryable": False,
                    "resource": project_id,
                },
            )
        import base64

        try:
            data = base64.b64decode(raw, validate=True)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={
                    "error_code": "invalid_document",
                    "message": "content_base64 is not valid",
                    "retryable": False,
                    "resource": project_id,
                },
            ) from exc
        return _respond(lambda: upload_document(documents, project_id, data=data, body=body))

    @app.post("/api/projects/{project_id}/retrieval/query")
    def post_query(project_id: str, body: dict):
        return _respond(lambda: query_documents(documents, project_id, body))

    @app.post("/api/projects/{project_id}/finance/appraisal")
    def post_appraisal(project_id: str, body: dict):
        return _respond(lambda: appraise(body))

    return app


def _respond(call):
    try:
        return call()
    except ApiError as exc:
        raise HTTPException(status_code=_STATUS.get(exc.code, 400), detail=exc.body()) from exc
