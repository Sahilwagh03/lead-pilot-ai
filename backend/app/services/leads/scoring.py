"""Deterministic lead scoring engine and temperature classification."""

from typing import Any

from app.models.lead import LeadTemperature
from app.models.qualification import LeadQualification
from app.schemas.ai import AIAnalysisResult


class LeadScoringEngine:
    """Calculates lead score (0-100) and assigns lead temperature."""

    DEFAULT_THRESHOLDS = {
        "hot_min_score": 70,
        "warm_min_score": 40,
        "service_points": 15,
        "budget_points": 20,
        "timeline_points": 15,
        "urgent_timeline_bonus": 20,
        "callback_points": 20,
        "explicit_intent_points": 10,
    }

    @classmethod
    def calculate_score(
        cls,
        qualification: LeadQualification | None,
        latest_analysis: AIAnalysisResult | None = None,
        custom_thresholds: dict[str, Any] | None = None,
    ) -> tuple[int, LeadTemperature, dict[str, int]]:
        """Calculate score based on accumulated qualification data and current analysis.

        Returns:
            (total_score, temperature, points_breakdown)
        """
        config = {**cls.DEFAULT_THRESHOLDS, **(custom_thresholds or {})}
        points: dict[str, int] = {}
        total = 0

        # 1. Service identified (+15)
        service = (
            qualification.interested_service
            if qualification and qualification.interested_service
            else (latest_analysis.interested_service if latest_analysis else None)
        )
        if service:
            pts = config["service_points"]
            points["service_identified"] = pts
            total += pts

        # 2. Budget provided (+20)
        has_budget = False
        if qualification and (qualification.budget_min or qualification.budget_max) or latest_analysis and (latest_analysis.budget_min or latest_analysis.budget_max):
            has_budget = True

        if has_budget:
            pts = config["budget_points"]
            points["budget_provided"] = pts
            total += pts

        # 3. Timeline provided (+15)
        timeline = (
            qualification.expected_timeline
            if qualification and qualification.expected_timeline
            else (latest_analysis.timeline if latest_analysis else None)
        )
        if timeline:
            pts = config["timeline_points"]
            points["timeline_provided"] = pts
            total += pts

            # Urgent / within 30 days bonus (+20)
            tl_lower = timeline.lower()
            if any(term in tl_lower for term in ["urgent", "immediate", "asap", "30_days", "30 days", "this month", "1 month"]):
                pts_bonus = config["urgent_timeline_bonus"]
                points["urgent_timeline"] = pts_bonus
                total += pts_bonus

        # 4. Callback requested (+20)
        callback = (
            qualification.callback_requested
            if qualification and qualification.callback_requested
            else (latest_analysis.callback_requested if latest_analysis else False)
        )
        if callback:
            pts = config["callback_points"]
            points["callback_requested"] = pts
            total += pts

        # 5. Explicit buying intent (+10)
        intent = latest_analysis.intent if latest_analysis else "medium"
        if intent.lower() == "high":
            pts = config["explicit_intent_points"]
            points["high_intent"] = pts
            total += pts

        # Cap score at 100
        total_score = min(total, 100)

        # Assign temperature
        if total_score >= config["hot_min_score"]:
            temp = LeadTemperature.HOT
        elif total_score >= config["warm_min_score"]:
            temp = LeadTemperature.WARM
        else:
            temp = LeadTemperature.COLD

        return total_score, temp, points
