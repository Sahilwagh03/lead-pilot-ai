"""Follow-up automation sequences; drops the unused followup_jobs table.

Revision ID: 020_automation_sequences
Revises: 019_broadcast_campaigns
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "020_automation_sequences"
down_revision: str | None = "019_broadcast_campaigns"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ID = sa.CHAR(36)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "automation_sequences",
        sa.Column("id", ID, primary_key=True),
        sa.Column("organization_id", ID, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false(), index=True),
        sa.Column("trigger_type", sa.String(24), nullable=False, index=True),
        sa.Column("trigger_config", sa.JSON(), nullable=False),
        sa.Column("entry_filter", sa.JSON(), nullable=False),
        sa.Column("exit_rules", sa.JSON(), nullable=False),
        sa.Column("channels", sa.JSON(), nullable=False),
        sa.Column("ignore_quiet_hours", sa.Boolean(), nullable=False, server_default=sa.false()),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default="0") for c in (
            "enrolled_count", "completed_count", "cancelled_count", "replied_count")],
        sa.Column("created_by", ID),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "automation_steps",
        sa.Column("id", ID, primary_key=True),
        sa.Column("sequence_id", ID, sa.ForeignKey("automation_sequences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("delay_minutes", sa.Integer(), nullable=False),
        sa.Column("message_kind", sa.String(20), nullable=False),
        sa.Column("text_body", sa.Text()),
        sa.Column("template_snapshot", sa.JSON()),
        sa.Column("variable_mapping", sa.JSON(), nullable=False),
        sa.Column("header_media", sa.JSON()),
        sa.Column("skip_if_window_closed", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "automation_enrollments",
        sa.Column("id", ID, primary_key=True),
        sa.Column("organization_id", ID, nullable=False, index=True),
        sa.Column("sequence_id", ID, sa.ForeignKey("automation_sequences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("lead_id", ID, sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("conversation_id", ID),
        sa.Column("meeting_id", ID, index=True),
        sa.Column("occurrence_date", sa.Date()),
        sa.Column("status", sa.String(16), nullable=False, index=True),
        sa.Column("current_position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("armed_at", TS, nullable=False),
        sa.Column("next_run_at", TS, index=True),
        sa.Column("step_job_id", ID),
        sa.Column("cancel_reason", sa.String(32)),
        sa.Column("last_error", sa.Text()),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    # One ACTIVE enrollment per lead+sequence (and per meeting / per date occurrence).
    op.execute(
        "CREATE UNIQUE INDEX uq_enrollment_active_lead ON automation_enrollments (sequence_id, lead_id, "
        "COALESCE(meeting_id, ''), COALESCE(occurrence_date, '1970-01-01')) WHERE status = 'ACTIVE'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_enrollment_occurrence ON automation_enrollments (sequence_id, lead_id, occurrence_date) "
        "WHERE occurrence_date IS NOT NULL"
    )
    op.drop_table("followup_jobs")


def downgrade() -> None:
    op.drop_table("automation_enrollments")
    op.drop_table("automation_steps")
    op.drop_table("automation_sequences")
    op.create_table(
        "followup_jobs",
        sa.Column("id", ID, primary_key=True),
        sa.Column("lead_id", ID, sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("conversation_id", ID, sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("scheduled_at", TS, nullable=False, index=True),
        sa.Column("status", sa.String(32), nullable=False, index=True),
        sa.Column("template_name", sa.String(128), nullable=False),
        sa.Column("template_variables", sa.JSON()),
        sa.Column("trigger_reason", sa.String(255)),
        sa.Column("sent_at", TS),
        sa.Column("error_details", sa.Text()),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
