"""Structured logging with sensitive data redaction."""

import logging
import re
import sys

SENSITIVE_PATTERNS = [
    # URL query credentials: redact the whole value up to the next "&", so app tokens
    # like "APP_ID%7CAPP_SECRET" (app_id|app_secret) are hidden entirely, not just the id.
    (
        re.compile(
            r"(\b(?:access_token|input_token|fb_exchange_token|client_secret|code)=)[^&\s\"']+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(password[\"':\s=]+)[\w@#$%^&*!]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(secret[\"':\s=]+)[\w\.-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(verify_token[\"':\s=]+)[\w\.-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(Bearer\s+)[\w\.-]+", re.IGNORECASE), r"\1[REDACTED]"),
]


class RedactingFormatter(logging.Formatter):
    """Custom logging formatter that strips tokens, secrets and passwords."""

    def format(self, record: logging.LogRecord) -> str:
        msg = super().format(record)
        for pattern, replacement in SENSITIVE_PATTERNS:
            msg = pattern.sub(replacement, msg)
        return msg


def setup_logging(log_level: str = "INFO") -> logging.Logger:
    """Configure root logger with structured redacting formatter."""
    level = getattr(logging, log_level.upper(), logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    formatter = RedactingFormatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s:%(lineno)d - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Avoid adding duplicate handlers if already configured
    if not root_logger.handlers:
        root_logger.addHandler(handler)
    else:
        root_logger.handlers[0] = handler

    return logging.getLogger("leadpilot")


logger = setup_logging()
