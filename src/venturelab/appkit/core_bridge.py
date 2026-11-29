"""Calls into Astra's skill registry and graph worker.

The dashboard does not open data/checkpoints.sqlite. That file belongs to
`venturelab graph-demo`. Graph checkpoints for the HTTP service use a
different file, and the writer is run_graph_fixture.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from pathlib import Path

from venturelab.errors import AppError, NotFound
from venturelab.finance.presentation import DEMO_LABEL
from venturelab.graph_worker import run_graph_fixture
from venturelab.settings import Settings
from venturelab.skill_tools import run_local_skill, skill_input_example
from venturelab.skills import SkillRegistry

CLI_CHECKPOINT_NAME = "checkpoints.sqlite"
GRAPH_RUN_ID = "dashboard-graph-fixture"


def graph_checkpoint_path(settings: Settings) -> Path:
    path = Path(settings.app_db).resolve().with_name("venturelab-app-graph-checkpoints.sqlite")
    if path.name == CLI_CHECKPOINT_NAME:
        raise AppError(
            "checkpoint_path_refused",
            "The dashboard does not write data/checkpoints.sqlite. That file belongs to venturelab graph-demo.",
            409,
        )
    return path


def skill_catalog() -> list[dict]:
    registry = SkillRegistry.load()
    catalog = []
    for pin in registry.pins:
        described = registry.describe(pin.skill_id)
        catalog.append(
            {
                **asdict(pin),
                "description": described.description,
                "allowed_tools": sorted(described.allowed_tools),
            }
        )
    return catalog


def describe_installed_skill(skill_id: str) -> dict:
    registry = SkillRegistry.load()
    try:
        definition = registry.describe(skill_id)
    except KeyError as exc:
        raise NotFound(skill_id) from exc
    return {
        "pin": asdict(definition.pin),
        "procedure": definition.instructions,
        "example": skill_input_example(skill_id),
    }


def run_installed_skill(skill_id: str, payload: dict) -> dict:
    registry = SkillRegistry.load()
    try:
        pin = registry.pin(skill_id)
    except KeyError as exc:
        raise NotFound(skill_id) from exc
    try:
        execution = run_local_skill(registry, pin, payload)
    except (ValueError, TypeError) as exc:
        raise AppError(
            "invalid_skill_inputs", f"Check the inputs against the installed {skill_id} procedure.", 422
        ) from exc
    return {
        "skill": asdict(pin),
        "result": execution["result"],
        "output": execution["output"],
        "demo_label": DEMO_LABEL if payload.get("fixture") else None,
        "presented_as_research": False,
    }


def learning_catalog() -> dict:
    """List available lessons; project attempts and assessment decisions live in CurriculumStore."""
    from venturelab.curriculum.public import CONCEPTS

    return {
        "source": "pr-2-curriculum",
        "lessons_available": True,
        "mastery_store": "cur_mastery",
        "understands_accepted": False,
        "lesson_route": "/api/projects/{project_id}/learning/{concept_id}",
        "demo_label": DEMO_LABEL,
        "presented_as_research": False,
        "note": "Open a project lesson to save an explanation and see assessment history.",
        "concepts": [
            {"concept_id": item.concept_id, "skill_id": item.workflow_id, "title": item.title}
            for item in CONCEPTS
        ],
    }


def run_dashboard_graph(settings: Settings) -> dict:
    checkpoints = graph_checkpoint_path(settings)
    snapshot = asyncio.run(run_graph_fixture(settings.app_db, checkpoints, run_id=GRAPH_RUN_ID))
    return {
        "checkpoint_file": checkpoints.name,
        "cli_checkpoint_used": False,
        "snapshot": snapshot,
        "demo_label": DEMO_LABEL,
        "presented_as_research": False,
        "fictional": True,
    }
