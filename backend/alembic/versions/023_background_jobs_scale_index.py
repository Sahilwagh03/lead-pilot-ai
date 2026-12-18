"""Add composite scale index on background_jobs for fast job claiming.

Revision ID: 023_background_jobs_scale_index
Revises: 022_contact_import_names
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "023_background_jobs_scale_index"
down_revision: str | None = "022_contact_import_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_background_jobs_status_next_run",
        "background_jobs",
        ["status", "next_run_time"],
    )
    bind = op.get_bind()
    if bind and bind.dialect.name == "postgresql":
        op.create_index(
            "ix_background_jobs_claimable",
            "background_jobs",
            ["next_run_time"],
            postgresql_where=sa.text("status IN ('PENDING', 'RUNNING')"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind and bind.dialect.name == "postgresql":
        op.drop_index("ix_background_jobs_claimable", table_name="background_jobs")
    op.drop_index("ix_background_jobs_status_next_run", table_name="background_jobs")
