"""Messaging foundations: opt-out/consent, per-workspace lead identity, custom fields,
message origin, messaging settings and media assets (Phase 3, Part 0).

Revision ID: 017_messaging_foundations
Revises: 016_copilot_tables
Create Date: 2026-12-10 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "017_messaging_foundations"
down_revision: str | None = "016_copilot_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Leads: opt-out, consent and custom fields
    op.add_column("leads", sa.Column("marketing_opt_out_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("leads", sa.Column("marketing_opt_out_source", sa.String(32), nullable=True))
    op.add_column("leads", sa.Column("consent_source", sa.String(32), nullable=True))
    op.add_column("leads", sa.Column("consent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("leads", sa.Column("custom_fields", sa.JSON(), nullable=False, server_default="{}"))

    # Everyone who already messaged the business consented by doing so.
    op.execute(
        "UPDATE leads SET consent_source = 'INBOUND_MESSAGE', consent_at = first_contact_at "
        "WHERE last_customer_message_at IS NOT NULL"
    )

    # 2. Phone / IGSID unique per workspace instead of globally
    op.drop_index("ix_leads_whatsapp_phone", table_name="leads")
    op.drop_index("ix_leads_instagram_user_id", table_name="leads")
    # Normalize phones to digits only (E.164 without '+'), the format Meta sends as wa_id.
    op.execute(
        "UPDATE leads SET whatsapp_phone = regexp_replace(whatsapp_phone, '[^0-9]', '', 'g') "
        "WHERE whatsapp_phone IS NOT NULL AND whatsapp_phone ~ '[^0-9]'"
    )
    op.create_index("ix_leads_whatsapp_phone", "leads", ["whatsapp_phone"])
    op.create_index("ix_leads_instagram_user_id", "leads", ["instagram_user_id"])
    op.create_unique_constraint("uq_leads_org_whatsapp_phone", "leads", ["organization_id", "whatsapp_phone"])
    op.create_unique_constraint("uq_leads_org_instagram_user_id", "leads", ["organization_id", "instagram_user_id"])

    # 3. Messages: origin of automated sends (campaign / automation)
    op.add_column("messages", sa.Column("origin_type", sa.String(16), nullable=True))
    op.add_column("messages", sa.Column("origin_id", sa.CHAR(36), nullable=True))
    op.create_index("ix_messages_origin_id", "messages", ["origin_id"])

    # 4. Custom field registry
    op.create_table(
        "lead_custom_fields",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("label", sa.String(128), nullable=False),
        sa.Column("field_type", sa.String(16), nullable=False, server_default="TEXT"),
        sa.Column("created_from_import_id", sa.CHAR(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "key", name="uq_lead_custom_fields_org_key"),
    )

    # 5. Per-workspace messaging settings
    op.create_table(
        "messaging_settings",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("quiet_hours_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("quiet_hours_start", sa.String(5), nullable=False, server_default="23:00"),
        sa.Column("quiet_hours_end", sa.String(5), nullable=False, server_default="08:00"),
        sa.Column("send_rate_per_second", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("daily_broadcast_cap", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("marketing_frequency_cap_count", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("marketing_frequency_cap_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("opt_out_keywords", sa.JSON(), nullable=False),
        sa.Column("opt_out_confirmation_text", sa.Text(), nullable=False),
        sa.Column("opt_in_keywords", sa.JSON(), nullable=False),
        sa.Column("test_recipients", sa.JSON(), nullable=False),
        sa.Column("default_reply_handling", sa.String(16), nullable=False, server_default="AI"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 6. Media assets (stored in Postgres, never on disk)
    op.create_table(
        "media_assets",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("meta_media_id", sa.String(128), nullable=True),
        sa.Column("meta_media_uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("meta_phone_number_id", sa.String(64), nullable=True),
        sa.Column("created_by", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "sha256", name="uq_media_assets_org_sha256"),
    )


def downgrade() -> None:
    op.drop_table("media_assets")
    op.drop_table("messaging_settings")
    op.drop_table("lead_custom_fields")
    op.drop_index("ix_messages_origin_id", table_name="messages")
    op.drop_column("messages", "origin_id")
    op.drop_column("messages", "origin_type")
    op.drop_constraint("uq_leads_org_instagram_user_id", "leads", type_="unique")
    op.drop_constraint("uq_leads_org_whatsapp_phone", "leads", type_="unique")
    op.drop_index("ix_leads_instagram_user_id", table_name="leads")
    op.drop_index("ix_leads_whatsapp_phone", table_name="leads")
    op.create_index("ix_leads_instagram_user_id", "leads", ["instagram_user_id"], unique=True)
    op.create_index("ix_leads_whatsapp_phone", "leads", ["whatsapp_phone"], unique=True)
    for col in ("custom_fields", "consent_at", "consent_source", "marketing_opt_out_source", "marketing_opt_out_at"):
        op.drop_column("leads", col)
