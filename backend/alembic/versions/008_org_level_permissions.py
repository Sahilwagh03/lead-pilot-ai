"""Scope custom permissions per organization

Revision ID: 008_org_level_permissions
Revises: 007_rbac_and_password_policy
Create Date: 2026-12-05 10:36:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "008_org_level_permissions"
down_revision: str | None = "007_rbac_and_password_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "permissions",
        sa.Column("organization_id", sa.CHAR(36), nullable=True),
    )
    op.create_index("ix_permissions_organization_id", "permissions", ["organization_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.create_foreign_key(
            "fk_permissions_organization_id",
            "permissions",
            "organizations",
            ["organization_id"],
            ["id"],
            ondelete="CASCADE",
        )
        # Drop old global unique index on permissions.code if present, replace with per-org unique
        op.execute("DROP INDEX IF EXISTS ix_permissions_code")
        op.create_index("ix_permissions_code", "permissions", ["code"], unique=False)
        op.create_unique_constraint("uq_org_permission_code", "permissions", ["organization_id", "code"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("uq_org_permission_code", "permissions", type_="unique")
        op.drop_constraint("fk_permissions_organization_id", "permissions", type_="foreignkey")
    op.drop_index("ix_permissions_organization_id", table_name="permissions")
    op.drop_column("permissions", "organization_id")
