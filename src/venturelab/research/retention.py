"""Expire social handles, excerpts and raw payloads. Public URLs and counts remain."""

from __future__ import annotations

from datetime import datetime

from venturelab.contracts import Signal
from venturelab.research.store import ResearchStore

_REDACTED = "Expired social text."


def purge_expired_social(store: ResearchStore, *, now: datetime) -> int:
    """Remove author handles and excerpts whose expiry has passed.

    The public URL, platform, classification and origin stay. A de-identified
    count of purged rows is recorded and is not deleted by a later purge.
    """
    purged = 0
    with store._db:
        store._db.execute("BEGIN IMMEDIATE")
        rows = list(
            store._db.execute(
                """SELECT project_id, signal_id, version, payload, canonical_url, platform,
                          classification, independent_origin_id, expires_at
                   FROM rs_signals
                   WHERE expires_at IS NOT NULL AND expires_at <= ?
                     AND (data_label IS NULL OR data_label != 'purged')""",
                (now.isoformat(),),
            )
        )
        for row in rows:
            signal = Signal.model_validate_json(row["payload"])
            redacted = signal.model_copy(
                update={
                    "author_or_organisation": None,
                    "professional_context": None,
                    "excerpt_or_paraphrase": _REDACTED,
                }
            )
            store._db.execute(
                """UPDATE rs_signals
                   SET payload=?, data_label='purged', content_fingerprint=NULL
                   WHERE project_id=? AND signal_id=? AND version=?""",
                (redacted.model_dump_json(), row["project_id"], row["signal_id"], row["version"]),
            )
            store._db.execute(
                """INSERT INTO rs_signal_counts(project_id, platform, classification, independent_origin_id, canonical_url, purged)
                   VALUES (?, ?, ?, ?, ?, 1)
                   ON CONFLICT(project_id, platform, classification, independent_origin_id, canonical_url)
                   DO UPDATE SET purged = purged + 1""",
                (
                    row["project_id"],
                    row["platform"],
                    row["classification"],
                    row["independent_origin_id"],
                    row["canonical_url"],
                ),
            )
            purged += 1
    return purged


def counts(store: ResearchStore, project_id: str) -> list[dict]:
    rows = store._db.execute(
        "SELECT * FROM rs_signal_counts WHERE project_id=? ORDER BY canonical_url",
        (project_id,),
    )
    return [dict(row) for row in rows]
