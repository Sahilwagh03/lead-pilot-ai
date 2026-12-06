"""Repository for multi-tenant Organization, OrganizationUser and WhatsAppChannel entities."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import (
    ChannelProvider,
    Organization,
    OrganizationRole,
    OrganizationStatus,
    OrganizationUser,
    WhatsAppChannel,
)


class OrganizationRepository:
    """Data access layer for multi-tenant organizations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_organization(
        self,
        name: str,
        slug: str,
        industry: str | None = None,
        description: str | None = None,
        website: str | None = None,
        timezone: str = "Asia/Kolkata",
        default_language: str = "en",
        status: OrganizationStatus = OrganizationStatus.ACTIVE,
    ) -> Organization:
        """Create a new organization."""
        org = Organization(
            name=name,
            slug=slug.lower().strip(),
            industry=industry,
            description=description,
            website=website,
            timezone=timezone,
            default_language=default_language,
            status=status,
        )
        self.session.add(org)
        await self.session.flush()
        return org

    async def get_by_id(self, org_id: uuid.UUID) -> Organization | None:
        """Fetch organization by primary key."""
        stmt = select(Organization).where(Organization.id == org_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Organization | None:
        """Fetch organization by unique slug."""
        stmt = select(Organization).where(Organization.slug == slug.lower().strip())
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_all(self, limit: int = 50, offset: int = 0) -> Sequence[Organization]:
        """List all organizations (superadmin view)."""
        stmt = select(Organization).order_by(Organization.created_at.desc()).limit(limit).offset(offset)
        res = await self.session.execute(stmt)
        return res.scalars().all()

    async def list_for_user(self, user_id: uuid.UUID) -> Sequence[Organization]:
        """List organizations where the user is an active member."""
        stmt = (
            select(Organization)
            .join(OrganizationUser, OrganizationUser.organization_id == Organization.id)
            .where(OrganizationUser.user_id == user_id)
            .order_by(Organization.created_at.desc())
        )
        res = await self.session.execute(stmt)
        return res.scalars().all()

    async def add_user_to_org(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        role: OrganizationRole = OrganizationRole.AGENT,
        custom_role_id: uuid.UUID | None = None,
    ) -> OrganizationUser:
        """Link a user to an organization with a role."""
        org_user = OrganizationUser(
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            custom_role_id=custom_role_id,
        )
        self.session.add(org_user)
        await self.session.flush()
        return org_user

    async def get_user_role(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> OrganizationRole | None:
        """Return the user's role in the organization, or None if not a member."""
        stmt = select(OrganizationUser.role).where(
            OrganizationUser.organization_id == organization_id,
            OrganizationUser.user_id == user_id,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_members(self, organization_id: uuid.UUID) -> Sequence[OrganizationUser]:
        """List all members of an organization with their User accounts."""
        stmt = (
            select(OrganizationUser)
            .options(
                selectinload(OrganizationUser.user),
                selectinload(OrganizationUser.custom_role),
            )
            .where(OrganizationUser.organization_id == organization_id)
            .order_by(OrganizationUser.created_at.asc())
        )
        res = await self.session.execute(stmt)
        return res.scalars().all()

    async def get_member(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> OrganizationUser | None:
        """Fetch a specific OrganizationUser membership."""
        stmt = (
            select(OrganizationUser)
            .options(
                selectinload(OrganizationUser.user),
                selectinload(OrganizationUser.custom_role),
            )
            .where(
                OrganizationUser.organization_id == organization_id,
                OrganizationUser.user_id == user_id,
            )
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def remove_member(self, org_user: OrganizationUser) -> None:
        """Remove a user's membership from an organization."""
        await self.session.delete(org_user)
        await self.session.flush()

    async def create_channel(
        self,
        organization_id: uuid.UUID,
        phone_number_id: str,
        provider: ChannelProvider = ChannelProvider.META_CLOUD,
        waba_id: str | None = None,
        display_phone_number: str | None = None,
    ) -> WhatsAppChannel:
        """Create a WhatsApp channel binding for an organization."""
        channel = WhatsAppChannel(
            organization_id=organization_id,
            phone_number_id=phone_number_id.strip(),
            provider=provider,
            waba_id=waba_id.strip() if waba_id else None,
            display_phone_number=display_phone_number.strip() if display_phone_number else None,
            status="ACTIVE",
        )
        self.session.add(channel)
        await self.session.flush()
        return channel

    async def get_channel_by_phone_number_id(self, phone_number_id: str) -> WhatsAppChannel | None:
        """Find the WhatsApp channel and associated organization by Meta Phone Number ID."""
        stmt = (
            select(WhatsAppChannel)
            .options(selectinload(WhatsAppChannel.organization))
            .where(WhatsAppChannel.phone_number_id == phone_number_id.strip())
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_channels(self, organization_id: uuid.UUID) -> Sequence[WhatsAppChannel]:
        """List channels registered to an organization."""
        stmt = select(WhatsAppChannel).where(WhatsAppChannel.organization_id == organization_id)
        res = await self.session.execute(stmt)
        return res.scalars().all()
