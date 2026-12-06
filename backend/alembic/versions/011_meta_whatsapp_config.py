"""Add Meta WhatsApp channel credential & number metadata columns

Revision ID: 011_meta_whatsapp_config
Revises: 010_google_meet_scheduling
Create Date: 2026-12-06 19:15:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "011_meta_whatsapp_config"
down_revision: str | None = "010_google_meet_scheduling"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("whatsapp_channels", sa.Column("verified_name", sa.String(255), nullable=True))
    op.add_column("whatsapp_channels", sa.Column("quality_rating", sa.String(64), nullable=True))
    op.add_column("whatsapp_channels", sa.Column("access_token", sa.Text(), nullable=True))
    op.add_column("whatsapp_channels", sa.Column("app_secret", sa.String(255), nullable=True))
    op.add_column("whatsapp_channels", sa.Column("verify_token", sa.String(255), nullable=True))
    op.add_column(
        "whatsapp_channels",
        sa.Column(
            "connected_by",
            sa.CHAR(36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("whatsapp_channels", "connected_by")
    op.drop_column("whatsapp_channels", "verify_token")
    op.drop_column("whatsapp_channels", "app_secret")
    op.drop_column("whatsapp_channels", "access_token")
    op.drop_column("whatsapp_channels", "quality_rating")
    op.drop_column("whatsapp_channels", "verified_name")
