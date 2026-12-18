"""Unit and API tests for Sprint 1 notification foundation."""

import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.jobs.types import JobType
from app.models.background_job import BackgroundJob
from app.models.base import utc_now
from app.models.notification import (
    Notification,
    NotificationPreference,
    NotificationPriority,
    NotificationType,
    PushSubscription,
)
from app.models.organization import Organization, OrganizationRole, OrganizationUser
from app.models.user import User, UserRole
from app.services.notifications import NotificationService


async def _create_org_with_users(session: AsyncSession) -> tuple[Organization, User, User]:
    org = Organization(name="Acme Corp", slug=f"acme-{uuid.uuid4().hex[:6]}")
    session.add(org)
    await session.flush()

    manager = User(
        name="Org Manager",
        email=f"manager-{uuid.uuid4().hex[:6]}@acme.com",
        password_hash=hash_password("ManagerPass1!"),
        role=UserRole.MANAGER,
        is_active=True,
    )
    agent = User(
        name="Org Agent",
        email=f"agent-{uuid.uuid4().hex[:6]}@acme.com",
        password_hash=hash_password("AgentPass1!"),
        role=UserRole.AGENT,
        is_active=True,
    )
    session.add_all([manager, agent])
    await session.flush()

    session.add_all(
        [
            OrganizationUser(organization_id=org.id, user_id=manager.id, role=OrganizationRole.MANAGER),
            OrganizationUser(organization_id=org.id, user_id=agent.id, role=OrganizationRole.AGENT),
        ]
    )
    await session.commit()
    return org, manager, agent


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token(
        subject=str(user.id),
        email=user.email,
        role=user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_emit_resolves_org_managers_and_deduplicates(db_session: AsyncSession):
    org, manager, agent = await _create_org_with_users(db_session)

    # First emit without explicit recipients targets manager (not regular AGENT)
    created = await NotificationService.emit(
        db_session,
        organization_id=org.id,
        type=NotificationType.HUMAN_HANDOFF,
        priority=NotificationPriority.URGENT,
        title="Handoff Requested",
        body="Lead asked for a human agent",
        entity_type="lead",
        entity_id="lead-1",
        action_url="/dashboard/inbox?leadId=lead-1",
        dedup_key="handoff-lead-1",
        dedup_window_seconds=120,
    )
    assert len(created) == 1
    assert created[0].user_id == manager.id

    # Duplicate emit within window is skipped
    dup = await NotificationService.emit(
        db_session,
        organization_id=org.id,
        type=NotificationType.HUMAN_HANDOFF,
        priority=NotificationPriority.URGENT,
        title="Handoff Requested",
        body="Duplicate",
        dedup_key="handoff-lead-1",
        dedup_window_seconds=120,
    )
    assert dup == []

    # Explicit recipient list with exclude_user_id
    targeted = await NotificationService.emit(
        db_session,
        organization_id=org.id,
        type=NotificationType.INBOUND_MESSAGE,
        title="New message",
        body="Hi there",
        recipient_user_ids=[manager.id, agent.id],
        exclude_user_id=manager.id,
    )
    assert len(targeted) == 1
    assert targeted[0].user_id == agent.id


@pytest.mark.asyncio
async def test_emit_respects_muted_types_and_queues_push(db_session: AsyncSession):
    org, manager, agent = await _create_org_with_users(db_session)

    # Mute LEAD_CREATED for manager
    db_session.add(
        NotificationPreference(
            organization_id=org.id,
            user_id=manager.id,
            in_app_enabled=True,
            push_enabled=True,
            muted_types=[NotificationType.LEAD_CREATED.value],
        )
    )
    # Register active push subscription for agent
    db_session.add(
        PushSubscription(
            organization_id=org.id,
            user_id=agent.id,
            endpoint="https://push.example.com/sub/123",
            p256dh="p256dh-key",
            auth="auth-key",
            is_active=True,
        )
    )
    await db_session.commit()

    # Muted type should not notify manager
    muted_res = await NotificationService.emit(
        db_session,
        organization_id=org.id,
        type=NotificationType.LEAD_CREATED,
        title="New Lead",
        body="Someone joined",
        recipient_user_ids=[manager.id],
    )
    assert muted_res == []

    # Active push subscription for agent should enqueue DISPATCH_WEB_PUSH
    res = await NotificationService.emit(
        db_session,
        organization_id=org.id,
        type=NotificationType.HUMAN_HANDOFF,
        priority=NotificationPriority.URGENT,
        title="Urgent Handoff",
        body="Agent needed",
        recipient_user_ids=[agent.id],
    )
    await db_session.commit()
    assert len(res) == 1

    jobs = (
        await db_session.execute(
            select(BackgroundJob).where(BackgroundJob.job_type == JobType.DISPATCH_WEB_PUSH)
        )
    ).scalars().all()
    assert len(jobs) == 1
    assert jobs[0].payload["user_id"] == str(agent.id)


@pytest.mark.asyncio
async def test_notification_api_crud_and_tenant_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
):
    org_a, manager_a, agent_a = await _create_org_with_users(db_session)
    org_b, manager_b, _ = await _create_org_with_users(db_session)

    # Create 2 notifications for agent_a and 1 for manager_b
    n1 = Notification(
        organization_id=org_a.id,
        user_id=agent_a.id,
        type=NotificationType.LEAD_QUALIFIED.value,
        title="Lead Qualified",
        body="Score 85",
        created_at=utc_now() - timedelta(minutes=2),
    )
    n2 = Notification(
        organization_id=org_a.id,
        user_id=agent_a.id,
        type=NotificationType.HUMAN_HANDOFF.value,
        priority=NotificationPriority.URGENT.value,
        title="Handoff",
        body="Please reply",
        created_at=utc_now() - timedelta(minutes=1),
    )
    n_other = Notification(
        organization_id=org_b.id,
        user_id=manager_b.id,
        type=NotificationType.SYSTEM_ALERT.value,
        title="Other Org",
        body="Secret",
    )
    db_session.add_all([n1, n2, n_other])
    await db_session.commit()

    headers_a = _auth_header(agent_a)
    headers_b = _auth_header(manager_b)

    # List & unread count for agent_a
    res = await client.get("/api/v1/notifications", headers=headers_a)
    assert res.status_code == 200
    data = res.json()
    assert data["unread_count"] == 2
    assert len(data["items"]) == 2
    assert data["items"][0]["id"] == str(n2.id)

    # Filter by type
    res_filtered = await client.get(
        f"/api/v1/notifications?type={NotificationType.HUMAN_HANDOFF.value}",
        headers=headers_a,
    )
    assert res_filtered.status_code == 200
    assert len(res_filtered.json()["items"]) == 1

    # Tenant isolation: manager_b cannot mark agent_a's notification read
    res_forbidden = await client.patch(
        f"/api/v1/notifications/{n1.id}/read",
        headers=headers_b,
    )
    assert res_forbidden.status_code == 404

    # Mark single read
    res_read = await client.patch(
        f"/api/v1/notifications/{n2.id}/read",
        headers=headers_a,
    )
    assert res_read.status_code == 200
    assert res_read.json()["is_read"] is True

    # Unread count is now 1
    res_count = await client.get("/api/v1/notifications/unread-count", headers=headers_a)
    assert res_count.status_code == 200
    assert res_count.json()["unread_count"] == 1

    # Mark all read
    res_all = await client.post("/api/v1/notifications/read-all", headers=headers_a)
    assert res_all.status_code == 200
    assert res_all.json()["updated_count"] == 1

    # Push subscription register + unregister
    sub_res = await client.post(
        "/api/v1/notifications/push-subscriptions",
        headers=headers_a,
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/abc",
            "keys": {"p256dh": "key1", "auth": "auth1"},
            "user_agent": "Chrome/130",
        },
    )
    assert sub_res.status_code == 201
    assert sub_res.json()["is_active"] is True

    del_res = await client.request(
        "DELETE",
        "/api/v1/notifications/push-subscriptions",
        headers=headers_a,
        json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc"},
    )
    assert del_res.status_code == 204

    # Preferences GET & PUT
    pref_get = await client.get("/api/v1/notifications/preferences", headers=headers_a)
    assert pref_get.status_code == 200
    assert pref_get.json()["in_app_enabled"] is True

    pref_put = await client.put(
        "/api/v1/notifications/preferences",
        headers=headers_a,
        json={
            "push_enabled": False,
            "muted_types": [NotificationType.LEAD_CREATED.value],
        },
    )
    assert pref_put.status_code == 200
    assert pref_put.json()["push_enabled"] is False
    assert pref_put.json()["muted_types"] == [NotificationType.LEAD_CREATED.value]

    # Test notification endpoint
    test_res = await client.post("/api/v1/notifications/test", headers=headers_a)
    assert test_res.status_code == 200
    assert test_res.json()["created_count"] == 1


