"""LangGraph execution cursor over the canonical task store and provider ledger.

Business outputs and human answers live in the application database. The
separate checkpointer stores only the graph route, run key and interrupted task ID.
Transport implementations must enforce the priced input bound and configured
timeout, disable SDK retries, and return only a receipt from the assigned request.
"""

import asyncio
import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TypedDict

from venturelab.contracts import Limits, TaskEnvelope, TaskResult, validate_result_identity
from venturelab.dispatch import APIDispatch
from venturelab.handoff import canonical_json
from venturelab.providers import CostLedger
from venturelab.skill_tools import STAGE_SKILLS
from venturelab.skills import SkillRegistry
from venturelab.workflow import Conflict, Workflow


class Cursor(TypedDict, total=False):
    run_id: str
    route: str
    waiting_task: str


def _digest(value):
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _thread_id(db, run_id):
    identity = db.execute("SELECT value FROM graph_identity WHERE id=1").fetchone()
    if not identity or not identity[0]:
        raise Conflict("missing original graph database identity")
    return "venturelab-v1-" + _digest([identity[0], run_id])


def _check_database_paths(database, checkpoints):
    """Compare resolved paths and existing inode aliases before opening either store."""
    business = Path(database).resolve()
    cursor = Path(checkpoints).resolve()
    # SQLite owns its WAL, shared memory and journal alongside the main file.
    for db, other in ((business, cursor), (cursor, business)):
        for suffix in ("", "-wal", "-shm", "-journal"):
            protected = Path(str(db) + suffix)
            if protected == other or (protected.exists() and other.exists() and protected.samefile(other)):
                raise ValueError("graph checkpoints require a separate database")
    return business, cursor


def _distinct_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate request field")
        result[key] = value
    return result


def _register(engine, project, run, policy, mode):
    root = _digest(policy)
    engine.admit(project, run, root, mode, profile="commercial-v1")
    with engine._tx() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS graph_identity(id INTEGER PRIMARY KEY CHECK(id=1), value TEXT)"
        )
        db.execute("INSERT OR IGNORE INTO graph_identity VALUES(1,?)", (uuid.uuid4().hex,))
        db.execute("""CREATE TABLE IF NOT EXISTS graph_policies(
                   run TEXT PRIMARY KEY REFERENCES wf_runs, policy BLOB NOT NULL)""")
        db.execute("INSERT OR IGNORE INTO graph_policies VALUES(?,?)", (run, canonical_json(policy)))
        db.execute("""CREATE TABLE IF NOT EXISTS graph_outputs(
                   task_id TEXT PRIMARY KEY REFERENCES wf_tasks, stage TEXT NOT NULL, record BLOB NOT NULL)""")


def _policy(registry, source_hash, require_human, *, allowed_tools=(), max_output_tokens=1024):
    from venturelab.skill_tools.gates import GATE_VERSION, gate_implementation_pin

    if not isinstance(source_hash, str) or re.fullmatch("[a-f0-9]{64}", source_hash) is None:
        raise ValueError("source snapshot requires a SHA-256 digest")
    if type(max_output_tokens) is not int or max_output_tokens < 1 or type(require_human) is not bool:
        raise ValueError("invalid graph policy")
    return {
        "version": 1,
        "source_hash": source_hash,
        "human": require_human,
        "skills": {x.skill_id: asdict(x) for x in registry.pins},
        "gate_version": GATE_VERSION,
        "gate_pin": gate_implementation_pin(),
        "stages": STAGE_SKILLS,
        "allowed_tools": sorted(set(allowed_tools)),
        "max_output_tokens": max_output_tokens,
    }


def admit_api_graph(
    workflow,
    project_id,
    run_id,
    source_hash,
    *,
    allowed_tools=(),
    max_output_tokens=1024,
    require_human=False,
):
    """Pin local skills, grants, role ownership and a server-authorised source snapshot."""
    if allowed_tools:
        raise ValueError("the text-only Responses graph requires an empty provider tool grant")
    registry = SkillRegistry.load()
    policy = _policy(
        registry, source_hash, require_human, allowed_tools=allowed_tools, max_output_tokens=max_output_tokens
    )
    _register(workflow, project_id, run_id, policy, "api")


