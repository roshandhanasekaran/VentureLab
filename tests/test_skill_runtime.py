import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

import pytest
from pydantic import ValidationError

from venturelab.contracts import Limits, TaskEnvelope
from venturelab.skills import SkillRegistry
from venturelab.skills.registry import fingerprint_procedure


def assignment(pin, *tools, pages=1, models=1):
    return TaskEnvelope(
        schema_version=1,
        project_id="project",
        run_id="run",
        task_id="task",
        input_manifest_hash="a" * 64,
        role=pin.role,
        skill=pin.skill_id,
        skill_version=pin.version,
        objective="Measure the fictional case.",
        dependencies=[],
        allowed_tools=list(tools),
        limits=Limits(max_opened_pages=pages, max_model_calls=models, max_seconds=5),
        required_outputs=["summary"],
        success_conditions=["Return a scoped observation."],
        status="running",
    )


def complete(task):
    return {
        **task.model_dump(
            include={"schema_version", "project_id", "run_id", "task_id", "input_manifest_hash"}
        ),
        "status": "succeeded",
        "summary": "Fictional result.",
        "usage": {"billing_kind": "fixture", "actual_cost_usd": "0"},
    }


def run(registry, pin, task, executor, handlers=None):
    return registry.run(
        pin,
        task,
        handlers=handlers or {},
        execute=executor,
        trusted_tools=set(task.allowed_tools),
        limits=task.limits,
    )


def test_catalog_roundtrip_every_bundled_procedure():
    registry = SkillRegistry.load()
    assert len(registry.pins) == 12
    for pin in registry.pins:
        skill = registry.describe(pin.skill_id)
        assert (
            fingerprint_procedure(skill.instructions.encode(), skill.scripts) == pin.content_hash
        )
        assert registry.pin(pin.skill_id) == pin
        assert run(registry, pin, assignment(pin), lambda task, session: complete(task)).status == "succeeded"


def test_new_catalog_rejects_old_pin_after_in_place_edit(tmp_path):
    procedure = "venturelab-market-sizing"
    source = Path(__file__).resolve().parents[1] / "skills"
    shutil.copytree(source, tmp_path / "skills")
    root = tmp_path / "skills"
    existing = SkillRegistry.load(root)
    pin = existing.pin(procedure)
    path = root / procedure / "SKILL.md"
    path.write_bytes(path.read_bytes() + b"\nAdditional acceptance condition.\n")
    changed = SkillRegistry.load(root)
    assert changed.pin(procedure).version == pin.version
    assert changed.pin(procedure).content_hash != pin.content_hash
    with pytest.raises(ValueError, match="pin"):
        run(changed, pin, assignment(pin), lambda task, _: complete(task))


def test_task_cannot_expand_host_or_skill_permission_or_role():
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-market-sizing")
    task = assignment(pin, "render_artifact")
    with pytest.raises(ValueError, match="tool"):
        run(registry, pin, task, lambda t, _: complete(t))
    task = assignment(pin, "calculate_market")
    with pytest.raises(ValueError, match="tool"):
        registry.validate_assignment(pin, task, trusted_tools=set(), limits=task.limits)
    task.role = "publisher"
    with pytest.raises(ValueError, match="role"):
        run(registry, pin, task, lambda t, _: complete(t))
    with pytest.raises(ValueError, match="pin"):
        run(registry, replace(pin, version="0.0.1"), task, lambda t, _: complete(t))


def test_failed_tool_attempt_spends_page_budget_and_session_expires():
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-market-sizing")
    task = assignment(pin, "open_permitted_url", "search_public_web")
    captured_sessions = []
    calls = []

    def unavailable():
        calls.append("attempt")
        raise LookupError("blocked source")

    def execute(t, session):
        captured_sessions.append(session)
        with pytest.raises(LookupError):
            session.call("open_permitted_url")
        with pytest.raises(ValueError, match="budget"):
            session.call("search_public_web")
        with pytest.raises(PermissionError):
            session.call("read_project_sources")
        return complete(t)

    handlers = {"open_permitted_url": unavailable, "search_public_web": unavailable}
    run(registry, pin, task, execute, handlers)
    assert calls == ["attempt"]
    with pytest.raises(ValueError, match="ended"):
        captured_sessions[0].call("open_permitted_url")


def test_one_model_attempt_for_two_simultaneous_calls(tmp_path):
    # Integration hosts may declare the provider adapter in their trusted skill version.
    root = tmp_path / "skills"
    shutil.copytree(Path(__file__).resolve().parents[1] / "skills", root)
    path = root / "venturelab-intake" / "SKILL.md"
    original = path.read_text()
    path.write_text(original.replace("allowed-tools: ", "allowed-tools: query_model "))
    registry = SkillRegistry.load(root)
    pin = registry.pin("venturelab-intake")
    attempts = []

    def execute(task, session):
        start = Barrier(2)

        def compete():
            start.wait(timeout=5)
            try:
                session.call("query_model")
                return True
            except ValueError as exc:
                assert "budget" in str(exc)
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(compete) for _ in range(2)]
        assert sum(f.result() for f in futures) == 1
        return complete(task)

    run(registry, pin, assignment(pin, "query_model"), execute, {"query_model": lambda: attempts.append(1)})
    assert attempts == [1]


def test_deadline_after_blocking_tool_prevents_acceptance():
    time = [4.0]
    registry = SkillRegistry.load(clock=lambda: time[0])
    pin = registry.pin("venturelab-review")
    task = assignment(pin, "review_evidence")

    def execute(t, session):
        session.call("review_evidence")
        return complete(t)

    with pytest.raises(TimeoutError):
        run(registry, pin, task, execute, {"review_evidence": lambda: time.__setitem__(0, 9.0)})


@pytest.mark.parametrize("failure", ["missing_summary", "changed_task"])
def test_rejects_invalid_or_misattributed_result(failure):
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-intake")
    task = assignment(pin)

    def execute(t, session):
        t.task_id = "different" if failure == "changed_task" else t.task_id
        result = complete(t)
        if failure == "missing_summary":
            result.pop("summary")
        return result

    with pytest.raises((ValidationError, ValueError)):
        run(registry, pin, task, execute)
    assert task.task_id == "task"
