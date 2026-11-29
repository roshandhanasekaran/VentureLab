"""One accepted result per task.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_task_result_accepted "
        "ON task_results (task_id) WHERE status = 'accepted'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_task_result_accepted")
