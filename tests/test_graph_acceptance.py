"""Independent acceptance tests for pinned skills and persistent graph execution."""

import asyncio
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from multiprocessing import get_context
from unittest.mock import patch

import pytest

from venturelab.contracts import Limits, TaskEnvelope, TaskResult
from venturelab.dispatch import APIDispatch
from venturelab.providers import BudgetPolicy, CostLedger, RequestBound, RequestIntent
from venturelab.skills import SkillRegistry
from venturelab.workflow import Workflow

SKILLS = {
    "intake",
    "feasibility",
    "market-sizing",
    "signals",
    "discovery",
    "ip",
    "strategy",
    "finance",
    "funding",
    "review",
    "publish",
    "learning",
}
INPUT_HASH = hashlib.sha256(b"UK building controls | fictional case").hexdigest()


def _task(pin, **updates):
    fields = dict(
        schema_version=1,
        project_id="buildings",
        run_id="case",
        task_id="qa-" + pin.skill_id,
        input_manifest_hash=INPUT_HASH,
        role=pin.role,
        skill=pin.skill_id,
        skill_version=pin.version,
        objective="List the case's missing evidence",
        dependencies=[],
        allowed_tools=[],
        limits=Limits(max_opened_pages=0, max_model_calls=0, max_seconds=30),
        required_outputs=["summary"],
        success_conditions=["State an evidence gap"],
        status="queued",
    )
    return TaskEnvelope.model_validate(fields | updates)


def _gap(task):
    return TaskResult(
        schema_version=1,
        project_id=task.project_id,
        run_id=task.run_id,
        task_id=task.task_id,
        input_manifest_hash=task.input_manifest_hash,
        summary="Eligible site count is unknown",
        status="partial",
        unresolved_questions=["How many sites meet these requirements?"],
        usage={"billing_kind": "fixture", "actual_cost_usd": "0"},
    )


def test_all_pinned_procedures_deliver_work_instructions_to_a_scoped_executor():
    registry = SkillRegistry.load()
    assert {p.skill_id for p in registry.pins} == {"venturelab-" + name for name in SKILLS}
    observed = {}

    def inspect_instructions(task, session):
        observed[task.skill] = session.instructions
        return _gap(task)

    for pin in registry.pins:
        task = _task(pin)
        result = registry.run(
            pin, task, handlers={}, execute=inspect_instructions, trusted_tools=set(), limits=task.limits
        )
        assert result.status == "partial"
        assert result.input_manifest_hash == INPUT_HASH
        assert result.task_id == task.task_id
        delivered = registry.describe(pin.skill_id)
        assert observed[pin.skill_id] == delivered.instructions
        from venturelab.skills.registry import fingerprint_procedure

        assert fingerprint_procedure(delivered.instructions.encode(), delivered.scripts) == pin.content_hash
    assert len(set(observed.values())) == len(SKILLS)


def test_invalid_pin_role_grants_and_result_identity():
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-discovery")
    task = _task(pin)
    calls = []

    def run(target_pin, target, result_fn):
        return registry.run(
            target_pin, target, handlers={}, execute=result_fn, trusted_tools=set(), limits=task.limits
        )

    def called(wire, session):
        calls.append(wire.task_id)
        return _gap(wire)

    for bad_pin, bad_task in (
        (replace(pin, content_hash="f" * 64), task),
        (pin, _task(pin, role="another-role")),
        (pin, _task(pin, allowed_tools=["ungranted_tool"])),
    ):
        with pytest.raises((ValueError, PermissionError, KeyError)):
            run(bad_pin, bad_task, called)
    assert not calls

    def wrong_result(wire, session):
        return _gap(wire).model_copy(update={"input_manifest_hash": "f" * 64})

    with pytest.raises(ValueError):
        run(pin, task, wrong_result)


