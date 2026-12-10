"""Contact imports (Excel/CSV/documents/links with AI mapping).

Revision ID: 018_contact_imports
Revises: 017_messaging_foundations
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "018_contact_imports"
down_revision: str | None = "017_messaging_foundations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ID = sa.CHAR(36)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "contact_imports",
        sa.Column("id", ID, primary_key=True),
        sa.Column("organization_id", ID, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("source_type", sa.String(8), nullable=False),
        sa.Column("file_name", sa.String(255)),
        sa.Column("source_url", sa.Text()),
        sa.Column("file_kind", sa.String(8), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, index=True),
        sa.Column("headers", sa.JSON(), nullable=False),
        sa.Column("source_text", sa.Text()),
        sa.Column("column_mapping", sa.JSON(), nullable=False),
        sa.Column("ai_suggestions", sa.JSON()),
        sa.Column("default_country_code", sa.String(4), nullable=False, server_default="91"),
        sa.Column("duplicate_policy", sa.String(24), nullable=False, server_default="UPDATE_EMPTY_FIELDS"),
        sa.Column("tags_to_apply", sa.JSON(), nullable=False),
        sa.Column("temperature", sa.String(16)),
        sa.Column("consent_confirmed_by", ID),
        sa.Column("consent_confirmed_at", TS),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default="0") for c in (
            "total_rows", "valid_rows", "invalid_rows", "duplicate_rows", "existing_rows", "created_count", "updated_count")],
        sa.Column("import_tag_id", ID),
        sa.Column("error", sa.Text()),
        sa.Column("created_by", ID),
        sa.Column("completed_at", TS),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "contact_import_rows",
        sa.Column("id", ID, primary_key=True),
        sa.Column("import_id", ID, sa.ForeignKey("contact_imports.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("raw", sa.JSON(), nullable=False),
        sa.Column("normalized", sa.JSON()),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("errors", sa.JSON()),
        sa.Column("lead_id", ID),
    )
    op.add_column("leads", sa.Column("import_id", ID, nullable=True))
    op.create_index("ix_leads_import_id", "leads", ["import_id"])


def downgrade() -> None:
    op.drop_index("ix_leads_import_id", table_name="leads")
    op.drop_column("leads", "import_id")
    op.drop_table("contact_import_rows")
    op.drop_table("contact_imports")
