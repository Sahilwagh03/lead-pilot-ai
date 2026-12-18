"""Lead repository handling lead creation, lookups and lifecycle persistence."""

import uuid
from collections.abc import Sequence

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import (
    Lead,
    LeadSource,
    LeadStatus,
    LeadStatusHistory,
    LeadTemperature,
)
from app.models.base import utc_now
from app.repositories.base import BaseRepository
from app.services.messaging.phone import digits_only


class LeadRepository(BaseRepository[Lead]):
    def __init__(self, session: AsyncSession):
        super().__init__(Lead, session)

    @staticmethod
    def _scope(query, organization_id: uuid.UUID | None):
        """Phones/IGSIDs are unique per workspace. Legacy rows without an org are adopted by the caller."""
        if organization_id is None:
            return query
        return query.where(
            or_(Lead.organization_id == organization_id, Lead.organization_id.is_(None))
        ).order_by(Lead.organization_id.is_(None))

    async def get_by_phone(self, phone: str, organization_id: uuid.UUID | None = None) -> Lead | None:
        query = self._scope(select(Lead).where(Lead.whatsapp_phone == digits_only(phone)), organization_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def get_by_instagram_user_id(
        self, ig_user_id: str, organization_id: uuid.UUID | None = None
    ) -> Lead | None:
        query = self._scope(select(Lead).where(Lead.instagram_user_id == ig_user_id.strip()), organization_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def create_or_get_instagram_lead(
        self,
        instagram_user_id: str,
        username: str | None = None,
        name: str | None = None,
        organization_id: uuid.UUID | None = None,
    ) -> tuple[Lead, bool]:
        """Find existing lead by Instagram user ID (IGSID) in the workspace or create a new lead record."""
        ig_id = instagram_user_id.strip()
        lead = await self.get_by_instagram_user_id(ig_id, organization_id)
        if lead:
            if lead.organization_id is None and organization_id is not None:
                lead.organization_id = organization_id
            if username and not lead.instagram_username:
                lead.instagram_username = username
            if name and not lead.name:
                lead.name = name
            await self.session.flush()
            return lead, False

        display_name = name or (f"@{username}" if username else f"IG {ig_id[-6:]}")
        new_lead = Lead(
            organization_id=organization_id,
            consent_source="INBOUND_MESSAGE",
            consent_at=utc_now(),
            instagram_user_id=ig_id,
            instagram_username=username,
            name=display_name,
            source=LeadSource.INSTAGRAM_DM,
            current_status=LeadStatus.NEW,
            temperature=LeadTemperature.UNCLASSIFIED,
            lead_score=0,
        )
        self.session.add(new_lead)
        await self.session.flush()
        return new_lead, True

    async def create_or_get_lead(
        self,
        phone: str,
        name: str | None = None,
        source: LeadSource = LeadSource.ORGANIC_WHATSAPP,
        contact_id: str | None = None,
        organization_id: uuid.UUID | None = None,
    ) -> tuple[Lead, bool]:
        """Find existing lead by phone in the workspace or create a new lead record."""
        normalized_phone = digits_only(phone)
        lead = await self.get_by_phone(normalized_phone, organization_id)

        if lead:
            if lead.organization_id is None and organization_id is not None:
                lead.organization_id = organization_id
            # Update name if previously empty
            if not lead.name and name:
                lead.name = name
            if not lead.whatsapp_contact_id and contact_id:
                lead.whatsapp_contact_id = contact_id
            await self.session.flush()
            return lead, False

        # Create new lead
        new_lead = Lead(
            organization_id=organization_id,
            consent_source="INBOUND_MESSAGE",
            consent_at=utc_now(),
            whatsapp_phone=normalized_phone,
            whatsapp_contact_id=contact_id,
            name=name,
            source=source,
            current_status=LeadStatus.NEW,
            temperature=LeadTemperature.UNCLASSIFIED,
            lead_score=0,
        )
        self.session.add(new_lead)
        await self.session.flush()

        # Record initial status in history
        history = LeadStatusHistory(
            lead_id=new_lead.id,
            previous_status="NONE",
            new_status=LeadStatus.NEW.value,
            changed_by="SYSTEM",
            change_reason="Lead created via incoming WhatsApp message",
        )
        self.session.add(history)
        await self.session.flush()

        return new_lead, True

    async def update_status(
        self,
        lead: Lead,
        new_status: LeadStatus,
        changed_by: str,
        reason: str | None = None,
    ) -> None:
        """Update lead status and persist audit trail in lead_status_history."""
        if lead.current_status == new_status:
            return

        prev_status_val = lead.current_status.value
        lead.current_status = new_status
        await self.session.flush()

        history = LeadStatusHistory(
            lead_id=lead.id,
            previous_status=prev_status_val,
            new_status=new_status.value,
            changed_by=changed_by,
            change_reason=reason,
        )
        self.session.add(history)
        await self.session.flush()
        try:
            from app.services.automations.engine import on_status_changed

            async with self.session.begin_nested():
                await on_status_changed(self.session, lead, new_status.value)
        except Exception as exc:  # follow-ups must never break a status change
            from app.core.logging import logger

            logger.warning("Automation status hook failed for lead %s: %s", lead.id, exc)

        await self._emit_status_notification(lead, prev_status_val, new_status)

    async def _emit_status_notification(
        self,
        lead: Lead,
        prev_status_val: str,
        new_status: LeadStatus,
    ) -> None:
        """Emit notification for key lead status transitions without failing the caller."""
        if not lead.organization_id:
            return
        try:
            from app.models.notification import NotificationPriority, NotificationType
            from app.services.notifications import NotificationService

            lead_label = lead.name or lead.whatsapp_phone or lead.instagram_username or "Lead"
            recipients = [lead.assigned_agent_id] if lead.assigned_agent_id else None

            if new_status == LeadStatus.HUMAN_HANDOFF:
                notif_type = NotificationType.HUMAN_HANDOFF
                priority = NotificationPriority.URGENT
                title = "Human Handoff Requested"
                body = f"{lead_label} requires human attention."
                action_url = f"/dashboard/inbox?leadId={lead.id}"
                dedup_key = f"handoff-{lead.id}"
            elif new_status == LeadStatus.QUALIFIED:
                notif_type = NotificationType.LEAD_QUALIFIED
                priority = NotificationPriority.HIGH
                title = "Lead Qualified"
                body = f"{lead_label} is now qualified."
                action_url = f"/dashboard/leads?leadId={lead.id}"
                dedup_key = f"qualified-{lead.id}"
            elif new_status in {
                LeadStatus.CONVERTED,
                LeadStatus.LOST,
                LeadStatus.FOLLOW_UP_REQUIRED,
            }:
                notif_type = NotificationType.LEAD_STATUS_CHANGED
                priority = NotificationPriority.NORMAL
                title = f"Lead {new_status.value.replace('_', ' ').title()}"
                body = f"{lead_label} moved from {prev_status_val} to {new_status.value}."
                action_url = f"/dashboard/leads?leadId={lead.id}"
                dedup_key = f"status-{lead.id}-{new_status.value}"
            else:
                return

            async with self.session.begin_nested():
                await NotificationService.emit(
                    self.session,
                    organization_id=lead.organization_id,
                    type=notif_type,
                    priority=priority,
                    title=title,
                    body=body,
                    recipient_user_ids=recipients,
                    entity_type="lead",
                    entity_id=str(lead.id),
                    action_url=action_url,
                    dedup_key=dedup_key,
                    dedup_window_seconds=60,
                    metadata={
                        "lead_id": str(lead.id),
                        "previous_status": prev_status_val,
                        "new_status": new_status.value,
                    },
                )
        except Exception as exc:
            from app.core.logging import logger

            logger.warning("Status notification hook failed for lead %s: %s", lead.id, exc)

    async def list_leads_filtered(
        self,
        status: str | None = None,
        temperature: str | None = None,
        assigned_agent_id: uuid.UUID | None = None,
        search: str | None = None,
        organization_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[Sequence[Lead], int]:
        """Filter leads with search, status, temperature and pagination."""
        query = select(Lead)

        if organization_id:
            query = query.where(Lead.organization_id == organization_id)
        if status:
            query = query.where(Lead.current_status == status)
        if temperature:
            query = query.where(Lead.temperature == temperature)
        if assigned_agent_id:
            query = query.where(Lead.assigned_agent_id == assigned_agent_id)
        if search:
            # Accept "+91…" for phones and "@handle" for Instagram usernames.
            # autoescape: "_" and "%" in usernames are literal, not LIKE wildcards.
            term = search.strip().lstrip("@+")
            query = query.where(
                Lead.name.icontains(term, autoescape=True)
                | Lead.whatsapp_phone.icontains(term, autoescape=True)
                | Lead.instagram_username.icontains(term, autoescape=True)
            )

        # Count total matching
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Sort by latest activity
        query = query.order_by(desc(Lead.last_contact_at)).limit(limit).offset(offset)
        result = await self.session.execute(query)
        leads = result.scalars().all()

        return leads, total
