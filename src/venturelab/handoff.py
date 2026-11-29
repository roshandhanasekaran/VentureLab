"""Prepare exact, permission-checked inputs for a native Grok task."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZipInfo

from .contracts import Limits, Project, Source, SourceChunk, TaskEnvelope, validate_task_scope
from .skills import SkillPin, SkillRegistry


def canonical_json(value: object) -> bytes:
    """Canonical UTF-8 for VentureLab manifests (integer and string quantities)."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


@dataclass(frozen=True)
class Extract:
    """Pair a trusted source revision with a chunk read from local storage."""

    source: Source
    chunk: SourceChunk


def native_manifest(
    project: Project, extracts: list[Extract], *, skill_pins: tuple[SkillPin, ...] = ()
) -> dict:
    """Build the v1 input manifest from current, server-authorised source records.

    During export the caller reloads these records and the current project
    policy from its authenticated project snapshot. Keep user-supplied URLs,
    model instructions and provider credentials outside this interface.
    """
    if "native_grok" not in project.source_policy:
        raise ValueError("Project policy disallows native processing")
    if len(extracts) > 128:
        raise ValueError("Too many source extracts")
    entries = []
    seen = set()
    total = 0
    for item in sorted(extracts, key=lambda item: item.chunk.chunk_id):
        src, chunk = item.source, item.chunk
        if project.project_id != src.project_id or project.project_id != chunk.project_id:
            raise ValueError("Source and chunk must belong to this project")
        if "native_grok" not in src.permitted_processing or src.access_status not in {
            "accessible",
            "partial",
        }:
            raise ValueError("Source unavailable for native processing")
        if (chunk.source.source_id, chunk.source.version) != (src.source_id, src.version):
            raise ValueError("Source revision differs from the extracted chunk")
        if chunk.chunk_id in seen:
            raise ValueError("Duplicate chunk ID")
        seen.add(chunk.chunk_id)
        payload = chunk.text.encode("utf-8")
        total += len(payload)
        if total > 2 * 1024 * 1024:
            raise ValueError("Source extracts exceed the 2 MiB handoff limit")
        entries.append(
            {
                "path": f"inputs/{len(entries) + 1:04d}.txt",
                "chunk_id": chunk.chunk_id,
                "source_id": src.source_id,
                "version": src.version,
                "source_sha256": src.content_hash,
                "locator": chunk.source.locator,
                "access": src.access_status,
                "quality": chunk.extraction_quality,
                "sha256": sha256(payload).hexdigest(),
            }
        )
    manifest = {"schema_version": 1, "project_id": project.project_id, "files": entries}
    if skill_pins:
        if len({pin.skill_id for pin in skill_pins}) != len(skill_pins):
            raise ValueError("Duplicate skill assignment in the run manifest")
        manifest["skill_pins"] = [asdict(pin) for pin in sorted(skill_pins, key=lambda pin: pin.skill_id)]
    return manifest


def export_native_task(
    task: TaskEnvelope,
    project: Project,
    extracts: list[Extract],
    *,
    workflow_manifest: bytes,
    allowed_tools: set[str],
    limits: Limits,
    approved_answers_hash: str | None = None,
    skill_pins: tuple[SkillPin, ...] = (),
    registry: SkillRegistry | None = None,
) -> bytes:
    """Build a ZIP of task.json, manifest.json and the exact pinned UTF-8 extracts."""
    if task.project_id != project.project_id:
        raise ValueError("Task belongs to a different project")
    validate_task_scope(task, allowed_tools=allowed_tools, limits=limits)
    procedure = None
    if registry is not None or skill_pins:
        if not registry or not skill_pins:
            raise ValueError("Skill-aware exports require the pinned catalog and installed registry")
        pin = next((entry for entry in skill_pins if entry.skill_id == task.skill), None)
        if pin is None:
            raise ValueError("Assigned skill is missing from the admitted catalog")
        registry.validate_assignment(pin, task, trusted_tools=allowed_tools, limits=limits)
        definition = registry.describe(pin.skill_id)
        procedure = definition.instructions
        scripts = definition.scripts
    else:
        scripts = ()
    manifest = native_manifest(project, extracts, skill_pins=skill_pins)
    manifest_bytes = canonical_json(manifest)
    if sha256(workflow_manifest).hexdigest() != task.input_manifest_hash:
        raise ValueError("Workflow manifest differs from the admitted task")
    workflow = json.loads(workflow_manifest)
    if workflow["root_hash"] != sha256(manifest_bytes).hexdigest() or workflow["task_id"] != task.task_id:
        raise ValueError("Source manifest differs from the admitted inputs")
    if (
        workflow["human_input"]
        and sha256(canonical_json(workflow["human_input"])).hexdigest() != approved_answers_hash
    ):
        raise ValueError("Human answers require a server-side grant for this exact native export")
    by_id = {item.chunk.chunk_id: item.chunk.text for item in extracts}
    out = BytesIO()
    with ZipFile(out, "w") as bundle:
        bundle.writestr(ZipInfo("task.json"), task.model_dump_json())
        bundle.writestr(ZipInfo("manifest.json"), workflow_manifest)
        bundle.writestr(ZipInfo("sources.json"), manifest_bytes)
        if procedure is not None:
            bundle.writestr(ZipInfo("procedure/SKILL.md"), procedure)
            for name, data in scripts:
                bundle.writestr(ZipInfo(f"procedure/scripts/{name}"), data)
        for entry in manifest["files"]:
            bundle.writestr(ZipInfo(entry["path"]), by_id[entry["chunk_id"]])
    return out.getvalue()
