"""Experiment tracker. Simulated notes and social posts are not primary evidence.

An interview or a paid pilot counts as primary only when it has a reference and
does not refute the hypothesis. No outcome is invented for an empty experiment.
"""

import sqlite3

from venturelab.fixture_mark import fixture_mark

from .learning import _now
from .store import CurriculumStore, _require_id

_TABLE = """CREATE TABLE IF NOT EXISTS cur_experiments(
    project_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    hypothesis TEXT NOT NULL,
    expected_observation TEXT NOT NULL,
    stopping_criterion TEXT NOT NULL,
    owner TEXT NOT NULL,
    fictional INTEGER NOT NULL,
    evidence_kind TEXT,
    reference_id TEXT,
    observation TEXT,
    refutes INTEGER,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (project_id, experiment_id, version)
)"""
_KINDS = {"interview", "social", "simulated", "paid_pilot"}
_PRIMARY = {"interview", "paid_pilot"}


def open_experiment(
    store: CurriculumStore,
    project_id: str,
    experiment_id: str,
    *,
    hypothesis: str,
    expected_observation: str,
    stopping_criterion: str,
    owner: str,
    fictional: bool,
) -> dict:
    """Open a planned experiment. The fictional flag has no default."""
    _require_id(project_id, "project_id")
    _require_id(experiment_id, "experiment_id")
    if type(fictional) is not bool:
        raise ValueError("fictional must be an explicit boolean")
    fields = {
        "hypothesis": _text(hypothesis, "hypothesis"),
        "expected_observation": _text(expected_observation, "expected_observation"),
        "stopping_criterion": _text(stopping_criterion, "stopping_criterion"),
        "owner": _text(owner, "owner"),
    }
    with store._transaction(write=True) as db:
        _ensure(db)
        if _latest(db, project_id, experiment_id) is not None:
            raise ValueError("experiment already exists; record an outcome instead of opening it again")
        _insert(db, project_id, experiment_id, 1, fields, fictional, None, None, None, None, _now(store))
        return _view(db, project_id, experiment_id)


def record_outcome(
    store: CurriculumStore,
    project_id: str,
    experiment_id: str,
    *,
    evidence_kind: str,
    observation: str,
    reference_id: str | None = None,
    refutes: bool = False,
) -> dict:
    """Append an outcome version. Social and simulated evidence stay non-primary."""
    if evidence_kind not in _KINDS:
        raise ValueError("evidence_kind must be interview, social, simulated, or paid_pilot")
    if type(refutes) is not bool:
        raise ValueError("refutes must be a boolean")
    text = _text(observation, "observation")
    reference = None if reference_id is None else reference_id.strip()
    if evidence_kind in _PRIMARY and not reference:
        raise ValueError("an interview or paid pilot needs a reference")
    if reference is not None:
        _require_id(reference, "reference_id")
    with store._transaction(write=True) as db:
        _ensure(db)
        current = _latest_row(db, project_id, experiment_id)
        if current is None:
            raise ValueError("open the experiment before recording an outcome")
        version = current["version"] + 1
        _insert(
            db,
            project_id,
            experiment_id,
            version,
            {
                "hypothesis": current["hypothesis"],
                "expected_observation": current["expected_observation"],
                "stopping_criterion": current["stopping_criterion"],
                "owner": current["owner"],
            },
            bool(current["fictional"]),
            evidence_kind,
            reference,
            text,
            refutes,
            _now(store),
        )
        return _view(db, project_id, experiment_id)


def experiment_summary(store: CurriculumStore, project_id: str) -> dict:
    with store._transaction(write=False) as db:
        _ensure(db)
        rows = db.execute(
            """SELECT * FROM cur_experiments
               WHERE project_id=? AND version=(
                 SELECT MAX(version) FROM cur_experiments newer
                 WHERE newer.project_id=cur_experiments.project_id
                   AND newer.experiment_id=cur_experiments.experiment_id
               )
               ORDER BY experiment_id""",
            (project_id,),
        ).fetchall()
    experiments = tuple(_public(row) for row in rows)
    return {
        "project_id": project_id,
        "experiments": experiments,
        "primary_evidence_count": sum(item["support_class"] == "primary" for item in experiments),
        "non_primary_count": sum(item["support_class"] == "not_primary" for item in experiments),
        "refuted_count": sum(item["support_class"] == "refuted" for item in experiments),
    }


def _insert(
    db,
    project_id,
    experiment_id,
    version,
    fields,
    fictional,
    kind,
    reference,
    observation,
    refutes,
    recorded_at,
):
    db.execute(
        """INSERT INTO cur_experiments(
            project_id, experiment_id, version, hypothesis, expected_observation, stopping_criterion,
            owner, fictional, evidence_kind, reference_id, observation, refutes, recorded_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            project_id,
            experiment_id,
            version,
            fields["hypothesis"],
            fields["expected_observation"],
            fields["stopping_criterion"],
            fields["owner"],
            int(fictional),
            kind,
            reference,
            observation,
            None if refutes is None else int(refutes),
            recorded_at,
        ),
    )


def _view(db, project_id, experiment_id) -> dict:
    return _public(_latest_row(db, project_id, experiment_id))


def _public(row) -> dict:
    kind = row["evidence_kind"]
    refutes = None if row["refutes"] is None else bool(row["refutes"])
    if kind is None:
        support = "planned"
    elif refutes:
        support = "refuted"
    elif kind in _PRIMARY and not row["fictional"]:
        support = "primary"
    else:
        support = "not_primary"
    return {
        "experiment_id": row["experiment_id"],
        "version": row["version"],
        "hypothesis": row["hypothesis"],
        "expected_observation": row["expected_observation"],
        "stopping_criterion": row["stopping_criterion"],
        "owner": row["owner"],
        "fictional": bool(row["fictional"]),
        "demo_label": fixture_mark(bool(row["fictional"])),
        "evidence_kind": kind,
        "reference_id": row["reference_id"],
        "observation": row["observation"],
        "refutes": refutes,
        "support_class": support,
    }


def _latest(db, project_id, experiment_id):
    row = _latest_row(db, project_id, experiment_id)
    return None if row is None else row["version"]


def _latest_row(db, project_id, experiment_id):
    return db.execute(
        """SELECT * FROM cur_experiments
           WHERE project_id=? AND experiment_id=?
           ORDER BY version DESC LIMIT 1""",
        (project_id, experiment_id),
    ).fetchone()


def _ensure(db: sqlite3.Connection) -> None:
    db.execute(_TABLE)


def _text(value: str, name: str) -> str:
    if not isinstance(value, str) or len(value.strip()) < 8:
        raise ValueError(f"{name} must be at least 8 characters")
    return value.strip()
