"""Attach scoped, revision-specific passages to native result claims."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE IF NOT EXISTS app_native_claim_refs(
               claim_id TEXT NOT NULL REFERENCES claims(id), source_id TEXT NOT NULL,
               version INTEGER NOT NULL, locator TEXT NOT NULL,
               PRIMARY KEY(claim_id,source_id,version,locator))""")


def downgrade():
    if op.get_bind().exec_driver_sql("SELECT 1 FROM app_native_claim_refs LIMIT 1").first():
        raise RuntimeError("preserve native claim provenance before downgrading")
    op.execute("DROP TABLE IF EXISTS app_native_claim_refs")
