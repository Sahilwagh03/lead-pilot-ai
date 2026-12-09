"""Copilot tables + playbook version provenance

Revision ID: 016_copilot_tables
Revises: 015_knowledge_text_only
Create Date: 2026-12-10 01:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "016_copilot_tables"
down_revision: str | None = "015_knowledge_text_only"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Version provenance columns on business_playbook_versions
    op.add_column("business_playbook_versions", sa.Column("change_source", sa.String(16), nullable=True))
    op.add_column("business_playbook_versions", sa.Column("change_summary", sa.Text(), nullable=True))
    op.add_column("business_playbook_versions", sa.Column("parent_version_id", sa.CHAR(36), nullable=True))

    op.create_index("ix_bpv_change_source", "business_playbook_versions", ["change_source"])

    # Backfill existing published versions as MANUAL
    op.execute(
        "UPDATE business_playbook_versions SET change_source = 'MANUAL' WHERE status = 'PUBLISHED'"
    )

    # 2. copilot_sessions table
    op.create_table(
        "copilot_sessions",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("messages", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 3. copilot_proposals table
    op.create_table(
        "copilot_proposals",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("session_id", sa.CHAR(36), sa.ForeignKey("copilot_sessions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_by", sa.CHAR(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("base_version_id", sa.CHAR(36), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("ops", sa.JSON(), nullable=False),
        sa.Column("before_snapshot", sa.JSON(), nullable=True),
        sa.Column("after_snapshot", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(16), default="PENDING", nullable=False, index=True),
        sa.Column("applied_version_id", sa.CHAR(36), nullable=True),
        sa.Column("preview_results", sa.JSON(), nullable=True),
        sa.Column("warnings", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("copilot_proposals")
    op.drop_table("copilot_sessions")
    op.drop_index("ix_bpv_change_source", table_name="business_playbook_versions")
    op.drop_column("business_playbook_versions", "parent_version_id")
    op.drop_column("business_playbook_versions", "change_summary")
    op.drop_column("business_playbook_versions", "change_source")
