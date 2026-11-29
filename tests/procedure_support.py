"""Loaders for procedure text and skill scripts. Not a test module."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SECTIONS = (
    "## Trigger",
    "## Purpose",
    "## Inputs",
    "## Procedure",
    "## Uncertainty and insufficient evidence",
    "## Failure handling",
    "## Outputs",
    "## Acceptance",
    "## Worked example",
)


def skill_text(skill_id: str) -> str:
    return (ROOT / "skills" / skill_id / "SKILL.md").read_text(encoding="utf-8")


def assert_procedure(skill_id: str, *, version: str = "1.1.0") -> str:
    text = skill_text(skill_id)
    assert f"name: {skill_id}\n" in text
    assert f"version: '{version}'" in text
    for section in SECTIONS:
        assert section in text, section
    example = text.split("## Worked example", 1)[1]
    assert "DEMO/FIXTURE" in example
    assert "insufficient_evidence" in text
    return text


def load_script(skill_id: str, filename: str):
    path = ROOT / "skills" / skill_id / "scripts" / filename
    spec = importlib.util.spec_from_file_location(f"{skill_id}_{filename}", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module
