"""Name imported contact lists so they can be picked as a broadcast audience.

Revision ID: 022_contact_import_names
Revises: 021_knowledge_entries_org
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "022_contact_import_names"
down_revision: str | None = "021_knowledge_entries_org"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("contact_imports", sa.Column("name", sa.String(120), nullable=True))


def downgrade() -> None:
    op.drop_column("contact_imports", "name")
