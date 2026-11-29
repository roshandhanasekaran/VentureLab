"""Stable import surface and independent JSON Schema documents for v1."""

from .base import EntityRef, SourceRef
from .records import (
    Artifact,
    Assumption,
    Claim,
    Decision,
    Finding,
    Organisation,
    Project,
    ProviderRequest,
    Relationship,
    Run,
    RunEvent,
    Signal,
    Source,
    SourceChunk,
)
from .task import (
    Limits,
    TaskEnvelope,
    TaskIdentity,
    TaskResult,
    Usage,
    validate_result_identity,
    validate_task_scope,
)

__all__ = [
    "Artifact",
    "Assumption",
    "Claim",
    "Decision",
    "EntityRef",
    "Finding",
    "Limits",
    "Organisation",
    "Project",
    "ProviderRequest",
    "Relationship",
    "Run",
    "RunEvent",
    "Signal",
    "Source",
    "SourceChunk",
    "SourceRef",
    "TaskEnvelope",
    "TaskIdentity",
    "TaskResult",
    "Usage",
    "schema_catalog",
    "validate_result_identity",
    "validate_task_scope",
]


def schema_catalog() -> dict[str, dict]:
    """Each value is a self-contained JSON Schema 2020-12 document."""
    return {
        model.__name__: {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            **model.model_json_schema(),
        }
        for model in (
            Project,
            Run,
            TaskEnvelope,
            TaskResult,
            Source,
            SourceChunk,
            Claim,
            Assumption,
            Signal,
            Organisation,
            Relationship,
            Decision,
            Finding,
            Artifact,
            RunEvent,
            ProviderRequest,
        )
    }
