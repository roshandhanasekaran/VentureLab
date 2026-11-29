"""Track version heads for cited external evidence in the same SQLite transaction as ingestion."""

from .history import RevisionConflict, RevisionStore


def source_record_id(kind, source_id):
    return f"app:source:{kind}:{source_id}"


def register_source_version(db, project_id, kind, source_id, version, content_hash, *, subscribe=False):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_revisions'"
    ).fetchone():
        return
    store = RevisionStore.bound(db)
    record = source_record_id(kind, source_id)
    latest = store.latest_version(project_id, record)
    if not subscribe and not latest:
        return
    if version <= latest:
        return
    if version != latest + 1:
        raise RevisionConflict("Cited source version history is incomplete")
    return store.append(
        project_id,
        record,
        {"source_id": source_id, "content_hash": content_hash, "version": version, "kind": kind},
        expected_version=latest,
    )
