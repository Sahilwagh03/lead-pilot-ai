"""Create organization_secrets table for encrypted per-org API keys.

Revision ID: 024_organization_secrets
Revises: 023_background_jobs_scale_index
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "024_organization_secrets"
down_revision: str | None = "023_background_jobs_scale_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organization_secrets",
        sa.Column("id", sa.CHAR(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("organization_id", sa.CHAR(36), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("encrypted_api_key", sa.Text(), nullable=False),
        sa.Column("key_hint", sa.String(length=16), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "provider", name="uq_org_secrets_org_provider"),
    )
    op.create_index("ix_organization_secrets_organization_id", "organization_secrets", ["organization_id"])
    op.create_index("ix_organization_secrets_provider", "organization_secrets", ["provider"])


def downgrade() -> None:
    op.drop_index("ix_organization_secrets_provider", table_name="organization_secrets")
    op.drop_index("ix_organization_secrets_organization_id", table_name="organization_secrets")
    op.drop_table("organization_secrets")
