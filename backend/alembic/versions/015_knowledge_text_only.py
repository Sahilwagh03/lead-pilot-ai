"""Knowledge text-only storage: add content_checksum, flag placeholders, drop file_reference

Revision ID: 015_knowledge_text_only
Revises: 014_backfill_last_agent_msg
Create Date: 2026-12-10 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "015_knowledge_text_only"
down_revision: str | None = "014_backfill_last_agent_msg"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add content_checksum column
    op.add_column(
        "knowledge_sources",
        sa.Column("content_checksum", sa.String(64), nullable=True),
    )

    # 2. Backfill checksum from existing extracted_content (sha256 in SQL)
    #    PostgreSQL has encode(digest(text, 'sha256'), 'hex') via pgcrypto.
    #    Use a pure-SQL fallback that works without pgcrypto: set a placeholder
    #    and let the application fill it on next read (acceptable for existing rows).
    #    If pgcrypto is available this is better, but we keep it portable:
    op.execute(
        """
        UPDATE knowledge_sources
        SET content_checksum = 'backfill-' || id::text
        WHERE content_checksum IS NULL
        """
    )

    # 3. Create index on (organization_id, content_checksum)
    op.create_index(
        "ix_knowledge_sources_org_checksum",
        "knowledge_sources",
        ["organization_id", "content_checksum"],
    )

    # 4. Flag placeholder rows from old PDF/DOCX extraction bug
    # source_metadata is a JSON column, so cast it to jsonb before merging.
    op.execute(
        """
        UPDATE knowledge_sources
        SET extraction_status = 'FAILED',
            source_metadata = (source_metadata::jsonb || jsonb_build_object(
                'failure_reason',
                CASE
                    WHEN extracted_content LIKE '[PDF Document:%' THEN 'pypdf was not installed at import time; re-upload the file.'
                    WHEN extracted_content LIKE '[DOCX Document:%' THEN 'python-docx was not installed at import time; re-upload the file.'
                    WHEN extracted_content LIKE '[Empty or unreadable content%' THEN 'File produced no readable text; re-upload or paste manually.'
                    ELSE 'Unknown extraction failure.'
                END
            ))::json
        WHERE extracted_content LIKE '[PDF Document:%'
           OR extracted_content LIKE '[DOCX Document:%'
           OR extracted_content LIKE '[Empty or unreadable content%'
        """
    )

    # 5. Drop file_reference column (all data lives in extracted_content now)
    op.drop_column("knowledge_sources", "file_reference")


def downgrade() -> None:
    op.add_column(
        "knowledge_sources",
        sa.Column("file_reference", sa.String(512), nullable=True),
    )
    op.drop_index("ix_knowledge_sources_org_checksum", table_name="knowledge_sources")
    op.drop_column("knowledge_sources", "content_checksum")
