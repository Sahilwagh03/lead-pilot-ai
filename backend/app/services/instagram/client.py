"""Instagram Business Messaging API client (supports Unified Login & Instagram Login tokens)."""

import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ExternalServiceException
from app.core.logging import logger
from app.models.organization import InstagramChannel


class InstagramClient:
    """Async HTTP client for sending and fetching Instagram Business DMs & Message Requests."""

    def __init__(
        self,
        access_token: str | None = None,
        instagram_account_id: str | None = None,
    ):
        self.access_token = (access_token or "").strip()
        self.instagram_account_id = (instagram_account_id or "").strip()

    @property
    def _is_ig_direct_token(self) -> bool:
        return self.access_token.startswith("IG")

    @property
    def _api_base(self) -> str:
        return (
            settings.instagram_graph_base_url
            if self._is_ig_direct_token
            else settings.meta_base_url
        )

    @classmethod
    async def for_organization(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> "InstagramClient":
        stmt = (
            select(InstagramChannel)
            .where(
                InstagramChannel.organization_id == organization_id,
                InstagramChannel.status == "ACTIVE",
            )
            .order_by(InstagramChannel.updated_at.desc())
        )
        channel = (await session.execute(stmt)).scalars().first()
        if not channel or not channel.access_token:
            raise ExternalServiceException(
                "No active Instagram Business channel connected for this organization."
            )
        return cls(
            access_token=channel.access_token,
            instagram_account_id=channel.instagram_account_id,
        )

    async def send_text_message(
        self,
        recipient_igsid: str,
        body: str,
    ) -> dict[str, Any]:
        """Send a DM reply to an Instagram user (automatically accepts Message Requests)."""
        if not self.access_token:
            raise ExternalServiceException("Instagram access token is missing.")

        text = (body or "").strip()
        if len(text) > 1000:
            text = text[:997] + "..."

        payload = {
            "recipient": {"id": recipient_igsid.strip()},
            "message": {"text": text},
        }
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

        # Unified Login system-user tokens have no "me" that maps to the Instagram account,
        # so address the Instagram account directly. Legacy Page tokens resolve "me" to the
        # Page, so they keep /me/messages as a fallback.
        urls = []
        if self.instagram_account_id:
            urls.append(f"{self._api_base}/{self.instagram_account_id}/messages")
        urls.append(f"{self._api_base}/me/messages")

        async with httpx.AsyncClient(timeout=15.0) as client:
            res: httpx.Response | None = None
            for url in urls:
                try:
                    res = await client.post(url, headers=headers, json=payload)
                except httpx.HTTPError as exc:
                    raise ExternalServiceException(
                        f"Instagram messaging request failed: {exc}"
                    ) from exc
                if res.status_code in (200, 201):
                    break
                logger.info(
                    "Instagram send via %s returned %s; trying next endpoint", url, res.status_code
                )

            if res is None or res.status_code not in (200, 201):
                if res is None:
                    raise ExternalServiceException("Instagram messaging request was not sent.")
                logger.error("Instagram send_text_message error (%s): %s", res.status_code, res.text[:300])
                try:
                    err = (res.json().get("error") or {}).get("message", res.text[:200])
                except Exception:
                    err = res.text[:200]
                raise ExternalServiceException(f"Instagram API error: {err}")

            return res.json()

    async def get_user_profile(self, igsid: str) -> dict[str, Any]:
        """Best-effort fetch of sender name and username from Instagram IGSID."""
        if not self.access_token:
            return {}
        url = f"{self._api_base}/{igsid.strip()}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                res = await client.get(
                    url,
                    params={
                        "fields": "name,username,profile_pic",
                        "access_token": self.access_token,
                    },
                )
                if res.status_code == 200:
                    return res.json()
            except httpx.HTTPError:
                pass
        return {}

    async def list_conversations(
        self,
        folder: str = "other",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """List Instagram conversations (folder='other' returns Message Requests)."""
        if not self.access_token:
            return []
        account_ref = self.instagram_account_id or "me"
        url = f"{self._api_base}/{account_ref}/conversations"
        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                res = await client.get(
                    url,
                    params={
                        "platform": "instagram",
                        "folder": folder,
                        "fields": "id,updated_time,participants,messages.limit(5){id,message,from,created_time}",
                        "limit": str(limit),
                        "access_token": self.access_token,
                    },
                )
                if res.status_code == 200:
                    return res.json().get("data") or []
                logger.warning("Instagram list_conversations (%s) returned %s: %s", folder, res.status_code, res.text[:200])
            except httpx.HTTPError as exc:
                logger.warning("Instagram list_conversations failed: %s", exc)
        return []
