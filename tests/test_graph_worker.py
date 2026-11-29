"""Offline acceptance of graph grants, checkpoints, input bounds and procedure pinning."""

import asyncio
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from threading import Barrier

import pytest

from venturelab.graph_worker import admit_api_graph, run_api_graph, run_graph_fixture
from venturelab.providers import BudgetPolicy, CostLedger, RequestBound, RequestIntent
from venturelab.skills import SkillRegistry
from venturelab.workflow import Conflict, Workflow

pytest.importorskip("langgraph.checkpoint.sqlite.aio")


class Unsent:
    def __init__(self, extra):
        self.extra = extra
        self.sends = 0

    def prepare(self, task, pin):
        procedure = SkillRegistry.load().describe(pin.skill_id).instructions
        body = {
            "input": "fixture",
            "instructions": procedure,
            "model": "test-model",
            "max_output_tokens": 10,
            **self.extra,
        }
        wire = json.dumps(body).encode()
        intent = RequestIntent(
            "i-" + task.task_id,
            task.project_id,
            task.run_id,
            task.task_id,
            "answer",
            "test-model",
            hashlib.sha256(wire).hexdigest(),
            RequestBound(20 + len(procedure.encode()) + 64, 10, 1, 1),
        )
        return intent, wire

    async def send(self, intent, wire):
        self.sends += 1
        raise AssertionError("unexpected send")


@pytest.mark.parametrize(
    "extra",
    [
        {"input": ["unexpected additional data"]},
        {"input": "x" * 21},
        {"max_output_tokens": 11},
        {"previous_response_id": "another-run"},
    ],
)
def test_invalid_wire_is_denied_before_grant(tmp_path, extra):
    workflow = Workflow(tmp_path / "business.sqlite")
    admit_api_graph(workflow, "project", "run", "b" * 64)
    ledger = CostLedger(workflow.path)
    ledger.configure(BudgetPolicy(True, 100_000, 100_000))
    adapter = Unsent(extra)
    with pytest.raises(RuntimeError, match="Graph step failed"):
        asyncio.run(run_api_graph(workflow, tmp_path / "checkpoints.sqlite", "run", adapter=adapter))
    assert adapter.sends == 0
    assert ledger.summary(run_id="run") == {"held_ticks": 0, "known_ticks": 0, "uncertain_requests": 0}
    assert workflow.snapshot("run")["tasks"][0]["status"] == "queued"


def test_terminal_fixture_bound_to_all_twelve_procedures(tmp_path):
    app, checkpoints = tmp_path / "app.sqlite", tmp_path / "checkpoints.sqlite"
    result = asyncio.run(run_graph_fixture(app, checkpoints, "offline"))
    assert result["status"] == "succeeded"
    with closing(sqlite3.connect(app)) as db:
        records = [json.loads(row[0]) for row in db.execute("SELECT record FROM graph_outputs")]
        [policy_row] = db.execute("SELECT policy FROM graph_policies")
    policy = json.loads(policy_row[0])
    assert {row["skill"] for row in records} == set(policy["skills"])
    assert len(policy["skills"]) == 12
    assert all(row["content_hash"] == policy["skills"][row["skill"]]["content_hash"] for row in records)
    assert policy["gate_version"] == "1"
    from venturelab.skill_tools.gates import gate_implementation_pin

    assert policy["gate_pin"] == gate_implementation_pin()
    assert all(row["output"].get("evidence_outcome") for row in records)
    assert all(row["output"].get("gate_version") == "1" for row in records)
    assert any(row["output"].get("unresolved_questions") for row in records)
    published = next(row for row in records if row["skill"] == "venturelab-publish")
    assert Decimal(published["output"]["operating_result"]) == Decimal("-33300")
    assert all(row["tool_calls"] and row["output"]["fixture"] for row in records)

    def checkpoint_count():
        with closing(sqlite3.connect(checkpoints)) as db:
            return db.execute("SELECT count(*) FROM checkpoints").fetchone()[0]

    before = checkpoint_count()
    replay = asyncio.run(run_graph_fixture(app, checkpoints, "offline"))
    assert replay == result
    assert checkpoint_count() == before


def test_independent_research_branches_can_execute_simultaneously(tmp_path, monkeypatch):
    from langsmith import get_tracing_context

    from venturelab import skill_tools

    barrier = Barrier(3, timeout=10)
    original = skill_tools.run_task_skill
    waiting = []

    def gated(registry, pin, task, payload):
        assert get_tracing_context()["enabled"] is False
        if pin.skill_id in {"venturelab-feasibility", "venturelab-market-sizing", "venturelab-signals"}:
            waiting.append(pin.skill_id)
            barrier.wait()
        return original(registry, pin, task, payload)

    monkeypatch.setattr(skill_tools, "run_task_skill", gated)
    final = asyncio.run(run_graph_fixture(tmp_path / "app.sqlite", tmp_path / "cursor.sqlite"))
    assert final["status"] == "succeeded"
    assert len(waiting) == 3


