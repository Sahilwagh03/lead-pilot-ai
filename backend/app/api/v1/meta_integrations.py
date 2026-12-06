"""Meta WhatsApp Business Account Integration & Number Configuration API."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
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
from app.services.integrations.meta_whatsapp import MetaWhatsAppService

meta_integrations_router = APIRouter(prefix="/integrations/meta", tags=["Meta Integration"])


class MetaDiscoverNumbersRequest(BaseModel):
    access_token: str | None = Field(default=None, description="Meta Graph API access token (uses saved token if omitted)")
    waba_id: str | None = Field(default=None, description="Optional WhatsApp Business Account ID")


class MetaConnectRequest(BaseModel):
    access_token: str | None = Field(default=None, description="Meta Graph API access token (uses saved token if omitted)")
    phone_number_id: str = Field(..., min_length=3, description="Meta Phone Number ID")
    waba_id: str | None = Field(default=None, description="WhatsApp Business Account ID")
    display_phone_number: str | None = Field(default=None, description="Display phone number")
    verify_token: str | None = Field(default=None, description="Webhook verify token")
    app_secret: str | None = Field(default=None, description="Optional Meta App Secret for webhook HMAC verification")
    subscribe_webhook: bool = Field(default=True, description="Automatically subscribe app webhook to WABA")


class MetaTemplateButtonRequest(BaseModel):
    type: str = Field(default="QUICK_REPLY", description="QUICK_REPLY, URL, or PHONE_NUMBER")
    text: str = Field(..., min_length=1, max_length=25)
    url: str | None = None
    phone_number: str | None = None


class MetaCreateTemplateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    category: str = Field(default="UTILITY", description="UTILITY, MARKETING, or AUTHENTICATION")
    language: str = Field(default="en_US", min_length=2, max_length=16)
    header_text: str | None = Field(default=None, max_length=60)
    body_text: str = Field(..., min_length=1, max_length=1024)
    footer_text: str | None = Field(default=None, max_length=60)
    body_examples: list[str] | None = Field(default=None)
    buttons: list[MetaTemplateButtonRequest] | None = Field(default=None)


class MetaTestMessageRequest(BaseModel):
    to_phone: str = Field(..., min_length=7, description="Recipient WhatsApp number with country code")
    message: str = Field(
        default="Hello from LeadFlow AI! Your Meta WhatsApp integration is connected and working.",
        min_length=1,
        max_length=1000,
    )


@meta_integrations_router.get("/status")
async def get_meta_status(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Get Meta WhatsApp connection & active number configuration for the workspace."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    return await MetaWhatsAppService.get_status(target_org_id, session)


@meta_integrations_router.get("/connect-url")
async def get_meta_connect_url(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    """Generate a Meta (Facebook) OAuth URL for connecting WhatsApp Business Account."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    auth_url = MetaWhatsAppService.build_auth_url(target_org_id, current_user.id)
    return {"auth_url": auth_url}