@pytest.mark.asyncio
async def test_sse_stream_ticket_and_manager_pubsub(
    client: AsyncClient,
    db_session: AsyncSession,
):
    from app.core.security import decode_token
    from app.services.notifications import sse_manager

    org, manager, agent = await _create_org_with_users(db_session)
    headers = _auth_header(agent)

    # Issue SSE ticket
    res = await client.post("/api/v1/notifications/stream-ticket", headers=headers)
    assert res.status_code == 200
    ticket_data = res.json()
    assert ticket_data["expires_in_seconds"] > 0
    claims = decode_token(ticket_data["ticket"])
    assert claims["type"] == "sse_ticket"
    assert claims["sub"] == str(agent.id)
    assert claims["org_id"] == str(org.id)

    # Reject non-sse_ticket on /stream
    access_token = headers["Authorization"].split(" ", 1)[1]
    bad_res = await client.get(f"/api/v1/notifications/stream?ticket={access_token}")
    assert bad_res.status_code == 401

    # Verify local pub/sub delivery via sse_manager
    queue = sse_manager.subscribe(org.id, agent.id)
    try:
        await NotificationService.emit(
            db_session,
            organization_id=org.id,
            type=NotificationType.HUMAN_HANDOFF,
            priority=NotificationPriority.URGENT,
            title="Live Handoff",
            body="Customer wants human",
            recipient_user_ids=[agent.id],
        )
        await db_session.commit()
        pushed = queue.get_nowait()
        assert pushed["type"] == NotificationType.HUMAN_HANDOFF.value
        assert pushed["title"] == "Live Handoff"
    finally:
        sse_manager.unsubscribe(org.id, agent.id, queue)


