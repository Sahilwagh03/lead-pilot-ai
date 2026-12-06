"""Add multi-tenant organizations, organization_users, and whatsapp_channels tables

Revision ID: 003_multi_tenant
Revises: 002_twilio_and_followup
Create Date: 2026-11-22 12:00:00.000000

"""
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "003_multi_tenant"
down_revision: str | None = "002_twilio_and_followup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. organizations table
    op.create_table(
        "organizations",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(100), unique=True, index=True, nullable=False),
        sa.Column("industry", sa.String(100), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("website", sa.String(255), nullable=True),
        sa.Column("timezone", sa.String(64), default="Asia/Kolkata", nullable=False),
        sa.Column("default_language", sa.String(8), default="en", nullable=False),
        sa.Column("status", sa.String(32), default="ACTIVE", index=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 2. organization_users table
    op.create_table(
        "organization_users",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("role", sa.String(32), default="AGENT", index=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_organization_user"),
    )

    # 3. whatsapp_channels table
    op.create_table(
        "whatsapp_channels",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("provider", sa.String(32), default="META_CLOUD", index=True, nullable=False),
        sa.Column("phone_number_id", sa.String(64), unique=True, index=True, nullable=False),
        sa.Column("waba_id", sa.String(64), nullable=True, index=True),
        sa.Column("display_phone_number", sa.String(32), nullable=True),
        sa.Column("status", sa.String(32), default="ACTIVE", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 4. Add nullable organization_id to existing entity tables
    op.add_column("leads", sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_leads_organization_id", "leads", ["organization_id"])

    op.add_column("conversations", sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_conversations_organization_id", "conversations", ["organization_id"])

    op.add_column("messages", sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_messages_organization_id", "messages", ["organization_id"])

    op.add_column("tags", sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_tags_organization_id", "tags", ["organization_id"])

    # 5. Data backfill: Create default Organization
    default_org_id = "00000000-0000-0000-0000-000000000001"
    now_iso = "2026-11-20 00:00:00+00"

    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    if is_postgres:
        op.execute(
            f"""
            INSERT INTO organizations (id, name, slug, industry, description, timezone, default_language, status, created_at, updated_at)
            VALUES ('{default_org_id}', 'LeadPilot Default', 'leadpilot-default', 'Digital Marketing', 'Primary LeadPilot Organization', 'Asia/Kolkata', 'en', 'ACTIVE', '{now_iso}', '{now_iso}')
            ON CONFLICT (id) DO NOTHING;
            """
        )
        op.execute(f"UPDATE leads SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")
        op.execute(f"UPDATE conversations SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")
        op.execute(f"UPDATE messages SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")
        op.execute(f"UPDATE tags SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")

        # Link existing users in organization_users
        op.execute(
            f"""
            INSERT INTO organization_users (id, organization_id, user_id, role, created_at)
            SELECT 
                gen_random_uuid()::text,
                '{default_org_id}',
                id,
                CASE WHEN role = 'ADMIN' THEN 'OWNER' ELSE 'AGENT' END,
                created_at
            FROM users
            ON CONFLICT DO NOTHING;
            """
        )

        # Insert default Meta WhatsApp channel
        op.execute(
            f"""
            INSERT INTO whatsapp_channels (id, organization_id, provider, phone_number_id, waba_id, display_phone_number, status, created_at, updated_at)
            VALUES (
                '00000000-0000-0000-0000-000000000002',
                '{default_org_id}',
                'META_CLOUD',
                '1372016022671262',
                '1867694584400524',
                '+1 555-179-8304',
                'ACTIVE',
                '{now_iso}',
                '{now_iso}'
            )
            ON CONFLICT (phone_number_id) DO NOTHING;
            """
        )
    else:
        # SQLite fallback for test environments
        op.execute(
            f"""
            INSERT OR IGNORE INTO organizations (id, name, slug, industry, description, timezone, default_language, status, created_at, updated_at)
            VALUES ('{default_org_id}', 'LeadPilot Default', 'leadpilot-default', 'Digital Marketing', 'Primary LeadPilot Organization', 'Asia/Kolkata', 'en', 'ACTIVE', '{now_iso}', '{now_iso}');
            """
        )
        op.execute(f"UPDATE leads SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")
        op.execute(f"UPDATE conversations SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")
        op.execute(f"UPDATE messages SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")
        op.execute(f"UPDATE tags SET organization_id = '{default_org_id}' WHERE organization_id IS NULL;")


def downgrade() -> None:
    op.drop_index("ix_tags_organization_id", "tags")
    op.drop_column("tags", "organization_id")

    op.drop_index("ix_messages_organization_id", "messages")
    op.drop_column("messages", "organization_id")

    op.drop_index("ix_conversations_organization_id", "conversations")
    op.drop_column("conversations", "organization_id")

    op.drop_index("ix_leads_organization_id", "leads")
    op.drop_column("leads", "organization_id")

    op.drop_table("whatsapp_channels")
    op.drop_table("organization_users")
    op.drop_table("organizations")
