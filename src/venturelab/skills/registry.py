"""Load immutable portable procedures and run trusted local executors under their grants."""

import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from threading import Lock
from types import MappingProxyType
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from venturelab.contracts import (
    Limits,
    TaskEnvelope,
    TaskResult,
    validate_result_identity,
    validate_task_scope,
)

# These are the role owners of the version-one commercial procedures in section six.
_ROLES = {
    "venturelab-intake": "director",
    "venturelab-feasibility": "evidence_analyst",
    "venturelab-market-sizing": "evidence_analyst",
    "venturelab-signals": "evidence_analyst",
    "venturelab-discovery": "commercial_analyst",
    "venturelab-ip": "evidence_analyst",
    "venturelab-strategy": "commercial_analyst",
    "venturelab-finance": "financial_analyst",
    "venturelab-funding": "financial_analyst",
    "venturelab-review": "independent_reviewer",
    "venturelab-publish": "publisher",
    "venturelab-learning": "director",
}

# Classify every callable entry point here, including local operations that do not debit a counter.
CATALOG_SKILL_IDS = frozenset(_ROLES)

_TOOL_UNITS = {
    "read_project_sources": None,
    "search_public_web": "pages",
    "open_permitted_url": "pages",
    "query_model": "model_calls",
    "calculate_market": None,
    "calculate_finance": None,
    "review_evidence": None,
    "render_artifact": None,
    "inspect_artifacts": None,
    "generate_artifacts": None,
}


@dataclass(frozen=True)
class SkillPin:
    skill_id: str
    version: str
    content_hash: str
    role: str


@dataclass(frozen=True)
class SkillDefinition:
    pin: SkillPin
    description: str
    instructions: str
    allowed_tools: frozenset[str]
    scripts: tuple[tuple[str, bytes], ...] = ()


def installed_skill_root() -> Path:
    """Directory of SKILL.md files, either the installed package or the source tree."""
    root = files("venturelab").joinpath("skill_assets")
    if not root.is_dir():
        root = Path(__file__).resolve().parents[3] / "skills"
    return Path(str(root))


def fingerprint_procedure(skill_markdown: bytes, scripts: tuple[tuple[str, bytes], ...]) -> str:
    """Hash each relative path together with that file's content digest.

    Entries are SKILL.md, then scripts/<filename> in filename order. Renaming a
    script changes the pin even when the file bytes stay the same.
    """
    entries = [("SKILL.md", skill_markdown)]
    for name, data in scripts:
        relative = name if "/" in name else f"scripts/{name}"
        entries.append((relative, data))
    payload = b"".join(path.encode("utf-8") + b"\0" + hashlib.sha256(data).digest() for path, data in entries)
    return hashlib.sha256(payload).hexdigest()


def _script_files(skill_dir: Path) -> tuple[tuple[str, bytes], ...]:
    folder = skill_dir / "scripts"
    if not folder.is_dir():
        return ()
    files_found = []
    for path in sorted(folder.glob("*.py")):
        if path.name == "__init__.py":
            continue
        files_found.append((path.name, path.read_bytes()))
    return tuple(files_found)


class _Metadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    role: str


