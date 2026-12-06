"""Add Google Calendar connections and Lead Meetings tables

Revision ID: 010_google_meet_scheduling
Revises: 009_playbook_portfolio_items
Create Date: 2026-12-06 15:45:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "010_google_meet_scheduling"
down_revision: str | None = "009_playbook_portfolio_items"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "google_calendar_connections",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.CHAR(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("google_email", sa.String(255), nullable=False),
        sa.Column("calendar_id", sa.String(255), nullable=False, server_default="primary"),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("refresh_token", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("connected_by", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_google_calendar_connections_organization_id", "google_calendar_connections", ["organization_id"])

    op.create_table(
        "lead_meetings",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.CHAR(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            sa.CHAR(36),
            sa.ForeignKey("leads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("attendee_email", sa.String(255), nullable=True),
        sa.Column("google_event_id", sa.String(255), nullable=True),
        sa.Column("meet_link", sa.String(500), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="SCHEDULED"),
        sa.Column("booked_by", sa.String(32), nullable=False, server_default="HUMAN"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_lead_meetings_organization_id", "lead_meetings", ["organization_id"])
    op.create_index("ix_lead_meetings_lead_id", "lead_meetings", ["lead_id"])
    op.create_index("ix_lead_meetings_start_time", "lead_meetings", ["start_time"])
    op.create_index("ix_lead_meetings_status", "lead_meetings", ["status"])


def downgrade() -> None:
    op.drop_table("lead_meetings")
    op.drop_table("google_calendar_connections")
