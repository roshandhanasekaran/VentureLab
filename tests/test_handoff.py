import json
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest

from venturelab.contracts import Limits, Project, Source, SourceChunk, TaskEnvelope
from venturelab.handoff import Extract, canonical_json, export_native_task, native_manifest
from venturelab.skills import SkillRegistry
from venturelab.workflow import Workflow


@pytest.fixture
def assignment(tmp_path):
    now = datetime.now(UTC)
    project = Project(
        schema_version=1,
        project_id="p",
        name="Controls",
        objective="Evaluate",
        geography="UK",
        reporting_currency="GBP",
        source_policy=["native_grok"],
        requirements_version=1,
        created_at=now,
        updated_at=now,
    )
    source = Source(
        schema_version=1,
        project_id="p",
        source_id="s",
        version=1,
        original_file_id="file1",
        title="Example",
        retrieved_at=now,
        content_hash=sha256(b"example").hexdigest(),
        source_type="fixture",
        access_status="accessible",
        permitted_processing=["native_grok"],
        independent_origin_id="org",
    )
    chunk = SourceChunk(
        schema_version=1,
        project_id="p",
        chunk_id="c",
        text="A verified extract",
        source={"source_id": "s", "version": 1, "locator": "p. 1"},
        extraction_quality="complete",
    )
    extracts = [Extract(source, chunk)]
    engine = Workflow(tmp_path / "app.sqlite")
    engine.admit("p", "run", sha256(canonical_json(native_manifest(project, extracts))).hexdigest())
    return engine, project, extracts


def prepare(assignment):
    engine, project, extracts = assignment
    lease = engine.claim("run", "worker")
    bounds = Limits(max_opened_pages=3, max_model_calls=0, max_seconds=90)
    task = TaskEnvelope(
        schema_version=1,
        task_id=lease.task_id,
        run_id="run",
        project_id="p",
        input_manifest_hash=lease.input_manifest_hash,
        role="analyst",
        skill="intake",
        skill_version="1",
        objective="Explain the excerpt",
        dependencies=[],
        allowed_tools=["read_project_sources"],
        limits=bounds,
        required_outputs=["result.json"],
        success_conditions=["Cite the excerpt"],
        status="running",
    )
    options = dict(
        workflow_manifest=engine.input_manifest("run", lease.task_id),
        allowed_tools={"read_project_sources"},
        limits=bounds,
    )
    return lease, task, options


def test_assisted_export_and_actual_result(assignment):
    from venturelab.native_results import import_native_result

    engine, project, extracts = assignment
    lease, task, options = prepare(assignment)
    package = export_native_task(task, project, extracts, **options)
    dispatch = engine.handoff(lease)
    with ZipFile(BytesIO(package)) as archive:
        exported = TaskEnvelope.model_validate_json(archive.read("task.json"))
        assert exported == task
        manifest = archive.read("manifest.json")
        assert sha256(manifest).hexdigest() == exported.input_manifest_hash
        sources = archive.read("sources.json")
        assert sha256(sources).hexdigest() == json.loads(manifest)["root_hash"]
        (entry,) = json.loads(sources)["files"]
        assert sha256(archive.read(entry["path"])).hexdigest() == entry["sha256"]
        assert archive.read(entry["path"]).decode() == extracts[0].chunk.text
    payload = canonical_json(
        {
            "schema_version": 1,
            "project_id": "p",
            "run_id": "run",
            "task_id": exported.task_id,
            "input_manifest_hash": exported.input_manifest_hash,
            "summary": "A fictional controls brief.",
            "status": "succeeded",
            "usage": {"billing_kind": "native_subscription", "actual_cost_usd": None},
        }
    )
    scope = dict(project_id="p", run_id="run", task_id=exported.task_id, dispatch_id=dispatch)
    assert import_native_result(engine, payload, **scope)
    assert not import_native_result(engine, payload, **scope)
    stored = next(task for task in engine.snapshot("run")["tasks"] if task["task_id"] == exported.task_id)
    assert stored["status"] == "partial"
    assert engine.claim("run", "worker") is None


def test_verified_procedure_travels_with_native_assignment(assignment):
    engine, project, extracts = assignment
    registry = SkillRegistry.load()
    pin = registry.pin("venturelab-intake")
    root = sha256(canonical_json(native_manifest(project, extracts, skill_pins=registry.pins))).hexdigest()
    engine.admit("p", "pinned-native", root)
    lease = engine.claim("pinned-native", "worker")
    _, sample, _ = prepare(assignment)
    task = sample.model_copy(
        update={
            "run_id": lease.run_id,
            "task_id": lease.task_id,
            "role": pin.role,
            "input_manifest_hash": lease.input_manifest_hash,
            "skill": pin.skill_id,
            "skill_version": pin.version,
        }
    )
    options = dict(
        workflow_manifest=engine.input_manifest(lease.run_id, lease.task_id),
        limits=sample.limits,
        allowed_tools={"read_project_sources"},
    )
    with ZipFile(
        BytesIO(
            export_native_task(
                task, project, extracts, **options, registry=registry, skill_pins=registry.pins
            )
        )
    ) as bundle:
        from venturelab.skills.registry import fingerprint_procedure

        script_names = [
            name.split("/", 2)[-1]
            for name in bundle.namelist()
            if name.startswith("procedure/scripts/") and name.endswith(".py")
        ]
        scripts = tuple((name, bundle.read(f"procedure/scripts/{name}")) for name in sorted(script_names))
        assert scripts == registry.describe(pin.skill_id).scripts
        assert fingerprint_procedure(bundle.read("procedure/SKILL.md"), scripts) == pin.content_hash
        assert sha256(bundle.read("sources.json")).hexdigest() == root
    with pytest.raises(ValueError):
        export_native_task(task, project, extracts, **options)
    with pytest.raises(ValueError):
        export_native_task(
            task,
            project,
            extracts,
            **options,
            registry=registry,
            skill_pins=(replace(pin, content_hash="0" * 64),),
        )


def test_export_rechecks_grants_and_pinned_content(assignment):
    _, project, extracts = assignment
    _, task, options = prepare(assignment)
    src, chunk = extracts[0].source, extracts[0].chunk
    for change in (
        {"project_id": "other"},
        {"permitted_processing": ["local"]},
        {"access_status": "blocked"},
    ):
        with pytest.raises(ValueError):
            export_native_task(task, project, [Extract(src.model_copy(update=change), chunk)], **options)
    with pytest.raises(ValueError, match="admitted inputs"):
        export_native_task(
            task, project, [Extract(src, chunk.model_copy(update={"text": "Different"}))], **options
        )
    with pytest.raises(ValueError):
        export_native_task(task, project, extracts, **(options | {"allowed_tools": set()}))


def test_human_answer_requires_fresh_permission(assignment):
    engine, project, extracts = assignment
    lease, _, _ = prepare(assignment)
    engine.wait_for_input(lease, "Which geography?")
    engine.answer("run", lease.task_id, "United Kingdom")
    _, task, options = prepare(assignment)
    with pytest.raises(ValueError, match="Human answers"):
        export_native_task(task, project, extracts, **options)
    approval = sha256(canonical_json(json.loads(options["workflow_manifest"])["human_input"])).hexdigest()
    assert export_native_task(task, project, extracts, **options, approved_answers_hash=approval)
