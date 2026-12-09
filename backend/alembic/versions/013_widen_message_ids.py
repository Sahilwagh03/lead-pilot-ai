"""Widen provider message ID columns for Instagram message IDs

Instagram message IDs ("mid") are ~180 characters, longer than WhatsApp's, so
messages.whatsapp_message_id / reply_to_message_id (VARCHAR 128) rejected them, and
webhook_events.event_id ("ig_msg_<mid>", VARCHAR 255) had little headroom.

Revision ID: 013_widen_message_ids
Revises: 012_instagram_channel
Create Date: 2026-12-09 00:05:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "013_widen_message_ids"
down_revision: str | None = "012_instagram_channel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "messages",
        "whatsapp_message_id",
        existing_type=sa.String(128),
        type_=sa.String(512),
        existing_nullable=True,
    )
    op.alter_column(
        "messages",
        "reply_to_message_id",
        existing_type=sa.String(128),
        type_=sa.String(512),
        existing_nullable=True,
    )
    op.alter_column(
        "webhook_events",
        "event_id",
        existing_type=sa.String(255),
        type_=sa.String(512),
        existing_nullable=False,
    )


def downgrade() -> None:
    # Fails if any stored ID is longer than the old limit (e.g. Instagram mids).
    op.alter_column(
        "webhook_events",
        "event_id",
        existing_type=sa.String(512),
        type_=sa.String(255),
        existing_nullable=False,
    )
    op.alter_column(
        "messages",
        "reply_to_message_id",
        existing_type=sa.String(512),
        type_=sa.String(128),
        existing_nullable=True,
    )
    op.alter_column(
        "messages",
        "whatsapp_message_id",
        existing_type=sa.String(512),
        type_=sa.String(128),
        existing_nullable=True,
    )
