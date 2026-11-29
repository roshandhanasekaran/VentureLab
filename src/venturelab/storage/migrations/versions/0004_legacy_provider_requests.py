"""Move a pre-ledger provider_requests table out of the ledger's way.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29

An early dashboard build stored usage notes in provider_requests without a
month column. Astra's CostLedger owns that name and requires month. Renaming
the old table lets the ledger create its own.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    exists = connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='provider_requests'"
    ).fetchone()
    if exists is None:
        return
    columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(provider_requests)")}
    if "month" in columns:
        return
    connection.exec_driver_sql("ALTER TABLE provider_requests RENAME TO dashboard_provider_requests_legacy")


def downgrade() -> None:
    connection = op.get_bind()
    legacy = connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dashboard_provider_requests_legacy'"
    ).fetchone()
    if legacy is None:
        return
    connection.exec_driver_sql("ALTER TABLE dashboard_provider_requests_legacy RENAME TO provider_requests")
