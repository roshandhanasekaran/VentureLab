"""Registered gates run inside the executor. Skill scripts are pinned data, not code."""

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from venturelab.skill_tools import fixture_skill_inputs, run_local_skill
from venturelab.skill_tools.gates import GATE_VERSION
from venturelab.skills import SkillRegistry
from venturelab.workflow import Workflow

ROOT = Path(__file__).resolve().parents[1]


def _cli(*args):
    exe = Path(sys.executable).with_name("venturelab")
    return subprocess.run([exe, *args], check=True, capture_output=True, text=True)


def test_gate_pin_names_the_helper_modules():
    from venturelab.skill_tools import gates

    root = Path(gates.__file__).resolve().parent
    payload = b"".join(
        f"venturelab/skill_tools/{name}".encode()
        + b"\0"
        + hashlib.sha256((root / name).read_bytes()).digest()
        for name in ("gates.py", "origin.py", "decisions.py")
    )
    assert gates.gate_implementation_pin() == hashlib.sha256(payload).hexdigest()
    origin = (root / "origin.py").read_bytes()
    mutated = payload.replace(hashlib.sha256(origin).digest(), hashlib.sha256(origin + b"\n").digest(), 1)
    assert hashlib.sha256(mutated).hexdigest() != gates.gate_implementation_pin()


def test_cli_known_good_market_and_false_positive_conflict(tmp_path):
    good = json.loads(_cli("skills", "run", "venturelab-market-sizing", "--example").stdout)
    assert good["result"]["status"] == "succeeded"
    assert good["output"]["annual_som_run_rate"] == "57600"
    assert good["output"]["evidence_outcome"] == "gap"
    assert good["output"]["unresolved_questions"]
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
    with pytest.raises(ValueError, match="unsupported skill pin"):
        run_local_skill(
            registry, registry.pin("venturelab-learning"), fixture_skill_inputs()["venturelab-learning"]
        )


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
    assert cash["output"]["schedule"][0]["receipts"] == "0"
    assert cash["output"]["unverified_committed"] == "1000"


def test_cli_does_not_let_an_unevidenced_receipt_cover_cost(tmp_path):
    payload = fixture_skill_inputs()["venturelab-funding"]
    payload["opening_cash"] = "0"
    payload["minimum_buffer"] = "0"
    payload["milestones"] = [{"month": 1, "objective": "Pilot", "cost": "5000", "committed_receipts": "5000"}]
    path = tmp_path / "cash.json"
    path.write_text(json.dumps(payload))
    result = json.loads(_cli("skills", "run", "venturelab-funding", "--input", str(path)).stdout)
    assert result["result"]["status"] == "partial"
    assert result["output"]["schedule"][0]["closing_cash"] == "-5000"
    assert result["output"]["unverified_committed"] == "5000"
    assert result["result"]["unresolved_questions"]


def test_renamed_script_and_older_catalog_are_rejected_before_work(tmp_path):
    shutil.copytree(ROOT / "skills", tmp_path / "renamed")
    scripts = tmp_path / "renamed" / "venturelab-market-sizing" / "scripts"
    (scripts / "size.py").rename(scripts / "measure.py")
    renamed = SkillRegistry.load(tmp_path / "renamed")
    approved = SkillRegistry.from_default().pin("venturelab-market-sizing")
    assert renamed.pin("venturelab-market-sizing") != approved
    with pytest.raises(ValueError, match="unsupported skill pin"):
        run_local_skill(
            renamed,
            renamed.pin("venturelab-market-sizing"),
            fixture_skill_inputs()["venturelab-market-sizing"],
        )

    shutil.copytree(ROOT / "skills", tmp_path / "old")
    old_skill = tmp_path / "old" / "venturelab-market-sizing"
    text = (old_skill / "SKILL.md").read_text()
    (old_skill / "SKILL.md").write_text(text.replace("version: '1.1.0'", "version: '1.0.0'", 1))
    shutil.rmtree(old_skill / "scripts")
    old = SkillRegistry.load(tmp_path / "old")
    assert old.pin("venturelab-market-sizing").version == "1.0.0"
    assert old.pin("venturelab-market-sizing") != approved
    with pytest.raises(ValueError, match="unsupported skill pin"):
        run_local_skill(
            old,
            old.pin("venturelab-market-sizing"),
            fixture_skill_inputs()["venturelab-market-sizing"],
        )


def test_installed_wheel_binds_the_same_pin_and_rejects_a_changed_script(tmp_path):
    wheel_dir = tmp_path / "wheels"
    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    built = subprocess.run(
        [uv, "build", "--wheel", "--out-dir", str(wheel_dir)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert built.returncode == 0, built.stderr
    wheel = next(wheel_dir.glob("*.whl"))
    extracted = tmp_path / "pkg"
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        assert any(name.endswith("venturelab-market-sizing/scripts/size.py") for name in names)
        archive.extractall(extracted)
    assets = extracted / "venturelab" / "skill_assets"
    packaged = SkillRegistry.load(assets)
    approved = SkillRegistry.from_default()
    assert packaged.pin("venturelab-market-sizing") == approved.pin("venturelab-market-sizing")
    script = assets / "venturelab-learning" / "scripts" / "screen.py"
    script.write_bytes(script.read_bytes().replace(b"return False", b"return True", 1))
    mutated = SkillRegistry.load(assets)
    assert mutated.pin("venturelab-learning") != approved.pin("venturelab-learning")
    with pytest.raises(ValueError, match="unsupported skill pin"):
        run_local_skill(
            mutated,
            mutated.pin("venturelab-learning"),
            fixture_skill_inputs()["venturelab-learning"],
        )
