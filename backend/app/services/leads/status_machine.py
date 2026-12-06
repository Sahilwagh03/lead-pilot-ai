"""Lead status transition validator protecting terminal states and governing AI handoff."""


from app.models.lead import Lead, LeadStatus
from app.schemas.ai import AIAnalysisResult

TERMINAL_STATUSES: set[LeadStatus] = {
    LeadStatus.CONVERTED,
    LeadStatus.LOST,
    LeadStatus.SPAM,
}

# Permitted state transitions for human agents and automated systems
ALLOWED_TRANSITIONS = {
    LeadStatus.NEW: {
        LeadStatus.AI_ENGAGED,
        LeadStatus.QUALIFYING,
        LeadStatus.HUMAN_HANDOFF,
        LeadStatus.SPAM,
    },
    LeadStatus.AI_ENGAGED: {
        LeadStatus.QUALIFYING,
        LeadStatus.QUALIFIED,
        LeadStatus.HUMAN_HANDOFF,
        LeadStatus.FOLLOW_UP_REQUIRED,
        LeadStatus.LOST,
        LeadStatus.SPAM,
    },
    LeadStatus.QUALIFYING: {
        LeadStatus.QUALIFIED,
        LeadStatus.HUMAN_HANDOFF,
        LeadStatus.FOLLOW_UP_REQUIRED,
        LeadStatus.LOST,
        LeadStatus.SPAM,
    },
    LeadStatus.QUALIFIED: {
        LeadStatus.HUMAN_HANDOFF,
        LeadStatus.FOLLOW_UP_REQUIRED,
        LeadStatus.CONVERTED,
        LeadStatus.LOST,
    },
    LeadStatus.FOLLOW_UP_REQUIRED: {
        LeadStatus.AI_ENGAGED,
        LeadStatus.QUALIFIED,
        LeadStatus.HUMAN_HANDOFF,
        LeadStatus.CONVERTED,
        LeadStatus.LOST,
    },
    LeadStatus.HUMAN_HANDOFF: {
        LeadStatus.AI_ENGAGED,
        LeadStatus.QUALIFIED,
        LeadStatus.FOLLOW_UP_REQUIRED,
        LeadStatus.CONVERTED,
        LeadStatus.LOST,
        LeadStatus.SPAM,
    },
    LeadStatus.CONVERTED: {
        # Only manual reactivation allowed
        LeadStatus.FOLLOW_UP_REQUIRED,
    },
    LeadStatus.LOST: {
        # Re-engagement
        LeadStatus.NEW,
        LeadStatus.AI_ENGAGED,
    },
    LeadStatus.SPAM: set(),
}


class LeadStatusMachine:
    """Enforces valid status transitions and protects terminal business states."""

    @classmethod
    def can_transition(cls, current_status: LeadStatus, new_status: LeadStatus, is_ai: bool = False) -> bool:
        if current_status == new_status:
            return True

        # AI must NEVER overwrite terminal statuses
        if is_ai and current_status in TERMINAL_STATUSES:
            return False

        # AI cannot transition a lead to CONVERTED or LOST (requires human confirmation)
        if is_ai and new_status in {LeadStatus.CONVERTED, LeadStatus.LOST}:
            return False

        allowed = ALLOWED_TRANSITIONS.get(current_status, set())
        return new_status in allowed

    @classmethod
    def evaluate_ai_status_transition(
        cls,
        lead: Lead,
        analysis: AIAnalysisResult,
    ) -> LeadStatus | None:
        """Determine if AI response warrants a status change, respecting terminal protection."""
        current = lead.current_status

        # If lead is in terminal status, AI cannot alter it
        if current in TERMINAL_STATUSES:
            return None

        # 1. Human handoff trigger
        if analysis.human_handoff_requested or analysis.callback_requested:
            if cls.can_transition(current, LeadStatus.HUMAN_HANDOFF, is_ai=True):
                return LeadStatus.HUMAN_HANDOFF

        # 2. Fully qualified trigger
        if analysis.qualification_completed:
            if cls.can_transition(current, LeadStatus.QUALIFIED, is_ai=True):
                return LeadStatus.QUALIFIED

        # 3. Partial qualification progression
        if analysis.interested_service or analysis.budget_min or analysis.timeline:
            if current in [LeadStatus.NEW, LeadStatus.AI_ENGAGED]:
                if cls.can_transition(current, LeadStatus.QUALIFYING, is_ai=True):
                    return LeadStatus.QUALIFYING

        # 4. First AI engagement
        if current == LeadStatus.NEW:
            if cls.can_transition(current, LeadStatus.AI_ENGAGED, is_ai=True):
                return LeadStatus.AI_ENGAGED

        return None
