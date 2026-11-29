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
from venturelab.skill_tools import execute_skill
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


def run_installed_skill(skill_id: str, payload: dict) -> dict:
    registry = SkillRegistry.load()
    try:
        pin = registry.pin(skill_id)
    except KeyError as exc:
        raise NotFound(skill_id) from exc
    return {
        "skill": asdict(pin),
        "output": execute_skill(skill_id, payload),
        "demo_label": DEMO_LABEL if payload.get("fixture") else None,
        "presented_as_research": False,
    }


# PR #2's nine concepts and their Astra skill ids. This list is the catalog
# until venturelab.curriculum is on this branch. It is not a mastery table.
_CURRICULUM = (
    ("entrepreneurship", "venturelab-intake"),
    ("team-dynamics", "venturelab-learning"),
    ("opportunity-evaluation", "venturelab-market-sizing"),
    ("intellectual-property", "venturelab-ip"),
    ("business-models", "venturelab-strategy"),
    ("routes-to-market", "venturelab-strategy"),
    ("investor-readiness", "venturelab-funding"),
    ("venture-progression", "venturelab-review"),
    ("supplemental-finance", "venturelab-finance"),
)


def learning_catalog() -> dict:
    """Name PR #2's lessons. Do not store understands or grant mastery here."""
    concepts = [{"concept_id": concept_id, "skill_id": skill_id} for concept_id, skill_id in _CURRICULUM]
    lessons_available = False
    try:
        from venturelab.curriculum.public import CONCEPTS
    except ImportError:
        CONCEPTS = ()
    if CONCEPTS:
        concepts = [
            {
                "concept_id": spec[0] if isinstance(spec, tuple) else spec.concept_id,
                "skill_id": spec[2] if isinstance(spec, tuple) else spec.workflow_id,
                "title": spec[1] if isinstance(spec, tuple) else spec.title,
            }
            for spec in CONCEPTS
        ]
        lessons_available = True
    return {
        "source": "pr-2-curriculum",
        "lessons_available": lessons_available,
        "mastery_store": "cur_mastery",
        "understands_accepted": False,
        "lesson_route": "/api/projects/{project_id}/learning/{concept_id}",
        "demo_label": DEMO_LABEL,
        "presented_as_research": False,
        "note": (
            "PR #2 owns the nine concepts, the cur_mastery table, and the Astra skill ids. "
            "This route does not accept understands and does not mark a concept mastered. "
            "When venturelab.curriculum is installed, the concept list is read from that module. "
            "Explanations and assessments belong on the project lesson route."
        ),
        "concepts": concepts,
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
