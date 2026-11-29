"""Learning mode. A generated report never marks a concept mastered.

Each lesson is ordered method, evidence, calculation, main uncertainty, then a
defend-your-decision prompt. Mastery changes only when an assessor records an
explicit decision.
"""

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC
from decimal import Decimal

from venturelab.finance import CustomerInputs, customer_value, finance_fixture_inputs
from venturelab.fixture_mark import fixture_mark
from venturelab.skills import SkillRegistry

from .store import CurriculumStore

_TABLES = (
    """CREATE TABLE IF NOT EXISTS cur_explanations(
        project_id TEXT NOT NULL,
        concept_id TEXT NOT NULL,
        explanation_id TEXT NOT NULL,
        body TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        PRIMARY KEY (project_id, explanation_id)
    )""",
    """CREATE TABLE IF NOT EXISTS cur_mastery(
        project_id TEXT NOT NULL,
        concept_id TEXT NOT NULL,
        status TEXT NOT NULL,
        actor TEXT,
        rationale TEXT,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (project_id, concept_id)
    )""",
    """CREATE TABLE IF NOT EXISTS cur_artifacts(
        project_id TEXT NOT NULL,
        concept_id TEXT NOT NULL,
        artifact_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        PRIMARY KEY (project_id, concept_id, artifact_id)
    )""",
)
_KINDS = {"report", "deck", "video", "workbook", "script", "other"}
_PARTS = ("method", "evidence", "calculation", "main_uncertainty", "defend_prompt")
_BLOCKED_ASSESSOR = re.compile(r"automated|report", re.IGNORECASE)


@dataclass(frozen=True)
class AssessmentConfig:
    """Who may record mastery. Roshan chooses the id; a request cannot supply it.

    Automated and report actors are refused even if placed in this config.
    """

    assessor_id: str = "local-assessor"


def lesson(store: CurriculumStore, project_id: str, concept_id: str) -> dict:
    """Return one concept lesson for the current curriculum version."""
    snapshot = store.snapshot(project_id)
    concept = _concept(snapshot, concept_id)
    pin = SkillRegistry.load().pin(concept["workflow_id"])
    with store._transaction(write=True) as db:
        _ensure(db)
        status, assessor = _status(db, project_id, concept_id)
        explanations = _explanations(db, project_id, concept_id)
        artifacts = _artifacts(db, project_id, concept_id)
    calculation = _calculation(concept)
    team = None
    if concept_id == "team-dynamics":
        team = {
            "supplied": False,
            "responsibilities": [],
            "working_agreement": None,
            "decision_log": [],
            "note": "No team pack has been supplied.",
        }
    parts = [
        {"part": "method", "text": concept["method"]},
        {"part": "evidence", "items": concept["evidence"]},
        {"part": "calculation", "value": calculation},
        {"part": "main_uncertainty", "text": concept["uncertainty"]},
        {"part": "defend_prompt", "text": concept["defend_prompt"]},
    ]
    if [item["part"] for item in parts] != list(_PARTS):
        raise RuntimeError("lesson parts are out of order")
    return {
        "project_id": project_id,
        "curriculum_version": snapshot["version"],
        "concept_id": concept_id,
        "title": concept["title"],
        "alignment_status": concept["alignment_status"],
        "workflow": {
            "skill_id": pin.skill_id,
            "version": pin.version,
            "content_hash": pin.content_hash,
            "role": pin.role,
        },
        "parts": parts,
        "team": team,
        "explanations": explanations,
        "artifacts": artifacts,
        "mastery_status": status,
        "assessor": assessor,
        "mastered_by_artifact": False,
    }


def record_explanation(store: CurriculumStore, project_id: str, concept_id: str, body: str) -> dict:
    """Store the learner's words. This does not grant mastery."""
    _known(store, project_id, concept_id)
    text = _text(body, "explanation")
    with store._transaction(write=True) as db:
        _ensure(db)
        current, _assessor = _status(db, project_id, concept_id)
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        explanation_id = f"exp-{digest}"
        db.execute(
            """INSERT OR IGNORE INTO cur_explanations(project_id, concept_id, explanation_id, body, recorded_at)
               VALUES (?,?,?,?,?)""",
            (project_id, concept_id, explanation_id, text, _now(store)),
        )
        if current != "mastered":
            _write_status(db, project_id, concept_id, "explanation_recorded", None, None, _now(store))
    view = lesson(store, project_id, concept_id)
    if view["mastery_status"] == "mastered" and current != "mastered":
        raise RuntimeError("an explanation must not mark a concept mastered")
    return view


def attach_artifact(
    store: CurriculumStore, project_id: str, concept_id: str, artifact_id: str, kind: str
) -> dict:
    """Record a generated artifact. Mastery is left unchanged."""
    _known(store, project_id, concept_id)
    if kind not in _KINDS:
        raise ValueError("artifact kind must be report, deck, video, workbook, script, or other")
    if not isinstance(artifact_id, str) or not artifact_id.strip():
        raise ValueError("artifact_id is required")
    with store._transaction(write=True) as db:
        _ensure(db)
        before, _assessor = _status(db, project_id, concept_id)
        db.execute(
            """INSERT OR IGNORE INTO cur_artifacts(project_id, concept_id, artifact_id, kind, recorded_at)
               VALUES (?,?,?,?,?)""",
            (project_id, concept_id, artifact_id.strip(), kind, _now(store)),
        )
        after, _assessor_after = _status(db, project_id, concept_id)
        if before != after:
            raise RuntimeError("attaching an artifact changed mastery")
    view = lesson(store, project_id, concept_id)
    if view["mastery_status"] != before or view["mastered_by_artifact"] is not False:
        raise RuntimeError("a report or other artifact changed mastery")
    return view


