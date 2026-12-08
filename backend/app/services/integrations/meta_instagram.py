"""Separate Instagram Unified Login OAuth & Channel Management Service."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestException
from app.core.logging import logger
from app.models.organization import InstagramChannel

META_DIALOG_OAUTH_URL = "https://www.facebook.com/dialog/oauth"


class MetaInstagramService:
    """Manages Instagram Unified Login OAuth and channel credentials per organization."""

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
            settings.INSTAGRAM_LOGIN_CONFIG_ID
            and settings.META_APP_ID
            and settings.META_APP_SECRET
            and settings.META_APP_SECRET != "mock_meta_app_secret"
        )

    @classmethod
    def build_auth_url(cls, organization_id: uuid.UUID, user_id: uuid.UUID) -> str:
        if not cls.is_oauth_enabled():
            raise BadRequestException(
                "Instagram Unified Login is not configured on the server (INSTAGRAM_LOGIN_CONFIG_ID missing). "
                "You can still connect using a direct Instagram Access Token."
            )

        state_payload = {
            "org_id": str(organization_id),
            "user_id": str(user_id),
            "exp": datetime.now(UTC) + timedelta(minutes=15),
            "purpose": "instagram_oauth",
        }
        state = jwt.encode(state_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        params = {
            "client_id": settings.META_APP_ID,
            "redirect_uri": settings.INSTAGRAM_REDIRECT_URI,
            "config_id": settings.INSTAGRAM_LOGIN_CONFIG_ID,
            "display": "popup",
            "response_type": "code",
            "override_default_response_type": "true",
            "state": state,
        }
        return f"{META_DIALOG_OAUTH_URL}?{urlencode(params)}"

    @staticmethod
    def decode_state(state: str) -> tuple[uuid.UUID, uuid.UUID]:
        try:
            payload = jwt.decode(state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
            if payload.get("purpose") != "instagram_oauth":
                raise BadRequestException("Invalid OAuth state purpose")
            return uuid.UUID(payload["org_id"]), uuid.UUID(payload["user_id"])
        except Exception as exc:
            raise BadRequestException(f"Invalid or expired Instagram OAuth state: {exc}") from exc

    @classmethod
    async def exchange_code_and_connect(
        cls,
        code: str,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        session: AsyncSession,
    ) -> InstagramChannel:
        if not cls.is_oauth_enabled():
            raise BadRequestException("Instagram Unified Login is not configured on the server")

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                res = await client.get(
                    f"{settings.meta_base_url}/oauth/access_token",
                    params={
                        "client_id": settings.META_APP_ID,
                        "client_secret": settings.META_APP_SECRET,
                        "redirect_uri": settings.INSTAGRAM_REDIRECT_URI,
                        "code": code,
                    },
                )
            except httpx.HTTPError as exc:
                raise BadRequestException(f"Unable to reach Meta OAuth endpoint: {exc}") from exc

            if res.status_code != 200:
                logger.error("Instagram Unified Login code exchange failed: %s", res.text)
                raise BadRequestException(f"Failed to exchange Instagram OAuth code: {res.text[:200]}")

            data = res.json()
            access_token = data.get("access_token")
            if not access_token:
                raise BadRequestException("Meta OAuth response did not include an access_token")

            expires_in = data.get("expires_in")
            expires_at = (
                datetime.now(UTC) + timedelta(seconds=int(expires_in))
                if expires_in
                else None  # SUAT (System-User Access Token) does not expire
            )

        return await cls.connect_with_token(
            organization_id=organization_id,
            user_id=user_id,
            access_token=str(access_token),
            token_expires_at=expires_at,
            session=session,
        )

    @classmethod
    async def fetch_profile(cls, access_token: str) -> dict[str, Any]:
        """Resolve Instagram Business profile via Unified Login (FB Graph /me/accounts) or IG Graph (/me)."""
        token = access_token.strip()
        async with httpx.AsyncClient(timeout=15.0) as client:
            # 1. Try Unified Login / Facebook Graph API (/me/accounts -> instagram_business_account)
            try:
                fb_res = await client.get(
                    f"{settings.meta_base_url}/me/accounts",
                    params={
                        "fields": "id,name,access_token,instagram_business_account{id,username,name,profile_picture_url}",
                        "access_token": token,
                    },
                )
                if fb_res.status_code == 200:
                    pages = fb_res.json().get("data") or []
                    for page in pages:
                        ig = page.get("instagram_business_account")
                        if ig and ig.get("id"):
                            # Prefer Page-scoped token if available, otherwise keep SUAT/user token
                            effective_token = page.get("access_token") or token
                            return {
                                "user_id": str(ig["id"]),
                                "username": ig.get("username"),
                                "name": ig.get("name") or page.get("name"),
                                "profile_picture_url": ig.get("profile_picture_url"),
                                "effective_token": str(effective_token),
                                "page_id": str(page["id"]),
                            }
            except httpx.HTTPError:
                pass

            # 2. Fallback to Instagram Graph API (/me) for direct IG tokens
            try:
                ig_res = await client.get(
                    f"{settings.instagram_graph_base_url}/me",
                    params={
                        "fields": "user_id,username,name,profile_picture_url",
                        "access_token": token,
                    },
                )
            except httpx.HTTPError as exc:
                raise BadRequestException(f"Unable to reach Instagram Graph API: {exc}") from exc

            if ig_res.status_code != 200:
                try:
                    err = (ig_res.json().get("error") or {}).get("message", ig_res.text[:200])
                except Exception:
                    err = ig_res.text[:200]
                raise BadRequestException(
                    f"Could not find a linked Instagram Business account or valid token: {err}"
                )

            data = ig_res.json()
            data["effective_token"] = token
            return data

    @classmethod
    async def connect_with_token(
        cls,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        access_token: str,
        session: AsyncSession,
        token_expires_at: datetime | None = None,
        auto_reply_requests: bool = True,
    ) -> InstagramChannel:
        profile = await cls.fetch_profile(access_token)
        ig_account_id = str(profile.get("user_id") or profile.get("id") or "").strip()
        if not ig_account_id:
            raise BadRequestException("Could not resolve Instagram account ID from profile.")

        effective_token = str(profile.get("effective_token") or access_token).strip()
        page_id = profile.get("page_id")

        # Best-effort subscribe Page to messaging webhooks if connected via Unified Login
        if page_id:
            async with httpx.AsyncClient(timeout=10.0) as client:
                try:
                    await client.post(
                        f"{settings.meta_base_url}/{page_id}/subscribed_apps",
                        params={
                            "subscribed_fields": "messages,messaging_postbacks",
                            "access_token": effective_token,
                        },
                    )
                except httpx.HTTPError as exc:
                    logger.warning("Failed to subscribe Page %s to Instagram webhooks: %s", page_id, exc)

        existing = (
            await session.execute(
                select(InstagramChannel).where(
                    InstagramChannel.instagram_account_id == ig_account_id
                )
            )
        ).scalar_one_or_none()

        if existing:
            existing.organization_id = organization_id
            existing.username = profile.get("username")
            existing.name = profile.get("name")
            existing.profile_picture_url = profile.get("profile_picture_url")
            existing.access_token = effective_token
            existing.token_expires_at = token_expires_at
            existing.auto_reply_requests = auto_reply_requests
            existing.connected_by = user_id
            existing.status = "ACTIVE"
            channel = existing
        else:
            channel = InstagramChannel(
                organization_id=organization_id,
                instagram_account_id=ig_account_id,
                username=profile.get("username"),
                name=profile.get("name"),
                profile_picture_url=profile.get("profile_picture_url"),
                access_token=effective_token,
                token_expires_at=token_expires_at,
                verify_token=settings.INSTAGRAM_VERIFY_TOKEN,
                auto_reply_requests=auto_reply_requests,
                connected_by=user_id,
                status="ACTIVE",
            )
            session.add(channel)

        await session.commit()
        await session.refresh(channel)
        return channel

    @classmethod
    async def get_active_channel(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> InstagramChannel | None:
        stmt = (
            select(InstagramChannel)
            .where(
                InstagramChannel.organization_id == organization_id,
                InstagramChannel.status == "ACTIVE",
            )
            .order_by(InstagramChannel.updated_at.desc())
        )
        return (await session.execute(stmt)).scalars().first()

    @classmethod
    async def get_status(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> dict[str, Any]:
        channel = await cls.get_active_channel(organization_id, session)
        if not channel:
            return {
                "connected": False,
                "oauth_enabled": cls.is_oauth_enabled(),
                "redirect_uri": settings.INSTAGRAM_REDIRECT_URI,
                "verify_token": settings.INSTAGRAM_VERIFY_TOKEN,
                "account": None,
            }

        return {
            "connected": True,
            "oauth_enabled": cls.is_oauth_enabled(),
            "redirect_uri": settings.INSTAGRAM_REDIRECT_URI,
            "verify_token": channel.verify_token or settings.INSTAGRAM_VERIFY_TOKEN,
            "account": {
                "id": str(channel.id),
                "instagram_account_id": channel.instagram_account_id,
                "username": channel.username,
                "name": channel.name,
                "profile_picture_url": channel.profile_picture_url,
                "auto_reply_requests": channel.auto_reply_requests,
                "token_expires_at": channel.token_expires_at.isoformat() if channel.token_expires_at else None,
                "masked_token": cls.mask_token(channel.access_token),
                "status": channel.status,
            },
        }

    @classmethod
    async def refresh_long_lived_token(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> InstagramChannel:
        channel = await cls.get_active_channel(organization_id, session)
        if not channel or not channel.access_token:
            raise BadRequestException("No active Instagram channel found to refresh.")

        if channel.token_expires_at is None:
            # System-user access tokens (SUAT) do not expire
            return channel

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                res = await client.get(
                    "https://graph.instagram.com/refresh_access_token",
                    params={
                        "grant_type": "ig_refresh_token",
                        "access_token": channel.access_token,
                    },
                )
            except httpx.HTTPError as exc:
                raise BadRequestException(f"Unable to reach Instagram refresh endpoint: {exc}") from exc

            if res.status_code != 200:
                raise BadRequestException(f"Failed to refresh Instagram token: {res.text[:200]}")

            data = res.json()
            if data.get("access_token"):
                channel.access_token = str(data["access_token"])
                expires_in = int(data.get("expires_in") or 5184000)
                channel.token_expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
                await session.commit()
                await session.refresh(channel)
        return channel

    @classmethod
    async def update_settings(
        cls,
        organization_id: uuid.UUID,
        auto_reply_requests: bool,
        session: AsyncSession,
    ) -> InstagramChannel:
        channel = await cls.get_active_channel(organization_id, session)
        if not channel:
            raise BadRequestException("No active Instagram channel connected.")
        channel.auto_reply_requests = auto_reply_requests
        await session.commit()
        await session.refresh(channel)
        return channel

    @classmethod
    async def disconnect(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> None:
        channel = await cls.get_active_channel(organization_id, session)
        if channel:
            channel.status = "DISCONNECTED"
            channel.access_token = None
            await session.commit()
