"""Scope knowledge_entries to organizations.

Knowledge entries were created before multi-tenancy and had no organization_id,
so every workspace read the same rows. Existing rows are assigned to the
default organization they were seeded for.

Revision ID: 021_knowledge_entries_org
Revises: 020_automation_sequences
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "021_knowledge_entries_org"
down_revision: str | None = "020_automation_sequences"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_ORG_ID = "00000000-0000-0000-0000-000000000001"


def upgrade() -> None:
    with op.batch_alter_table("knowledge_entries") as batch:
        batch.add_column(sa.Column("organization_id", sa.CHAR(36), nullable=True))
        batch.create_foreign_key(
            "fk_knowledge_entries_organization_id",
            "organizations",
            ["organization_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_index("ix_knowledge_entries_organization_id", ["organization_id"])

    op.execute(
        sa.text(
            "UPDATE knowledge_entries SET organization_id = :org "
            "WHERE organization_id IS NULL "
            "AND EXISTS (SELECT 1 FROM organizations WHERE id = :org)"
        ).bindparams(org=DEFAULT_ORG_ID)
    )


def downgrade() -> None:
    with op.batch_alter_table("knowledge_entries") as batch:
        batch.drop_index("ix_knowledge_entries_organization_id")
        batch.drop_constraint("fk_knowledge_entries_organization_id", type_="foreignkey")
        batch.drop_column("organization_id")
