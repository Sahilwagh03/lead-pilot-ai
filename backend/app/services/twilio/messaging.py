"""Twilio WhatsApp Messaging Service implementing WhatsAppProvider protocol."""

import json
import uuid
from typing import Any

from app.core.config import settings
from app.core.exceptions import WhatsAppAPIError
from app.core.logging import logger
from app.services.twilio.client import TwilioService
from app.services.twilio.templates import TwilioTemplateRegistry
from app.services.whatsapp.provider import WhatsAppProvider


class TwilioWhatsAppProvider(WhatsAppProvider):
    """Production Twilio implementation of WhatsAppProvider."""

    def __init__(self, service: TwilioService | None = None) -> None:
        self.service = service or TwilioService()
        self.mock_mode = self.service.mock_mode
        self.sent_messages: list[dict[str, Any]] = []

    def _format_recipient(self, to: str) -> str:
        """Ensure recipient is in 'whatsapp:+...' format."""
        cleaned = to.strip()
        if not cleaned.startswith("whatsapp:"):
            if not cleaned.startswith("+"):
                cleaned = f"+{cleaned}"
            cleaned = f"whatsapp:{cleaned}"
        return cleaned

    async def send_text(
        self,
        to: str,
        body: str,
    ) -> str:
        """Send free-form text message via Twilio Programmable Messaging."""
        to_formatted = self._format_recipient(to)

        if self.mock_mode:
            sid = f"SM_mock_{uuid.uuid4().hex[:24]}"
            logger.info("[MOCK TWILIO] Sent text to %s (SID: %s): %s", to_formatted, sid, body[:60])
            self.sent_messages.append({
                "sid": sid,
                "to": to_formatted,
                "body": body,
                "type": "text",
            })
            return sid

        try:
            params: dict[str, Any] = {
                "from_": self.service.from_number,
                "to": to_formatted,
                "body": body,
            }
            if settings.TWILIO_STATUS_CALLBACK_URL:
                params["status_callback"] = settings.TWILIO_STATUS_CALLBACK_URL

            message = self.service.client.messages.create(**params)
            logger.info("Twilio text message sent successfully (SID: %s)", message.sid)
            return message.sid
        except Exception as exc:
            err_msg = str(exc)
            if "21654" in err_msg or "ContentSid Required" in err_msg:
                logger.warning(
                    "Twilio Sandbox constraint: Outbound REST messages without an active session/template require ContentSid. In sandbox mode, messages are delivered via TwiML webhook response. (err: %s)",
                    err_msg,
                )
                return "SM_sandbox_suppressed"
            logger.error("Twilio send_text error for %s: %s", to_formatted, exc)
            raise WhatsAppAPIError(f"Twilio messaging error: {exc}") from exc

    async def send_template(
        self,
        to: str,
        template_id: str,
        variables: dict[str, Any],
    ) -> str:
        """Send approved WhatsApp template message via Twilio Content API."""
        to_formatted = self._format_recipient(to)
        content_sid = TwilioTemplateRegistry.get_content_sid(template_id)
        content_vars = TwilioTemplateRegistry.format_variables(variables)

        if self.mock_mode:
            sid = f"SM_mock_template_{uuid.uuid4().hex[:24]}"
            logger.info("[MOCK TWILIO] Sent template %s to %s (SID: %s)", content_sid, to_formatted, sid)
            self.sent_messages.append({
                "sid": sid,
                "to": to_formatted,
                "content_sid": content_sid,
                "variables": content_vars,
                "type": "template",
            })
            return sid

        try:
            params: dict[str, Any] = {
                "from_": self.service.from_number,
                "to": to_formatted,
                "content_sid": content_sid,
                "content_variables": json.dumps(content_vars),
            }
            if settings.TWILIO_STATUS_CALLBACK_URL:
                params["status_callback"] = settings.TWILIO_STATUS_CALLBACK_URL

            message = self.service.client.messages.create(**params)
            logger.info("Twilio template message sent successfully (SID: %s)", message.sid)
            return message.sid
        except Exception as exc:
            logger.error("Twilio send_template error for %s: %s", to_formatted, exc)
            raise WhatsAppAPIError(f"Twilio template error: {exc}") from exc

    async def send_media_message(
        self,
        to: str,
        media_url: str,
        caption: str | None = None,
    ) -> str:
        """Send media message via Twilio Programmable Messaging."""
        to_formatted = self._format_recipient(to)

        if self.mock_mode:
            sid = f"SM_mock_media_{uuid.uuid4().hex[:24]}"
            logger.info("[MOCK TWILIO] Sent media to %s: %s", to_formatted, media_url)
            return sid

        try:
            params: dict[str, Any] = {
                "from_": self.service.from_number,
                "to": to_formatted,
                "media_url": [media_url],
            }
            if caption:
                params["body"] = caption
            if settings.TWILIO_STATUS_CALLBACK_URL:
                params["status_callback"] = settings.TWILIO_STATUS_CALLBACK_URL

            message = self.service.client.messages.create(**params)
            return message.sid
        except Exception as exc:
            logger.error("Twilio send_media error for %s: %s", to_formatted, exc)
            raise WhatsAppAPIError(f"Twilio media error: {exc}") from exc

    async def get_message_status(
        self,
        message_id: str,
    ) -> str:
        """Fetch delivery status for a Twilio message SID."""
        if self.mock_mode or message_id.startswith("SM_mock"):
            return "delivered"

        try:
            msg = self.service.client.messages(message_id).fetch()
            return msg.status or "unknown"
        except Exception as exc:
            logger.error("Twilio fetch message status error for %s: %s", message_id, exc)
            return "unknown"
