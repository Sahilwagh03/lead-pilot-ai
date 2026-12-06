"""Initial database schema

Revision ID: 001_initial_schema
Revises: 
Create Date: 2026-11-20 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. users
    op.create_table(
        "users",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), unique=True, index=True, nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("is_active", sa.Boolean(), default=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 2. leads
    op.create_table(
        "leads",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("whatsapp_phone", sa.String(32), unique=True, index=True, nullable=False),
        sa.Column("whatsapp_contact_id", sa.String(64), nullable=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("current_status", sa.String(32), index=True, nullable=False),
        sa.Column("temperature", sa.String(32), index=True, nullable=False),
        sa.Column("lead_score", sa.Integer(), default=0, nullable=False),
        sa.Column("assigned_agent_id", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("first_contact_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_contact_at", sa.DateTime(timezone=True), index=True, nullable=False),
        sa.Column("last_customer_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_agent_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 3. conversations
    op.create_table(
        "conversations",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("lead_id", sa.CHAR(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("channel", sa.String(32), default="WHATSAPP", nullable=False),
        sa.Column("mode", sa.String(32), index=True, nullable=False),
        sa.Column("assigned_agent_id", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True, index=True),
        sa.Column("last_customer_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("customer_service_window_expires_at", sa.DateTime(timezone=True), nullable=True, index=True),
        sa.Column("ai_paused_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 4. messages
    op.create_table(
        "messages",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("conversation_id", sa.CHAR(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("whatsapp_message_id", sa.String(128), unique=True, nullable=True, index=True),
        sa.Column("direction", sa.String(16), index=True, nullable=False),
        sa.Column("sender_type", sa.String(32), index=True, nullable=False),
        sa.Column("message_type", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("media_metadata", sa.JSON(), nullable=True),
        sa.Column("delivery_status", sa.String(32), index=True, nullable=False),
        sa.Column("reply_to_message_id", sa.String(128), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), index=True, nullable=False),
    )

    # 5. tags
    op.create_table(
        "tags",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("name", sa.String(64), unique=True, index=True, nullable=False),
        sa.Column("category", sa.String(32), index=True, nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("color", sa.String(16), default="#3B82F6", nullable=False),
        sa.Column("is_active", sa.Boolean(), default=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 6. lead_tags
    op.create_table(
        "lead_tags",
        sa.Column("lead_id", sa.CHAR(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), primary_key=True, index=True),
        sa.Column("tag_id", sa.CHAR(36), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True),
        sa.Column("assigned_by", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assignment_source", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 7. lead_qualifications
    op.create_table(
        "lead_qualifications",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("lead_id", sa.CHAR(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), unique=True, nullable=False, index=True),
        sa.Column("interested_service", sa.String(128), nullable=True),
        sa.Column("budget_min", sa.Numeric(12, 2), nullable=True),
        sa.Column("budget_max", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(8), default="INR", nullable=False),
        sa.Column("expected_timeline", sa.String(64), nullable=True),
        sa.Column("location", sa.String(128), nullable=True),
        sa.Column("requirements", sa.Text(), nullable=True),
        sa.Column("callback_requested", sa.Boolean(), default=False, nullable=False),
        sa.Column("preferred_callback_time", sa.String(128), nullable=True),
        sa.Column("qualification_completed", sa.Boolean(), default=False, nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("last_analyzed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 8. campaign_attributions
    op.create_table(
        "campaign_attributions",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("lead_id", sa.CHAR(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("conversation_id", sa.CHAR(36), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("source_type", sa.String(64), default="ad", nullable=False),
        sa.Column("source_id", sa.String(128), nullable=True, index=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_metadata", sa.JSON(), nullable=True),
        sa.Column("ctwa_clid", sa.String(256), nullable=True, index=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 9. knowledge_entries
    op.create_table(
        "knowledge_entries",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("category", sa.String(32), index=True, nullable=False),
        sa.Column("title", sa.String(255), index=True, nullable=False),
        sa.Column("question", sa.Text(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("language", sa.String(8), default="en", index=True, nullable=False),
        sa.Column("is_active", sa.Boolean(), default=True, index=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 10. lead_status_history
    op.create_table(
        "lead_status_history",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("lead_id", sa.CHAR(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("previous_status", sa.String(32), nullable=False),
        sa.Column("new_status", sa.String(32), nullable=False),
        sa.Column("changed_by", sa.String(64), nullable=False),
        sa.Column("change_reason", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 11. conversation_assignments
    op.create_table(
        "conversation_assignments",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("conversation_id", sa.CHAR(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("agent_id", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("assigned_by", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("unassigned_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 12. webhook_events
    op.create_table(
        "webhook_events",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("event_id", sa.String(255), unique=True, index=True, nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("processing_status", sa.String(32), index=True, nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
    )

    # 13. background_jobs
    op.create_table(
        "background_jobs",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("job_type", sa.String(64), index=True, nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), index=True, nullable=False),
        sa.Column("attempts", sa.Integer(), default=0, nullable=False),
        sa.Column("max_attempts", sa.Integer(), default=5, nullable=False),
        sa.Column("next_run_time", sa.DateTime(timezone=True), index=True, nullable=False),
        sa.Column("lock_owner", sa.String(128), nullable=True),
        sa.Column("lock_expiry", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("conversation_id", sa.CHAR(36), nullable=True, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 14. ai_runs
    op.create_table(
        "ai_runs",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("conversation_id", sa.CHAR(36), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("input_token_count", sa.Integer(), default=0, nullable=False),
        sa.Column("output_token_count", sa.Integer(), default=0, nullable=False),
        sa.Column("estimated_cost", sa.Numeric(8, 5), default=0.0, nullable=False),
        sa.Column("latency", sa.Float(), default=0.0, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), index=True, nullable=False),
    )

    # 15. automation_settings
    op.create_table(
        "automation_settings",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("ai_enabled", sa.Boolean(), default=True, nullable=False),
        sa.Column("business_timezone", sa.String(64), default="Asia/Kolkata", nullable=False),
        sa.Column("default_language", sa.String(8), default="en", nullable=False),
        sa.Column("human_handoff_settings", sa.JSON(), nullable=False),
        sa.Column("qualification_questions", sa.JSON(), nullable=False),
        sa.Column("scoring_thresholds", sa.JSON(), nullable=False),
        sa.Column("follow_up_settings", sa.JSON(), nullable=False),
        sa.Column("business_info", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 16. audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("actor", sa.String(128), index=True, nullable=False),
        sa.Column("action", sa.String(64), index=True, nullable=False),
        sa.Column("entity", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), index=True, nullable=False),
    )

    # 17. revoked_tokens
    op.create_table(
        "revoked_tokens",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("jti", sa.String(64), unique=True, index=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), index=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("revoked_tokens")
    op.drop_table("audit_logs")
    op.drop_table("automation_settings")
    op.drop_table("ai_runs")
    op.drop_table("background_jobs")
    op.drop_table("webhook_events")
    op.drop_table("conversation_assignments")
    op.drop_table("lead_status_history")
    op.drop_table("knowledge_entries")
    op.drop_table("campaign_attributions")
    op.drop_table("lead_qualifications")
    op.drop_table("lead_tags")
    op.drop_table("tags")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("leads")
    op.drop_table("users")
