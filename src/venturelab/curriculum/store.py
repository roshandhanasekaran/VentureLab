"""Versioned curriculum requirements. A new pack creates a new version.

Public EnterpriseTECH placeholders keep null word, page, slide, and duration
limits. Confirmed alignment requires a cohort source and a locator. Practice
limits stay provisional. Conflicting cohort numbers are not silently chosen.
"""

import json
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from venturelab.skills import CATALOG_SKILL_IDS

from .public import CONCEPTS, REQUIREMENTS, concept_payload, public_source_payload

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cur_schema(version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS cur_versions(
    project_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    label TEXT NOT NULL,
    note TEXT NOT NULL,
    source_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, version)
);
CREATE TABLE IF NOT EXISTS cur_concepts(
    project_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    title TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    learning_output TEXT NOT NULL,
    locator TEXT,
    alignment_status TEXT NOT NULL,
    basis TEXT NOT NULL,
    method TEXT NOT NULL,
    uncertainty TEXT NOT NULL,
    defend_prompt TEXT NOT NULL,
    calculation_kind TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    PRIMARY KEY (project_id, version, concept_id),
    FOREIGN KEY (project_id, version) REFERENCES cur_versions(project_id, version)
);
CREATE TABLE IF NOT EXISTS cur_requirements(
    project_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    requirement_id TEXT NOT NULL,
    deliverable TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    basis TEXT NOT NULL,
    alignment_status TEXT NOT NULL,
    source_id TEXT,
    locator TEXT,
    page INTEGER,
    word_limit INTEGER,
    page_limit INTEGER,
    slide_limit INTEGER,
    duration_seconds INTEGER,
    permitted_processing TEXT NOT NULL,
    supplied INTEGER NOT NULL,
    PRIMARY KEY (project_id, version, requirement_id),
    FOREIGN KEY (project_id, version) REFERENCES cur_versions(project_id, version)
);
CREATE TABLE IF NOT EXISTS cur_explanations(
    project_id TEXT NOT NULL,
    concept_id TEXT NOT NULL,
    explanation_id TEXT NOT NULL,
    body TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (project_id, explanation_id)
);
CREATE TABLE IF NOT EXISTS cur_mastery(
    project_id TEXT NOT NULL,
    concept_id TEXT NOT NULL,
    status TEXT NOT NULL,
    actor TEXT,
    rationale TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, concept_id)
);
CREATE TABLE IF NOT EXISTS cur_artifacts(
    project_id TEXT NOT NULL,
    concept_id TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (project_id, concept_id, artifact_id)
);
CREATE TABLE IF NOT EXISTS cur_conflicts(
    project_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    deliverable TEXT NOT NULL,
    field_name TEXT NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY (project_id, version, deliverable, field_name),
    FOREIGN KEY (project_id, version) REFERENCES cur_versions(project_id, version)
);
"""

_LIMIT_FIELDS = ("word_limit", "page_limit", "slide_limit", "duration_seconds")
_DESTINATIONS = {"local", "native_grok", "xai_api"}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


class VersionConflict(ValueError):
    """The caller edited a curriculum version that is no longer current."""


class ConstraintConflict(ValueError):
    """Two cohort sources state different limits and neither was withdrawn."""


@dataclass(frozen=True)
class SuppliedRequirement:
    requirement_id: str
    deliverable: str
    workflow_id: str
    basis: str
    source_id: str
    locator: str
    page: int | None
    word_limit: int | None
    page_limit: int | None
    slide_limit: int | None
    duration_seconds: int | None
    permitted_processing: tuple[str, ...]
    alignment_status: str


class CurriculumStore:
    """Curriculum tables use the cur_ prefix so they can share another SQLite file."""

    def __init__(self, path: str | Path, *, clock: Callable[[], datetime] | None = None):
        self.path = Path(path)
        self._clock = clock or (lambda: datetime.now(UTC))
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)
        with self._transaction(write=True) as db:
            versions = [row[0] for row in db.execute("SELECT version FROM cur_schema")]
            if not versions:
                db.execute("INSERT INTO cur_schema(version) VALUES (1)")
            elif versions != [1]:
                raise VersionConflict("unsupported curriculum schema")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def _transaction(self, *, write: bool):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def install_public_baseline(self, project_id: str) -> dict:
        """Create version 1 from the cited public page, or replay it unchanged."""
        _require_id(project_id, "project_id")
        with self._transaction(write=True) as db:
            current = _latest(db, project_id)
            if current is not None:
                return _snapshot(db, project_id, current)
            _insert_version(
                db,
                project_id,
                1,
                "public-enterprisetech-2026-11-29",
                "Private pack not supplied. Output limits are empty. "
                "Provisional workflow links are not university endorsement.",
                public_source_payload(),
                _stamp(self._clock),
            )
            for spec in CONCEPTS:
                _insert_concept(db, project_id, 1, spec)
            for spec in REQUIREMENTS:
                _insert_public_requirement(db, project_id, 1, spec)
            return _snapshot(db, project_id, 1)

    def add_supplied_requirement(
        self, project_id: str, requirement: SuppliedRequirement, *, expected_version: int
    ) -> dict:
        """Copy the current map forward and apply one sourced requirement."""
        _require_id(project_id, "project_id")
        checked = _validate_supplied(requirement)
        with self._transaction(write=True) as db:
            current = _latest(db, project_id)
            if current is None:
                raise VersionConflict("install the public baseline before adding a requirement")
            if current != expected_version:
                raise VersionConflict(f"current curriculum version is {current}")
            existing = _requirement_rows(db, project_id, current)
            problems = _limit_conflicts(existing, checked)
            if problems and checked.alignment_status == "confirmed":
                raise ConstraintConflict(
                    "cohort limits disagree; keep both provisional until an owner chooses one: "
                    + ", ".join(problems)
                )
            if problems:
                checked = replace(checked, alignment_status="provisional")
            version = current + 1
            source = json.loads(_version_row(db, project_id, current)["source_json"])
            _insert_version(
                db,
                project_id,
                version,
                f"requirements-{version}",
                "Supplied requirement added. Earlier versions remain readable.",
                source,
                _stamp(self._clock),
            )
            _copy_concepts(db, project_id, current, version)
            _copy_requirements(db, project_id, current, version, replace=checked)
            _copy_conflicts(db, project_id, current, version)
            if problems:
                db.execute(
                    """UPDATE cur_requirements SET alignment_status='provisional'
                       WHERE project_id=? AND version=? AND basis='cohort'
                         AND lower(deliverable)=lower(?)""",
                    (project_id, version, checked.deliverable),
                )
            for field in problems:
                db.execute(
                    """INSERT OR IGNORE INTO cur_conflicts(project_id, version, deliverable, field_name, detail)
               VALUES (?,?,?,?,?)""",
                    (
                        project_id,
                        version,
                        checked.deliverable,
                        field,
                        "Two cohort sources state different values. Neither is treated as confirmed.",
                    ),
                )
            return _snapshot(db, project_id, version)

    def snapshot(self, project_id: str, version: int | None = None) -> dict:
        with self._transaction(write=False) as db:
            chosen = _latest(db, project_id) if version is None else version
            if chosen is None or _version_row(db, project_id, chosen) is None:
                raise VersionConflict("curriculum version was not found")
            return _snapshot(db, project_id, chosen)


def _validate_supplied(requirement: SuppliedRequirement) -> SuppliedRequirement:
    if not isinstance(requirement, SuppliedRequirement):
        raise ValueError("requirement must be a SuppliedRequirement")
    _require_id(requirement.requirement_id, "requirement_id")
    _require_id(requirement.source_id, "source_id")
    if requirement.workflow_id not in CATALOG_SKILL_IDS:
        raise ValueError("workflow_id must be an installed VentureLab skill")
    if requirement.basis not in ("cohort", "practice"):
        raise ValueError("a supplied requirement is cohort or practice")
    if requirement.alignment_status not in ("confirmed", "provisional"):
        raise ValueError("alignment_status must be confirmed or provisional")
    if requirement.basis == "practice" and requirement.alignment_status == "confirmed":
        raise ValueError("a user-selected practice requirement stays provisional")
    if requirement.alignment_status == "confirmed" and not requirement.locator.strip():
        raise ValueError("confirmed alignment requires a source locator")
    if not requirement.deliverable.strip() or not requirement.locator.strip():
        raise ValueError("deliverable and locator are required")
    limits = {name: _positive(getattr(requirement, name), name) for name in _LIMIT_FIELDS}
    page = _positive(requirement.page, "page") if requirement.page is not None else None
    if any(value is not None for value in limits.values()) or page is not None:
        if not requirement.source_id or not requirement.locator.strip():
            raise ValueError("a numeric limit requires a source and a locator")
    grants = tuple(requirement.permitted_processing)
    if not grants or len(grants) != len(set(grants)) or any(item not in _DESTINATIONS for item in grants):
        raise ValueError("permitted processing must list local, native_grok, and/or xai_api")
    return SuppliedRequirement(
        requirement.requirement_id,
        requirement.deliverable.strip(),
        requirement.workflow_id,
        requirement.basis,
        requirement.source_id,
        requirement.locator.strip(),
        page,
        limits["word_limit"],
        limits["page_limit"],
        limits["slide_limit"],
        limits["duration_seconds"],
        tuple(sorted(grants)),
        requirement.alignment_status,
    )


def _limit_conflicts(existing: list[sqlite3.Row], new: SuppliedRequirement) -> list[str]:
    problems = []
    if new.basis != "cohort":
        return problems
    for row in existing:
        if row["requirement_id"] == new.requirement_id:
            continue
        if row["deliverable"].casefold() != new.deliverable.casefold():
            continue
        if row["basis"] != "cohort":
            continue
        for field in _LIMIT_FIELDS:
            left = row[field]
            right = getattr(new, field)
            if left is not None and right is not None and left != right:
                problems.append(field)
    return problems


def _insert_version(db, project_id, version, label, note, source, created_at) -> None:
    db.execute(
        """INSERT INTO cur_versions(project_id, version, label, note, source_json, created_at)
           VALUES (?,?,?,?,?,?)""",
        (project_id, version, label, note, json.dumps(source, sort_keys=True), created_at),
    )


def _insert_concept(db, project_id, version, spec) -> None:
    if spec.workflow_id not in CATALOG_SKILL_IDS:
        raise ValueError(f"unknown workflow for {spec.concept_id}")
    if spec.alignment_status not in ("confirmed", "provisional", "unmapped"):
        raise ValueError("invalid alignment")
    body = concept_payload(spec)
    db.execute(
        """INSERT INTO cur_concepts(
            project_id, version, concept_id, title, workflow_id, learning_output, locator,
            alignment_status, basis, method, uncertainty, defend_prompt, calculation_kind, evidence_json
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            project_id,
            version,
            spec.concept_id,
            spec.title,
            spec.workflow_id,
            spec.learning_output,
            spec.locator,
            spec.alignment_status,
            spec.basis,
            spec.method,
            spec.uncertainty,
            spec.defend_prompt,
            spec.calculation_kind,
            json.dumps(body["evidence"], sort_keys=True),
        ),
    )


