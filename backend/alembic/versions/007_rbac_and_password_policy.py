"""Add RBAC (permissions, roles, role_permissions) and user must_change_password

Revision ID: 007_rbac_and_password_policy
Revises: 006_knowledge_sources
Create Date: 2026-12-05 10:25:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "007_rbac_and_password_policy"
down_revision: str | None = "006_knowledge_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add must_change_password to users
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    # 2. permissions table
    op.create_table(
        "permissions",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("code", sa.String(100), nullable=False, unique=True, index=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(50), nullable=False, server_default="GENERAL", index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # 3. roles table (per-organization roles)
    op.create_table(
        "roles",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("organization_id", sa.CHAR(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False, index=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "slug", name="uq_org_role_slug"),
    )

    # 4. role_permissions table
    op.create_table(
        "role_permissions",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("role_id", sa.CHAR(36), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("permission_id", sa.CHAR(36), sa.ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),
    )

    # 5. Add custom_role_id to organization_users
    op.add_column(
        "organization_users",
        sa.Column("custom_role_id", sa.CHAR(36), nullable=True),
    )
    op.create_index("ix_organization_users_custom_role_id", "organization_users", ["custom_role_id"])
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.create_foreign_key(
            "fk_organization_users_custom_role_id",
            "organization_users",
            "roles",
            ["custom_role_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("fk_organization_users_custom_role_id", "organization_users", type_="foreignkey")
    op.drop_index("ix_organization_users_custom_role_id", table_name="organization_users")
    op.drop_column("organization_users", "custom_role_id")
    op.drop_table("role_permissions")
    op.drop_table("roles")
    op.drop_table("permissions")
    op.drop_column("users", "must_change_password")
