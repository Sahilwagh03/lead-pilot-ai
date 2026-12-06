"""Add Twilio message SID, outbound_messages, followup_jobs, and refresh_tokens tables

Revision ID: 002_twilio_and_followup
Revises: 001_initial_schema
Create Date: 2026-11-21 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "002_twilio_and_followup"
down_revision: str | None = "001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add twilio_message_sid to messages table
    op.add_column("messages", sa.Column("twilio_message_sid", sa.String(128), nullable=True))
    op.create_index("ix_messages_twilio_message_sid", "messages", ["twilio_message_sid"], unique=True)

    # 2. outbound_messages table
    op.create_table(
        "outbound_messages",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("conversation_id", sa.CHAR(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("twilio_message_sid", sa.String(128), unique=True, nullable=True, index=True),
        sa.Column("recipient", sa.String(64), nullable=False, index=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("template_sid", sa.String(128), nullable=True),
        sa.Column("sender_type", sa.String(32), default="AI", nullable=False),
        sa.Column("status", sa.String(32), default="QUEUED", nullable=False, index=True),
        sa.Column("provider_error_code", sa.String(32), nullable=True),
        sa.Column("provider_error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )

    # 3. followup_jobs table
    op.create_table(
        "followup_jobs",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("lead_id", sa.CHAR(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("conversation_id", sa.CHAR(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("status", sa.String(32), default="PENDING", nullable=False, index=True),
        sa.Column("template_name", sa.String(128), nullable=False),
        sa.Column("template_variables", sa.JSON(), nullable=True),
        sa.Column("trigger_reason", sa.String(255), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 4. refresh_tokens table
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("user_id", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("token_hash", sa.String(255), unique=True, index=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("is_revoked", sa.Boolean(), default=False, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("refresh_tokens")
    op.drop_table("followup_jobs")
    op.drop_table("outbound_messages")
    op.drop_index("ix_messages_twilio_message_sid", "messages")
    op.drop_column("messages", "twilio_message_sid")
