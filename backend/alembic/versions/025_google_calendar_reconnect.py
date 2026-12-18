"""Add needs_reconnect and last_error to google_calendar_connections.

Revision ID: 025_google_calendar_reconnect
Revises: 024_organization_secrets
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "025_google_calendar_reconnect"
down_revision: str | None = "024_organization_secrets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "google_calendar_connections",
        sa.Column("needs_reconnect", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "google_calendar_connections",
        sa.Column("last_error", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("google_calendar_connections", "last_error")
    op.drop_column("google_calendar_connections", "needs_reconnect")