def _insert_public_requirement(db, project_id, version, spec) -> None:
    db.execute(
        """INSERT INTO cur_requirements(
            project_id, version, requirement_id, deliverable, workflow_id, basis, alignment_status,
            source_id, locator, page, word_limit, page_limit, slide_limit, duration_seconds,
            permitted_processing, supplied
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            project_id,
            version,
            spec.requirement_id,
            spec.deliverable,
            spec.workflow_id,
            "public_programme",
            "provisional",
            "S17",
            spec.locator,
            None,
            None,
            None,
            None,
            None,
            json.dumps(["local"]),
            0,
        ),
    )


def _copy_concepts(db, project_id, source_version, target_version) -> None:
    rows = db.execute(
        "SELECT * FROM cur_concepts WHERE project_id=? AND version=?",
        (project_id, source_version),
    ).fetchall()
    for row in rows:
        values = dict(row)
        values["version"] = target_version
        columns = list(values)
        db.execute(
            f"INSERT INTO cur_concepts({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
            [values[column] for column in columns],
        )


def _copy_conflicts(db, project_id, source_version, target_version) -> None:
    rows = db.execute(
        """SELECT deliverable, field_name, detail FROM cur_conflicts
           WHERE project_id=? AND version=?""",
        (project_id, source_version),
    ).fetchall()
    for row in rows:
        db.execute(
            """INSERT OR IGNORE INTO cur_conflicts(project_id, version, deliverable, field_name, detail)
               VALUES (?,?,?,?,?)""",
            (project_id, target_version, row["deliverable"], row["field_name"], row["detail"]),
        )


def _copy_requirements(
    db, project_id, source_version, target_version, *, replace: SuppliedRequirement
) -> None:
    rows = [
        row
        for row in _requirement_rows(db, project_id, source_version)
        if row["requirement_id"] != replace.requirement_id
    ]
    for row in rows:
        values = dict(row)
        values["version"] = target_version
        columns = list(values)
        db.execute(
            f"INSERT INTO cur_requirements({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
            [values[column] for column in columns],
        )
    db.execute(
        """INSERT INTO cur_requirements(
            project_id, version, requirement_id, deliverable, workflow_id, basis, alignment_status,
            source_id, locator, page, word_limit, page_limit, slide_limit, duration_seconds,
            permitted_processing, supplied
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            project_id,
            target_version,
            replace.requirement_id,
            replace.deliverable,
            replace.workflow_id,
            replace.basis,
            replace.alignment_status,
            replace.source_id,
            replace.locator,
            replace.page,
            replace.word_limit,
            replace.page_limit,
            replace.slide_limit,
            replace.duration_seconds,
            json.dumps(list(replace.permitted_processing)),
            1,
        ),
    )


