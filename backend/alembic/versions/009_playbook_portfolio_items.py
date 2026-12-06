"""Add portfolio_items to business_playbook_versions

Revision ID: 009_playbook_portfolio_items
Revises: 008_org_level_permissions
Create Date: 2026-12-06 14:25:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "009_playbook_portfolio_items"
down_revision: str | None = "008_org_level_permissions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "business_playbook_versions",
        sa.Column("portfolio_items", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("business_playbook_versions", "portfolio_items")