def record_assessment(
    store: CurriculumStore,
    project_id: str,
    concept_id: str,
    *,
    mastered: bool,
    rationale: str,
    config: AssessmentConfig | None = None,
) -> dict:
    """Record mastery from the server-side assessor config, never from a request actor."""
    _known(store, project_id, concept_id)
    if type(mastered) is not bool:
        raise ValueError("mastered must be a boolean")
    policy = config or AssessmentConfig()
    actor = _allowed_assessor(policy)
    reason = _text(rationale, "rationale")
    with store._transaction(write=True) as db:
        _ensure(db)
        if mastered and not _explanations(db, project_id, concept_id):
            raise ValueError("mastery requires a recorded learner attempt")
        if mastered:
            status = "mastered"
        elif _explanations(db, project_id, concept_id):
            status = "explanation_recorded"
        else:
            status = "not_started"
        _write_status(db, project_id, concept_id, status, actor, reason, _now(store))
    return lesson(store, project_id, concept_id)


def _allowed_assessor(config: AssessmentConfig) -> str:
    if not isinstance(config, AssessmentConfig):
        raise ValueError("assessment config must come from the server")
    actor = config.assessor_id.strip()
    if not actor:
        raise ValueError("assessor_id is required")
    if _BLOCKED_ASSESSOR.search(actor):
        raise ValueError("automated or report actors cannot record mastery")
    return actor


def _calculation(concept: dict) -> dict:
    if concept["calculation_kind"] != "fictional_customer_fixture":
        return {
            "kind": "none",
            "result": None,
            "demo_label": None,
            "reason": "No deterministic calculation is defined for this concept.",
        }
    raw = finance_fixture_inputs()
    inputs = CustomerInputs(**raw["customer"])
    value = customer_value(inputs, prepaid_subscription=False, months=60)
    return {
        "kind": "fictional_customer_fixture",
        "fictional": True,
        "demo_label": fixture_mark(True),
        "presented_as_research": False,
        "case": raw["case"],
        "currency": raw["currency"],
        "formula": "(first-year net benefit) / (installation + annual subscription + annual maintenance)",
        "assumptions": (
            "Constant tariffs.",
            "Unchanged comfort.",
            "Smooth accrual.",
            "No taxes, financing, or replacement costs.",
            "The subscription is not prepaid.",
            "Installation is paid at time zero.",
        ),
        "inputs": raw["customer"],
        "result": {
            "addressable_spend": _wire(value.addressable_spend),
            "gross_annual_saving": _wire(value.gross_annual_saving),
            "recurring_annual_net_saving": _wire(value.recurring_annual_net_saving),
            "first_year_net_benefit": _wire(value.first_year_net_benefit),
            "first_year_roi": _wire(value.first_year_roi),
            "simple_payback_months": _wire(value.simple_payback_months),
        },
    }


def _concept(snapshot: dict, concept_id: str) -> dict:
    for concept in snapshot["concepts"]:
        if concept["concept_id"] == concept_id:
            return concept
    raise ValueError(f"unknown concept {concept_id}")


def _known(store: CurriculumStore, project_id: str, concept_id: str) -> None:
    _concept(store.snapshot(project_id), concept_id)


def _ensure(db: sqlite3.Connection) -> None:
    for statement in _TABLES:
        db.execute(statement)


def _status(db, project_id, concept_id) -> tuple[str, str | None]:
    row = db.execute(
        "SELECT status, actor FROM cur_mastery WHERE project_id=? AND concept_id=?",
        (project_id, concept_id),
    ).fetchone()
    if row is None:
        return "not_started", None
    return row["status"], row["actor"]


def _write_status(db, project_id, concept_id, status, actor, rationale, updated_at) -> None:
    db.execute(
        """INSERT INTO cur_mastery(project_id, concept_id, status, actor, rationale, updated_at)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(project_id, concept_id) DO UPDATE SET
             status=excluded.status, actor=excluded.actor, rationale=excluded.rationale,
             updated_at=excluded.updated_at""",
        (project_id, concept_id, status, actor, rationale, updated_at),
    )


def _explanations(db, project_id, concept_id) -> tuple[dict, ...]:
    rows = db.execute(
        """SELECT explanation_id, body, recorded_at FROM cur_explanations
           WHERE project_id=? AND concept_id=? ORDER BY recorded_at, explanation_id""",
        (project_id, concept_id),
    )
    return tuple(dict(row) for row in rows)


def _artifacts(db, project_id, concept_id) -> tuple[dict, ...]:
    rows = db.execute(
        """SELECT artifact_id, kind, recorded_at FROM cur_artifacts
           WHERE project_id=? AND concept_id=? ORDER BY recorded_at, artifact_id""",
        (project_id, concept_id),
    )
    return tuple(dict(row) for row in rows)


def _text(value: str, name: str) -> str:
    if not isinstance(value, str) or len(value.strip()) < 12:
        raise ValueError(f"{name} must be at least 12 characters")
    return value.strip()


def _now(store: CurriculumStore) -> str:
    value = store._clock()
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _wire(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")
