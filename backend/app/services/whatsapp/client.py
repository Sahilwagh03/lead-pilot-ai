"""Meta WhatsApp Cloud API client for sending messages and reading receipts."""

import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import WhatsAppAPIError
from app.core.logging import logger


class WhatsAppClient:
    """Client for Meta's official WhatsApp Business Platform Cloud API."""

    def __init__(
        self,
        access_token: str = settings.WHATSAPP_ACCESS_TOKEN,
        phone_number_id: str = settings.WHATSAPP_PHONE_NUMBER_ID,
        graph_version: str = settings.META_GRAPH_API_VERSION,
        mock_mode: bool = False,
    ):
        self.access_token = access_token
        self.phone_number_id = phone_number_id
        self.graph_version = graph_version
        self.mock_mode = mock_mode or (access_token == "mock_whatsapp_access_token")
        self.base_url = f"https://graph.facebook.com/{graph_version}/{phone_number_id}"

    @classmethod
    async def for_organization(
        cls,
        organization_id: uuid.UUID,
        session: AsyncSession,
    ) -> "WhatsAppClient":
        """Build a WhatsAppClient using the organization's active DB channel credentials, or .env fallback."""
        from app.models.organization import ChannelProvider, WhatsAppChannel

        stmt = (
            select(WhatsAppChannel)
            .where(
                WhatsAppChannel.organization_id == organization_id,
                WhatsAppChannel.provider == ChannelProvider.META_CLOUD,
                WhatsAppChannel.status == "ACTIVE",
            )
            .order_by(WhatsAppChannel.updated_at.desc())
        )
        channel = (await session.execute(stmt)).scalars().first()
        if channel and channel.phone_number_id:
            token = channel.access_token or settings.WHATSAPP_ACCESS_TOKEN
            return cls(access_token=token, phone_number_id=channel.phone_number_id)
        return cls()

    async def send_text_message(
        self,
        to_phone: str,
        body: str,
        reply_to_message_id: str | None = None,
    ) -> dict[str, Any]:
        """Send a free-form text message to a customer via Cloud API."""
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_phone.strip().replace("+", ""),
            "type": "text",
            "text": {"preview_url": False, "body": body},
        }

        if reply_to_message_id:
            payload["context"] = {"message_id": reply_to_message_id}

        if self.mock_mode:
            logger.info("[MOCK] WhatsApp send_text_message to %s: %s", to_phone, body[:60])
            import uuid
            return {
                "messaging_product": "whatsapp",
                "contacts": [{"input": to_phone, "wa_id": to_phone}],
                "messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}],
            }

        return await self._dispatch_request("POST", f"{self.base_url}/messages", payload)

    async def send_template_message(
        self,
        to_phone: str,
        template_name: str,
        language_code: str = "en",
        components: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Send a pre-approved Meta message template (required outside 24h window)."""
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_phone.strip().replace("+", ""),
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": components or [],
            },
        }

        if self.mock_mode:
            logger.info("[MOCK] WhatsApp send_template_message '%s' to %s", template_name, to_phone)
            import uuid
            return {
                "messaging_product": "whatsapp",
                "contacts": [{"input": to_phone, "wa_id": to_phone}],
                "messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}],
            }

        return await self._dispatch_request("POST", f"{self.base_url}/messages", payload)

    async def upload_media(self, data: bytes, mime_type: str, file_name: str) -> str:
        """Upload media to this phone number and return Meta's media id (reusable for ~30 days)."""
        if self.mock_mode:
            import uuid
            return f"mock-media-{uuid.uuid4().hex}"
        async with httpx.AsyncClient(timeout=60.0) as http_client:
            try:
                response = await http_client.post(
                    f"{self.base_url}/media",
                    headers={"Authorization": f"Bearer {self.access_token}"},
                    data={"messaging_product": "whatsapp", "type": mime_type},
                    files={"file": (file_name, data, mime_type)},
                )
            except httpx.RequestError as exc:
                raise WhatsAppAPIError(f"Network error uploading media to Meta: {exc}") from exc
        body = response.json() if response.content else {}
        if response.status_code >= 400 or not body.get("id"):
            err = body.get("error", {})
            raise WhatsAppAPIError(
                f"Meta media upload failed ({err.get('code', response.status_code)}): {err.get('message', response.text[:200])}",
                details={"status_code": response.status_code, "meta_error": err},
            )
        return str(body["id"])

    async def mark_message_as_read(self, message_id: str) -> dict[str, Any]:
        """Send read receipt to Meta for an incoming message."""
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id,
        }

        if self.mock_mode:
            logger.info("[MOCK] WhatsApp mark_message_as_read: %s", message_id)
            return {"success": True}

        return await self._dispatch_request("POST", f"{self.base_url}/messages", payload)

    async def _dispatch_request(self, method: str, url: str, json_data: dict[str, Any]) -> dict[str, Any]:
        """Execute HTTP request with authentication and error handling."""
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=15.0) as http_client:
            try:
                response = await http_client.request(method, url, json=json_data, headers=headers)
                data = response.json() if response.content else {}

                if response.status_code >= 400:
                    error_msg = data.get("error", {}).get("message", response.text)
                    error_code = data.get("error", {}).get("code", response.status_code)
                    logger.error("Meta WhatsApp API error (%s): %s", error_code, error_msg)
                    raise WhatsAppAPIError(
                        f"Meta API call failed ({error_code}): {error_msg}",
                        details={"status_code": response.status_code, "meta_error": data.get("error")},
                    )

                return data
            except httpx.RequestError as exc:
                logger.error("Network error communicating with Meta API: %s", exc)
                raise WhatsAppAPIError(f"Network error communicating with Meta API: {exc}")