def _envelope(engine, lease, registry, skill_id, policy, tools, limits):
    pin = registry.pin(skill_id)
    if policy["skills"].get(skill_id) != asdict(pin):
        raise Conflict("pinned skill definition is unavailable")
    manifest = json.loads(engine.input_manifest(lease.run_id, lease.task_id))
    task = TaskEnvelope(
        schema_version=1,
        project_id=lease.project_id,
        run_id=lease.run_id,
        task_id=lease.task_id,
        input_manifest_hash=lease.input_manifest_hash,
        role=pin.role,
        owner=lease.owner,
        skill=pin.skill_id,
        skill_version=pin.version,
        objective=registry.describe(skill_id).description,
        dependencies=[d["task_id"] for d in manifest["dependencies"]],
        allowed_tools=sorted(tools),
        limits=limits,
        required_outputs=["result.json"],
        success_conditions=["Apply the pinned procedure."],
        status="running",
    )
    registry.validate_assignment(pin, task, trusted_tools=set(tools), limits=limits)
    return pin, task


def _previous(engine, lease):
    with engine._tx(write=False) as db:
        return {
            row["stage"]: json.loads(row["record"])["output"]
            for row in db.execute(
                """WITH RECURSIVE ancestors(id) AS (SELECT parent FROM wf_edges WHERE child=?
               UNION SELECT e.parent FROM wf_edges e JOIN ancestors a ON e.child=a.id)
               SELECT o.stage,o.record FROM ancestors a JOIN graph_outputs o ON o.task_id=a.id
               JOIN wf_tasks t ON t.task_id=a.id ORDER BY t.round,t.rowid""",
                (lease.task_id,),
            )
        }


def _fixture_step(engine, registry, policy, lease):
    from venturelab import skill_tools

    skill_id, payload = skill_tools.stage_assignment(lease.stage, _previous(engine, lease))
    if skill_id != "venturelab-" + policy["stages"][lease.stage]:
        raise Conflict("fixture assignment differs from the pinned graph")
    inputs = json.loads(engine.input_manifest(lease.run_id, lease.task_id))["human_input"]
    if lease.stage == "strategy" and inputs:
        payload = {**payload, "segment": inputs[-1]["answer"]}
    tools = skill_tools.skill_grants(skill_id)
    pin, task = _envelope(
        engine,
        lease,
        registry,
        skill_id,
        policy,
        tools,
        skill_tools.local_limits(),
    )
    record = dict(skill_tools.run_task_skill(registry, pin, task, payload))
    result = TaskResult.model_validate(record["result"])
    validate_result_identity(task, result)
    record["result"] = result.model_dump(mode="json")
    if (
        result.usage.billing_kind != "fixture"
        or result.output_artifact_ids
        or result.claim_ids
        or result.finding_ids
    ):
        raise Conflict("fixture skill returned an unsupported result reference or billing type")
    data = canonical_json(record)

    def save(db):
        db.execute("INSERT INTO graph_outputs VALUES(?,?,?)", (lease.task_id, lease.stage, data))

    decision = (
        record["output"]["decision"]
        if lease.stage == "independent_review" and result.status == "succeeded"
        else None
    )
    engine.complete(
        lease,
        summary=result.summary,
        status=result.status,
        decision=decision,
        unresolved_questions=result.unresolved_questions,
        write_records=save,
        records_hash=hashlib.sha256(data).hexdigest(),
    )


def _route(route, task=""):
    return {"route": route, "waiting_task": task}


@contextmanager
def _thread_lock(checkpoints, thread_id):
    # A separate tiny SQLite lock file isolates checkpoint writers for this
    # thread. The OS releases its lock on process death, including abrupt exits.
    folder = checkpoints.parent / (checkpoints.name + ".locks")
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / (_digest(thread_id) + ".sqlite"), timeout=0)) as guard:
        try:
            guard.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise Conflict("another graph worker holds this run") from exc
            raise
        yield


