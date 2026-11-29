"""Backfill linked assumption and artifact identities without changing historical files."""

import json

from alembic import op

from venturelab.review.history import RevisionStore
from venturelab.services.project_revisions import store_artifact_batch, store_assumption

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    db = conn.connection.driver_connection
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    RevisionStore.initialize(db)
    db.execute("""CREATE TABLE app_assumption_revisions(
       project_id TEXT NOT NULL, assumption_id TEXT NOT NULL REFERENCES assumptions(id),
       record_id TEXT NOT NULL,version INTEGER NOT NULL, PRIMARY KEY(project_id,assumption_id),
       UNIQUE(project_id,record_id,version), FOREIGN KEY(project_id,record_id,version)
          REFERENCES review_revisions(project_id,record_id,version))""")
    families = {}
    for row in conn.exec_driver_sql(
        "SELECT * FROM assumptions ORDER BY project_id,family_id,version,created_at,id"
    ).mappings():
        data = {
            k: row[k]
            for k in (
                "id",
                "project_id",
                "family_id",
                "version",
                "definition",
                "unit",
                "rationale",
                "owner",
                "created_at",
            )
        }
        data["customer"], data["vendor"], data["evidence"] = (
            json.loads(row["customer_json"]),
            json.loads(row["vendor_json"]),
            [],
        )
        key = (row["project_id"], row["family_id"])
        families[key] = store_assumption(db, data, expected=families.get(key, 0)).version
    rows = conn.exec_driver_sql("""SELECT a.id,a.project_id,a.run_id,a.kind,a.filename,a.mime,a.storage_key,a.content_hash,a.assumption_version_id,a.created_at
        FROM artifacts a JOIN app_assumption_revisions r ON r.project_id=a.project_id AND r.assumption_id=a.assumption_version_id ORDER BY a.project_id,a.run_id,a.created_at,a.id""").mappings()
    store_artifact_batch(db, [dict(row) for row in rows])


def downgrade():
    # The canonical history can contain approvals and snapshots absent from the projections.
    if (
        op.get_bind()
        .exec_driver_sql("SELECT 1 FROM review_revisions WHERE record_id LIKE 'app:%' LIMIT 1")
        .first()
    ):
        raise RuntimeError("Preserve analytical revision history before downgrading")
    op.execute("DROP TABLE app_assumption_revisions")
