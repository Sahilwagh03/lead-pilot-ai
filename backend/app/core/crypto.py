"""Symmetric encryption and masking helpers for per-organization API keys."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _get_fernet() -> Fernet:
    raw_key = (settings.SECRETS_ENCRYPTION_KEY or "").strip()
    if raw_key:
        return Fernet(raw_key.encode("utf-8"))
    derived = hashlib.sha256(settings.JWT_SECRET_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret string using Fernet authenticated encryption."""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a Fernet-encrypted secret string."""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored secret; check SECRETS_ENCRYPTION_KEY.") from exc


def mask_secret(plaintext: str) -> str:
    """Return a non-reversible masked hint like '••••a1b2'."""
    cleaned = plaintext.strip()
    if len(cleaned) <= 4:
        return "••••"
    return f"••••{cleaned[-4:]}"
