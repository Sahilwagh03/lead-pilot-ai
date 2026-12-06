"""Lead qualification orchestration service."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import Lead, LeadStatus, LeadTemperature
from app.models.qualification import LeadQualification
from app.repositories.lead_repository import LeadRepository
from app.repositories.qualification_repository import QualificationRepository
from app.schemas.ai import AIAnalysisResult
from app.services.leads.scoring import LeadScoringEngine
from app.services.leads.status_machine import LeadStatusMachine
from app.services.leads.tag_service import LeadTagService


class QualificationOrchestrator:
    """Orchestrates qualification update, scoring, temperature and tagging."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.lead_repo = LeadRepository(session)
        self.qual_repo = QualificationRepository(session)
        self.tag_service = LeadTagService(session)

    async def process_ai_analysis(
        self,
        lead: Lead,
        analysis: AIAnalysisResult,
    ) -> tuple[LeadQualification, int, LeadTemperature, LeadStatus | None]:
        """Apply AI analysis to lead: qualification update, scoring, temperature, tagging, and status transition."""
        # 1. Update qualification record
        qual = await self.qual_repo.upsert_qualification(
            lead_id=lead.id,
            interested_service=analysis.interested_service,
            budget_min=analysis.budget_min,
            budget_max=analysis.budget_max,
            expected_timeline=analysis.timeline,
            location=analysis.location,
            requirements=analysis.requirements,
            callback_requested=analysis.callback_requested,
            preferred_callback_time=analysis.preferred_callback_time,
            qualification_completed=analysis.qualification_completed,
            confidence_score=analysis.confidence,
        )

        # 2. Calculate deterministic score and temperature
        score, temperature, _ = LeadScoringEngine.calculate_score(
            qualification=qual,
            latest_analysis=analysis,
        )
        lead.lead_score = score
        lead.temperature = temperature

        # 3. Apply tags
        await self.tag_service.apply_ai_suggested_tags(lead.id, analysis)

        # 4. Evaluate status transition
        new_status = LeadStatusMachine.evaluate_ai_status_transition(lead, analysis)
        if new_status and new_status != lead.current_status:
            await self.lead_repo.update_status(
                lead=lead,
                new_status=new_status,
                changed_by="AI",
                reason=analysis.conversation_summary or "AI conversation classification",
            )

        await self.session.flush()
        return qual, score, temperature, new_status