async def _drive(engine, checkpoints, run_id, registry, *, adapter=None, ledger=None, answer=None):
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt
    from langsmith import tracing_context

    _, checkpoints = _check_database_paths(engine.path, checkpoints)
    checkpoints.parent.mkdir(parents=True, exist_ok=True)
    with engine._tx(write=False) as db:
        run = engine._run(db, run_id)
        policy_row = db.execute("SELECT policy FROM graph_policies WHERE run=?", (run_id,)).fetchone()
        if policy_row is None:
            raise Conflict("run must be admitted with a pinned graph policy")
        policy = json.loads(policy_row[0])
        if _digest(policy) != run["seed"] or policy["skills"] != {
            p.skill_id: asdict(p) for p in registry.pins
        }:
            raise Conflict("local runtime differs from the graph's pinned configuration")
        from venturelab.skill_tools.gates import GATE_VERSION, gate_implementation_pin

        if policy.get("gate_version") != GATE_VERSION or policy.get("gate_pin") != gate_implementation_pin():
            raise Conflict("local runtime differs from the graph's pinned configuration")
        thread = _thread_id(db, run_id)
        mode = run["mode"]
    if (mode == "api") != (adapter is not None) or mode not in {"api", "fixture"}:
        raise Conflict("graph executor does not match run mode")
    if answer is None:
        current = engine.snapshot(run_id)
        if "pending_leases" in current:
            # No claim, receipt or human decision can progress yet. Reading
            # status should neither grow checkpoints nor contend for the graph lock.
            return dict(current, thread_id=thread, waiting_for_input=False)
    dispatch = APIDispatch(engine, ledger or CostLedger(engine.path)) if adapter is not None else None
    observed = set()

    def receive(task, intent, response):
        try:
            outcome = dispatch.receive(run_id, task["task_id"], intent, response)
        except ValueError:
            # An accepted terminal review is durable before a human verdict.
            saved = dispatch.recover(run_id, task["task_id"])
            if (
                task["stage"] == "independent_review"
                and saved["result_pending"]
                and saved["outcome"] == "accepted"
            ):
                return _route("human", task["task_id"])
            raise
        if outcome.status in {"pending", "unknown_response"}:
            observed.add(task["task_id"])
        return _route("work")

    async def step(state):
        if state["run_id"] != run_id:
            raise Conflict("checkpoint refers to another run")
        snapshot = engine.snapshot(run_id)
        if snapshot["status"] in {"cancelled", "succeeded", "paused"}:
            return _route("end")
        for row in snapshot["tasks"]:
            task_id = row["task_id"]
            if row["status"] == "waiting_input":
                return _route("human", task_id)
            if dispatch and row["status"] == "waiting_commit":
                if row["stage"] == "independent_review":
                    return _route("human", task_id)
                dispatch.apply_pending(run_id, task_id, dispatch.recover(run_id, task_id)["intent_id"])
                return _route("work")
            if (
                dispatch
                and row["status"] in {"dispatch_unknown", "waiting_provider"}
                and task_id not in observed
            ):
                observed.add(task_id)
                context = dispatch.recover(run_id, task_id)
                lookup = getattr(adapter, "lookup", None)
                if lookup:
                    receipt = await lookup(context["intent_id"], context["provider_request_id"])
                    if receipt is not None:
                        return receive(row, context["intent_id"], receipt)
        lease = engine.claim(run_id, "langgraph", local_process=True)
        if lease is None:
            return _route("end")
        manifest = json.loads(engine.input_manifest(run_id, lease.task_id))
        if policy["human"] and lease.stage == "strategy" and not manifest["human_input"]:
            engine.wait_for_input(lease, "Which customer segment should the strategy evaluate?")
            return _route("human", lease.task_id)
        if mode == "fixture":
            leases = [lease]
            if lease.stage in {"technology", "market", "signals", "ip"}:
                while (sibling := engine.claim(run_id, "langgraph", local_process=True)) is not None:
                    leases.append(sibling)
            outcomes = await asyncio.gather(
                *(asyncio.to_thread(_fixture_step, engine, registry, policy, item) for item in leases),
                return_exceptions=True,
            )
            for outcome in outcomes:
                if isinstance(outcome, BaseException):
                    raise outcome
            return _route("work")
        skill_id = "venturelab-" + policy["stages"][lease.stage]
        tools = registry.describe(skill_id).allowed_tools.intersection(policy["allowed_tools"])
        pin, task = _envelope(
            engine,
            lease,
            registry,
            skill_id,
            policy,
            tools,
            Limits(max_opened_pages=0, max_model_calls=1, max_seconds=60),
        )
        try:
            intent, wire = adapter.prepare(task, pin)
            if not isinstance(wire, bytes) or hashlib.sha256(wire).hexdigest() != intent.input_hash:
                raise ValueError("wire payload differs from the priced request")
            body = json.loads(wire.decode("utf-8"), object_pairs_hook=_distinct_keys)
            ceiling = body.get("max_output_tokens")
            if (
                set(body) != {"input", "model", "max_output_tokens", "instructions"}
                or body["instructions"] != registry.describe(skill_id).instructions
                or not isinstance(body["input"], str)
                or not body["input"].strip()
                # UTF-8 bytes bound byte-level tokenization conservatively. Include
                # fixed framing headroom. The adapter must also price model-specific overhead.
                or len(body["input"].encode()) + len(body["instructions"].encode()) + 64
                > intent.bound.max_input_tokens
                or body["model"] != intent.model
                or type(ceiling) is not int
                or ceiling <= 0
                or ceiling > min(intent.bound.max_output_tokens, policy["max_output_tokens"])
                or intent.bound.max_tool_calls
                or intent.bound.timeout_seconds > task.limits.max_seconds
            ):
                raise ValueError("wire model, input, output, tools or timeout exceeds the pinned request")
            intent_id = dispatch.begin(lease, intent)
        except Exception:
            # Admission has made no external call. Retry is safe after a policy
            # or preparation fix if this worker still owns the running lease.
            with engine._tx() as db:
                updated = db.execute(
                    """UPDATE wf_tasks SET status='queued',token=NULL,expires=NULL,owner=NULL,
                                        attempts=attempts-1 WHERE task_id=? AND status='running' AND token=?""",
                    (lease.task_id, lease.token),
                )
                if updated.rowcount:
                    engine._event(db, run_id, "api_preflight_blocked", lease.task_id)
            raise
        try:
            async with asyncio.timeout(intent.bound.timeout_seconds):
                response = await adapter.send(intent, wire)
        except (TimeoutError, OSError):
            response = {}
        return receive({"stage": lease.stage, "task_id": lease.task_id}, intent_id, response)

    async def work(state):
        try:
            return await step(state)
        except Exception:
            # LangGraph persists node error representations. A transport or
            # validator exception may include credentials or private document text.
            raise RuntimeError("Graph step failed. Check canonical task and request state.") from None

    def human(state):
        # This node may replay. Domain mutations happen outside the interrupt.
        approved = interrupt({"task_id": state["waiting_task"]})
        if approved != state["waiting_task"]:
            raise Conflict("continuation belongs to a different task")
        return _route("work")

    with _thread_lock(checkpoints, thread), tracing_context(enabled=False, parent=False):
        async with AsyncSqliteSaver.from_conn_string(str(checkpoints)) as saver:
            builder = StateGraph(Cursor)
            builder.add_node("work", work)
            builder.add_node("human", human)
            builder.add_edge(START, "work")
            builder.add_conditional_edges(
                "work", lambda state: state["route"], {"work": "work", "end": END, "human": "human"}
            )
            builder.add_edge("human", "work")
            graph = builder.compile(checkpointer=saver)
            config = {"configurable": {"thread_id": thread}, "recursion_limit": 120}
            prior = await graph.aget_state(config)
            pause = next((i for t in prior.tasks for i in t.interrupts), None)
            current_run = engine.snapshot(run_id)
            if not prior.next and current_run["status"] in {"succeeded", "cancelled"}:
                if answer is not None:
                    raise Conflict("answer requires an interrupted task")
                return dict(current_run, thread_id=thread, waiting_for_input=False)
            invocation = None if prior.next else {"run_id": run_id}
            if pause:
                target = pause.value["task_id"]
                current = next(t for t in engine.snapshot(run_id)["tasks"] if t["task_id"] == target)
                if current["status"] == "waiting_input" and answer is not None:
                    engine.answer(run_id, target, answer)
                elif current["status"] == "waiting_commit" and answer is not None:
                    if answer not in {"accept", "repair"}:
                        raise ValueError("independent review requires accept or repair")
                    dispatch.apply_pending(
                        run_id, target, dispatch.recover(run_id, target)["intent_id"], decision=answer
                    )
                elif current["status"] in {"waiting_input", "waiting_commit"}:
                    return dict(engine.snapshot(run_id), thread_id=thread, waiting_for_input=True)
                invocation = Command(resume=target)
            elif answer is not None:
                raise Conflict("answer requires an interrupted task")
            await graph.ainvoke(invocation, config, durability="sync")
            final = await graph.aget_state(config)
    return dict(
        engine.snapshot(run_id), thread_id=thread, waiting_for_input=any(t.interrupts for t in final.tasks)
    )


