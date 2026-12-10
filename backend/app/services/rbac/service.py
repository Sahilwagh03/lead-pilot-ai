"""RBAC Service for seeding permissions, managing org roles, and resolving user permissions."""

import re
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import OrganizationRole, OrganizationUser
from app.models.rbac import Permission, Role, RolePermission
from app.models.user import User, UserRole

DEFAULT_PERMISSIONS = [
    ("leads:read", "View Leads", "View leads pipeline and qualification details", "LEADS"),
    ("leads:write", "Manage Leads", "Update lead status, temperature, and assignments", "LEADS"),
    ("inbox:read", "View Inbox", "Read live WhatsApp conversations and messages", "INBOX"),
    ("inbox:reply", "Reply & Handoff", "Send manual replies and pause/resume AI", "INBOX"),
    ("playbook:read", "View Playbook", "Read business playbook and test-chat sandbox", "PLAYBOOK"),
    ("playbook:write", "Edit Playbook", "Edit draft playbook and import knowledge", "PLAYBOOK"),
    ("playbook:publish", "Publish Playbook", "Publish playbook live or roll back versions", "PLAYBOOK"),
    ("team:read", "View Team", "View organization members and roles", "TEAM"),
    ("team:write", "Manage Team", "Add, update, or remove organization members", "TEAM"),
    ("roles:manage", "Manage Roles", "Create, edit, and delete custom roles & permissions", "TEAM"),
    ("channels:manage", "Manage Channels", "Connect and configure WhatsApp Cloud channels", "CHANNELS"),
    ("analytics:read", "View Analytics", "View dashboard KPIs and AI usage telemetry", "ANALYTICS"),
    ("campaigns:read", "View Campaigns", "View broadcast campaigns and their results", "CAMPAIGNS"),
    ("campaigns:write", "Edit Campaigns", "Create and edit campaign drafts, media and test sends", "CAMPAIGNS"),
    ("campaigns:send", "Launch Campaigns", "Launch, schedule, pause and cancel broadcast campaigns", "CAMPAIGNS"),
    ("automations:read", "View Automations", "View follow-up sequences and enrollments", "CAMPAIGNS"),
    ("automations:write", "Manage Automations", "Create, edit and activate follow-up sequences", "CAMPAIGNS"),
    ("leads:import", "Import Leads", "Import customer lists from Excel, CSV, documents or links", "LEADS"),
]

DEFAULT_ROLE_TEMPLATES: dict[str, tuple[str, list[str]]] = {
    "owner": (
        "Full organization control including billing, channels, roles, and team",
        [p[0] for p in DEFAULT_PERMISSIONS],
    ),
    "admin": (
        "Manage team members, roles, channels, and publish AI playbooks",
        [
            "leads:read", "leads:write", "inbox:read", "inbox:reply",
            "playbook:read", "playbook:write", "playbook:publish",
            "team:read", "team:write", "roles:manage", "channels:manage", "analytics:read",
            "campaigns:read", "campaigns:write", "campaigns:send",
            "automations:read", "automations:write", "leads:import",
        ],
    ),
    "manager": (
        "Edit playbook drafts, manage leads, and oversee inbox",
        [
            "leads:read", "leads:write", "inbox:read", "inbox:reply",
            "playbook:read", "playbook:write", "team:read", "analytics:read",
            "campaigns:read", "campaigns:write", "automations:read", "automations:write", "leads:import",
        ],
    ),
    "agent": (
        "Handle live WhatsApp inbox and qualify assigned leads",
        ["leads:read", "leads:write", "inbox:read", "inbox:reply", "playbook:read", "campaigns:read", "automations:read"],
    ),
}


class RBACService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def ensure_permissions_seeded(self) -> dict[str, Permission]:
        """Ensure all default permissions exist in DB and return {code: Permission}."""
        existing = (
            await self.session.execute(
                select(Permission).where(Permission.organization_id.is_(None))
            )
        ).scalars().all()
        by_code = {p.code: p for p in existing}

        added = False
        for code, name, desc, cat in DEFAULT_PERMISSIONS:
            if code not in by_code:
                perm = Permission(code=code, name=name, description=desc, category=cat)
                self.session.add(perm)
                by_code[code] = perm
                added = True

        if added:
            await self.session.flush()
        return by_code

    async def seed_default_roles_for_org(self, organization_id: uuid.UUID) -> dict[str, Role]:
        """Ensure default system roles (Owner, Admin, Manager, Agent) exist for an organization."""
        perms_by_code = await self.ensure_permissions_seeded()
        existing_roles = (
            await self.session.execute(
                select(Role)
                .options(selectinload(Role.permission_links).selectinload(RolePermission.permission))
                .where(Role.organization_id == organization_id)
            )
        ).scalars().all()
        by_slug = {r.slug: r for r in existing_roles}

        created_any = False
        for slug, (desc, perm_codes) in DEFAULT_ROLE_TEMPLATES.items():
            if slug in by_slug:
                continue
            role = Role(
                organization_id=organization_id,
                name=slug.capitalize(),
                slug=slug,
                description=desc,
                is_system=True,
            )
            self.session.add(role)
            await self.session.flush()
            for code in perm_codes:
                perm = perms_by_code.get(code)
                if perm:
                    self.session.add(RolePermission(role_id=role.id, permission_id=perm.id))
            by_slug[slug] = role
            created_any = True

        if created_any:
            await self.session.flush()
        return by_slug

    @staticmethod
    def slugify(name: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "custom-role"

    async def set_role_permissions(self, role_id: uuid.UUID, permission_ids: list[uuid.UUID]) -> None:
        """Replace all permissions assigned to a role."""
        await self.session.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
        for pid in set(permission_ids):
            self.session.add(RolePermission(role_id=role_id, permission_id=pid))
        await self.session.flush()

    async def get_role_with_permissions(self, role_id: uuid.UUID) -> Role | None:
        stmt = (
            select(Role)
            .options(selectinload(Role.permission_links).selectinload(RolePermission.permission))
            .where(Role.id == role_id)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_user_permissions(self, organization_id: uuid.UUID, user: User) -> list[str]:
        """Resolve effective permission codes for a user within an organization."""
        if user.role == UserRole.ADMIN:
            return [p[0] for p in DEFAULT_PERMISSIONS]

        stmt = (
            select(OrganizationUser)
            .options(
                selectinload(OrganizationUser.custom_role)
                .selectinload(Role.permission_links)
                .selectinload(RolePermission.permission)
            )
            .where(
                OrganizationUser.organization_id == organization_id,
                OrganizationUser.user_id == user.id,
            )
        )
        membership = (await self.session.execute(stmt)).scalar_one_or_none()
        if not membership:
            return []

        if membership.custom_role:
            return [
                link.permission.code
                for link in membership.custom_role.permission_links
                if link.permission
            ]

        template = DEFAULT_ROLE_TEMPLATES.get(membership.role.value.lower())
        return list(template[1]) if template else []
