"""Dashboard analytics service for CRM lead intelligence and AI metrics."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.ai_run import AIRun
from app.models.conversation import Conversation
from app.models.lead import Lead, LeadStatus, LeadTemperature
from app.models.message import Message, SenderType
from app.models.organization import OrganizationUser
from app.models.qualification import LeadQualification
from app.models.user import User
from app.schemas.dashboard import (
    AgentPerformanceItem,
    AgentPerformanceResponse,
    AIUsageMetricsResponse,
    ConversionMetricsResponse,
    DashboardOverviewResponse,
    GroupCount,
    LeadSourceBreakdownResponse,
    LeadStatusBreakdownResponse,
    LeadTemperatureBreakdownResponse,
    ServiceInterestsBreakdownResponse,
)


class AnalyticsService:
    """Aggregates CRM dashboard statistics and marketing attribution insights."""

    def __init__(self, session: AsyncSession, organization_id: uuid.UUID | None = None):
        self.session = session
        self.organization_id = organization_id

    def _lead_filter(self, stmt):
        if self.organization_id:
            return stmt.where(Lead.organization_id == self.organization_id)
        return stmt

    async def get_overview_metrics(self) -> DashboardOverviewResponse:
        total_leads = (await self.session.execute(self._lead_filter(select(func.count(Lead.id))))).scalar() or 0
        new_leads = (await self.session.execute(self._lead_filter(select(func.count(Lead.id)).where(Lead.current_status == LeadStatus.NEW)))).scalar() or 0
        qualified_leads = (await self.session.execute(self._lead_filter(select(func.count(Lead.id)).where(Lead.current_status == LeadStatus.QUALIFIED)))).scalar() or 0
        hot_leads = (await self.session.execute(self._lead_filter(select(func.count(Lead.id)).where(Lead.temperature == LeadTemperature.HOT)))).scalar() or 0
        converted_leads = (await self.session.execute(self._lead_filter(select(func.count(Lead.id)).where(Lead.current_status == LeadStatus.CONVERTED)))).scalar() or 0
        follow_up = (await self.session.execute(self._lead_filter(select(func.count(Lead.id)).where(Lead.current_status == LeadStatus.FOLLOW_UP_REQUIRED)))).scalar() or 0
        handoffs = (await self.session.execute(self._lead_filter(select(func.count(Lead.id)).where(Lead.current_status == LeadStatus.HUMAN_HANDOFF)))).scalar() or 0

        msg_q = select(func.count(Message.id)).where(Message.sender_type == SenderType.AI)
        if self.organization_id:
            msg_q = msg_q.where(Message.organization_id == self.organization_id)
        ai_msgs = (await self.session.execute(msg_q)).scalar() or 0

        cost_q = select(func.sum(AIRun.estimated_cost))
        if self.organization_id:
            cost_q = cost_q.join(Conversation, AIRun.conversation_id == Conversation.id).where(
                Conversation.organization_id == self.organization_id
            )
        ai_cost = (await self.session.execute(cost_q)).scalar() or 0.0

        conversion_rate = round((converted_leads / total_leads * 100), 2) if total_leads > 0 else 0.0

        return DashboardOverviewResponse(
            total_leads=total_leads,
            new_leads=new_leads,
            qualified_leads=qualified_leads,
            hot_leads=hot_leads,
            converted_leads=converted_leads,
            follow_up_required=follow_up,
            human_handoffs=handoffs,
            conversion_rate=conversion_rate,
            ai_messages_sent=ai_msgs,
            estimated_ai_cost_usd=float(ai_cost),
        )

    async def get_lead_status_breakdown(self) -> LeadStatusBreakdownResponse:
        query = self._lead_filter(select(Lead.current_status, func.count(Lead.id)).group_by(Lead.current_status))
        results = (await self.session.execute(query)).all()
        total = sum(r[1] for r in results) or 1

        items = [
            GroupCount(
                key=status_val.value if hasattr(status_val, "value") else str(status_val),
                count=count,
                percentage=round(count / total * 100, 1),
            )
            for status_val, count in results
        ]
        return LeadStatusBreakdownResponse(items=items)

    async def get_lead_source_breakdown(self) -> LeadSourceBreakdownResponse:
        query = self._lead_filter(select(Lead.source, func.count(Lead.id)).group_by(Lead.source))
        results = (await self.session.execute(query)).all()
        total = sum(r[1] for r in results) or 1

        items = [
            GroupCount(
                key=source_val.value if hasattr(source_val, "value") else str(source_val),
                count=count,
                percentage=round(count / total * 100, 1),
            )
            for source_val, count in results
        ]
        return LeadSourceBreakdownResponse(items=items)

    async def get_lead_temperature_breakdown(self) -> LeadTemperatureBreakdownResponse:
        query = self._lead_filter(select(Lead.temperature, func.count(Lead.id)).group_by(Lead.temperature))
        results = (await self.session.execute(query)).all()
        total = sum(r[1] for r in results) or 1

        items = [
            GroupCount(
                key=temp_val.value if hasattr(temp_val, "value") else str(temp_val),
                count=count,
                percentage=round(count / total * 100, 1),
            )
            for temp_val, count in results
        ]
        return LeadTemperatureBreakdownResponse(items=items)

    async def get_service_interests_breakdown(self) -> ServiceInterestsBreakdownResponse:
        query = (
            select(LeadQualification.interested_service, func.count(LeadQualification.id))
            .where(LeadQualification.interested_service.is_not(None))
            .group_by(LeadQualification.interested_service)
        )
        if self.organization_id:
            query = query.join(Lead, LeadQualification.lead_id == Lead.id).where(
                Lead.organization_id == self.organization_id
            )
        results = (await self.session.execute(query)).all()
        total = sum(r[1] for r in results) or 1

        items = [
            GroupCount(
                key=svc,
                count=count,
                percentage=round(count / total * 100, 1),
            )
            for svc, count in results
        ]
        return ServiceInterestsBreakdownResponse(items=items)

    async def get_conversion_metrics(self) -> ConversionMetricsResponse:
        total = (await self.session.execute(self._lead_filter(select(func.count(Lead.id))))).scalar() or 0
        qualified = (
            await self.session.execute(
                self._lead_filter(
                    select(func.count(Lead.id)).where(
                        Lead.current_status.in_([LeadStatus.QUALIFIED, LeadStatus.CONVERTED])
                    )
                )
            )
        ).scalar() or 0
        converted = (
            await self.session.execute(
                self._lead_filter(
                    select(func.count(Lead.id)).where(Lead.current_status == LeadStatus.CONVERTED)
                )
            )
        ).scalar() or 0

        qual_rate = round(qualified / total * 100, 2) if total > 0 else 0.0
        conv_rate = round(converted / total * 100, 2) if total > 0 else 0.0
        q_to_c_rate = round(converted / qualified * 100, 2) if qualified > 0 else 0.0

        return ConversionMetricsResponse(
            total_leads=total,
            qualified_leads=qualified,
            converted_leads=converted,
            qualification_rate=qual_rate,
            conversion_rate=conv_rate,
            qualification_to_conversion_rate=q_to_c_rate,
        )

    async def get_agent_performance(self) -> AgentPerformanceResponse:
        agent_q = select(User).where(User.is_active.is_(True)).order_by(User.name)
        if self.organization_id:
            agent_q = (
                select(User)
                .join(OrganizationUser, OrganizationUser.user_id == User.id)
                .where(
                    OrganizationUser.organization_id == self.organization_id,
                    User.is_active.is_(True),
                )
                .order_by(User.name)
            )
        agents = (await self.session.execute(agent_q)).scalars().all()

        items: list[AgentPerformanceItem] = []
        for agent in agents:
            leads_cnt = (
                await self.session.execute(
                    self._lead_filter(select(func.count(Lead.id)).where(Lead.assigned_agent_id == agent.id))
                )
            ).scalar() or 0

            conv_q = select(func.count(Conversation.id)).where(Conversation.assigned_agent_id == agent.id)
            if self.organization_id:
                conv_q = conv_q.where(Conversation.organization_id == self.organization_id)
            active_convs = (await self.session.execute(conv_q)).scalar() or 0

            converted_cnt = (
                await self.session.execute(
                    self._lead_filter(
                        select(func.count(Lead.id)).where(
                            Lead.assigned_agent_id == agent.id,
                            Lead.current_status == LeadStatus.CONVERTED,
                        )
                    )
                )
            ).scalar() or 0

            items.append(
                AgentPerformanceItem(
                    agent_id=agent.id,
                    agent_name=agent.name,
                    assigned_leads_count=leads_cnt,
                    active_conversations_count=active_convs,
                    converted_leads_count=converted_cnt,
                )
            )

        return AgentPerformanceResponse(items=items)

    async def get_ai_usage_metrics(self) -> AIUsageMetricsResponse:
        base_filter = []
        if self.organization_id:
            base_filter.append(Conversation.organization_id == self.organization_id)

        def _q(expr):
            stmt = select(expr)
            if self.organization_id:
                stmt = stmt.join(Conversation, AIRun.conversation_id == Conversation.id).where(*base_filter)
            return stmt

        total_runs = (await self.session.execute(_q(func.count(AIRun.id)))).scalar() or 0
        input_tokens = (await self.session.execute(_q(func.sum(AIRun.input_token_count)))).scalar() or 0
        output_tokens = (await self.session.execute(_q(func.sum(AIRun.output_token_count)))).scalar() or 0
        total_cost = (await self.session.execute(_q(func.sum(AIRun.estimated_cost)))).scalar() or 0.0
        avg_latency = (await self.session.execute(_q(func.avg(AIRun.latency)))).scalar() or 0.0

        return AIUsageMetricsResponse(
            total_ai_runs=total_runs,
            total_input_tokens=int(input_tokens),
            total_output_tokens=int(output_tokens),
            total_estimated_cost_usd=float(total_cost),
            average_latency_seconds=round(float(avg_latency), 3),
            model=settings.GEMINI_MODEL,
        )
