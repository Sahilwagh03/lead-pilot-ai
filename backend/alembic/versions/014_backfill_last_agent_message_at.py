"""Backfill leads.last_agent_message_at from outbound messages

AI replies did not set leads.last_agent_message_at before (only human replies did).
The dashboard now uses it to flag leads still waiting for a reply, so fill it from
each lead's most recent outbound message. Data-only; no schema change.

Revision ID: 014_backfill_last_agent_msg
Revises: 013_widen_message_ids
Create Date: 2026-12-09 00:40:00.000000

"""
from collections.abc import Sequence

from alembic import op

revision: str = "014_backfill_last_agent_msg"
down_revision: str | None = "013_widen_message_ids"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE leads
        SET last_agent_message_at = latest.sent_at
        FROM (
            SELECT c.lead_id, MAX(m.created_at) AS sent_at
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE m.direction = 'OUTBOUND'
            GROUP BY c.lead_id
        ) AS latest
        WHERE leads.id = latest.lead_id
          AND (leads.last_agent_message_at IS NULL
               OR leads.last_agent_message_at < latest.sent_at)
        """
    )


def downgrade() -> None:
    # Backfilled timestamps are indistinguishable from real ones; nothing to undo.
    pass
