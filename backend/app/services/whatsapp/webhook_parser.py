"""Parser for Meta WhatsApp Cloud API incoming webhook payloads."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.models.message import DeliveryStatus, MessageType


@dataclass
class ParsedMessage:
    message_id: str
    from_phone: str
    sender_name: str | None
    message_type: MessageType
    content: str | None
    timestamp: datetime
    media_metadata: dict[str, Any] | None = None
    referral: dict[str, Any] | None = None
    reply_to_message_id: str | None = None
    is_echo: bool = False


@dataclass
class ParsedStatus:
    status_id: str
    recipient_phone: str
    status: DeliveryStatus
    timestamp: datetime
    error_details: dict[str, Any] | None = None


class WhatsAppWebhookParser:
    """Robust extractor for Meta WhatsApp webhook events."""

    @classmethod
    def parse_payload(cls, payload: dict[str, Any]) -> dict[str, Any]:
        """Extract all incoming messages and statuses from the webhook payload."""
        parsed_messages: list[ParsedMessage] = []
        parsed_statuses: list[ParsedStatus] = []

        entries = payload.get("entry", [])
        for entry in entries:
            for change in entry.get("changes", []):
                value = change.get("value", {})
                contacts_map = cls._build_contacts_map(value.get("contacts", []))

                # 1. Process Messages
                for msg in value.get("messages", []):
                    parsed_msg = cls._parse_single_message(msg, contacts_map)
                    if parsed_msg:
                        parsed_messages.append(parsed_msg)

                # 2. Process Delivery Statuses
                for st in value.get("statuses", []):
                    parsed_status = cls._parse_single_status(st)
                    if parsed_status:
                        parsed_statuses.append(parsed_status)

        return {
            "messages": parsed_messages,
            "statuses": parsed_statuses,
        }

    @classmethod
    def _build_contacts_map(cls, contacts: list[dict[str, Any]]) -> dict[str, str]:
        contact_names = {}
        for c in contacts:
            wa_id = c.get("wa_id")
            name = c.get("profile", {}).get("name")
            if wa_id and name:
                contact_names[wa_id] = name
        return contact_names

    @classmethod
    def _parse_single_message(
        cls,
        msg: dict[str, Any],
        contacts_map: dict[str, str],
    ) -> ParsedMessage | None:
        msg_id = msg.get("id")
        from_phone = msg.get("from")
        if not msg_id or not from_phone:
            return None

        # Timestamp
        ts_raw = msg.get("timestamp")
        try:
            ts = datetime.fromtimestamp(int(ts_raw), tz=UTC) if ts_raw else datetime.now(UTC)
        except Exception:
            ts = datetime.now(UTC)

        sender_name = contacts_map.get(from_phone)
        raw_type = msg.get("type", "unknown").lower()
        content = None
        media_metadata = None
        message_type = MessageType.UNSUPPORTED

        if raw_type == "text":
            message_type = MessageType.TEXT
            content = msg.get("text", {}).get("body", "").strip()
        elif raw_type in ["image", "video", "audio", "document"]:
            message_type = MessageType[raw_type.upper()]
            media_data = msg.get(raw_type, {})
            content = media_data.get("caption") or f"[{raw_type.upper()} received]"
            media_metadata = {
                "media_id": media_data.get("id"),
                "mime_type": media_data.get("mime_type"),
                "sha256": media_data.get("sha256"),
                "filename": media_data.get("filename"),
            }
        elif raw_type == "interactive":
            message_type = MessageType.INTERACTIVE
            interactive = msg.get("interactive", {})
            int_type = interactive.get("type")
            if int_type == "button_reply":
                content = interactive.get("button_reply", {}).get("title")
            elif int_type == "list_reply":
                content = interactive.get("list_reply", {}).get("title")
            else:
                content = "[Interactive selection]"
        else:
            message_type = MessageType.UNSUPPORTED
            content = f"[Unsupported message type: {raw_type}]"

        # Context / reply_to
        reply_to_message_id = msg.get("context", {}).get("id")

        # Referral / Meta Ad attribution
        referral_raw = msg.get("referral")
        referral = None
        if referral_raw:
            referral = {
                "source_url": referral_raw.get("source_url"),
                "source_type": referral_raw.get("source_type", "ad"),
                "source_id": referral_raw.get("source_id"),
                "headline": referral_raw.get("headline"),
                "body": referral_raw.get("body"),
                "media_type": referral_raw.get("media_type"),
                "ctwa_clid": referral_raw.get("ctwa_clid"),
            }

        is_echo = bool(msg.get("is_echo") or msg.get("echo"))

        return ParsedMessage(
            message_id=msg_id,
            from_phone=from_phone,
            sender_name=sender_name,
            message_type=message_type,
            content=content,
            timestamp=ts,
            media_metadata=media_metadata,
            referral=referral,
            reply_to_message_id=reply_to_message_id,
            is_echo=is_echo,
        )

    @classmethod
    def _parse_single_status(cls, st: dict[str, Any]) -> ParsedStatus | None:
        status_id = st.get("id")
        recipient = st.get("recipient_id")
        raw_status = st.get("status", "").upper()
        if not status_id:
            return None

        # Map to DeliveryStatus
        status_enum = DeliveryStatus.SENT
        if raw_status in DeliveryStatus.__members__:
            status_enum = DeliveryStatus[raw_status]

        ts_raw = st.get("timestamp")
        try:
            ts = datetime.fromtimestamp(int(ts_raw), tz=UTC) if ts_raw else datetime.now(UTC)
        except Exception:
            ts = datetime.now(UTC)

        error_details = None
        if st.get("errors"):
            error_details = {"errors": st.get("errors")}

        return ParsedStatus(
            status_id=status_id,
            recipient_phone=recipient or "",
            status=status_enum,
            timestamp=ts,
            error_details=error_details,
        )
