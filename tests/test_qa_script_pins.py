"""QA-proposed: procedure pins must cover the skill scripts, and scripts must be loadable."""

from __future__ import annotations

import hashlib
from pathlib import Path

from tests.procedure_support import load_script
from venturelab.skills.registry import SkillRegistry

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = {
    "venturelab-discovery": "screen.py",
    "venturelab-feasibility": "readiness.py",
    "venturelab-finance": "guards.py",
    "venturelab-funding": "screen.py",
    "venturelab-intake": "screen.py",
    "venturelab-ip": "screen.py",
    "venturelab-learning": "screen.py",
    "venturelab-market-sizing": "size.py",
    "venturelab-publish": "screen.py",
    "venturelab-review": "screen.py",
    "venturelab-signals": "screen.py",
    "venturelab-strategy": "screen.py",
}


def _named_digest(skill_md: bytes, filename: str, script: bytes) -> str:
    payload = b"SKILL.md\0" + hashlib.sha256(skill_md).digest()
    payload += f"scripts/{filename}".encode() + b"\0" + hashlib.sha256(script).digest()
    return hashlib.sha256(payload).hexdigest()


def test_each_skill_script_is_loadable_and_is_part_of_the_procedure_pin():
    """The pin names every script. A body-only hash stays the same when the file is renamed."""
    registry = SkillRegistry.from_default()
    for skill_id, filename in SCRIPTS.items():
        module = load_script(skill_id, filename)
        assert module is not None
        skill_md = (ROOT / "skills" / skill_id / "SKILL.md").read_bytes()
        script = (ROOT / "skills" / skill_id / "scripts" / filename).read_bytes()
        pin = registry.pin(skill_id)
        assert pin.content_hash == _named_digest(skill_md, filename, script)
        assert pin.content_hash != hashlib.sha256(skill_md).hexdigest()
        assert pin.content_hash != hashlib.sha256(skill_md + b"\0" + script).hexdigest()
        assert pin.content_hash != _named_digest(skill_md, "renamed.py", script)