def test_private_answer_changes_strategy_without_entering_checkpoints(tmp_path):
    db, checkpoints = tmp_path / "app.sqlite", tmp_path / "checkpoints.sqlite"
    options = {"require_human": True, "run_id": "decision"}
    initial = asyncio.run(run_graph_fixture(db, checkpoints, **options))
    assert initial["waiting_for_input"]
    segment = "UK-Facilities-Private-Decision-49302"
    final = asyncio.run(run_graph_fixture(db, checkpoints, answer=segment, **options))
    assert final["status"] == "succeeded"
    with closing(sqlite3.connect(db)) as conn:
        data = conn.execute("SELECT record FROM graph_outputs WHERE stage='strategy'").fetchone()[0]
        assert json.loads(data)["output"]["segment"] == segment
    with closing(sqlite3.connect(checkpoints)) as conn:
        for table in ("checkpoints", "writes"):
            for row in conn.execute(f"SELECT * FROM {table}"):
                assert all(segment not in str(cell) for cell in row)


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_checkpoint_collision_rejected_before_creating_business_database(tmp_path, suffix):
    app = tmp_path / "new" / "app.sqlite"
    with pytest.raises(ValueError, match="separate database"):
        asyncio.run(run_graph_fixture(app, app.with_name(app.name + suffix), "must-not-exist"))
    assert not app.parent.exists()


def test_checkpoint_inode_alias_preserves_existing_business_database(tmp_path):
    app, alias = tmp_path / "app.sqlite", tmp_path / "checkpoint.sqlite"
    with closing(sqlite3.connect(app)) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    alias.hardlink_to(app)
    with pytest.raises(ValueError, match="separate database"):
        asyncio.run(run_graph_fixture(app, alias, "must-not-exist"))
    with closing(sqlite3.connect(app)) as db:
        assert db.execute("SELECT name FROM sqlite_master").fetchall() == [("unrelated",)]


def _prior_fixture(tmp_path, monkeypatch, require_human=False):
    from venturelab import skill_tools

    folder = tmp_path / "previous-install"
    shutil.copytree(Path(__file__).resolve().parents[1] / "skills", folder)
    finance = folder / "venturelab-finance" / "SKILL.md"
    with finance.open("a", encoding="utf-8") as stream:
        stream.write("\nPrevious release procedure.\n")
    old_skills = SkillRegistry.load(folder)
    inputs = skill_tools.fixture_skill_inputs()
    inputs["venturelab-finance"].pop("currency", None)
    database, checkpoints = tmp_path / "app.sqlite", tmp_path / "cursor.sqlite"
    with monkeypatch.context() as old:
        old.setattr(SkillRegistry, "load", classmethod(lambda cls: old_skills))
        old.setattr(skill_tools, "fixture_skill_inputs", lambda: inputs)
        before = asyncio.run(run_graph_fixture(database, checkpoints, require_human=require_human))
    return database, checkpoints, before


def test_old_completed_default_reopens_read_only_with_original_thread_and_policy(tmp_path, monkeypatch):
    db, checkpoints, before = _prior_fixture(tmp_path, monkeypatch)
    assert before["status"] == "succeeded"
    old_events = Workflow(db).events(before["run_id"])

    def unexpected_writer(*args, **kwargs):
        pytest.fail("historical inspection must not initialise a workflow writer")

    with monkeypatch.context() as guard:
        guard.setattr(Workflow, "__init__", unexpected_writer)
        missing_checkpoint = tmp_path / "absent" / "cursor.sqlite"
        assert asyncio.run(run_graph_fixture(db, missing_checkpoint)) == before
        assert not missing_checkpoint.parent.exists()
        with pytest.raises(Conflict, match="different pinned inputs"):
            asyncio.run(run_graph_fixture(db, checkpoints, require_human=True))
        with pytest.raises(Conflict, match="answer requires"):
            asyncio.run(run_graph_fixture(db, checkpoints, answer="private-answer"))
    assert Workflow(db).events(before["run_id"]) == old_events


def test_unfinished_run_detects_a_changed_gate_helper_without_a_new_registry(tmp_path, monkeypatch):
    from venturelab.skill_tools import gates

    database, checkpoints = tmp_path / "app.sqlite", tmp_path / "cursor.sqlite"
    before = asyncio.run(run_graph_fixture(database, checkpoints, require_human=True))
    assert before["waiting_for_input"] is True
    events = Workflow(database).events(before["run_id"])
    pins = SkillRegistry.load().pins
    monkeypatch.setattr(gates, "gate_implementation_pin", lambda: "0" * 64)
    with pytest.raises(Conflict, match="original pinned inputs and skills"):
        asyncio.run(run_graph_fixture(database, checkpoints, require_human=True))
    assert SkillRegistry.load().pins == pins
    assert Workflow(database).events(before["run_id"]) == events


def test_unfinished_old_fixture_keeps_human_gate_and_refuses_new_procedures(tmp_path, monkeypatch):
    db, checkpoints, before = _prior_fixture(tmp_path, monkeypatch, require_human=True)
    assert before["waiting_for_input"] is True
    events = Workflow(db).events(before["run_id"])
    with pytest.raises(Conflict, match="original pinned inputs and skills"):
        asyncio.run(run_graph_fixture(db, checkpoints, require_human=True, answer="private-answer"))
    assert Workflow(db).events(before["run_id"]) == events
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT count(*) FROM wf_tasks WHERE answer IS NOT NULL").fetchone()[0] == 0
