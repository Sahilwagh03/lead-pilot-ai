"""Add knowledge_sources and knowledge_documents tables

Revision ID: 006_knowledge_sources
Revises: 005_conversation_memory
Create Date: 2026-11-22 13:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "006_knowledge_sources"
down_revision: str | None = "005_conversation_memory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. knowledge_sources table
    op.create_table(
        "knowledge_sources",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("playbook_id", sa.CHAR(36), sa.ForeignKey("business_playbooks.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("source_type", sa.String(32), default="MANUAL", index=True, nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("source_url", sa.String(1024), nullable=True),
        sa.Column("file_reference", sa.String(512), nullable=True),
        sa.Column("original_filename", sa.String(255), nullable=True),
        sa.Column("mime_type", sa.String(128), nullable=True),
        sa.Column("extraction_status", sa.String(32), default="PENDING", index=True, nullable=False),
        sa.Column("extracted_content", sa.Text(), nullable=False),
        sa.Column("source_metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 2. knowledge_documents table
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("knowledge_source_id", sa.CHAR(36), sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("category", sa.String(64), default="GENERAL", index=True, nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("is_approved", sa.Boolean(), default=False, index=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("knowledge_documents")
    op.drop_table("knowledge_sources")
