"""Journal unpublished Office packs so a restarted worker can reclaim its files."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE app_pending_packs(pack_id TEXT PRIMARY KEY,
                  project_id TEXT NOT NULL REFERENCES projects(id),task_id TEXT NOT NULL REFERENCES wf_tasks(task_id),
                  marker TEXT NOT NULL)""")


def downgrade():
    if op.get_bind().exec_driver_sql("SELECT 1 FROM app_pending_packs LIMIT 1").first():
        raise RuntimeError("reconcile pending workflow publications before downgrading")
    op.execute("DROP TABLE app_pending_packs")
