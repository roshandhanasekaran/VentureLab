"""Learning notes were not adopted.

Astra's venturelab-learning skill owns that exercise. This revision stays in
the chain so databases that already applied 0002 remain current. It does not
create a second learning table.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    return None


def downgrade() -> None:
    return None
