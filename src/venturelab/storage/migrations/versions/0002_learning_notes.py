"""Add learning notes. Existing tables are left in place.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

from alembic import op

from venturelab.storage.orm import Base

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    op.drop_table("learning_notes")
