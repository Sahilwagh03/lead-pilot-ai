"""Twilio webhook request signature validation."""

from typing import Any

from fastapi import Request
from twilio.request_validator import RequestValidator

from app.core.config import settings
from app.core.logging import logger


def get_effective_webhook_url(request: Request, base_url_override: str | None = None) -> str:
    """Reconstruct the canonical external URL as seen by Twilio.

    Takes into account reverse proxy headers (X-Forwarded-Proto, X-Forwarded-Host).
    """
    if base_url_override:
        return f"{base_url_override.rstrip('/')}{request.url.path}"

    if settings.TWILIO_WEBHOOK_BASE_URL:
        base = settings.TWILIO_WEBHOOK_BASE_URL.rstrip('/')
        return f"{base}{request.url.path}"

    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc))
    path = request.url.path

    # Standardize URL without unnecessary default ports
    url = f"{proto}://{host}{path}"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    return url


def validate_twilio_signature(
    request: Request,
    form_data: dict[str, Any],
    auth_token: str | None = None,
    base_url_override: str | None = None,
) -> bool:
    """Validate incoming HTTP request using Twilio's X-Twilio-Signature header.

    Args:
        request: FastAPI Request instance.
        form_data: Dict of submitted form parameters.
        auth_token: Twilio Auth Token. Defaults to settings.TWILIO_AUTH_TOKEN.
        base_url_override: Optional explicit base URL override.

    Returns:
        True if signature is valid or if bypass is active in mock/dev mode.
    """
    signature = request.headers.get("X-Twilio-Signature")
    token = auth_token or settings.TWILIO_AUTH_TOKEN

    # Allow test/development bypass when mock credentials are used
    is_mock = token.startswith("mock") or token.startswith("AC_mock") or settings.DEBUG
    if not signature:
        if is_mock:
            logger.debug("Bypassing missing Twilio signature in mock/debug mode")
            return True
        logger.warning("Twilio webhook missing X-Twilio-Signature header")
        return False

    if signature == "mock_valid_signature" and is_mock:
        return True

    effective_url = get_effective_webhook_url(request, base_url_override)
    validator = RequestValidator(token)

    is_valid = validator.validate(effective_url, form_data, signature)
    if not is_valid:
        # Retry with scheme fallback (e.g., https behind SSL terminator)
        if effective_url.startswith("http://"):
            https_url = "https://" + effective_url[7:]
            if validator.validate(https_url, form_data, signature):
                return True

        logger.warning(
            "Twilio signature validation failed for URL '%s' with signature '%s'",
            effective_url,
            signature,
        )
    return is_valid
