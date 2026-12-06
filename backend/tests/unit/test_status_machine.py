"""Unit tests for status transition machine and terminal status protections."""

import uuid

from app.models.lead import Lead, LeadStatus, LeadTemperature
from app.schemas.ai import AIAnalysisResult
from app.services.leads.status_machine import LeadStatusMachine


def test_ai_cannot_overwrite_terminal_statuses():
    # If lead is already CONVERTED, AI cannot alter it
    lead = Lead(
        id=uuid.uuid4(),
        whatsapp_phone="919876543210",
        current_status=LeadStatus.CONVERTED,
        temperature=LeadTemperature.HOT,
    )
    analysis = AIAnalysisResult(
        reply="Hello",
        qualification_completed=True,
        human_handoff_requested=True,
    )
    transition = LeadStatusMachine.evaluate_ai_status_transition(lead, analysis)
    assert transition is None


def test_ai_cannot_transition_to_converted():
    assert LeadStatusMachine.can_transition(LeadStatus.QUALIFIED, LeadStatus.CONVERTED, is_ai=True) is False
    assert LeadStatusMachine.can_transition(LeadStatus.QUALIFIED, LeadStatus.CONVERTED, is_ai=False) is True


def test_ai_transitions_to_human_handoff_on_request():
    lead = Lead(
        id=uuid.uuid4(),
        whatsapp_phone="919876543210",
        current_status=LeadStatus.AI_ENGAGED,
        temperature=LeadTemperature.WARM,
    )
    analysis = AIAnalysisResult(
        reply="Connecting you with an agent",
        human_handoff_requested=True,
    )
    transition = LeadStatusMachine.evaluate_ai_status_transition(lead, analysis)
    assert transition == LeadStatus.HUMAN_HANDOFF
