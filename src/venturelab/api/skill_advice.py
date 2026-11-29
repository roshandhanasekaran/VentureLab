"""Explicit advice on a selected field of a locally executed, project-scoped skill."""

from dataclasses import asdict
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from venturelab.appkit.session import COOKIE, token_ok
from venturelab.contracts import SourceRef, TaskResult
from venturelab.errors import AppError, Unauthorized
from venturelab.judgments.client import JudgmentService, SentenceInput
from venturelab.judgments.config import JudgmentSettings
from venturelab.services import project_sources
from venturelab.services.operations import get_project
from venturelab.skill_tools import run_local_skill
from venturelab.skills import SkillRegistry


class SkillAdvice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill_id: Literal["venturelab-discovery", "venturelab-publish"]
    exercise: dict
    passage: SourceRef
    field: Literal["question", "recommendation", "title", "figure_name", "limitation"]
    index: int = Field(default=0, ge=0, le=200)


class AdviceCost(BaseModel):
    basis: Literal["not_called", "local_fixture", "metered", "unknown"]
    usd: str | None


class AdviceResult(BaseModel):
    source: SourceRef
    field: str
    index: int
    mode: str
    model: str
    decision: dict | None
    cost: AdviceCost
    status: str
    reason: str | None = None
    input_hash: str | None = None
    question_set_pin: str | None = None


class SkillExecution(BaseModel):
    skill: str
    skill_version: str
    content_hash: str
    pin: dict
    result: TaskResult
    output: dict
    tool_calls: list[str]


class SkillAdviceResponse(BaseModel):
    skill: SkillExecution
    advisory_only: Literal[True]
    advice: AdviceResult


def _selected(body, value):
    if body.skill_id == "venturelab-discovery" and body.field == "question":
        options = value["interview_guide"]
    elif body.skill_id == "venturelab-publish" and body.field != "question":
        packet = value["decision_packet"]
        if body.field == "figure_name":
            options = [f["name"] for f in packet["figures"]]
        elif body.field == "limitation":
            options = packet["limitations"]
        else:
            options = [packet[body.field]]
    else:
        options = []
    if body.index >= len(options):
        raise AppError("invalid_selection", "Select a field and index present in this skill's output.", 422)
    return options[body.index]


def skill_advice_router(settings, db_dependency):
    def session_required(request: Request):
        if not token_ok(settings, request.cookies.get(COOKIE)):
            raise Unauthorized()

    router = APIRouter(prefix="/api/projects/{project_id}/research", dependencies=[Depends(session_required)])

    @router.post("/skill-advice", response_model=SkillAdviceResponse)
    def advise(project_id: str, body: SkillAdvice, session=Depends(db_dependency)):
        project = get_project(session, project_id)
        # Reading locally is independently permissioned, even if advice is disabled.
        project_sources.resolve(session, project, body.passage, "local")
        registry = SkillRegistry.load()
        try:
            skill = run_local_skill(
                registry, registry.pin(body.skill_id), body.exercise, assigned_project=project_id
            )
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            raise AppError(
                "invalid_exercise", "The selected skill could not validate its local inputs.", 422
            ) from exc
        value = skill["output"]
        config = JudgmentSettings.from_env()
        advice = {
            "source": body.passage.model_dump(mode="json"),
            "field": body.field,
            "index": body.index,
            "mode": config.mode,
            "model": config.model,
            "decision": None,
            "cost": {"basis": "not_called", "usd": "0"},
            "status": "off",
        }
        response = {"skill": skill, "advisory_only": True, "advice": advice}
        if value.get("status") == "blocked":
            advice["status"] = "blocked_by_skill"
            return response
        selected = _selected(body, value)
        if config.mode == "off":
            return response
        if config.live and value["fixture"]:
            advice["status"] = "fixture_requires_demo"
            return response

        source = project_sources.resolve(session, project, body.passage, "typesafe")
        start = source.chunk.text.find(selected)
        if start < 0:
            raise AppError(
                "source_mismatch", "The selected wording was not found in the approved passage.", 422
            )
        # Send only bytes drawn from this authorised passage. The segment, model
        # figures, interview notes and other arbitrary exercise fields stay local.
        wording = source.chunk.text[start : start + len(selected)]
        selection = (
            f"{project_sources.entity_key(body.passage)}:{body.field}:{sha256(wording.encode()).hexdigest()}"
        )
        entity = "s" + sha256(selection.encode()).hexdigest()[:32]
        receipts = []
        advisor = JudgmentService(config, on_receipt=receipts.append)
        common = {
            "project_id": project_id,
            "run_id": "skill-advice",
            "task_id": body.skill_id,
            "permissions": [source.source.permitted_processing],
        }
        if body.field == "question":
            decision = advisor.discovery_question(entity_ref=entity, question=wording, **common)
        else:
            (decision,) = advisor.publish_sentences([SentenceInput(entity, wording, body.field)], **common)
        (receipt,) = receipts
        cost = {"basis": "unknown", "usd": None}
        if receipt.demo:
            cost = {"basis": "local_fixture", "usd": "0"}
        elif receipt.cost_usd is not None:
            cost = {"basis": "metered", "usd": receipt.cost_usd}
        elif receipt.status.startswith("skipped"):
            cost = {"basis": "not_called", "usd": "0"}
        advice.update(
            status=receipt.status,
            reason=receipt.reason,
            decision=asdict(decision),
            cost=cost,
            model=receipt.model or config.model,
            input_hash=receipt.input_hash,
            question_set_pin=receipt.question_set_pin,
        )
        return response

    return router
