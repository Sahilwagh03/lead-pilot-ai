"""Integration tests for Google Calendar token expiry tracking, safe AI fallback, and reconnect."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token
from app.jobs.handlers import handle_whatsapp_message_job
from app.models.lead import Lead, LeadStatus
from app.models.meeting import GoogleCalendarConnection
from app.models.message import Message, MessageDirection, SenderType
from app.models.organization import Organization, OrganizationRole, OrganizationUser, WhatsAppChannel
from app.models.user import User
from app.schemas.ai import AIAnalysisResult
from app.services.ai.client import GeminiAIClient
from app.services.integrations.google_meet import (
    CalendarAuthExpiredError,
    GoogleMeetService,
    SlotConflictError,
)
from app.services.whatsapp.client import WhatsAppClient
from tests.fixtures.sample_webhooks import SAMPLE_TEXT_MESSAGE_WEBHOOK


async def _setup_org_and_calendar(
    db_session: AsyncSession,
    owner: User,
    *,
    needs_reconnect: bool = False,
    expired_token: bool = True,
) -> tuple[Organization, GoogleCalendarConnection]:
    org = Organization(name="Calendar Test Org", slug=f"cal-org-{owner.id.hex[:6]}")
    db_session.add(org)
    await db_session.flush()
    db_session.add(
        OrganizationUser(organization_id=org.id, user_id=owner.id, role=OrganizationRole.OWNER)
    )
    sample_pn_id = SAMPLE_TEXT_MESSAGE_WEBHOOK["entry"][0]["changes"][0]["value"]["metadata"]["phone_number_id"]
    db_session.add(
        WhatsAppChannel(
            organization_id=org.id,
            phone_number_id=sample_pn_id,
            access_token="mock_whatsapp_access_token",
            status="ACTIVE",
        )
    )
    conn = GoogleCalendarConnection(
        organization_id=org.id,
        google_email="owner@example.com",
        calendar_id="primary",
        access_token="expired-access-token",
        refresh_token="revoked-refresh-token",
        token_expires_at=(
            datetime.now(UTC) - timedelta(hours=2)
            if expired_token
            else datetime.now(UTC) + timedelta(hours=1)
        ),
        is_active=True,
        needs_reconnect=needs_reconnect,
        last_error="Google Calendar authorization expired." if needs_reconnect else None,
        connected_by=owner.id,
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)
    return org, conn


@pytest.mark.asyncio
async def test_refresh_failure_marks_needs_reconnect_and_raises(
    db_session: AsyncSession,
    test_admin_user: User,
    monkeypatch,
):
    _, conn = await _setup_org_and_calendar(db_session, test_admin_user)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "client-secret")

    class FakeHttpClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            return SimpleNamespace(status_code=400, text='{"error":"invalid_grant"}')

    monkeypatch.setattr("app.services.integrations.google_meet.httpx.AsyncClient", lambda **_kw: FakeHttpClient())

    with pytest.raises(CalendarAuthExpiredError):
        await GoogleMeetService._get_valid_access_token(conn, db_session)

    assert conn.needs_reconnect is True
    assert conn.last_error is not None


@pytest.mark.asyncio
async def test_mid_flow_calendar_expiry_switches_to_safe_handoff(
    db_session: AsyncSession,
    test_admin_user: User,
    monkeypatch,
):
    org, conn = await _setup_org_and_calendar(db_session, test_admin_user)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "client-secret")

    class FakeHttpClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            return SimpleNamespace(status_code=400, text='{"error":"invalid_grant"}')

    monkeypatch.setattr("app.services.integrations.google_meet.httpx.AsyncClient", lambda **_kw: FakeHttpClient())

    mock_ai = GeminiAIClient(mock_mode=True)
    booking_analysis = AIAnalysisResult(
        reply="I have booked your Google Meet and shared the link!",
        detected_language="en",
        intent="high",
        meeting_requested=True,
        meeting_datetime_iso=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
        meeting_topic="Strategy Call",
        confidence=0.95,
    )
    monkeypatch.setattr(
        mock_ai,
        "generate_reply_and_analysis",
        AsyncMock(return_value=(booking_analysis, {"model": "mock", "input_tokens": 10, "output_tokens": 10, "latency": 0.1, "status": "SUCCESS"})),
    )

    mock_wa = WhatsAppClient(mock_mode=True)
    await handle_whatsapp_message_job(
        session=db_session,
        payload={"event_id": "evt_cal_exp_1", "payload": SAMPLE_TEXT_MESSAGE_WEBHOOK},
        ai_client=mock_ai,
        whatsapp_client=mock_wa,
    )

    await db_session.refresh(conn)
    assert conn.needs_reconnect is True

    lead = (await db_session.execute(select(Lead).where(Lead.organization_id == org.id))).scalar_one()
    assert lead.current_status == LeadStatus.HUMAN_HANDOFF

    outbound = (
        await db_session.execute(
            select(Message).where(
                Message.direction == MessageDirection.OUTBOUND,
                Message.sender_type == SenderType.AI,
            )
        )
    ).scalar_one()
    assert "our team will share the meeting invite" in outbound.content.lower()
    assert "google meet" not in outbound.content.lower()


@pytest.mark.asyncio
async def test_already_flagged_needs_reconnect_skips_google_http(
    db_session: AsyncSession,
    test_admin_user: User,
    monkeypatch,
):
    _, conn = await _setup_org_and_calendar(db_session, test_admin_user, needs_reconnect=True)
    called = False

    def fail_if_called(**_kw):
        nonlocal called
        called = True
        raise AssertionError("Should not call Google HTTP when needs_reconnect is already True")

    monkeypatch.setattr("app.services.integrations.google_meet.httpx.AsyncClient", fail_if_called)

    with pytest.raises(CalendarAuthExpiredError):
        await GoogleMeetService._get_valid_access_token(conn, db_session)

    assert called is False


@pytest.mark.asyncio
async def test_slot_conflict_preserves_healthy_connection_and_suggests_slots(
    db_session: AsyncSession,
    test_admin_user: User,
    monkeypatch,
):
    _, conn = await _setup_org_and_calendar(db_session, test_admin_user, expired_token=False)

    alt_slot = datetime.now(UTC) + timedelta(days=1, hours=2)
    monkeypatch.setattr(
        GoogleMeetService,
        "schedule_meet_for_lead",
        AsyncMock(side_effect=SlotConflictError("Busy", suggested_slots=[alt_slot])),
    )

    mock_ai = GeminiAIClient(mock_mode=True)
    booking_analysis = AIAnalysisResult(
        reply="Booking your call now.",
        detected_language="en",
        intent="high",
        meeting_requested=True,
        meeting_datetime_iso=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
        confidence=0.95,
    )
    monkeypatch.setattr(
        mock_ai,
        "generate_reply_and_analysis",
        AsyncMock(return_value=(booking_analysis, {"model": "mock", "input_tokens": 10, "output_tokens": 10, "latency": 0.1, "status": "SUCCESS"})),
    )

    await handle_whatsapp_message_job(
        session=db_session,
        payload={"event_id": "evt_slot_conflict_1", "payload": SAMPLE_TEXT_MESSAGE_WEBHOOK},
        ai_client=mock_ai,
        whatsapp_client=WhatsAppClient(mock_mode=True),
    )

    await db_session.refresh(conn)
    assert conn.needs_reconnect is False

    outbound = (
        await db_session.execute(
            select(Message).where(Message.direction == MessageDirection.OUTBOUND)
        )
    ).scalar_one()
    assert "already booked" in outbound.content.lower()


@pytest.mark.asyncio
async def test_status_endpoint_and_oauth_reconnect_clears_flag(
    client: AsyncClient,
    db_session: AsyncSession,
    test_admin_user: User,
    monkeypatch,
):
    org, conn = await _setup_org_and_calendar(db_session, test_admin_user, needs_reconnect=True)
    token = create_access_token(
        subject=str(test_admin_user.id),
        email=test_admin_user.email,
        role=test_admin_user.role.value,
    )
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Status shows needs_reconnect=True
    res = await client.get(f"/api/v1/integrations/google/status?organization_id={org.id}", headers=headers)
    assert res.status_code == 200
    assert res.json()["needs_reconnect"] is True
    assert res.json()["last_error"] is not None

    # 2. Simulate OAuth reconnect callback
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "client-secret")

    class FakeOAuthHttp:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600},
            )

        async def get(self, *_args, **_kwargs):
            return SimpleNamespace(status_code=200, json=lambda: {"email": "owner@example.com"})

    from urllib.parse import parse_qs, urlparse

    monkeypatch.setattr("app.services.integrations.google_meet.httpx.AsyncClient", lambda **_kw: FakeOAuthHttp())
    auth_url = GoogleMeetService.build_auth_url(org.id, test_admin_user.id)
    state_token = parse_qs(urlparse(auth_url).query)["state"][0]
    await GoogleMeetService.handle_oauth_callback(code="auth-code", state=state_token, session=db_session)

    # 3. Status now shows needs_reconnect=False
    res2 = await client.get(f"/api/v1/integrations/google/status?organization_id={org.id}", headers=headers)
    assert res2.status_code == 200
    assert res2.json()["needs_reconnect"] is False
    assert res2.json()["last_error"] is None
