"""Add instagram_channels table and Instagram lead identity fields

Revision ID: 012_instagram_channel
Revises: 011_meta_whatsapp_config
Create Date: 2026-12-08 13:05:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "012_instagram_channel"
down_revision: str | None = "011_meta_whatsapp_config"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "instagram_channels",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.CHAR(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("instagram_account_id", sa.String(64), nullable=False),
        sa.Column("username", sa.String(255), nullable=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("profile_picture_url", sa.Text(), nullable=True),
        sa.Column("access_token", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verify_token", sa.String(255), nullable=True),
        sa.Column("auto_reply_requests", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "connected_by",
            sa.CHAR(36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_instagram_channels_organization_id", "instagram_channels", ["organization_id"])
    op.create_index(
        "ix_instagram_channels_instagram_account_id",
        "instagram_channels",
        ["instagram_account_id"],
        unique=True,
    )

    op.alter_column("leads", "whatsapp_phone", existing_type=sa.String(32), nullable=True)
    op.add_column("leads", sa.Column("instagram_user_id", sa.String(64), nullable=True))
    op.add_column("leads", sa.Column("instagram_username", sa.String(255), nullable=True))
    op.create_index("ix_leads_instagram_user_id", "leads", ["instagram_user_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_leads_instagram_user_id", table_name="leads")
    op.drop_column("leads", "instagram_username")
    op.drop_column("leads", "instagram_user_id")
    op.alter_column("leads", "whatsapp_phone", existing_type=sa.String(32), nullable=False)

    op.drop_index("ix_instagram_channels_instagram_account_id", table_name="instagram_channels")
    op.drop_index("ix_instagram_channels_organization_id", table_name="instagram_channels")
    op.drop_table("instagram_channels")
