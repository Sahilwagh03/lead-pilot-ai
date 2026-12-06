"""Unit tests for deterministic lead scoring and temperature assignment."""

from decimal import Decimal

from app.models.lead import LeadTemperature
from app.schemas.ai import AIAnalysisResult
from app.services.leads.scoring import LeadScoringEngine


def test_lead_scoring_empty():
    score, temp, breakdown = LeadScoringEngine.calculate_score(qualification=None, latest_analysis=None)
    assert score == 0
    assert temp == LeadTemperature.COLD
    assert breakdown == {}


def test_lead_scoring_progressive():
    # 1. Just service identified (+15)
    analysis1 = AIAnalysisResult(
        reply="Hello!",
        interested_service="Website Development",
        intent="medium",
    )
    score1, temp1, _ = LeadScoringEngine.calculate_score(qualification=None, latest_analysis=analysis1)
    assert score1 == 15
    assert temp1 == LeadTemperature.COLD

    # 2. Add budget (+20) + timeline (+15) -> total 50 -> WARM
    analysis2 = AIAnalysisResult(
        reply="Sure!",
        interested_service="Website Development",
        budget_min=Decimal(50000),
        timeline="within 2 months",
        intent="medium",
    )
    score2, temp2, _ = LeadScoringEngine.calculate_score(qualification=None, latest_analysis=analysis2)
    assert score2 == 50  # 15 + 20 + 15
    assert temp2 == LeadTemperature.WARM

    # 3. Urgent timeline (+20 bonus) + callback requested (+20) + high intent (+10) -> total 100 -> HOT
    analysis3 = AIAnalysisResult(
        reply="Connecting you!",
        interested_service="Website Development",
        budget_min=Decimal(50000),
        timeline="urgent within 30 days",
        callback_requested=True,
        intent="high",
    )
    score3, temp3, _ = LeadScoringEngine.calculate_score(qualification=None, latest_analysis=analysis3)
    # 15 (service) + 20 (budget) + 15 (timeline) + 20 (urgent) + 20 (callback) + 10 (intent) = 100
    assert score3 == 100
    assert temp3 == LeadTemperature.HOT