@meta_integrations_router.get("/callback")
async def meta_oauth_callback(
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    """Handle Meta OAuth callback, save WABA/numbers, and notify opener popup."""
    frontend_base = settings.FRONTEND_URL.rstrip("/")
    status_flag = "error"
    if not error and code and state:
        try:
            await MetaWhatsAppService.handle_oauth_callback(code=code, state=state, session=session)
            await session.commit()
            status_flag = "connected"
        except Exception as exc:
            logger.error("Meta OAuth callback failed: %s", exc)
            await session.rollback()

    redirect_url = f"{frontend_base}/dashboard/settings?tab=integrations&meta={status_flag}"
    html_body = f"""<!DOCTYPE html>
<html>
<head><title>Meta WhatsApp Connection</title></head>
<body style="font-family:system-ui,sans-serif;background:#09090b;color:#fafafa;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="text-align:center;">
    <p>{"Meta WhatsApp connected! Closing window..." if status_flag == "connected" else "Connection failed. Redirecting..."}</p>
  </div>
  <script>
    (function() {{
      if (window.opener && !window.opener.closed) {{
        window.opener.postMessage({{ type: "META_WHATSAPP_OAUTH", status: "{status_flag}" }}, "{frontend_base}");
        window.close();
      }} else {{
        window.location.replace("{redirect_url}");
      }}
    }})();
  </script>
</body>
</html>"""
    return HTMLResponse(content=html_body)


@meta_integrations_router.post("/discover-numbers")
async def discover_meta_numbers(
    payload: MetaDiscoverNumbersRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Fetch WhatsApp Business Accounts and Phone Numbers from Meta Graph API."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    token = (payload.access_token or "").strip()
    if not token:
        active = await MetaWhatsAppService.get_active_channel(target_org_id, session)
        if active and active.access_token:
            token = active.access_token
        elif settings.WHATSAPP_ACCESS_TOKEN != "mock_whatsapp_access_token":
            token = settings.WHATSAPP_ACCESS_TOKEN

    numbers = await MetaWhatsAppService.discover_numbers(access_token=token, waba_id=payload.waba_id)
    return {"numbers": numbers}


@meta_integrations_router.post("/connect", status_code=status.HTTP_200_OK)
async def connect_meta_channel(
    payload: MetaConnectRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Validate and save Meta WhatsApp credentials and active phone number for the workspace."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaWhatsAppService.connect_channel(
        organization_id=target_org_id,
        user_id=current_user.id,
        phone_number_id=payload.phone_number_id,
        access_token=payload.access_token,
        waba_id=payload.waba_id,
        display_phone_number=payload.display_phone_number,
        verify_token=payload.verify_token,
        app_secret=payload.app_secret,
        subscribe_webhook=payload.subscribe_webhook,
        session=session,
    )
    await session.commit()
    return await MetaWhatsAppService.get_status(target_org_id, session)


@meta_integrations_router.delete("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_meta_channel(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Disconnect Meta WhatsApp integration from this workspace."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaWhatsAppService.disconnect(target_org_id, session)
    await session.commit()


@meta_integrations_router.delete("/channels/{phone_number_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_meta_channel(
    phone_number_id: str,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Remove a specific WhatsApp number from this workspace."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaWhatsAppService.remove_channel(target_org_id, phone_number_id, session)
    await session.commit()


@meta_integrations_router.post("/test-message", status_code=status.HTTP_200_OK)
async def send_meta_test_message(
    payload: MetaTestMessageRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Send a test WhatsApp message using the workspace's active Meta configuration."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    result = await MetaWhatsAppService.send_test_message(
        organization_id=target_org_id,
        to_phone=payload.to_phone,
        body=payload.message,
        session=session,
    )
    return {"status": "sent", "result": result}


@meta_integrations_router.get("/templates")
async def list_meta_templates(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Fetch WhatsApp message templates and their Meta approval status for this workspace."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    templates = await MetaWhatsAppService.list_templates(target_org_id, session)
    return {"templates": templates}


@meta_integrations_router.post("/templates", status_code=status.HTTP_201_CREATED)
async def create_meta_template(
    payload: MetaCreateTemplateRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Create and submit a WhatsApp message template to Meta for approval."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    return await MetaWhatsAppService.create_template(
        organization_id=target_org_id,
        name=payload.name,
        category=payload.category,
        language=payload.language,
        body_text=payload.body_text,
        header_text=payload.header_text,
        footer_text=payload.footer_text,
        body_examples=payload.body_examples,
        buttons=[b.model_dump() for b in payload.buttons] if payload.buttons else None,
        session=session,
    )


@meta_integrations_router.delete("/templates/{template_name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_meta_template(
    template_name: str,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a WhatsApp message template from Meta."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id,
        current_user,
        session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    await MetaWhatsAppService.delete_template(target_org_id, template_name, session)
