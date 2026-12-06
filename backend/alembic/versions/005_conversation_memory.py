"""Add conversation_memory table

Revision ID: 005_conversation_memory
Revises: 004_playbook_models
Create Date: 2026-11-22 13:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "005_conversation_memory"
down_revision: str | None = "004_playbook_models"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "conversation_memory",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("conversation_id", sa.CHAR(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), unique=True, nullable=False, index=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("important_facts", sa.JSON(), nullable=False),
        sa.Column("last_summarized_message_id", sa.CHAR(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("conversation_memory")
