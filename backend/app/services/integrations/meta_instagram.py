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
        """Exchange the Unified Login code for a token and connect the assigned Instagram account.

        With a Unified Login configuration (Facebook Login for Business, token type
        "System-user access token"), Meta returns a Business Integration System User
        token scoped to the Instagram accounts the user picked in the dialog. No
        Facebook Page is involved.
        """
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
            access_token = str(access_token)

            expires_at = await cls._resolve_token_expiry(client, access_token, data.get("expires_in"))

        return await cls.connect_with_token(
            organization_id=organization_id,
            user_id=user_id,
            access_token=access_token,
            token_expires_at=expires_at,
            session=session,
        )

    @staticmethod
    async def _resolve_token_expiry(
        client: httpx.AsyncClient,
        access_token: str,
        expires_in: Any,
    ) -> datetime | None:
        """Work out when a Meta token expires; None means it never expires (system-user token)."""
        if expires_in:
            try:
                return datetime.now(UTC) + timedelta(seconds=int(expires_in))
            except (TypeError, ValueError):
                pass

        # The code exchange often omits expires_in; ask debug_token for the real value.
        try:
            res = await client.get(
                f"{settings.meta_base_url}/debug_token",
                params={
                    "input_token": access_token,
                    "access_token": f"{settings.META_APP_ID}|{settings.META_APP_SECRET}",
                },
            )
            if res.status_code == 200:
                info = res.json().get("data") or {}
                scopes = info.get("scopes") or []
                if "instagram_manage_messages" not in scopes:
                    logger.warning(
                        "Instagram Unified Login token is missing instagram_manage_messages (scopes=%s); "
                        "DM replies will fail until the login configuration includes it.",
                        scopes,
                    )
                expires_ts = int(info.get("expires_at") or 0)
                if expires_ts > 0:
                    return datetime.fromtimestamp(expires_ts, tz=UTC)
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.warning("Instagram debug_token lookup failed: %s", exc)
        return None

    @staticmethod
    async def _list_assigned_instagram_accounts(
        client: httpx.AsyncClient,
        token: str,
    ) -> list[dict[str, Any]]:
        """Unified Login: Instagram accounts the system-user token was granted (no Page needed)."""
        accounts: list[dict[str, Any]] = []
        url: str | None = f"{settings.meta_base_url}/me/assigned_instagram_accounts"
        params: dict[str, str] | None = {
            "fields": "id,username,name,profile_picture_url",
            "limit": "100",
            "access_token": token,
        }
        # Follow pagination, but cap it so a bad response can't loop forever.
        for _ in range(10):
            if not url:
                break
            res = await client.get(url, params=params)
            if res.status_code != 200:
                logger.info(
                    "assigned_instagram_accounts returned %s: %s", res.status_code, res.text[:200]
                )
                break
            body = res.json()
            accounts.extend(a for a in (body.get("data") or []) if a.get("id"))
            url = (body.get("paging") or {}).get("next")
            params = None  # paging.next already carries the query string
        return accounts

    @classmethod
    async def fetch_profile(cls, access_token: str) -> dict[str, Any]:
        """Resolve the Instagram professional account behind a token.

        Order:
          1. Unified Login system-user token -> /me/assigned_instagram_accounts (no Page).
          2. Legacy Facebook Login user token -> /me/accounts -> Page.instagram_business_account.
          3. Direct Instagram Login token (IG...) -> graph.instagram.com/me.
        """
        token = access_token.strip()
        is_ig_direct = token.startswith("IG")
        async with httpx.AsyncClient(timeout=15.0) as client:
            if not is_ig_direct:
                # 1. Unified Login (Page-free)
                try:
                    assigned = await cls._list_assigned_instagram_accounts(client, token)
                except httpx.HTTPError as exc:
                    logger.warning("Unified Login account discovery failed: %s", exc)
                    assigned = []
                if assigned:
                    if len(assigned) > 1:
                        logger.warning(
                            "Unified Login token grants %d Instagram accounts; connecting the first (%s). "
                            "Pick a single Instagram account in the login dialog to control this.",
                            len(assigned),
                            assigned[0].get("username") or assigned[0]["id"],
                        )
                    ig = assigned[0]
                    return {
                        "user_id": str(ig["id"]),
                        "username": ig.get("username"),
                        "name": ig.get("name"),
                        "profile_picture_url": ig.get("profile_picture_url"),
                        "effective_token": token,
                        "page_id": None,
                    }

                # 2. Legacy Page-linked account (Facebook Login user token)
                try:
                    fb_res = await client.get(
                        f"{settings.meta_base_url}/me/accounts",
                        params={
                            "fields": "id,name,access_token,instagram_business_account{id,username,name,profile_picture_url}",
                            "access_token": token,
                        },
                    )
                    if fb_res.status_code == 200:
                        for page in fb_res.json().get("data") or []:
                            ig = page.get("instagram_business_account")
                            if ig and ig.get("id"):
                                return {
                                    "user_id": str(ig["id"]),
                                    "username": ig.get("username"),
                                    "name": ig.get("name") or page.get("name"),
                                    "profile_picture_url": ig.get("profile_picture_url"),
                                    "effective_token": str(page.get("access_token") or token),
                                    "page_id": str(page["id"]),
                                }
                except httpx.HTTPError:
                    pass

                raise BadRequestException(
                    "No Instagram professional account was shared with LeadFlow AI. In the Meta login "
                    "window, select your business portfolio and an Instagram account (Business or "
                    "Creator) that has been added to that portfolio in Meta Business Suite."
                )

            # 3. Direct Instagram Login token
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

        await cls._subscribe_webhooks(ig_account_id, page_id, effective_token)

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

    @staticmethod
    async def _subscribe_webhooks(ig_account_id: str, page_id: str | None, token: str) -> None:
        """Best-effort: subscribe the connected account to this app's messaging webhooks.

        - Legacy Page-linked accounts subscribe through the Page.
        - Unified Login / Instagram Login accounts subscribe on the Instagram account itself.
        Failures are logged only: the app-level webhook in the Meta dashboard still applies.
        """
        if page_id:
            url = f"{settings.meta_base_url}/{page_id}/subscribed_apps"
            fields = "messages,messaging_postbacks"
        else:
            base = (
                settings.instagram_graph_base_url if token.startswith("IG") else settings.meta_base_url
            )
            url = f"{base}/{ig_account_id}/subscribed_apps"
            fields = "messages,messaging_postbacks,messaging_seen"

        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                res = await client.post(
                    url,
                    params={"subscribed_fields": fields, "access_token": token},
                )
                if res.status_code != 200:
                    logger.warning(
                        "Instagram webhook subscription for %s returned %s: %s",
                        page_id or ig_account_id,
                        res.status_code,
                        res.text[:200],
                    )
            except httpx.HTTPError as exc:
                logger.warning(
                    "Failed to subscribe %s to Instagram webhooks: %s", page_id or ig_account_id, exc
                )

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
            # Unified Login system-user tokens do not expire
            return channel

        if not channel.access_token.startswith("IG"):
            # Facebook-issued tokens (Unified Login / Facebook Login) cannot be refreshed with
            # ig_refresh_token; the only way to renew them is to sign in again.
            raise BadRequestException(
                "This Instagram connection uses a Meta business token that can't be refreshed here. "
                "Disconnect and reconnect with 'Continue with Instagram' to renew it."
            )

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
