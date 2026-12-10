"""WhatsApp usage counts delivered messages the way Meta bills them, for the spend card."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.campaign import CampaignAttribution
from app.models.conversation import Conversation
from app.models.lead import Lead, LeadStatus
from app.models.message import DeliveryStatus, Message, MessageDirection, MessageType, SenderType
from app.models.organization import Organization
from app.services.analytics.analytics_service import AnalyticsService

T0 = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)


async def _setup(db: AsyncSession):
    org = Organization(name="Usage Org", slug=f"use-{uuid.uuid4().hex[:8]}")
    db.add(org)
    await db.flush()

    async def conversation(phone: str) -> Conversation:
        lead = Lead(organization_id=org.id, whatsapp_phone=phone, current_status=LeadStatus.NEW, lead_score=0)
        db.add(lead)
        await db.flush()
        conv = Conversation(organization_id=org.id, lead_id=lead.id)
        db.add(conv)
        await db.flush()
        return conv

    def msg(conv, at, mtype=MessageType.TEXT, category=None, status=DeliveryStatus.DELIVERED,
            direction=MessageDirection.OUTBOUND):
        return Message(
            organization_id=org.id, conversation_id=conv.id, direction=direction,
            sender_type=SenderType.AUTOMATION, message_type=mtype, content="x", delivery_status=status,
            media_metadata={"category": category} if category else {}, created_at=at,
        )

    return org, conversation, msg


@pytest.mark.asyncio
async def test_categories_failed_and_inbound(db_session: AsyncSession):
    org, conversation, msg = await _setup(db_session)
    conv = await conversation("+919811111111")
    db_session.add_all([
        msg(conv, T0, MessageType.TEMPLATE, "MARKETING"),
        msg(conv, T0, MessageType.TEMPLATE, "MARKETING", status=DeliveryStatus.READ),
        msg(conv, T0, MessageType.TEMPLATE, "UTILITY"),
        msg(conv, T0, MessageType.TEMPLATE, "AUTHENTICATION"),
        msg(conv, T0, MessageType.TEMPLATE),  # no category saved: counted as marketing
        msg(conv, T0, MessageType.TEMPLATE, "MARKETING", status=DeliveryStatus.FAILED),  # never delivered
        msg(conv, T0, MessageType.TEMPLATE, "MARKETING", status=DeliveryStatus.SENT),  # not delivered yet
        msg(conv, T0, direction=MessageDirection.INBOUND),  # from the customer: free
        msg(conv, T0),  # service reply, inside the free monthly tier
    ])
    await db_session.flush()

    u = await AnalyticsService(db_session, organization_id=org.id).get_whatsapp_usage()
    assert (u.marketing, u.utility, u.authentication, u.service) == (3, 1, 1, 0)
    assert (u.free_service_tier, u.free_entry_point) == (1, 0)


@pytest.mark.asyncio
async def test_free_service_tier_is_1000_per_month(db_session: AsyncSession):
    org, conversation, msg = await _setup(db_session)
    conv = await conversation("+919822222222")
    db_session.add_all([msg(conv, T0) for _ in range(1003)])  # November: 3 over the tier
    db_session.add_all([msg(conv, T0 + timedelta(days=31)) for _ in range(5)])  # December: new tier
    await db_session.flush()

    u = await AnalyticsService(db_session, organization_id=org.id).get_whatsapp_usage()
    assert (u.service, u.free_service_tier) == (3, 1005)


@pytest.mark.asyncio
async def test_click_to_whatsapp_free_entry_point(db_session: AsyncSession):
    org, conversation, msg = await _setup(db_session)
    ad_conv = await conversation("+919833333333")
    late_conv = await conversation("+919844444444")
    db_session.add_all([
        CampaignAttribution(lead_id=ad_conv.lead_id, conversation_id=ad_conv.id, source_type="ad", first_seen_at=T0),
        # Business replied after the 24h service window closed: no free window.
        CampaignAttribution(lead_id=late_conv.lead_id, conversation_id=late_conv.id, source_type="ad",
                            first_seen_at=T0),
    ])
    db_session.add_all([
        msg(ad_conv, T0 + timedelta(hours=1)),  # first reply opens the 7-day window
        msg(ad_conv, T0 + timedelta(days=3), MessageType.TEMPLATE, "MARKETING"),  # free inside it
        msg(ad_conv, T0 + timedelta(days=9), MessageType.TEMPLATE, "MARKETING"),  # window closed
        msg(late_conv, T0 + timedelta(hours=30), MessageType.TEMPLATE, "UTILITY"),
    ])
    await db_session.flush()

    u = await AnalyticsService(db_session, organization_id=org.id).get_whatsapp_usage()
    assert u.free_entry_point == 2
    assert (u.marketing, u.utility) == (1, 1)
