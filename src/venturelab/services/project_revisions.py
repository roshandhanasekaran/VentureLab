"""Bridge project projections and immutable analytical history on one physical connection."""

import json
from dataclasses import asdict
from pathlib import PurePosixPath

from venturelab.contracts import SourceRef
from venturelab.errors import AppError, NotFound
from venturelab.review.history import RevisionRef, RevisionStore
from venturelab.review.source_versions import register_source_version, source_record_id
from venturelab.services import project_sources


def connection(session, *, write=False):
    db = session.connection().connection.driver_connection
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    return db


def assumption_ref(db, project_id, row_id):
    row = db.execute(
        "SELECT record_id, version FROM app_assumption_revisions WHERE project_id=? AND assumption_id=?",
        (project_id, row_id),
    ).fetchone()
    if row is None:
        raise KeyError(row_id)
    return RevisionRef(*row)


def assumption_snapshot(session, project, row_id):
    """Read the immutable input and its reference in one statement, including during unlocked rendering."""
    db = session.connection().connection.driver_connection
    row = db.execute(
        """SELECT r.record_id, r.version, r.payload FROM app_assumption_revisions a
           JOIN review_revisions r USING(project_id, record_id, version)
           WHERE a.project_id=? AND a.assumption_id=?""",
        (project, row_id),
    ).fetchone()
    if row is None:
        raise KeyError(row_id)
    return RevisionRef(row[0], row[1]), json.loads(row[2])


def store_assumption(db, data, *, expected, pins=()):
    project = data["project_id"]
    record = "app:assumptions:" + data["family_id"]
    ref = RevisionStore.bound(db).append(project, record, data, expected_version=expected, dependencies=pins)
    db.execute(
        "INSERT INTO app_assumption_revisions VALUES(?,?,?,?)",
        (project, data["id"], ref.record_id, ref.version),
    )
    return ref


def evidence_dependencies(session, project, evidence):
    db = connection(session, write=True)
    indices = {}
    uses_fixture = False
    for item in evidence:
        ref = SourceRef.model_validate(item)
        actual = project_sources.resolve(session, project, ref, "local").source
        uses_fixture = uses_fixture or actual.data_label == "fixture"
        kind = "document" if actual.original_file_id == actual.source_id else "web"
        record_id = source_record_id(kind, actual.source_id)
        for source in sorted(
            project_sources.catalog(session, project.id, source_id=ref.source_id), key=lambda s: s.version
        ):
            if (source.original_file_id == source.source_id) != (kind == "document"):
                continue
            register_source_version(
                db, project.id, kind, source.source_id, source.version, source.content_hash, subscribe=True
            )
        if record_id in indices and indices[record_id] != ref.version:
            raise AppError("conflicting_evidence_versions", "Select a single revision of each source.", 409)
        indices[record_id] = ref.version
    return tuple(RevisionRef(k, v) for k, v in indices.items()), uses_fixture


def artifact_record(row):
    return {
        key: getattr(row, key)
        for key in (
            "id",
            "project_id",
            "run_id",
            "kind",
            "filename",
            "mime",
            "storage_key",
            "content_hash",
            "assumption_version_id",
            "created_at",
        )
    }


def store_artifact_batch(db, artifacts):
    """Group immutable files by publication directory; older workspaces can contain multiple batches per run."""
    groups = {}
    for item in artifacts:
        if item["assumption_version_id"]:
            group = (
                item["project_id"],
                item["assumption_version_id"],
                item["run_id"],
                str(PurePosixPath(item["storage_key"]).parent),
            )
            groups.setdefault(group, []).append(item)
    store = RevisionStore.bound(db)
    for (project, assumption, _, _), entries in groups.items():
        assumption_pin = assumption_ref(db, project, assumption)
        pins = {}

        def order(item):
            return 0 if item["kind"] == "model_results" else 2 if item["kind"].endswith("_preview") else 1

        for item in sorted(entries, key=order):
            kind = item["kind"]
            parent = pins.get(kind.removesuffix("_preview")) if kind.endswith("_preview") else None
            pin = parent or pins.get("model_results") or assumption_pin
            pins[kind] = store.record_frozen_output(
                project, "app:artifact:" + item["id"], item, dependencies=(pin,)
            )


def inspect_revision(session, project_id, record_id, version):
    # Keep project revisions distinct from core records owned by independent applications.
    if not record_id.startswith("app:"):
        raise NotFound("revision")
    store = RevisionStore.bound(connection(session))
    try:
        revision = store.inspect(project_id, RevisionRef(record_id, version))
    except KeyError as exc:
        raise NotFound("revision") from exc
    revision.update(
        dependencies=[asdict(x) for x in revision["dependencies"]],
        stale_inputs=[asdict(x) for x in revision["stale_inputs"]],
        revision_ref={"record_id": record_id, "version": version},
    )
    return revision