def _snapshot(db, project_id, version) -> dict:
    header = _version_row(db, project_id, version)
    concepts = [
        _concept_dict(row)
        for row in db.execute(
            "SELECT * FROM cur_concepts WHERE project_id=? AND version=? ORDER BY concept_id",
            (project_id, version),
        )
    ]
    requirements = [
        _requirement_dict(row)
        for row in db.execute(
            "SELECT * FROM cur_requirements WHERE project_id=? AND version=? ORDER BY requirement_id",
            (project_id, version),
        )
    ]
    conflicts = [
        dict(row)
        for row in db.execute(
            """SELECT deliverable, field_name, detail FROM cur_conflicts
               WHERE project_id=? AND version=? ORDER BY deliverable, field_name""",
            (project_id, version),
        )
    ]
    return {
        "project_id": project_id,
        "version": version,
        "label": header["label"],
        "note": header["note"],
        "source": json.loads(header["source_json"]),
        "concepts": concepts,
        "requirements": requirements,
        "conflicts": conflicts,
    }


def _concept_dict(row) -> dict:
    return {
        "concept_id": row["concept_id"],
        "title": row["title"],
        "workflow_id": row["workflow_id"],
        "learning_output": row["learning_output"],
        "official_source_id": "S17" if row["locator"] else None,
        "locator": row["locator"],
        "alignment_status": row["alignment_status"],
        "basis": row["basis"],
        "method": row["method"],
        "uncertainty": row["uncertainty"],
        "defend_prompt": row["defend_prompt"],
        "calculation_kind": row["calculation_kind"],
        "evidence": json.loads(row["evidence_json"]),
    }