@pytest.mark.asyncio
async def test_lead_status_update_emits_notifications(db_session: AsyncSession):
    from app.models.lead import Lead, LeadSource, LeadStatus
    from app.repositories.lead_repository import LeadRepository

    org, manager, agent = await _create_org_with_users(db_session)
    lead = Lead(
        organization_id=org.id,
        whatsapp_phone="+919999988888",
        name="Priya",
        source=LeadSource.ORGANIC_WHATSAPP,
        current_status=LeadStatus.QUALIFYING,
        assigned_agent_id=agent.id,
    )
    db_session.add(lead)
    await db_session.commit()

    repo = LeadRepository(db_session)
    await repo.update_status(
        lead=lead,
        new_status=LeadStatus.HUMAN_HANDOFF,
        changed_by="AI",
        reason="User asked for human",
    )
    await db_session.commit()

    notifs = (
        await db_session.execute(
            select(Notification).where(
                Notification.organization_id == org.id,
                Notification.user_id == agent.id,
            )
        )
    ).scalars().all()
    assert len(notifs) == 1
    assert notifs[0].type == NotificationType.HUMAN_HANDOFF.value
    assert notifs[0].priority == NotificationPriority.URGENT.value
    assert notifs[0].action_url == f"/dashboard/inbox?leadId={lead.id}"


@pytest.mark.asyncio
async def test_dispatch_web_push_handles_success_and_410_cleanup(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    from types import SimpleNamespace
    from pywebpush import WebPushException
    from app.core.config import settings
    from app.services.notifications.web_push import handle_dispatch_web_push

    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "test-pub-key")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "test-priv-key")

    org, _, agent = await _create_org_with_users(db_session)
    sub_ok = PushSubscription(
        organization_id=org.id,
        user_id=agent.id,
        endpoint="https://push.example.com/ok",
        p256dh="p256-ok",
        auth="auth-ok",
        is_active=True,
    )
    sub_gone = PushSubscription(
        organization_id=org.id,
        user_id=agent.id,
        endpoint="https://push.example.com/gone",
        p256dh="p256-gone",
        auth="auth-gone",
        is_active=True,
    )
    db_session.add_all([sub_ok, sub_gone])
    await db_session.commit()

    def fake_send(*, subscription_info, **_kwargs):
        if subscription_info["endpoint"].endswith("/gone"):
            raise WebPushException("Gone", response=SimpleNamespace(status_code=410))

    monkeypatch.setattr("app.services.notifications.web_push._send_webpush_sync", fake_send)

    await handle_dispatch_web_push(
        db_session,
        {
            "organization_id": str(org.id),
            "user_id": str(agent.id),
            "title": "Test Push",
            "body": "Hello",
            "action_url": "/dashboard/inbox",
        },
    )
    await db_session.commit()
    await db_session.refresh(sub_ok)
    await db_session.refresh(sub_gone)

    assert sub_ok.is_active is True
    assert sub_ok.last_used_at is not None
    assert sub_gone.is_active is False
