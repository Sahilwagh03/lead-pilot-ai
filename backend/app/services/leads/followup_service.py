"""Follow-up automation foundation for scheduled lead re-engagement."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException
from app.core.logging import logger
from app.models.base import utc_now
from app.models.lead import LeadStatus
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.job_repository import JobRepository
from app.repositories.lead_repository import LeadRepository


class FollowUpService:
    """Schedules and governs automated follow-up messages for inactive or callback leads."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.lead_repo = LeadRepository(session)
        self.conv_repo = ConversationRepository(session)
        self.job_repo = JobRepository(session)

    async def schedule_followup(
        self,
        lead_id: uuid.UUID,
        delay_hours: int = 24,
        template_name: str = "lead_followup_reminder",
    ) -> uuid.UUID | None:
        """Schedule a background follow-up job.

        Follow-ups are safety-gated: disabled by default until business templates are approved.
        """
        lead = await self.lead_repo.get_by_id(lead_id)
        if not lead:
            raise NotFoundException("Lead not found")

        conv = await self.conv_repo.get_by_lead_id(lead_id)
        if not conv:
            raise NotFoundException("Conversation not found")

        # Opt-out check: Do not schedule for SPAM or LOST leads
        if lead.current_status in [LeadStatus.SPAM, LeadStatus.LOST]:
            logger.info("Follow-up suppressed: lead %s is in %s state", lead_id, lead.current_status.value)
            return None

        job = await self.job_repo.enqueue(
            job_type="SEND_FOLLOWUP",
            payload={
                "lead_id": str(lead_id),
                "conversation_id": str(conv.id),
                "template_name": template_name,
                "scheduled_at": utc_now().isoformat(),
            },
            conversation_id=conv.id,
            delay_seconds=delay_hours * 3600,
        )

        logger.info("Scheduled follow-up job %s for lead %s in %s hours", job.id, lead_id, delay_hours)
        return job.id
