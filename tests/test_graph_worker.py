"""Offline acceptance of graph grants, checkpoints, input bounds and procedure pinning."""

import asyncio
import hashlib
import json
import sqlite3
from contextlib import closing
from threading import Barrier

import pytest

from venturelab.graph_worker import admit_api_graph, run_api_graph, run_graph_fixture
from venturelab.providers import BudgetPolicy, CostLedger, RequestBound, RequestIntent
from venturelab.skills import SkillRegistry
from venturelab.workflow import Workflow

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
