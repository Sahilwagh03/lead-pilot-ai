"""Broadcast campaigns and recipients.

Revision ID: 019_broadcast_campaigns
Revises: 018_contact_imports
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "019_broadcast_campaigns"
down_revision: str | None = "018_contact_imports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ID = sa.CHAR(36)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "broadcast_campaigns",
        sa.Column("id", ID, primary_key=True),
        sa.Column("organization_id", ID, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False, index=True),
        sa.Column("audience_filter", sa.JSON(), nullable=False),
        sa.Column("template_snapshot", sa.JSON()),
        sa.Column("variable_mapping", sa.JSON(), nullable=False),
        sa.Column("header_media", sa.JSON()),
        sa.Column("reply_handling", sa.String(16), nullable=False, server_default="AI"),
        sa.Column("send_rate_per_second", sa.Integer()),
        sa.Column("ignore_quiet_hours", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("scheduled_at", TS, index=True),
        sa.Column("started_at", TS),
        sa.Column("completed_at", TS),
        sa.Column("paused_reason", sa.String(255)),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default="0") for c in (
            "total_recipients", "skipped_count", "sent_count", "delivered_count", "read_count", "replied_count", "failed_count")],
        sa.Column("dispatch_job_id", ID),
        sa.Column("created_by", ID),
        sa.Column("launched_by", ID),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "broadcast_recipients",
        sa.Column("id", ID, primary_key=True),
        sa.Column("campaign_id", ID, sa.ForeignKey("broadcast_campaigns.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("organization_id", ID, nullable=False, index=True),
        sa.Column("lead_id", ID, sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("conversation_id", ID),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("variables", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, index=True),
        sa.Column("skip_reason", sa.String(32)),
        sa.Column("whatsapp_message_id", sa.String(512), unique=True, index=True),
        sa.Column("message_id", ID),
        sa.Column("sent_at", TS),
        sa.Column("delivered_at", TS),
        sa.Column("read_at", TS),
        sa.Column("replied_at", TS),
        sa.Column("error_code", sa.String(32)),
        sa.Column("error_title", sa.Text()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.UniqueConstraint("campaign_id", "lead_id", name="uq_broadcast_recipient_lead"),
    )
    op.create_index("ix_broadcast_recipients_campaign_status", "broadcast_recipients", ["campaign_id", "status"])


def downgrade() -> None:
    op.drop_table("broadcast_recipients")
    op.drop_table("broadcast_campaigns")