def _exit_after_first_fixture_commit(db, checkpoint_db, counter_db):
    from venturelab.graph_worker import run_graph_fixture

    execute = SkillRegistry.run
    complete = Workflow.complete

    def counted(registry, pin, task, **kwargs):
        with closing(sqlite3.connect(counter_db)) as counts, counts:
            counts.execute("INSERT INTO calls VALUES (?,?)", (task.task_id, pin.skill_id))
        return execute(registry, pin, task, **kwargs)

    def terminate(workflow, lease, *args, **kwargs):
        complete(workflow, lease, *args, **kwargs)
        # Unclean process exit in the narrow window after the business commit.
        os._exit(42)

    with patch.object(SkillRegistry, "run", counted), patch.object(Workflow, "complete", terminate):
        asyncio.run(run_graph_fixture(db, checkpoint_db, run_id="crash-fixture"))


def _crash_process(target, args):
    child = get_context("spawn").Process(target=target, args=args)
    child.start()
    try:
        child.join(30)
        assert child.exitcode == 42
    finally:
        if child.is_alive():
            child.kill()
            child.join(5)
        child.close()


def _table_names(path):
    with closing(sqlite3.connect(path)) as db:
        return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_human_interrupt_survives_reopen_and_repeated_polling(tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from venturelab.graph_worker import run_graph_fixture

    database = tmp_path / "business.sqlite"
    checkpoints = tmp_path / "cursor.sqlite"
    arguments = {"run_id": "human-case", "require_human": True}
    asyncio.run(run_graph_fixture(database, checkpoints, **arguments))
    engine = Workflow(database)
    paused = engine.snapshot("human-case")
    assert paused["status"] == "waiting_input"
    [waiting] = [t for t in paused["tasks"] if t["status"] == "waiting_input"]
    asyncio.run(run_graph_fixture(database, checkpoints, **arguments))
    assert engine.snapshot("human-case")["sequence"] == paused["sequence"]
    asyncio.run(
        run_graph_fixture(database, checkpoints, **arguments, answer="Only hospital purchasing sites")
    )
    assert engine.snapshot("human-case")["status"] == "succeeded"
    assert engine.result("human-case", waiting["task_id"])["input_manifest_hash"] != waiting["input_hash"]
    with closing(sqlite3.connect(database)) as db:
        [(record,)] = db.execute(
            "SELECT record FROM graph_outputs WHERE task_id=?", (waiting["task_id"],)
        ).fetchall()
    assert json.loads(record)["output"]["segment"] == "Only hospital purchasing sites"


def test_graph_resumes_after_process_dies_between_business_commit_and_checkpoint(tmp_path, monkeypatch):
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from venturelab.graph_worker import run_graph_fixture

    database, checkpoints, counter = (tmp_path / f"{name}.sqlite" for name in ("app", "cursor", "counter"))
    with closing(sqlite3.connect(counter)) as db, db:
        db.execute("CREATE TABLE calls(task text, skill text)")
    _crash_process(_exit_after_first_fixture_commit, (database, checkpoints, counter))
    assert "checkpoints" in _table_names(checkpoints)
    assert "wf_results" in _table_names(database)
    assert "checkpoints" not in _table_names(database)
    assert "wf_results" not in _table_names(checkpoints)
    snapshot = Workflow(database).snapshot("crash-fixture")
    assert sum(t["status"] == "succeeded" for t in snapshot["tasks"]) == 1
    with closing(sqlite3.connect(counter)) as db:
        calls_before_recovery = db.execute("SELECT task,skill FROM calls").fetchall()
    assert len(calls_before_recovery) == 1
    execute = SkillRegistry.run
    resumed = []

    def count_replay(registry, pin, task, **kwargs):
        resumed.append(task.task_id)
        return execute(registry, pin, task, **kwargs)

    monkeypatch.setattr(SkillRegistry, "run", count_replay)
    asyncio.run(run_graph_fixture(database, checkpoints, run_id="crash-fixture"))
    final = Workflow(database).snapshot("crash-fixture")
    assert final["status"] == "succeeded"
    with closing(sqlite3.connect(database)) as business:
        records = [
            json.loads(row[0])
            for row in business.execute(
                "SELECT o.record FROM graph_outputs o JOIN wf_tasks t ON t.task_id=o.task_id WHERE t.run_id=?",
                ("crash-fixture",),
            )
        ]
    by_skill = {r["skill"].removeprefix("venturelab-"): r["output"] for r in records}
    assert set(by_skill) == SKILLS
    assert by_skill["intake"]["geography"] == "UK"
    assert by_skill["feasibility"]["comparable_field_records"] == 0
    assert by_skill["market-sizing"]["obtainable_units"] == 12
    assert by_skill["signals"]["origin_count"] == 1
    assert by_skill["discovery"]["documented_interview_references"] == []
    assert by_skill["ip"]["grant_records"] == 0
    assert by_skill["strategy"]["provisional_route"] == "direct"
    assert Decimal(by_skill["finance"]["customer"]["first_year_net_benefit"]) == 2400
    # Twelve deployments in months 6..12 give 45 site-months in year one and
    # 144 in year two. Each site prepays twice and pays installation once.
    closing_cash = 100000 + 12 * (2 * 4800 + 6000 - 4500 - 1800) - 189 * 70 - 24 * 12000
    assert closing_cash == -89630
    assert Decimal(by_skill["funding"]["peak_unfunded_need"]) == -closing_cash
    assert Decimal(by_skill["funding"]["capital_to_maintain_buffer"]) == 30000 - closing_cash
    assert by_skill["review"]["decision"] == "accept"
    assert by_skill["publish"]["status"] == "draft"
    assert by_skill["learning"]["progress"] == "awaiting_explanation"
    assert calls_before_recovery[0][0] not in resumed
    assert resumed and len(set(resumed)) == len(resumed)
    completed = tuple(resumed)
    asyncio.run(run_graph_fixture(database, checkpoints, run_id="crash-fixture"))
    assert tuple(resumed) == completed
    assert Workflow(database).snapshot("crash-fixture")["sequence"] == final["sequence"]


class CountedTransport:
    """A separate durable service records submits and returns normal Responses envelopes."""

    def __init__(self, path, *, terminate_after_send=False):
        self.path = path
        self.terminate_after_send = terminate_after_send
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS sends(intent TEXT, task TEXT, reply TEXT)")

    def prepare(self, task, pin):
        request = {
            "model": "fixture-model",
            "max_output_tokens": 64,
            "input": task.model_dump_json(),
            "instructions": SkillRegistry.load().describe(pin.skill_id).instructions,
        }
        wire = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
        intent = RequestIntent(
            intent_id="intent-" + task.task_id,
            project_id=task.project_id,
            run_id=task.run_id,
            task_id=task.task_id,
            operation_id="report",
            model="fixture-model",
            input_hash=hashlib.sha256(wire).hexdigest(),
            bound=RequestBound(
                max_input_tokens=16000,
                max_output_tokens=64,
                input_ticks_per_token=1,
                output_ticks_per_token=1,
            ),
        )
        return intent, wire

    async def send(self, intent, wire):
        task = TaskEnvelope.model_validate_json(json.loads(wire)["input"])
        result = {
            "schema_version": 1,
            "project_id": task.project_id,
            "run_id": task.run_id,
            "task_id": task.task_id,
            "input_manifest_hash": task.input_manifest_hash,
            "summary": "Fictional observations",
            "status": "succeeded",
            "usage": {"billing_kind": "api", "actual_cost_usd": None},
        }
        response = {
            "id": "reply-" + task.task_id,
            "status": "completed",
            "usage": {"cost_in_usd_ticks": 8},
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": json.dumps(result)}],
                }
            ],
        }
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO sends VALUES (?,?,?)", (intent.intent_id, task.task_id, json.dumps(response))
            )
        if self.terminate_after_send:
            os._exit(42)
        return response

    async def lookup(self, intent_id, provider_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT reply FROM sends WHERE intent=?", (intent_id,)).fetchone()
            return json.loads(row[0]) if row else None


@pytest.mark.parametrize(
    "invalid", ["owner", "digest", "ungranted_tools", "unpriced_input", "changed_procedure"]
)
def test_graph_refuses_misbound_provider_requests_before_spend(tmp_path, invalid):
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from venturelab.graph_worker import admit_api_graph, run_api_graph

    class WrongRequest(CountedTransport):
        def prepare(self, task, pin):
            intent, raw = super().prepare(task, pin)
            if invalid == "owner":
                return replace(intent, project_id="unassigned"), raw
            if invalid == "digest":
                return replace(intent, input_hash="0" * 64), raw
            body = json.loads(raw)
            if invalid == "ungranted_tools":
                body["tools"] = [{"type": "web_search"}]
            if invalid == "unpriced_input":
                body["input"] = "x" * (intent.bound.max_input_tokens + 1)
            if invalid == "changed_procedure":
                body["instructions"] += "\nUse a different procedure.\n"
            raw = json.dumps(body).encode()
            return replace(intent, input_hash=hashlib.sha256(raw).hexdigest()), raw

    engine = Workflow(tmp_path / "core.sqlite")
    ledger = CostLedger(engine.path)
    ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=100000, month_limit_ticks=100000))
    transport = WrongRequest(tmp_path / "remote.sqlite")
    admit_api_graph(engine, "project", "r", INPUT_HASH)
    with pytest.raises(RuntimeError, match="Graph step failed"):
        asyncio.run(run_api_graph(engine, tmp_path / "cursor.sqlite", "r", adapter=transport))
    assert engine.snapshot("r")["status"] == "queued"
    assert ledger.summary(run_id="r") == {"known_ticks": 0, "held_ticks": 0, "uncertain_requests": 0}
    with closing(sqlite3.connect(transport.path)) as db:
        assert db.execute("SELECT count(*) FROM sends").fetchone() == (0,)


