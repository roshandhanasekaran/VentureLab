"""QA-proposed: procedure pins must cover the skill scripts, and scripts must be loadable."""

from __future__ import annotations

import hashlib
from pathlib import Path

from procedure_support import load_script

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


def test_each_skill_script_is_loadable_and_is_part_of_the_procedure_pin():
    """A pin of SKILL.md alone lets a weakened scripts/*.py keep the same hash.

    The handoff bundle also omits scripts/. Fold the script bytes into the pin
    (or into the executor) before treating the pin as a complete review.
    """
    registry = SkillRegistry.from_default()
    for skill_id, filename in SCRIPTS.items():
        module = load_script(skill_id, filename)
        assert module is not None
        skill_md = (ROOT / "skills" / skill_id / "SKILL.md").read_bytes()
        script = (ROOT / "skills" / skill_id / "scripts" / filename).read_bytes()
        md_only = hashlib.sha256(skill_md).hexdigest()
        with_script = hashlib.sha256(skill_md + b"\0" + script).hexdigest()
        pin = registry.pin(skill_id)
        assert pin.content_hash != md_only or pin.content_hash == with_script, (
            f"{skill_id}: pin is SKILL.md only and ignores {filename}"
        )
        assert pin.content_hash == with_script
