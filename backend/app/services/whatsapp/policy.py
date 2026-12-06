"""Customer service messaging window and Meta policy validator."""

from datetime import UTC, datetime, timedelta

from app.core.config import settings


class MessagingPolicyService:
    """Enforces Meta WhatsApp Business customer service window policies."""

    @staticmethod
    def calculate_window_expiry(
        message_time: datetime,
        is_click_to_whatsapp: bool = False,
    ) -> datetime:
        """Calculate when the free-form customer service messaging window expires.

        Meta standard window: 24 hours from the latest incoming customer message.
        Meta Click-to-WhatsApp free-entry window: 72 hours from first contact.
        """
        hours = (
            settings.CTWA_SERVICE_WINDOW_HOURS
            if is_click_to_whatsapp
            else settings.CUSTOMER_SERVICE_WINDOW_HOURS
        )
        return message_time + timedelta(hours=hours)

    @staticmethod
    def is_within_service_window(window_expires_at: datetime | None) -> bool:
        """Check if an outbound message can be sent as free-form text.

        Returns True if current UTC time is before the window expiration time.
        """
        if not window_expires_at:
            return False
        # Normalize naive datetime (e.g. from SQLite) to UTC-aware
        if window_expires_at.tzinfo is None:
            window_expires_at = window_expires_at.replace(tzinfo=UTC)
        return datetime.now(UTC) < window_expires_at
