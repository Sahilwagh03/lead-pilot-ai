"""Meta Webhook X-Hub-Signature-256 validation using HMAC-SHA256."""

import hashlib
import hmac

from app.core.config import settings
from app.core.logging import logger


def verify_meta_signature(
    raw_body: bytes,
    signature_header: str | None,
    app_secret: str = settings.META_APP_SECRET,
) -> bool:
    """Validate X-Hub-Signature-256 header against the raw request body.

    Args:
        raw_body: The unparsed raw bytes of the incoming webhook request body.
        signature_header: The value of the X-Hub-Signature-256 HTTP header.
        app_secret: Meta App Secret used for HMAC-SHA256 computation.

    Returns:
        True if the signature is valid, False otherwise.
    """
    if not signature_header:
        logger.warning("Webhook request missing X-Hub-Signature-256 header")
        return False

    if not signature_header.startswith("sha256="):
        logger.warning("Invalid signature header prefix, expected 'sha256='")
        return False

    expected_hash = hmac.new(
        key=app_secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    expected_signature = f"sha256={expected_hash}"
    is_valid = hmac.compare_digest(expected_signature, signature_header)

    if not is_valid:
        logger.warning("Meta webhook HMAC signature mismatch")

    return is_valid