def _historical_fixture(database, run_id, requested, answer):
    """Reopen completed output when bundled procedures changed between releases."""
    if not database.is_file():
        return None
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='graph_policies'").fetchone():
            return None
        run = db.execute(
            "SELECT r.*,p.policy FROM wf_runs r JOIN graph_policies p ON p.run=r.run_id WHERE r.run_id=?",
            (run_id,),
        ).fetchone()
        if run is None or run["seed"] == _digest(requested):
            return None  # Normal admission and drive retain all current-version checks.
        stored = json.loads(run["policy"])

        # Caller-selected policy must match. Procedure pins and the gate identity
        # may be absent or different on a completed fixture from an older release.
        # An unfinished run stays fenced to the policy that admitted it.
        def settings(policy):
            return {
                key: value
                for key, value in policy.items()
                if key not in {"source_hash", "skills", "gate_version", "gate_pin"}
            }

        procedure_changed = (
            stored.get("skills") != requested["skills"]
            or stored.get("gate_version") != requested.get("gate_version")
            or stored.get("gate_pin") != requested.get("gate_pin")
        )
        if (
            _digest(stored) != run["seed"]
            or settings(stored) != settings(requested)
            or not procedure_changed
            or run["mode"] != "fixture"
            or run["project_id"] != "predictive-building-controls"
            or run["profile"] != "commercial-v1"
            or run["max_parallel"] != 3
            or run["max_reviews"] != 2
        ):
            raise Conflict("run ID already has different pinned inputs")
        snapshot = Workflow._snapshot(db, run)
        if snapshot["status"] != "succeeded":
            raise Conflict("unfinished fixture requires its original pinned inputs and skills")
        if answer is not None:
            raise Conflict("answer requires an interrupted task")
        return dict(snapshot, thread_id=_thread_id(db, run_id), waiting_for_input=False)


async def run_graph_fixture(
    database,
    checkpoints,
    run_id="building-controls-graph-v1",
    *,
    require_human=False,
    answer=None,
    operations=None,
):
    from venturelab.skill_tools import fixture_skill_inputs

    database, checkpoints = _check_database_paths(database, checkpoints)
    registry = SkillRegistry.load()
    policy = _policy(registry, _digest(fixture_skill_inputs()), require_human)
    historical = _historical_fixture(database, run_id, policy, answer)
    if historical is not None:
        return historical
    database.parent.mkdir(parents=True, exist_ok=True)
    engine = Workflow(database, operations=operations)
    _register(engine, "predictive-building-controls", run_id, policy, "fixture")
    return await _drive(engine, checkpoints, run_id, registry, answer=answer)


async def run_api_graph(workflow, checkpoints, run_id, *, adapter, ledger=None, answer=None):
    return await _drive(
        workflow, checkpoints, run_id, SkillRegistry.load(), adapter=adapter, ledger=ledger, answer=answer
    )
