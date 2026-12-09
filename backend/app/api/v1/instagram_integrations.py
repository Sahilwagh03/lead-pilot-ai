"""Separate Instagram Business Login OAuth & Channel Integration API."""

import json
import uuid
from html import escape as html_escape
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.meetings import _resolve_authorized_org_id
from app.core.config import settings
from app.core.database import get_db_session
from app.core.logging import logger
from app.dependencies.auth import require_authenticated
from app.models.organization import OrganizationRole
from app.models.user import User
from app.services.integrations.meta_instagram import MetaInstagramService

instagram_integrations_router = APIRouter(
    prefix="/integrations/instagram",
    tags=["Instagram Integration"],
)


class InstagramConnectTokenRequest(BaseModel):
    access_token: str = Field(..., min_length=10, description="Instagram Business Access Token")
    auto_reply_requests: bool = Field(default=True, description="Auto-reply to Instagram Message Requests")


class InstagramSettingsRequest(BaseModel):
    auto_reply_requests: bool = Field(..., description="Auto-reply to Instagram Message Requests")


@instagram_integrations_router.get("/status")
async def get_instagram_status(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Get active Instagram Business channel connection status."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    return await MetaInstagramService.get_status(target_org_id, session)


@instagram_integrations_router.get("/connect-url")
async def get_instagram_connect_url(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    """Generate separate Instagram Business Login OAuth URL."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    auth_url = MetaInstagramService.build_auth_url(target_org_id, current_user.id)
    return {"auth_url": auth_url}


@instagram_integrations_router.get("/callback", response_class=HTMLResponse)
async def instagram_oauth_callback(
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    """Instagram Business Login OAuth callback: exchanges code for 60-day token and notifies popup opener."""
    frontend_base = settings.FRONTEND_URL.rstrip("/")
    status_flag = "error"
    message = "Instagram connection was cancelled or failed."

    if code and state and not error:
        try:
            org_id, user_id = MetaInstagramService.decode_state(state)
            channel = await MetaInstagramService.exchange_code_and_connect(
                code=code,
                organization_id=org_id,
                user_id=user_id,
                session=session,
            )
            status_flag = "connected"
            handle = f"@{channel.username}" if channel.username else channel.instagram_account_id
            message = f"Instagram account {handle} connected!"
        except Exception as exc:
            logger.exception("Instagram OAuth callback failed: %s", exc)
            message = str(exc)

    # Meta Unified Login can route through business.facebook.com, whose
    # Cross-Origin-Opener-Policy cuts window.opener. In that case hand off to the
    # frontend's /oauth/complete page, which notifies the dashboard over a
    # same-origin BroadcastChannel and closes the popup.
    complete_url = f"{frontend_base}/oauth/complete?" + urlencode(
        {"provider": "instagram", "status": status_flag, "message": message}
    )
    # Escape "<" so an error message can't close the <script> tag early.
    payload = json.dumps(
        {"type": "INSTAGRAM_OAUTH", "status": status_flag, "message": message}
    ).replace("<", "\\u003c")

    html = f"""<!DOCTYPE html>
<html>
<head><title>Instagram</title></head>
<body style="font-family: system-ui, sans-serif; padding: 32px; text-align: center;">
  <h3>{html_escape(message)}</h3>
  <p>You can close this window.</p>
  <script>
    (function() {{
      if (window.opener && !window.opener.closed) {{
        window.opener.postMessage({payload}, {json.dumps(frontend_base)});
        setTimeout(function() {{ window.close(); }}, 700);
      }} else {{
        window.location.replace({json.dumps(complete_url)});
      }}
    }})();
  </script>
</body>
</html>"""
    return HTMLResponse(content=html)


@instagram_integrations_router.post("/connect")
async def connect_instagram_token(
    payload: InstagramConnectTokenRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Connect an Instagram Business account using a direct access token."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaInstagramService.connect_with_token(
        organization_id=target_org_id,
        user_id=current_user.id,
        access_token=payload.access_token,
        auto_reply_requests=payload.auto_reply_requests,
        session=session,
    )
    return await MetaInstagramService.get_status(target_org_id, session)


@instagram_integrations_router.patch("/settings")
async def update_instagram_settings(
    payload: InstagramSettingsRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Update Instagram channel settings (e.g. auto-reply to Message Requests)."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaInstagramService.update_settings(
        organization_id=target_org_id,
        auto_reply_requests=payload.auto_reply_requests,
        session=session,
    )
    return await MetaInstagramService.get_status(target_org_id, session)


@instagram_integrations_router.post("/refresh-token")
async def refresh_instagram_token(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Extend the 60-day Instagram long-lived token."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaInstagramService.refresh_long_lived_token(target_org_id, session)
    return await MetaInstagramService.get_status(target_org_id, session)


@instagram_integrations_router.delete("/disconnect")
async def disconnect_instagram(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    """Disconnect the organization's Instagram Business channel."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaInstagramService.disconnect(target_org_id, session)
    return {"disconnected": True}


@instagram_integrations_router.post("/sync-requests")
async def sync_instagram_message_requests(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Poll Instagram Message Requests (folder=other) and enqueue unprocessed messages."""
    from app.repositories.job_repository import JobRepository
    from app.repositories.message_repository import MessageRepository
    from app.services.instagram.client import InstagramClient

    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    channel = await MetaInstagramService.get_active_channel(target_org_id, session)
    if not channel or not channel.access_token:
        return {"synced": 0}

    ig_client = InstagramClient(
        access_token=channel.access_token,
        instagram_account_id=channel.instagram_account_id,
    )
    conversations = await ig_client.list_conversations(folder="other", limit=20)
    msg_repo = MessageRepository(session)
    job_repo = JobRepository(session)
    enqueued = 0

    for conv in conversations:
        msgs = (conv.get("messages") or {}).get("data") or []
        if not msgs:
            continue
        latest = msgs[0]
        mid = str(latest.get("id") or "").strip()
        from_id = str((latest.get("from") or {}).get("id") or "").strip()
        text = latest.get("message") or ""
        if not mid or not from_id or from_id == channel.instagram_account_id:
            continue
        if await msg_repo.get_by_whatsapp_id(mid):
            continue

        await job_repo.create_job(
            job_type="PROCESS_INSTAGRAM_MESSAGE",
            payload={
                "instagram_account_id": channel.instagram_account_id,
                "messaging_event": {
                    "sender": {"id": from_id},
                    "recipient": {"id": channel.instagram_account_id},
                    "message": {"mid": mid, "text": text},
                },
            },
        )
        enqueued += 1

    await session.commit()
    return {"synced": enqueued}
