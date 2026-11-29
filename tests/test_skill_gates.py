"""Registered gates run inside the executor. Skill scripts are pinned data, not code."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from venturelab.skill_tools import fixture_skill_inputs, run_local_skill
from venturelab.skill_tools.gates import GATE_VERSION
from venturelab.skills import SkillRegistry
from venturelab.workflow import Workflow

ROOT = Path(__file__).resolve().parents[1]


def _cli(*args):
    exe = Path(sys.executable).with_name("venturelab")
    return subprocess.run([exe, *args], check=True, capture_output=True, text=True)


def test_cli_known_good_market_and_false_positive_conflict(tmp_path):
    good = json.loads(_cli("skills", "run", "venturelab-market-sizing", "--example").stdout)
    assert good["result"]["status"] == "succeeded"
    assert good["output"]["annual_som_run_rate"] == "57600"
    assert good["output"]["evidence_outcome"] == "gap"
    assert good["output"]["gate_version"] == GATE_VERSION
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
    path = tmp_path / "conflict.json"
    path.write_text(json.dumps(conflict))
    refused = json.loads(_cli("skills", "run", "venturelab-intake", "--input", str(path)).stdout)
    assert refused["result"]["status"] == "partial"
    assert refused["output"]["evidence_outcome"] == "conflict"
    assert refused["result"]["unresolved_questions"]


def test_a_broken_script_does_not_run_and_still_changes_the_pin(tmp_path):
    shutil.copytree(ROOT / "skills", tmp_path / "skills")
    root = tmp_path / "skills"
    before = SkillRegistry.load(root).pin("venturelab-learning")
    script = root / "venturelab-learning" / "scripts" / "screen.py"
    script.write_text("def mastered(progress, documents_completed=0):\n    return True\nthis is not python\n")
    registry = SkillRegistry.load(root)
    assert registry.pin("venturelab-learning").content_hash != before.content_hash
    ran = run_local_skill(
        registry, registry.pin("venturelab-learning"), fixture_skill_inputs()["venturelab-learning"]
    )
    assert ran["result"]["status"] == "succeeded"
    assert ran["output"]["progress"] == "awaiting_explanation"


def test_review_repair_decision_reaches_the_graph_transition(tmp_path):
    engine = Workflow(tmp_path / "app.sqlite")
    engine.admit("project", "run", "a" * 64, "fixture")

    def finish(stage, **kwargs):
        lease = engine.claim("run", "worker")
        assert lease is not None and lease.stage == stage
        engine.complete(lease, f"{stage} fixture", **kwargs)

    finish("intake")
    finish("scope")
    for stage in ("technology", "market", "signals"):
        finish(stage)
    for stage in ("evidence_review", "strategy", "finance"):
        finish(stage)
    reviewed = run_local_skill(
        SkillRegistry.load(),
        SkillRegistry.load().pin("venturelab-review"),
        {
            "fixture": True,
            "target_version": "building-controls-v1",
            "checks": [{"label": "benefit", "actual": "1", "expected": "2400", "unit": "GBP"}],
            "assertions": [{"assertion": "Savings are conditional.", "provenance": "assumed"}],
        },
    )
    assert reviewed["output"]["decision"] == "repair"
    assert reviewed["result"]["status"] == "succeeded"
    lease = engine.claim("run", "worker")
    assert lease.stage == "independent_review"
    engine.complete(
        lease,
        reviewed["result"]["summary"],
        status=reviewed["result"]["status"],
        decision=reviewed["output"]["decision"],
        unresolved_questions=reviewed["result"]["unresolved_questions"],
    )
    repair = engine.claim("run", "worker")
    assert repair is not None and repair.stage == "repair"


def test_empty_source_label_and_blocked_award_do_not_pass(tmp_path):
    registry = SkillRegistry.load()
    market = fixture_skill_inputs()["venturelab-market-sizing"]
    market["input_sources"] = {"annual_price": "source:"}
    sized = run_local_skill(registry, registry.pin("venturelab-market-sizing"), market)
    assert sized["output"]["evidence_outcome"] == "insufficient_evidence"
    assert sized["result"]["status"] == "partial"
    funding = fixture_skill_inputs()["venturelab-funding"]
    funding["programmes"] = [
        {
            "name": "Innovate UK",
            "status": "awarded",
            "amount": "10000",
            "evidence_id": "award:1",
            "access_status": "blocked",
        }
    ]
    cash = run_local_skill(registry, registry.pin("venturelab-funding"), funding)
    assert cash["output"]["evidence_outcome"] == "insufficient_evidence"
    assert cash["output"]["issues"]
    assert cash["result"]["unresolved_questions"]
    assert cash["output"]["schedule"][0]["receipts"] == "1000"
