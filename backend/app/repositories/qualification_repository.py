"""Lead qualification repository for progressive customer requirements storage."""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import utc_now
from app.models.qualification import LeadQualification
from app.repositories.base import BaseRepository


class QualificationRepository(BaseRepository[LeadQualification]):
    def __init__(self, session: AsyncSession):
        super().__init__(LeadQualification, session)

    async def get_by_lead_id(self, lead_id: uuid.UUID) -> LeadQualification | None:
        query = select(LeadQualification).where(LeadQualification.lead_id == lead_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def upsert_qualification(
        self,
        lead_id: uuid.UUID,
        interested_service: str | None = None,
        budget_min: Decimal | None = None,
        budget_max: Decimal | None = None,
        currency: str = "INR",
        expected_timeline: str | None = None,
        location: str | None = None,
        requirements: str | None = None,
        callback_requested: bool | None = None,
        preferred_callback_time: str | None = None,
        qualification_completed: bool | None = None,
        confidence_score: float | None = None,
    ) -> LeadQualification:
        """Progressively merge customer qualification data without overwriting existing data with nulls."""
        qual = await self.get_by_lead_id(lead_id)

        if not qual:
            qual = LeadQualification(
                lead_id=lead_id,
                interested_service=interested_service,
                budget_min=budget_min,
                budget_max=budget_max,
                currency=currency,
                expected_timeline=expected_timeline,
                location=location,
                requirements=requirements,
                callback_requested=callback_requested or False,
                preferred_callback_time=preferred_callback_time,
                qualification_completed=qualification_completed or False,
                confidence_score=confidence_score,
                last_analyzed_at=utc_now(),
            )
            self.session.add(qual)
        else:
            if interested_service is not None:
                qual.interested_service = interested_service
            if budget_min is not None:
                qual.budget_min = budget_min
            if budget_max is not None:
                qual.budget_max = budget_max
            if expected_timeline is not None:
                qual.expected_timeline = expected_timeline
            if location is not None:
                qual.location = location
            if requirements is not None:
                qual.requirements = requirements
            if callback_requested is not None:
                qual.callback_requested = callback_requested
            if preferred_callback_time is not None:
                qual.preferred_callback_time = preferred_callback_time
            if qualification_completed is not None:
                qual.qualification_completed = qualification_completed
            if confidence_score is not None:
                qual.confidence_score = confidence_score
            qual.last_analyzed_at = utc_now()

        await self.session.flush()
        return qual
