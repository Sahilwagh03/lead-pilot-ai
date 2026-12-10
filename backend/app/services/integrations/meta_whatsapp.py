"""Meta WhatsApp Business Account OAuth & Number Configuration Service."""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestException
from app.core.logging import logger
from app.models.organization import ChannelProvider, WhatsAppChannel
from app.services.whatsapp.client import WhatsAppClient

META_OAUTH_URL = f"https://www.facebook.com/{settings.META_GRAPH_API_VERSION}/dialog/oauth"


class MetaWhatsAppService:
    """Manages Meta WhatsApp Cloud API credentials, OAuth, and phone number bindings per organization."""

    @staticmethod
    def mask_token(token: str | None) -> str | None:
        if not token:
            return None
        t = token.strip()
        if len(t) <= 12:
            return "*" * len(t)
        return f"{t[:6]}...{t[-6:]}"

    @staticmethod
    def is_oauth_enabled() -> bool:
        return bool(
            settings.META_APP_ID
            and settings.META_APP_SECRET
            and settings.META_APP_SECRET != "mock_meta_app_secret"
        )

    @classmethod
    def build_auth_url(cls, organization_id: uuid.UUID, user_id: uuid.UUID) -> str:
        if not cls.is_oauth_enabled():
            raise BadRequestException(
                "Meta OAuth is not configured on the server (META_APP_ID / META_APP_SECRET missing). "
                "Use direct Access Token & Phone Number configuration instead."
            )

        state_payload = {
            "org_id": str(organization_id),
            "user_id": str(user_id),
            "exp": datetime.now(UTC) + timedelta(minutes=15),
            "purpose": "meta_oauth",
        }
        state = jwt.encode(state_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        params = {
            "client_id": settings.META_APP_ID,
            "redirect_uri": settings.META_REDIRECT_URI,
            "state": state,
            "response_type": "code",
            "scope": "whatsapp_business_management,whatsapp_business_messaging",
        }
        return f"{META_OAUTH_URL}?{urlencode(params)}"

    @staticmethod
    def decode_state(state: str) -> tuple[uuid.UUID, uuid.UUID]:
        try:
            payload = jwt.decode(state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
            if payload.get("purpose") != "meta_oauth":
                raise BadRequestException("Invalid OAuth state purpose")
            return uuid.UUID(payload["org_id"]), uuid.UUID(payload["user_id"])
        except Exception as exc:
            raise BadRequestException(f"Invalid or expired Meta OAuth state: {exc}") from exc

    @classmethod
    async def exchange_code_for_token(cls, code: str) -> str:
        if not cls.is_oauth_enabled():
            raise BadRequestException("Meta OAuth is not configured on the server")

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                res = await client.get(
                    f"{settings.meta_base_url}/oauth/access_token",
                    params={
                        "client_id": settings.META_APP_ID,
                        "client_secret": settings.META_APP_SECRET,
                        "redirect_uri": settings.META_REDIRECT_URI,
                        "code": code,
                    },
                )
            except httpx.HTTPError as exc:
                raise BadRequestException(
                    f"Unable to reach Meta OAuth endpoint: {exc}"
                ) from exc

            if res.status_code != 200:
                logger.error("Meta OAuth token exchange failed: %s", res.text)
                raise BadRequestException(f"Failed to exchange Meta OAuth code: {res.text[:200]}")
            data = res.json()
            short_lived_token = data.get("access_token")
            if not short_lived_token:
                raise BadRequestException("Meta OAuth response did not include an access_token")

            # Upgrade short-lived (~1-2h) OAuth token to a 60-day long-lived token
            try:
                exchange_res = await client.get(
                    f"{settings.meta_base_url}/oauth/access_token",
                    params={
                        "grant_type": "fb_exchange_token",
                        "client_id": settings.META_APP_ID,
                        "client_secret": settings.META_APP_SECRET,
                        "fb_exchange_token": str(short_lived_token),
                    },
                )
                if exchange_res.status_code == 200:
                    long_lived_token = exchange_res.json().get("access_token")
                    if long_lived_token:
                        return str(long_lived_token)
                logger.warning(
                    "Meta long-lived token exchange returned %s: %s",
                    exchange_res.status_code,
                    exchange_res.text[:200],
                )
            except httpx.HTTPError as exc:
                logger.warning("Meta long-lived token exchange failed: %s", exc)

            return str(short_lived_token)

    @classmethod
    async def get_active_channel(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> WhatsAppChannel | None:
        stmt = (
            select(WhatsAppChannel)
            .where(
                WhatsAppChannel.organization_id == organization_id,
                WhatsAppChannel.provider == ChannelProvider.META_CLOUD,
                WhatsAppChannel.status == "ACTIVE",
            )
            .order_by(WhatsAppChannel.updated_at.desc())
        )
        return (await session.execute(stmt)).scalars().first()

    @classmethod
    async def list_channels(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> list[WhatsAppChannel]:
        stmt = (
            select(WhatsAppChannel)
            .where(
                WhatsAppChannel.organization_id == organization_id,
                WhatsAppChannel.provider == ChannelProvider.META_CLOUD,
            )
            .order_by(WhatsAppChannel.updated_at.desc())
        )
        return list((await session.execute(stmt)).scalars().all())

    @classmethod
    async def get_status(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> dict[str, Any]:
        channels = await cls.list_channels(organization_id, session)
        active = next((c for c in channels if c.status == "ACTIVE"), None)

        if active:
            effective_token = active.access_token or (
                settings.WHATSAPP_ACCESS_TOKEN
                if settings.WHATSAPP_ACCESS_TOKEN != "mock_whatsapp_access_token"
                else None
            )
            return {
                "connected": True,
                "source": "database",
                "oauth_enabled": cls.is_oauth_enabled(),
                "redirect_uri": settings.META_REDIRECT_URI,
                "phone_number_id": active.phone_number_id,
                "waba_id": active.waba_id,
                "display_phone_number": active.display_phone_number,
                "verified_name": active.verified_name,
                "quality_rating": active.quality_rating,
                "status": active.status,
                "has_access_token": bool(effective_token),
                "masked_token": cls.mask_token(effective_token),
                "verify_token": active.verify_token or settings.WHATSAPP_VERIFY_TOKEN,
                "has_app_secret": bool(active.app_secret)
                or settings.META_APP_SECRET != "mock_meta_app_secret",
                "channels": [
                    {
                        "id": str(c.id),
                        "phone_number_id": c.phone_number_id,
                        "waba_id": c.waba_id,
                        "display_phone_number": c.display_phone_number,
                        "verified_name": c.verified_name,
                        "quality_rating": c.quality_rating,
                        "status": c.status,
                    }
                    for c in channels
                ],
            }

        return {
            "connected": False,
            "source": "none",
            "oauth_enabled": cls.is_oauth_enabled(),
            "redirect_uri": settings.META_REDIRECT_URI,
            "phone_number_id": None,
            "waba_id": None,
            "display_phone_number": None,
            "verified_name": None,
            "quality_rating": None,
            "status": "NOT_CONNECTED",
            "has_access_token": False,
            "masked_token": None,
            "verify_token": settings.WHATSAPP_VERIFY_TOKEN,
            "has_app_secret": settings.META_APP_SECRET != "mock_meta_app_secret",
            "channels": [],
        }

    @classmethod
    async def discover_numbers(
        cls,
        access_token: str,
        waba_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Discover WhatsApp Business Accounts and Phone Numbers accessible by the given Meta token."""
        token = access_token.strip()
        if not token or token == "mock_whatsapp_access_token":
            raise BadRequestException("A valid Meta Access Token is required to fetch phone numbers.")

        headers = {"Authorization": f"Bearer {token}"}
        wabas: list[tuple[str, str | None]] = []

        async with httpx.AsyncClient(timeout=15.0) as client:
            if waba_id and waba_id.strip():
                wabas.append((waba_id.strip(), None))
            else:
                # 1. Try /me/businesses -> owned_whatsapp_business_accounts
                biz_res = await client.get(
                    f"{settings.meta_base_url}/me/businesses",
                    headers=headers,
                    params={"fields": "id,name,owned_whatsapp_business_accounts{id,name}"},
                )
                if biz_res.status_code == 200:
                    for biz in biz_res.json().get("data", []):
                        for waba in (biz.get("owned_whatsapp_business_accounts") or {}).get("data", []):
                            if waba.get("id"):
                                wabas.append((str(waba["id"]), waba.get("name") or biz.get("name")))

                # 2. Fallback: debug_token granular_scopes if /me/businesses returned nothing
                if not wabas and cls.is_oauth_enabled():
                    dbg_res = await client.get(
                        f"{settings.meta_base_url}/debug_token",
                        params={
                            "input_token": token,
                            "access_token": f"{settings.META_APP_ID}|{settings.META_APP_SECRET}",
                        },
                    )
                    if dbg_res.status_code == 200:
                        scopes = (dbg_res.json().get("data") or {}).get("granular_scopes", [])
                        seen: set[str] = set()
                        for s in scopes:
                            if s.get("scope") in ("whatsapp_business_management", "whatsapp_business_messaging"):
                                for tid in s.get("target_ids", []):
                                    if str(tid) not in seen:
                                        seen.add(str(tid))
                                        wabas.append((str(tid), None))

                # 3. Fallback: configured env WABA ID if present
                if not wabas and settings.WHATSAPP_BUSINESS_ACCOUNT_ID != "mock_waba_id":
                    wabas.append((settings.WHATSAPP_BUSINESS_ACCOUNT_ID, None))

            if not wabas:
                raise BadRequestException(
                    "Could not auto-detect a WhatsApp Business Account (WABA) from this token. "
                    "Please enter your WABA ID and click Fetch Numbers again."
                )

            discovered: list[dict[str, Any]] = []
            seen_pn: set[str] = set()
            for wid, wname in wabas:
                pn_res = await client.get(
                    f"{settings.meta_base_url}/{wid}/phone_numbers",
                    headers=headers,
                    params={
                        "fields": "id,display_phone_number,verified_name,quality_rating,code_verification_status"
                    },
                )
                if pn_res.status_code != 200:
                    err_msg = (pn_res.json().get("error") or {}).get("message", pn_res.text[:180])
                    raise BadRequestException(f"Meta Graph API error for WABA {wid}: {err_msg}")

                for pn in pn_res.json().get("data", []):
                    pn_id = str(pn.get("id", ""))
                    if not pn_id or pn_id in seen_pn:
                        continue
                    seen_pn.add(pn_id)
                    discovered.append(
                        {
                            "waba_id": wid,
                            "waba_name": wname,
                            "phone_number_id": pn_id,
                            "display_phone_number": pn.get("display_phone_number"),
                            "verified_name": pn.get("verified_name"),
                            "quality_rating": pn.get("quality_rating"),
                            "code_verification_status": pn.get("code_verification_status"),
                        }
                    )

            return discovered

    @classmethod
    async def _fetch_phone_metadata(
        cls,
        phone_number_id: str,
        access_token: str,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=12.0) as client:
            res = await client.get(
                f"{settings.meta_base_url}/{phone_number_id.strip()}",
                headers={"Authorization": f"Bearer {access_token.strip()}"},
                params={"fields": "id,display_phone_number,verified_name,quality_rating"},
            )
            if res.status_code != 200:
                try:
                    err = (res.json().get("error") or {}).get("message", res.text[:200])
                except Exception:
                    err = res.text[:200]
                raise BadRequestException(f"Meta rejected Phone Number ID or Access Token: {err}")
            return res.json()

    @classmethod
    async def _subscribe_waba_webhook(cls, waba_id: str, access_token: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(
                    f"{settings.meta_base_url}/{waba_id.strip()}/subscribed_apps",
                    headers={"Authorization": f"Bearer {access_token.strip()}"},
                )
                if res.status_code == 200 and res.json().get("success"):
                    logger.info("Subscribed Meta app webhook for WABA %s", waba_id)
                    return True
                logger.warning("WABA webhook subscription returned %s: %s", res.status_code, res.text[:200])
        except Exception as exc:
            logger.warning("WABA webhook subscription skipped for %s: %s", waba_id, exc)
        return False

    @classmethod
    async def connect_channel(
        cls,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        phone_number_id: str,
        session: AsyncSession,
        access_token: str | None = None,
        waba_id: str | None = None,
        display_phone_number: str | None = None,
        verify_token: str | None = None,
        app_secret: str | None = None,
        subscribe_webhook: bool = True,
    ) -> WhatsAppChannel:
        pn_id = phone_number_id.strip()
        if not pn_id:
            raise BadRequestException("Phone Number ID is required")

        # Resolve token: new input -> existing org channel token -> env token
        existing_active = await cls.get_active_channel(organization_id, session)
        resolved_token = (access_token or "").strip()
        if not resolved_token and existing_active and existing_active.access_token:
            resolved_token = existing_active.access_token
        if not resolved_token and settings.WHATSAPP_ACCESS_TOKEN != "mock_whatsapp_access_token":
            resolved_token = settings.WHATSAPP_ACCESS_TOKEN

        if not resolved_token:
            raise BadRequestException("Meta Access Token is required to connect a WhatsApp number.")

        # Validate Phone Number ID + Access Token live against Meta Graph API
        meta_info = await cls._fetch_phone_metadata(pn_id, resolved_token)
        resolved_display = (
            meta_info.get("display_phone_number")
            or (display_phone_number.strip() if display_phone_number else None)
        )
        resolved_name = meta_info.get("verified_name")
        resolved_quality = meta_info.get("quality_rating")

        resolved_waba = (waba_id or "").strip() or (
            existing_active.waba_id if existing_active else None
        )
        if subscribe_webhook and resolved_waba:
            await cls._subscribe_waba_webhook(resolved_waba, resolved_token)

        # Ensure phone_number_id isn't owned by a DIFFERENT organization
        existing_by_pn = (
            await session.execute(
                select(WhatsAppChannel).where(WhatsAppChannel.phone_number_id == pn_id)
            )
        ).scalar_one_or_none()
        if existing_by_pn and existing_by_pn.organization_id != organization_id:
            raise BadRequestException(
                "This Phone Number ID is already connected to another workspace."
            )

        # Deactivate other channels in this organization so only one is ACTIVE
        await session.execute(
            update(WhatsAppChannel)
            .where(
                WhatsAppChannel.organization_id == organization_id,
                WhatsAppChannel.phone_number_id != pn_id,
            )
            .values(status="INACTIVE")
        )

        if existing_by_pn:
            existing_by_pn.waba_id = resolved_waba
            existing_by_pn.display_phone_number = resolved_display
            existing_by_pn.verified_name = resolved_name
            existing_by_pn.quality_rating = resolved_quality
            existing_by_pn.access_token = resolved_token
            if verify_token is not None:
                existing_by_pn.verify_token = verify_token.strip() or None
            if app_secret is not None:
                existing_by_pn.app_secret = app_secret.strip() or None
            existing_by_pn.connected_by = user_id
            existing_by_pn.status = "ACTIVE"
            channel = existing_by_pn
        else:
            channel = WhatsAppChannel(
                organization_id=organization_id,
                provider=ChannelProvider.META_CLOUD,
                phone_number_id=pn_id,
                waba_id=resolved_waba,
                display_phone_number=resolved_display,
                verified_name=resolved_name,
                quality_rating=resolved_quality,
                access_token=resolved_token,
                verify_token=verify_token.strip() if verify_token and verify_token.strip() else None,
                app_secret=app_secret.strip() if app_secret and app_secret.strip() else None,
                connected_by=user_id,
                status="ACTIVE",
            )
            session.add(channel)

        await session.flush()
        return channel

    @classmethod
    async def handle_oauth_callback(
        cls,
        code: str,
        state: str,
        session: AsyncSession,
    ) -> WhatsAppChannel:
        org_id, user_id = cls.decode_state(state)
        access_token = await cls.exchange_code_for_token(code)
        numbers = await cls.discover_numbers(access_token)
        if not numbers:
            raise BadRequestException("No WhatsApp phone numbers found on this Meta account.")
        # Save secondary numbers first as INACTIVE, then activate the first number
        for extra in numbers[1:]:
            await cls.connect_channel(
                organization_id=org_id,
                user_id=user_id,
                phone_number_id=extra["phone_number_id"],
                waba_id=extra.get("waba_id"),
                display_phone_number=extra.get("display_phone_number"),
                access_token=access_token,
                subscribe_webhook=False,
                session=session,
            )
        first = numbers[0]
        return await cls.connect_channel(
            organization_id=org_id,
            user_id=user_id,
            phone_number_id=first["phone_number_id"],
            waba_id=first.get("waba_id"),
            display_phone_number=first.get("display_phone_number"),
            access_token=access_token,
            session=session,
        )

    @classmethod
    async def disconnect(cls, organization_id: uuid.UUID, session: AsyncSession) -> None:
        channels = await cls.list_channels(organization_id, session)
        for ch in channels:
            await session.delete(ch)
        await session.flush()

    @classmethod
    async def remove_channel(
        cls,
        organization_id: uuid.UUID,
        phone_number_id: str,
        session: AsyncSession,
    ) -> None:
        """Remove a single WhatsApp channel from an organization and promote another if it was active."""
        ch = (
            await session.execute(
                select(WhatsAppChannel).where(
                    WhatsAppChannel.organization_id == organization_id,
                    WhatsAppChannel.phone_number_id == phone_number_id.strip(),
                )
            )
        ).scalar_one_or_none()
        if not ch:
            return
        was_active = ch.status == "ACTIVE"
        await session.delete(ch)
        await session.flush()

        if was_active:
            remaining = await cls.list_channels(organization_id, session)
            if remaining:
                remaining[0].status = "ACTIVE"
                await session.flush()

    @classmethod
    async def send_test_message(
        cls,
        organization_id: uuid.UUID,
        to_phone: str,
        body: str,
        session: AsyncSession,
    ) -> dict[str, Any]:
        client = await WhatsAppClient.for_organization(organization_id, session)
        return await client.send_text_message(to_phone=to_phone, body=body)

    @classmethod
    async def _resolve_waba_and_token(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> tuple[str, str]:
        """Resolve WABA ID and Meta access token for the organization."""
        channels = await cls.list_channels(organization_id, session)
        active = next((c for c in channels if c.status == "ACTIVE" and c.waba_id), None)
        fallback_ch = active or next((c for c in channels if c.waba_id), None)

        waba_id = fallback_ch.waba_id if fallback_ch else None
        token = fallback_ch.access_token if fallback_ch else None

        if not token and settings.WHATSAPP_ACCESS_TOKEN != "mock_whatsapp_access_token":
            token = settings.WHATSAPP_ACCESS_TOKEN
        if not waba_id and settings.WHATSAPP_BUSINESS_ACCOUNT_ID != "mock_waba_id":
            waba_id = settings.WHATSAPP_BUSINESS_ACCOUNT_ID

        if not token or not waba_id:
            raise BadRequestException(
                "Meta WhatsApp Business Account (WABA ID & Access Token) is not connected for this workspace."
            )
        return waba_id.strip(), token.strip()

    @staticmethod
    def _normalize_template(raw: dict[str, Any]) -> dict[str, Any]:
        components = raw.get("components") or []
        header_text: str | None = None
        header_format = "NONE"
        body_text = ""
        footer_text: str | None = None
        buttons: list[dict[str, Any]] = []

        for comp in components:
            ctype = str(comp.get("type", "")).upper()
            if ctype == "HEADER":
                header_format = str(comp.get("format") or "TEXT").upper()
                if comp.get("text"):
                    header_text = str(comp["text"])
            elif ctype == "BODY" and comp.get("text"):
                body_text = str(comp["text"])
            elif ctype == "FOOTER" and comp.get("text"):
                footer_text = str(comp["text"])
            elif ctype == "BUTTONS":
                buttons = list(comp.get("buttons") or [])

        var_indices = sorted(
            {int(m) for m in re.findall(r"\{\{(\d+)\}\}", body_text)}
        )

        return {
            "id": str(raw.get("id", "")),
            "name": str(raw.get("name", "")),
            "status": str(raw.get("status", "UNKNOWN")),
            "category": str(raw.get("category", "UTILITY")),
            "language": str(raw.get("language", "en")),
            "rejected_reason": raw.get("rejected_reason"),
            "header_format": header_format,
            "header_text": header_text,
            "body_text": body_text,
            "footer_text": footer_text,
            "buttons": buttons,
            "variable_count": len(var_indices),
            "components": components,
        }

    @classmethod
    async def list_templates(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> list[dict[str, Any]]:
        waba_id, token = await cls._resolve_waba_and_token(organization_id, session)
        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                res = await client.get(
                    f"{settings.meta_base_url}/{waba_id}/message_templates",
                    headers={"Authorization": f"Bearer {token}"},
                    params={
                        "fields": "id,name,status,category,language,components,rejected_reason",
                        "limit": "100",
                    },
                )
            except httpx.HTTPError as exc:
                raise BadRequestException(
                    f"Unable to reach Meta Graph API right now: {exc}"
                ) from exc
            if res.status_code != 200:
                try:
                    err = (res.json().get("error") or {}).get("message", res.text[:200])
                except Exception:
                    err = res.text[:200]
                raise BadRequestException(f"Failed to fetch Meta templates: {err}")
            items = res.json().get("data", [])
            return [cls._normalize_template(item) for item in items]

    @classmethod
    async def create_template(
        cls,
        organization_id: uuid.UUID,
        name: str,
        category: str,
        language: str,
        body_text: str,
        session: AsyncSession,
        header_text: str | None = None,
        footer_text: str | None = None,
        body_examples: list[str] | None = None,
        buttons: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        waba_id, token = await cls._resolve_waba_and_token(organization_id, session)

        clean_name = re.sub(r"[^a-z0-9_]", "_", name.strip().lower())
        clean_name = re.sub(r"_+", "_", clean_name).strip("_")
        if not clean_name:
            raise BadRequestException("Template name must contain letters or numbers.")

        clean_body = body_text.strip()
        if not clean_body:
            raise BadRequestException("Template body text is required.")

        components: list[dict[str, Any]] = []
        if header_text and header_text.strip():
            components.append(
                {
                    "type": "HEADER",
                    "format": "TEXT",
                    "text": header_text.strip(),
                }
            )

        body_comp: dict[str, Any] = {"type": "BODY", "text": clean_body}
        placeholders = sorted({int(m) for m in re.findall(r"\{\{(\d+)\}\}", clean_body)})
        if placeholders:
            provided = [str(v).strip() for v in (body_examples or []) if str(v).strip()]
            samples = [
                provided[idx] if idx < len(provided) else f"Sample {p}"
                for idx, p in enumerate(placeholders)
            ]
            body_comp["example"] = {"body_text": [samples]}
        components.append(body_comp)

        if footer_text and footer_text.strip():
            components.append({"type": "FOOTER", "text": footer_text.strip()})

        if buttons:
            clean_buttons: list[dict[str, Any]] = []
            for btn in buttons[:3]:
                btype = str(btn.get("type", "QUICK_REPLY")).upper()
                btext = str(btn.get("text", "")).strip()
                if not btext:
                    continue
                if btype == "URL" and btn.get("url"):
                    clean_buttons.append(
                        {"type": "URL", "text": btext, "url": str(btn["url"]).strip()}
                    )
                elif btype == "PHONE_NUMBER" and btn.get("phone_number"):
                    clean_buttons.append(
                        {
                            "type": "PHONE_NUMBER",
                            "text": btext,
                            "phone_number": str(btn["phone_number"]).strip(),
                        }
                    )
                else:
                    clean_buttons.append({"type": "QUICK_REPLY", "text": btext})
            if clean_buttons:
                components.append({"type": "BUTTONS", "buttons": clean_buttons})

        payload = {
            "name": clean_name,
            "language": language.strip() or "en_US",
            "category": category.strip().upper(),
            "components": components,
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                res = await client.post(
                    f"{settings.meta_base_url}/{waba_id}/message_templates",
                    headers={"Authorization": f"Bearer {token}"},
                    json=payload,
                )
            except httpx.HTTPError as exc:
                raise BadRequestException(
                    f"Unable to reach Meta Graph API right now: {exc}"
                ) from exc
            if res.status_code not in (200, 201):
                try:
                    err_obj = res.json().get("error") or {}
                    err = err_obj.get("error_user_msg") or err_obj.get("message") or res.text[:250]
                except Exception:
                    err = res.text[:250]
                raise BadRequestException(f"Meta rejected template submission: {err}")
            data = res.json()
            return {
                "id": str(data.get("id", "")),
                "name": clean_name,
                "status": str(data.get("status", "PENDING")),
                "category": str(data.get("category", payload["category"])),
                "language": payload["language"],
            }

    @classmethod
    async def delete_template(
        cls,
        organization_id: uuid.UUID,
        template_name: str,
        session: AsyncSession,
    ) -> None:
        waba_id, token = await cls._resolve_waba_and_token(organization_id, session)
        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                res = await client.delete(
                    f"{settings.meta_base_url}/{waba_id}/message_templates",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"name": template_name.strip()},
                )
            except httpx.HTTPError as exc:
                raise BadRequestException(
                    f"Unable to reach Meta Graph API right now: {exc}"
                ) from exc
            if res.status_code not in (200, 204):
                try:
                    err = (res.json().get("error") or {}).get("message", res.text[:200])
                except Exception:
                    err = res.text[:200]
                raise BadRequestException(f"Failed to delete Meta template: {err}")
