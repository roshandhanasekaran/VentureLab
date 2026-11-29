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


def learning_from_skill(explanation: str | None = None, concept: str | None = None) -> dict:
    """Teach from venturelab-learning. Notes are not stored in a second table."""
    exercises = [
        {
            "fixture": True,
            "concept": "roi",
            "annual_cost": "12000",
            "annual_benefit": "14400",
        },
        {
            "fixture": True,
            "concept": "prepaid_service",
            "annual_fee": "4800",
            "prepaid_contracts": 5,
        },
    ]
    if concept is not None:
        known = {item["concept"] for item in exercises}
        if concept not in known:
            raise NotFound(concept)
        exercises = [item for item in exercises if item["concept"] == concept]
    if explanation:
        for item in exercises:
            item["explanation"] = explanation
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-learning")
    return {
        "skill": asdict(pin),
        "demo_label": DEMO_LABEL,
        "presented_as_research": False,
        "cambridge_pack": "not supplied; this response is the installed learning skill, not a second curriculum table",
        "exercises": [execute_skill("venturelab-learning", item) for item in exercises],
    }


def run_dashboard_graph(settings: Settings) -> dict:
    checkpoints = graph_checkpoint_path(settings)
    snapshot = asyncio.run(run_graph_fixture(settings.app_db, checkpoints, run_id=GRAPH_RUN_ID))
    return {
        "checkpoint_file": checkpoints.name,
        "cli_checkpoint_used": False,
        "snapshot": snapshot,
    }
