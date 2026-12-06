"""Twilio Content API templates for WhatsApp pre-approved messaging."""

from typing import Any


class TwilioTemplateRegistry:
    """Registry for Twilio Content API templates.

    Allows mapping friendly template names to Twilio Content SIDs (HX...)
    and formatting variables.
    """

    # Pre-registered Content Template SIDs
    KNOWN_TEMPLATES: dict[str, str] = {
        "sandbox_default": "HXfe5ab5f00277942d4d4200328b4d403c",
        "lead_followup_reminder": "HXfe5ab5f00277942d4d4200328b4d403c",
        "appointment_confirmation": "HXfe5ab5f00277942d4d4200328b4d403c",
        "agent_handoff_notice": "HXfe5ab5f00277942d4d4200328b4d403c",
        "service_overview": "HXfe5ab5f00277942d4d4200328b4d403c",
    }

    @classmethod
    def get_content_sid(cls, template_name: str) -> str:
        """Resolve a template name to a Content SID or return as-is if already a SID."""
        if template_name.startswith("HX"):
            return template_name
        return cls.KNOWN_TEMPLATES.get(template_name, template_name)

    @classmethod
    def format_variables(cls, variables: dict[str, Any]) -> dict[str, str]:
        """Format variable dict values as strings for Content API JSON."""
        return {str(k): str(v) for k, v in variables.items()}
