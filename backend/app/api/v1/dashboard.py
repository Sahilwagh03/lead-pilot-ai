"""Dashboard Analytics API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import require_authenticated, resolve_org_scope
from app.models.user import User
from app.schemas.dashboard import (
    AgentPerformanceResponse,
    AIUsageMetricsResponse,
    ConversionMetricsResponse,
    DashboardOverviewResponse,
    LeadSourceBreakdownResponse,
    LeadStatusBreakdownResponse,
    LeadTemperatureBreakdownResponse,
    ServiceInterestsBreakdownResponse,
    WhatsAppUsageResponse,
)
from app.services.analytics.analytics_service import AnalyticsService

router = APIRouter(prefix="/dashboard", tags=["Dashboard Analytics"])


@router.get("/overview", response_model=DashboardOverviewResponse)
async def get_overview(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> DashboardOverviewResponse:
    """Get high-level summary KPIs (leads, conversions, AI cost, messages)."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_overview_metrics()


@router.get("/lead-status", response_model=LeadStatusBreakdownResponse)
async def get_lead_status(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> LeadStatusBreakdownResponse:
    """Get breakdown of leads grouped by status."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_lead_status_breakdown()


@router.get("/lead-sources", response_model=LeadSourceBreakdownResponse)
async def get_lead_sources(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> LeadSourceBreakdownResponse:
    """Get breakdown of leads by acquisition source."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_lead_source_breakdown()


@router.get("/lead-temperature", response_model=LeadTemperatureBreakdownResponse)
async def get_lead_temperature(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> LeadTemperatureBreakdownResponse:
    """Get distribution of leads by temperature (HOT, WARM, COLD)."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_lead_temperature_breakdown()


@router.get("/service-interests", response_model=ServiceInterestsBreakdownResponse)
async def get_service_interests(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ServiceInterestsBreakdownResponse:
    """Get breakdown of client service requirements."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_service_interests_breakdown()


@router.get("/conversions", response_model=ConversionMetricsResponse)
async def get_conversions(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ConversionMetricsResponse:
    """Get conversion funnel metrics."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_conversion_metrics()


@router.get("/agent-performance", response_model=AgentPerformanceResponse)
async def get_agent_performance(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> AgentPerformanceResponse:
    """Get agent assignment and conversion metrics."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_agent_performance()


@router.get("/ai-usage", response_model=AIUsageMetricsResponse)
async def get_ai_usage(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> AIUsageMetricsResponse:
    """Get AI execution statistics, token volumes, costs and latency."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_ai_usage_metrics()


@router.get("/whatsapp-usage", response_model=WhatsAppUsageResponse)
async def get_whatsapp_usage(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> WhatsAppUsageResponse:
    """Sent WhatsApp messages by Meta pricing category, for the spend estimate."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    analytics = AnalyticsService(session, organization_id=org_scope)
    return await analytics.get_whatsapp_usage()