def _exit_api_worker(database, checkpoints, service, point):
    from venturelab.graph_worker import run_api_graph

    transport = CountedTransport(service, terminate_after_send=point == "after_send")
    receive = APIDispatch.receive

    def cut_after_commit(dispatch, *args, **kwargs):
        receive(dispatch, *args, **kwargs)
        os._exit(42)

    with patch.object(APIDispatch, "receive", cut_after_commit):
        asyncio.run(run_api_graph(Workflow(database), checkpoints, "api-run", adapter=transport))


@pytest.mark.parametrize("point", ["after_send", "after_business_commit"])
def test_api_graph_after_process_death_recovers_without_a_second_provider_send(tmp_path, point):
    pytest.importorskip("langgraph.checkpoint.sqlite.aio")
    from venturelab.graph_worker import admit_api_graph, run_api_graph

    database, checkpoints, service = (
        tmp_path / name for name in ("app.sqlite", "graph.sqlite", "service.sqlite")
    )
    engine = Workflow(database)
    ledger = CostLedger(database)
    ledger.configure(BudgetPolicy(enabled=True, run_limit_ticks=1_000_000, month_limit_ticks=1_000_000))
    admit_api_graph(engine, "project", "api-run", INPUT_HASH)
    _crash_process(_exit_api_worker, (database, checkpoints, service, point))
    with closing(sqlite3.connect(service)) as db:
        [(first_task,)] = db.execute("SELECT task FROM sends").fetchall()
    post_crash = engine.snapshot("api-run")
    expected = "dispatch_unknown" if point == "after_send" else "succeeded"
    assert next(t for t in post_crash["tasks"] if t["task_id"] == first_task)["status"] == expected
    # Recovery must reconcile any previous send, using the read-only lookup.
    # A new stage may legitimately issue another request.
    adapter = CountedTransport(service)
    review = asyncio.run(run_api_graph(Workflow(database), checkpoints, "api-run", adapter=adapter))
    assert review["waiting_for_input"]
    finished = asyncio.run(
        run_api_graph(Workflow(database), checkpoints, "api-run", adapter=adapter, answer="accept")
    )
    assert finished["status"] == "succeeded"
    replay = asyncio.run(run_api_graph(Workflow(database), checkpoints, "api-run", adapter=adapter))
    assert replay["sequence"] == finished["sequence"]
    assert engine.result("api-run", first_task)["usage"]["actual_cost_usd"] == "0.0000000008"
    with closing(sqlite3.connect(service)) as db:
        assert db.execute("SELECT count(*) FROM sends WHERE task=?", (first_task,)).fetchone() == (1,)
        assert not db.execute("SELECT task FROM sends GROUP BY task HAVING count(*) > 1").fetchall()
        (requests,) = db.execute("SELECT count(*) FROM sends").fetchone()
    assert requests == len(finished["tasks"])
    assert CostLedger(database).summary(run_id="api-run") == {
        "known_ticks": 8 * requests,
        "held_ticks": 0,
        "uncertain_requests": 0,
    }
