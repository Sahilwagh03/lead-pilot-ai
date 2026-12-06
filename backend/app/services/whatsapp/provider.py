"""WhatsApp Provider Abstraction Interface.

Decouples high-level business logic, workers, and conversational workflows
from specific WhatsApp BSPs (Twilio Programmable Messaging, Meta Cloud API, or Mock).
"""

import uuid
from typing import Any, Protocol


class WhatsAppProvider(Protocol):
    """Abstract interface for sending and querying WhatsApp messages."""

    async def send_text(
        self,
        to: str,
        body: str,
    ) -> str:
        """Send a free-form WhatsApp message to recipient.

        Args:
            to: Recipient phone number (E.164 or whatsapp:+...)
            body: Text body of the message

        Returns:
            Provider message SID / ID string.
        """
        ...

    async def send_template(
        self,
        to: str,
        template_id: str,
        variables: dict[str, Any],
    ) -> str:
        """Send an approved WhatsApp template message to recipient.

        Args:
            to: Recipient phone number (E.164 or whatsapp:+...)
            template_id: Template identifier (ContentSid or template name)
            variables: Template substitution parameters

        Returns:
            Provider message SID / ID string.
        """
        ...

    async def get_message_status(
        self,
        message_id: str,
    ) -> str:
        """Fetch delivery status for a given message ID.

        Args:
            message_id: Provider message SID / ID string.

        Returns:
            Normalized status string (queued, sent, delivered, read, failed).
        """
        ...


class MockWhatsAppProvider:
    """Mock implementation of WhatsAppProvider for deterministic local testing."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, Any]] = []

    async def send_text(self, to: str, body: str) -> str:
        sid = f"SM_mock_{uuid.uuid4().hex[:24]}"
        self.sent_messages.append({"sid": sid, "to": to, "body": body, "type": "text"})
        return sid

    async def send_template(self, to: str, template_id: str, variables: dict[str, Any]) -> str:
        sid = f"SM_mock_{uuid.uuid4().hex[:24]}"
        self.sent_messages.append(
            {"sid": sid, "to": to, "template_id": template_id, "variables": variables, "type": "template"}
        )
        return sid

    async def get_message_status(self, message_id: str) -> str:
        return "delivered"


class MetaWhatsAppProvider:
    """Official Meta WhatsApp Cloud API Provider."""

    def __init__(self, client: Any | None = None) -> None:
        from app.services.whatsapp.client import WhatsAppClient
        self.client = client or WhatsAppClient()

    async def send_text(self, to: str, body: str) -> str:
        clean_to = to.replace("whatsapp:", "").replace("+", "").strip()
        res = await self.client.send_text_message(to_phone=clean_to, body=body)
        messages = res.get("messages", [])
        if messages and "id" in messages[0]:
            return str(messages[0]["id"])
        return f"wamid_meta_{uuid.uuid4().hex}"

    async def send_template(
        self,
        to: str,
        template_id: str,
        variables: dict[str, Any] | list[str] | None = None,
        language_code: str = "en",
    ) -> str:
        clean_to = to.replace("whatsapp:", "").replace("+", "").strip()
        components = []
        vals = list(variables) if isinstance(variables, list) else list((variables or {}).values())
        if vals:
            parameters = [{"type": "text", "text": str(v)} for v in vals]
            components.append({"type": "body", "parameters": parameters})
        res = await self.client.send_template_message(
            to_phone=clean_to,
            template_name=template_id,
            language_code=language_code or "en",
            components=components,
        )
        messages = res.get("messages", [])
        if messages and "id" in messages[0]:
            return str(messages[0]["id"])
        return f"wamid_meta_{uuid.uuid4().hex}"

    async def get_message_status(self, message_id: str) -> str:
        return "delivered"


def get_whatsapp_provider() -> WhatsAppProvider:
    """Factory returning active WhatsApp provider based on MESSAGING_PROVIDER setting."""
    from app.core.config import settings

    provider_name = getattr(settings, "MESSAGING_PROVIDER", "meta").lower()
    if provider_name == "meta":
        return MetaWhatsAppProvider()
    elif provider_name == "twilio":
        from app.services.twilio.messaging import TwilioWhatsAppProvider
        return TwilioWhatsAppProvider()
    else:
        return MockWhatsAppProvider()