class _FrontMatter(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str
    description: str = Field(min_length=1)
    metadata: _Metadata
    allowed_tools: str = Field(alias="allowed-tools")


def _read_definition(raw: bytes, skill_id: str, skill_dir: Path) -> SkillDefinition:
    if len(raw) > 256 * 1024:
        raise ValueError(f"oversized skill definition: {skill_id}")
    instructions = raw.decode("utf-8")
    lines = instructions.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError(f"missing YAML front matter: {skill_id}")
    end = lines.index("---", 1)
    if not any(line.strip() for line in lines[end + 1 :]):
        raise ValueError(f"missing procedure: {skill_id}")
    header = _FrontMatter.model_validate(yaml.safe_load("\n".join(lines[1:end])))
    if header.name != skill_id or _ROLES.get(skill_id) != header.metadata.role:
        raise ValueError(f"skill identity or role mismatch: {skill_id}")
    tools = frozenset(header.allowed_tools.split())
    if tools - _TOOL_UNITS.keys():
        raise ValueError(f"unknown tool declaration: {skill_id}")
    scripts = _script_files(skill_dir)
    pin = SkillPin(
        skill_id, header.metadata.version, fingerprint_procedure(raw, scripts), header.metadata.role
    )
    return SkillDefinition(pin, header.description, instructions, tools, scripts)


class SkillSession:
    """One synchronous invocation. Trusted handlers perform at most one charged operation per call.

    Local handlers can read time_remaining when configuring transport deadlines. A
    callback runs as trusted Python code. Never evaluate source or model text as Python.
    """

    def __init__(
        self,
        definition: SkillDefinition,
        task: TaskEnvelope,
        handlers: Mapping[str, Callable],
        clock: Callable[[], float],
    ):
        self.instructions = definition.instructions
        self._allowed = frozenset(task.allowed_tools)
        self._handlers = {name: fn for name, fn in handlers.items() if name in self._allowed}
        self._remaining = {"pages": task.limits.max_opened_pages, "model_calls": task.limits.max_model_calls}
        self._clock = clock
        self._deadline = clock() + task.limits.max_seconds
        self._lock = Lock()
        self._closed = False
        self._in_flight = 0

    @property
    def time_remaining(self) -> float:
        return max(0.0, self._deadline - self._clock())

    def _check_active(self) -> None:
        if self._closed:
            raise ValueError("skill session has ended")
        if self.time_remaining <= 0:
            raise TimeoutError("skill deadline exceeded")

    def call(self, name: str, **kwargs: Any) -> Any:
        """Debit before dispatch. A failed call consumes its reserved unit."""
        with self._lock:
            self._check_active()
            if name not in self._allowed:
                raise PermissionError(f"tool outside task grant: {name}")
            if name not in self._handlers:
                raise ValueError(f"tool has no configured handler: {name}")
            unit = _TOOL_UNITS[name]
            if unit is not None:
                if self._remaining[unit] == 0:
                    raise ValueError(f"skill budget exhausted: {unit}")
                self._remaining[unit] -= 1
            handler = self._handlers[name]
            self._in_flight += 1
        try:
            result = handler(**kwargs)
        finally:
            with self._lock:
                self._in_flight -= 1
        with self._lock:
            self._check_active()
        return result

    def _finish(self) -> None:
        with self._lock:
            self._check_active()
            if self._in_flight:
                raise ValueError("executor returned while tools were still running")
            self._closed = True

    def _close(self) -> None:
        with self._lock:
            self._closed = True


class SkillRegistry:
    """Snapshot of all twelve installed skill definitions."""

    def __init__(self, definitions: Mapping[str, SkillDefinition], *, clock: Callable[[], float]):
        self._definitions = MappingProxyType(dict(definitions))
        self._clock = clock

    @classmethod
    def from_default(cls, *, clock: Callable[[], float] = time.monotonic):
        """Load the installed twelve-skill catalog."""
        return cls.load(clock=clock)

    @classmethod
    def load(cls, directory: Path | str | None = None, *, clock: Callable[[], float] = time.monotonic):
        if directory is None:
            root = installed_skill_root()
        else:
            root = Path(directory)
        available = {
            item.name for item in root.iterdir() if item.is_dir() and item.joinpath("SKILL.md").is_file()
        }
        if available != _ROLES.keys():
            raise ValueError(
                f"skill catalog mismatch: missing={sorted(_ROLES.keys() - available)}, "
                f"unexpected={sorted(available - _ROLES.keys())}"
            )
        definitions = {
            name: _read_definition(root.joinpath(name, "SKILL.md").read_bytes(), name, root.joinpath(name))
            for name in sorted(available)
        }
        return cls(definitions, clock=clock)

    @property
    def pins(self) -> tuple[SkillPin, ...]:
        return tuple(item.pin for item in self._definitions.values())

    def describe(self, skill_id: str) -> SkillDefinition:
        return self._definitions[skill_id]

    def pin(self, skill_id: str) -> SkillPin:
        return self.describe(skill_id).pin

    def validate_assignment(
        self, pin: SkillPin, task: TaskEnvelope, *, trusted_tools: set[str], limits: Limits
    ) -> None:
        """Verify the durable pin and the intersection of policy, procedure and task scope."""
        definition = self.describe(pin.skill_id)
        if pin != definition.pin:
            raise ValueError("skill pin differs from installed version or content hash")
        task = TaskEnvelope.model_validate(task)
        if (task.skill, task.skill_version, task.role) != (pin.skill_id, pin.version, pin.role):
            raise ValueError("task skill, role or version differs from the saved pin")
        validate_task_scope(
            task,
            allowed_tools=trusted_tools.intersection(definition.allowed_tools),
            limits=Limits.model_validate(limits),
        )

    def run(
        self,
        pin: SkillPin,
        task: TaskEnvelope,
        *,
        handlers: Mapping[str, Callable],
        execute: Callable[[TaskEnvelope, SkillSession], TaskResult | dict],
        trusted_tools: set[str],
        limits: Limits,
    ) -> TaskResult:
        assigned = TaskEnvelope.model_validate(task)
        self.validate_assignment(pin, assigned, trusted_tools=trusted_tools, limits=limits)
        session = SkillSession(self.describe(pin.skill_id), assigned, handlers, self._clock)
        try:
            output = execute(assigned.model_copy(deep=True), session)
            result = TaskResult.model_validate(output)
            validate_result_identity(assigned, result)
            session._finish()
            return result
        finally:
            session._close()
