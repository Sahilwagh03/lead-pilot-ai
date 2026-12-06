"""Unit tests for Argon2 hashing and JWT token processing."""

import pytest

from app.core.exceptions import UnauthorizedException
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_argon2_password_hashing():
    plain = "SuperSecretP@ss123"
    hashed = hash_password(plain)
    assert hashed != plain
    assert hashed.startswith("$argon2")
    assert verify_password(plain, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_jwt_access_token_creation_and_decoding():
    user_id = "11111111-2222-3333-4444-555555555555"
    token = create_access_token(
        subject=user_id,
        email="test@example.com",
        role="ADMIN",
    )
    payload = decode_token(token)
    assert payload["sub"] == user_id
    assert payload["email"] == "test@example.com"
    assert payload["role"] == "ADMIN"
    assert payload["type"] == "access"
    assert "jti" in payload


def test_jwt_refresh_token_creation():
    user_id = "11111111-2222-3333-4444-555555555555"
    token = create_refresh_token(subject=user_id)
    payload = decode_token(token)
    assert payload["sub"] == user_id
    assert payload["type"] == "refresh"
    assert "jti" in payload


def test_invalid_token_raises_unauthorized():
    with pytest.raises(UnauthorizedException):
        decode_token("this.is.not.a.valid.jwt")
