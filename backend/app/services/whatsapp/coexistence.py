"""WhatsApp Business App Coexistence Boundary and Capability Matrix.

Documents and manages the integration boundary between Meta WhatsApp Cloud API
and the business's existing WhatsApp Business mobile app.
"""

from enum import Enum
from typing import Any


class CoexistenceCapability(str, Enum):
    EXISTING_NUMBER_ONBOARDING = "EXISTING_NUMBER_ONBOARDING"
    APP_ORIGINATED_MESSAGE_SYNC = "APP_ORIGINATED_MESSAGE_SYNC"
    HISTORICAL_MESSAGE_SYNC = "HISTORICAL_MESSAGE_SYNC"
    NATIVE_LABEL_SYNC = "NATIVE_LABEL_SYNC"
    HUMAN_REPLY_DETECTION = "HUMAN_REPLY_DETECTION"
    BOT_PAUSE_ON_HUMAN_ACTIVITY = "BOT_PAUSE_ON_HUMAN_ACTIVITY"


class CapabilityStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    CONDITIONAL = "CONDITIONAL"
    UNSUPPORTED = "UNSUPPORTED"


# Formal Capability Matrix based on official Meta WhatsApp Business Platform specifications
CAPABILITY_MATRIX: dict[CoexistenceCapability, dict[str, Any]] = {
    CoexistenceCapability.EXISTING_NUMBER_ONBOARDING: {
        "status": CapabilityStatus.SUPPORTED,
        "description": "A business phone number registered on WhatsApp Business App can be migrated or co-registered via Embedded Signup or Tech Provider On-Behalf-Of flow.",
        "notes": "Coexistence requires modern Cloud API WABA onboarding where Cloud API and the mobile app share the same account.",
    },
    CoexistenceCapability.APP_ORIGINATED_MESSAGE_SYNC: {
        "status": CapabilityStatus.CONDITIONAL,
        "description": "Messages sent by human agents from the WhatsApp Business App may generate echo webhook events depending on Meta coexistence feature flags and WABA tier.",
        "notes": "Echo messages contain sender_type=BUSINESS_APP and must trigger immediate AI response pausing.",
    },
    CoexistenceCapability.HISTORICAL_MESSAGE_SYNC: {
        "status": CapabilityStatus.UNSUPPORTED,
        "description": "Meta Cloud API does NOT sync historical chats that occurred before the Cloud API webhook was connected.",
        "notes": "Historical chat export from the mobile app is not available via Graph API.",
    },
    CoexistenceCapability.NATIVE_LABEL_SYNC: {
        "status": CapabilityStatus.UNSUPPORTED,
        "description": "Meta Cloud API does NOT expose endpoints to read, write, or synchronize native WhatsApp Business App colored contact labels.",
        "notes": "CRM tags must be managed independently in the PostgreSQL database and custom dashboard.",
    },
    CoexistenceCapability.HUMAN_REPLY_DETECTION: {
        "status": CapabilityStatus.SUPPORTED,
        "description": "Outbound echo events or agent messages through the dashboard immediately detect human intervention.",
        "notes": "Shifts conversation mode to HUMAN_ACTIVE and lead status to HUMAN_HANDOFF.",
    },
    CoexistenceCapability.BOT_PAUSE_ON_HUMAN_ACTIVITY: {
        "status": CapabilityStatus.SUPPORTED,
        "description": "Conversations in HUMAN_ACTIVE or AI_PAUSED mode strictly prevent the AI engine from generating replies.",
        "notes": "Mode is re-validated within a database transaction immediately prior to dispatching any automated reply.",
    },
}


class CoexistenceService:
    """Manages coexistence events and capability queries."""

    @classmethod
    def get_capability_matrix(cls) -> dict[str, dict[str, Any]]:
        return {cap.value: info for cap, info in CAPABILITY_MATRIX.items()}

    @classmethod
    def is_capability_supported(cls, capability: CoexistenceCapability) -> bool:
        return CAPABILITY_MATRIX[capability]["status"] == CapabilityStatus.SUPPORTED

    @classmethod
    def is_app_echo_event(cls, message_payload: dict[str, Any]) -> bool:
        """Identify if an incoming message is an outbound echo sent from the mobile Business App."""
        # Meta sends echo webhook if an agent replies directly from the phone app
        if message_payload.get("status") in ["sent", "delivered", "read"]:
            return False
        # In official coexistence echo webhooks, message has 'echo: true' or sender is WABA phone
        return bool(message_payload.get("is_echo") or message_payload.get("echo"))
