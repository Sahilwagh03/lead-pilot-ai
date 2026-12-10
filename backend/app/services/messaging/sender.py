"""Outbound sends for broadcasts and follow-ups: template or free text, persisted as messages."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import WhatsAppAPIError
from app.models.base import utc_now
from app.models.conversation import Conversation
from app.models.lead import Lead
from app.models.message import DeliveryStatus, Message, MessageDirection, MessageType, SenderType
from app.models.messaging import MediaAsset, MessagingSettings
from app.models.organization import Organization
from app.repositories.conversation_repository import ConversationRepository
from app.services.messaging.media import ensure_meta_media_id, invalidate_meta_media_id
from app.services.messaging.template_renderer import (
    RenderContext,
    build_components,
    missing_variables,
    render_preview,
    resolve_variables,
)
from app.services.whatsapp.client import WhatsAppClient

# Meta error codes that are permanent for this recipient (no retry).
UNDELIVERABLE_CODES = {"131026", "131021", "131051", "131052", "100"}
FREQUENCY_CAP_CODES = {"131049"}
MEDIA_ERROR_CODES = {"131053", "131052"}


@dataclass
class SendResult:
    ok: bool
    message: Message | None = None
    wamid: str | None = None
    error_code: str | None = None
    error_title: str | None = None
    retryable: bool = False


def meta_error(exc: WhatsAppAPIError) -> tuple[str | None, str]:
    details = getattr(exc, "details", None) or {}
    err = details.get("meta_error") or {}
    code = err.get("code")
    return (str(code) if code is not None else None, str(err.get("message") or exc)[:500])


async def get_conversation(session: AsyncSession, lead: Lead) -> Conversation:
    conv, _ = await ConversationRepository(session).get_or_create_by_lead_id(lead.id)
    if conv.organization_id is None:
        conv.organization_id = lead.organization_id
    return conv


def window_open(conv: Conversation | None, now: datetime | None = None) -> bool:
    now = now or utc_now()
    return bool(conv and conv.customer_service_window_expires_at and conv.customer_service_window_expires_at > now)


async def business_name(session: AsyncSession, org_id: uuid.UUID) -> str | None:
    org = await session.get(Organization, org_id)
    return org.name if org else None


async def marketing_sends_since(session: AsyncSession, lead_id: uuid.UUID, since: datetime) -> int:
    return (await session.execute(
        select(func.count(Message.id)).join(Conversation, Conversation.id == Message.conversation_id).where(
            Conversation.lead_id == lead_id,
            Message.origin_type == "BROADCAST",
            Message.direction == MessageDirection.OUTBOUND,
            Message.created_at >= since,
            Message.delivery_status != DeliveryStatus.FAILED,
        )
    )).scalar_one()


async def over_frequency_cap(session: AsyncSession, lead: Lead, cfg: MessagingSettings) -> bool:
    if cfg.marketing_frequency_cap_count <= 0:
        return False
    since = utc_now() - timedelta(days=max(cfg.marketing_frequency_cap_days, 1))
    return await marketing_sends_since(session, lead.id, since) >= cfg.marketing_frequency_cap_count


async def resolve_header_media(
    session: AsyncSession, header_media: dict[str, Any] | None, client: WhatsAppClient
) -> dict[str, Any] | None:
    """{"asset_id": ...} → {"kind", "id", "filename"}; {"link": ...} passes through."""
    if not header_media:
        return None
    if header_media.get("asset_id"):
        asset = await session.get(MediaAsset, uuid.UUID(str(header_media["asset_id"])))
        if not asset:
            raise ValueError("The header media file was deleted.")
        media_id = await ensure_meta_media_id(session, asset, client)
        return {"kind": asset.kind, "id": media_id, "filename": asset.file_name, "asset_id": str(asset.id)}
    return header_media


def _persist(
    session: AsyncSession, conv: Conversation, lead: Lead, content: str, mtype: MessageType,
    origin_type: str, origin_id: uuid.UUID, wamid: str | None, status: DeliveryStatus, meta: dict[str, Any],
) -> Message:
    now = utc_now()
    msg = Message(
        organization_id=lead.organization_id,
        conversation_id=conv.id,
        whatsapp_message_id=wamid,
        direction=MessageDirection.OUTBOUND,
        sender_type=SenderType.AUTOMATION,
        message_type=mtype,
        content=content,
        media_metadata=meta,
        delivery_status=status,
        sent_at=now if wamid else None,
        origin_type=origin_type,
        origin_id=origin_id,
    )
    session.add(msg)
    conv.last_message_at = now
    return msg


async def send_template(
    session: AsyncSession,
    client: WhatsAppClient,
    lead: Lead,
    conv: Conversation,
    snapshot: dict[str, Any],
    variable_mapping: dict[str, Any],
    header_media: dict[str, Any] | None,
    ctx: RenderContext,
    origin_type: str,
    origin_id: uuid.UUID,
) -> SendResult:
    values = resolve_variables(variable_mapping, lead, ctx)
    missing = missing_variables(snapshot, values)
    if missing:
        return SendResult(ok=False, error_code="MISSING_VARIABLES", error_title=f"Missing: {', '.join(missing)}")
    resolved_media = await resolve_header_media(session, header_media, client)
    components = build_components(snapshot, values, resolved_media)
    preview = render_preview(snapshot, values)
    meta = {
        "template_name": snapshot.get("name"), "language": snapshot.get("language"),
        "category": snapshot.get("category"), "variables": values,
    }
    try:
        res = await client.send_template_message(
            lead.whatsapp_phone or "", snapshot["name"], snapshot.get("language") or "en", components
        )
    except WhatsAppAPIError as exc:
        code, title = meta_error(exc)
        if code in MEDIA_ERROR_CODES and resolved_media and resolved_media.get("asset_id"):
            asset = await session.get(MediaAsset, uuid.UUID(resolved_media["asset_id"]))
            if asset:
                invalidate_meta_media_id(asset)
        retryable = code is None or code in {"4", "80007", "130429", "131000", "131048", "131056", "1", "2"}
        msg = _persist(session, conv, lead, preview, MessageType.TEMPLATE, origin_type, origin_id, None,
                       DeliveryStatus.FAILED, {**meta, "send_error": {"code": code, "title": title}})
        return SendResult(ok=False, message=msg, error_code=code, error_title=title, retryable=retryable)
    wamid = ((res.get("messages") or [{}])[0]).get("id")
    msg = _persist(session, conv, lead, preview, MessageType.TEMPLATE, origin_type, origin_id, wamid,
                   DeliveryStatus.SENT, meta)
    return SendResult(ok=True, message=msg, wamid=wamid)


async def send_text(
    session: AsyncSession, client: WhatsAppClient, lead: Lead, conv: Conversation, text: str,
    origin_type: str, origin_id: uuid.UUID,
) -> SendResult:
    try:
        res = await client.send_text_message(lead.whatsapp_phone or "", text)
    except WhatsAppAPIError as exc:
        code, title = meta_error(exc)
        msg = _persist(session, conv, lead, text, MessageType.TEXT, origin_type, origin_id, None,
                       DeliveryStatus.FAILED, {"send_error": {"code": code, "title": title}})
        return SendResult(ok=False, message=msg, error_code=code, error_title=title, retryable=code is None)
    wamid = ((res.get("messages") or [{}])[0]).get("id")
    msg = _persist(session, conv, lead, text, MessageType.TEXT, origin_type, origin_id, wamid, DeliveryStatus.SENT, {})
    return SendResult(ok=True, message=msg, wamid=wamid)


def fill_text(text: str, lead: Lead, ctx: RenderContext) -> str:
    """Free-text follow-ups support {{name}}, {{first_name}}, {{business_name}}, {{meeting_time}}, {{meeting_link}}, {{field_key}}."""
    import re

    first = (lead.name or "").strip().split(" ")[0] if lead.name else ""
    values = {
        "name": lead.name or "there", "first_name": first or "there", "business_name": ctx.business_name or "",
        "meeting_time": ctx.meeting_time or "", "meeting_link": ctx.meeting_link or "",
        **{k: str(v) for k, v in (lead.custom_fields or {}).items()},
    }
    return re.sub(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", lambda m: values.get(m.group(1), ""), text).strip()