def _requirement_dict(row) -> dict:
    return {
        "requirement_id": row["requirement_id"],
        "deliverable": row["deliverable"],
        "workflow_id": row["workflow_id"],
        "basis": row["basis"],
        "alignment_status": row["alignment_status"],
        "source_id": row["source_id"],
        "locator": row["locator"],
        "page": row["page"],
        "word_limit": row["word_limit"],
        "page_limit": row["page_limit"],
        "slide_limit": row["slide_limit"],
        "duration_seconds": row["duration_seconds"],
        "permitted_processing": json.loads(row["permitted_processing"]),
        "supplied": bool(row["supplied"]),
    }


def _requirement_rows(db, project_id, version):
    return db.execute(
        "SELECT * FROM cur_requirements WHERE project_id=? AND version=?",
        (project_id, version),
    ).fetchall()


def _version_row(db, project_id, version):
    return db.execute(
        "SELECT * FROM cur_versions WHERE project_id=? AND version=?",
        (project_id, version),
    ).fetchone()


def _latest(db, project_id):
    row = db.execute(
        "SELECT MAX(version) FROM cur_versions WHERE project_id=?",
        (project_id,),
    ).fetchone()
    return row[0]


def _positive(value, name: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 1 or value > 100_000:
        raise ValueError(f"{name} must be a positive integer or null")
    return value


def _require_id(value: str, name: str) -> None:
    if not isinstance(value, str) or _ID.fullmatch(value) is None:
        raise ValueError(f"{name} has an invalid identifier")


def _stamp(clock: Callable[[], datetime]) -> str:
    value = clock()
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("clock must return a timezone-aware timestamp")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
