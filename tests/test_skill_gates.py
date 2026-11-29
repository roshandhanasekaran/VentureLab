"""The local runner enforces hard evidence stops and pins every skill script."""

from pathlib import Path

from venturelab.skill_tools import execute_skill, fixture_skill_inputs, run_local_skill
from venturelab.skill_tools.gates import SCRIPTS, reset_scripts_loaded, scripts_loaded
from venturelab.skills import SkillRegistry
from venturelab.skills.registry import fingerprint_procedure


def test_every_script_is_loaded_by_the_fixture_gate():
    root = Path(__file__).resolve().parents[1] / "skills"
    on_disk = {
        (path.parent.parent.name, path.name)
        for path in root.glob("*/scripts/*.py")
        if path.name != "__init__.py"
    }
    assert on_disk == set(SCRIPTS.items())
    reset_scripts_loaded()
    for skill_id, payload in fixture_skill_inputs().items():
        output = execute_skill(skill_id, payload)
        assert output["evidence_outcome"] not in {"insufficient_evidence", "conflict", "blocked"}
        assert (
            run_local_skill(SkillRegistry.load(), SkillRegistry.load().pin(skill_id), payload)["result"][
                "status"
            ]
            == "succeeded"
        )
    assert scripts_loaded() == on_disk


def test_conflict_blocked_and_hard_gaps_are_partial():
    registry = SkillRegistry.load()
    conflict = fixture_skill_inputs()["venturelab-intake"]
    conflict["requirements"] = [
        {
            "deliverable": "Report",
            "applicability": "cohort",
            "word_limit": 1500,
            "source": "brief",
            "locator": "p.1",
        },
        {
            "deliverable": "Report",
            "applicability": "cohort",
            "word_limit": 1800,
            "source": "brief",
            "locator": "p.3",
        },
    ]
    refused = run_local_skill(registry, registry.pin("venturelab-intake"), conflict)
    assert refused["output"]["evidence_outcome"] == "conflict"
    assert refused["result"]["status"] == "partial"

    untied = {
        "fixture": True,
        "posts": [
            {
                "origin": "original",
                "link": "https://example.org/a",
                "theme": "scheduling",
                "kind": "promotional",
            },
            {
                "origin": "repost-9",
                "link": "https://example.org/b",
                "theme": "scheduling",
                "kind": "repost",
            },
        ],
    }
    signals = run_local_skill(registry, registry.pin("venturelab-signals"), untied)
    assert signals["output"]["evidence_outcome"] == "insufficient_evidence"
    assert signals["result"]["status"] == "partial"

    publish = fixture_skill_inputs()["venturelab-publish"]
    publish["operating_result"] = "-33300.00"
    publish["recommendation"] = "Collections left a cash surplus and put us in the black"
    blocked = run_local_skill(registry, registry.pin("venturelab-publish"), publish)
    assert blocked["output"]["status"] == "blocked"
    assert blocked["output"]["evidence_outcome"] == "blocked"
    assert blocked["result"]["status"] == "partial"
    assert any("profit" in issue for issue in blocked["output"]["blocking_issues"])


def test_a_script_change_changes_the_pin(tmp_path):
    source = Path(__file__).resolve().parents[1] / "skills"
    root = tmp_path / "skills"
    # copytree then edit one script
    import shutil

    shutil.copytree(source, root)
    before = SkillRegistry.load(root).pin("venturelab-finance")
    script = root / "venturelab-finance" / "scripts" / "guards.py"
    script.write_bytes(script.read_bytes() + b"\n")
    after = SkillRegistry.load(root).pin("venturelab-finance")
    assert after.content_hash != before.content_hash
    definition = SkillRegistry.load(root).describe("venturelab-finance")
    assert fingerprint_procedure(definition.instructions.encode(), definition.scripts) == after.content_hash
