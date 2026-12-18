"""Per-organization API key and secret configuration endpoints (BYOK)."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, NotFoundException
from app.dependencies.auth import require_authenticated
from app.models.base import utc_now
from app.models.organization import OrganizationRole
from app.models.organization_secret import OrganizationSecret
from app.models.user import User
from app.services.ai.providers import AIProviderRegistry

router = APIRouter(prefix="/settings/api-keys", tags=["API Keys"])

SUPPORTED_PROVIDERS = {
    "gemini": {
        "label": "Google Gemini AI",
        "description": "Google Gemini models (default platform AI). Configure BYOK for isolated rate limits.",
        "has_platform_default": True,
        "category": "ai",
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "description": "Claude Sonnet / Haiku models via Anthropic Messages API.",
        "has_platform_default": False,
        "category": "ai",
    },
    "openai": {
        "label": "OpenAI GPT",
        "description": "GPT-4o / GPT-4o-mini models via OpenAI Chat Completions API.",
        "has_platform_default": False,
        "category": "ai",
    },
    "openai_compatible": {
        "label": "Custom / OpenAI-Compatible",
        "description": "Groq, OpenRouter, Together, or self-hosted Ollama/vLLM via custom Base URL.",
        "has_platform_default": False,
        "category": "ai",
    },
    "resend": {
        "label": "Resend (Transactional Email)",
        "description": "Sends password resets, team invites, and daily lead digests from your workspace.",
        "has_platform_default": False,
        "category": "email",
    },
}

AI_PROVIDERS = {k for k, v in SUPPORTED_PROVIDERS.items() if v["category"] == "ai"}

ADMINS = [OrganizationRole.OWNER, OrganizationRole.ADMIN]


class ApiKeyStatusResponse(BaseModel):
    provider: str
    label: str
    description: str
    configured: bool
    key_hint: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = False
    last_verified_at: datetime | None = None
    using_platform_default: bool = False


class ApiKeyUpsertRequest(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApiKeyTestRequest(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    model_name: str | None = Field(default=None, max_length=128)
    base_url: str | None = Field(default=None, max_length=512)


class ApiKeyTestResponse(BaseModel):
    provider: str
    valid: bool
    message: str
    verified_at: datetime | None = None


def _validate_provider(provider: str) -> str:
    key = provider.strip().lower()
    if key not in SUPPORTED_PROVIDERS:
        raise BadRequestException(
            f"Unsupported provider '{provider}'. Supported: {', '.join(SUPPORTED_PROVIDERS.keys())}"
        )
    return key


def _to_status_response(provider: str, record: OrganizationSecret | None) -> ApiKeyStatusResponse:
    meta = SUPPORTED_PROVIDERS[provider]
    configured = bool(record and record.is_active)
    return ApiKeyStatusResponse(
        provider=provider,
        label=meta["label"],
        description=meta["description"],
        configured=configured,
        key_hint=record.key_hint if configured and record else None,
        metadata=(record.metadata_json or {}) if configured and record else {},
        is_active=configured,
        last_verified_at=record.last_verified_at if configured and record else None,
        using_platform_default=(not configured and meta["has_platform_default"]),
    )


@router.get("", response_model=list[ApiKeyStatusResponse])
async def list_api_keys(
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[ApiKeyStatusResponse]:
    """List masked API key status for all supported providers (Admin/Owner only)."""
    org_id = await _resolve_authorized_org_id(
        org_id=organization_id,
        current_user=current_user,
        session=session,
        required_roles=ADMINS,
    )
    rows = list(
        (
            await session.execute(
                select(OrganizationSecret).where(OrganizationSecret.organization_id == org_id)
            )
        ).scalars().all()
    )
    by_provider = {r.provider: r for r in rows}
    return [_to_status_response(p, by_provider.get(p)) for p in SUPPORTED_PROVIDERS]


@router.put("/{provider}", response_model=ApiKeyStatusResponse)
async def upsert_api_key(
    provider: str,
    payload: ApiKeyUpsertRequest,
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ApiKeyStatusResponse:
    """Encrypt and save (or update) an organization's API key for a provider."""
    provider_key = _validate_provider(provider)
    org_id = await _resolve_authorized_org_id(
        org_id=organization_id,
        current_user=current_user,
        session=session,
        required_roles=ADMINS,
    )

    cleaned_key = (payload.api_key or "").strip()

    record = (
        await session.execute(
            select(OrganizationSecret).where(
                OrganizationSecret.organization_id == org_id,
                OrganizationSecret.provider == provider_key,
            )
        )
    ).scalar_one_or_none()

    if not cleaned_key and not record:
        raise BadRequestException("API key is required when configuring a new provider")
    if cleaned_key and len(cleaned_key) < 4:
        raise BadRequestException("API key must be at least 4 characters")

    metadata = dict(payload.metadata or {})
    if provider_key in AI_PROVIDERS and metadata.get("is_default_ai") is True:
        other_rows = list(
            (
                await session.execute(
                    select(OrganizationSecret).where(
                        OrganizationSecret.organization_id == org_id,
                        OrganizationSecret.provider.in_(AI_PROVIDERS),
                        OrganizationSecret.provider != provider_key,
                    )
                )
            ).scalars().all()
        )
        for other in other_rows:
            if (other.metadata_json or {}).get("is_default_ai"):
                other.metadata_json = {**(other.metadata_json or {}), "is_default_ai": False}

    if record:
        if cleaned_key:
            record.encrypted_api_key = encrypt_secret(cleaned_key)
            record.key_hint = mask_secret(cleaned_key)
            record.last_verified_at = None
        record.metadata_json = metadata
        record.is_active = True
    else:
        record = OrganizationSecret(
            organization_id=org_id,
            provider=provider_key,
            encrypted_api_key=encrypt_secret(cleaned_key),
            key_hint=mask_secret(cleaned_key),
            metadata_json=metadata,
            is_active=True,
        )
        session.add(record)

    await session.commit()
    await session.refresh(record)
    return _to_status_response(provider_key, record)


@router.delete("/{provider}", status_code=status.HTTP_200_OK)
async def delete_api_key(
    provider: str,
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ApiKeyStatusResponse:
    """Remove the organization's custom API key and revert to platform default if available."""
    provider_key = _validate_provider(provider)
    org_id = await _resolve_authorized_org_id(
        org_id=organization_id,
        current_user=current_user,
        session=session,
        required_roles=ADMINS,
    )

    record = (
        await session.execute(
            select(OrganizationSecret).where(
                OrganizationSecret.organization_id == org_id,
                OrganizationSecret.provider == provider_key,
            )
        )
    ).scalar_one_or_none()

    if not record:
        raise NotFoundException(f"No custom API key configured for '{provider_key}'")

    await session.delete(record)
    await session.commit()
    return _to_status_response(provider_key, None)


@router.post("/{provider}/test", response_model=ApiKeyTestResponse)
async def test_api_key(
    provider: str,
    payload: ApiKeyTestRequest | None = None,
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ApiKeyTestResponse:
    """Verify connectivity for a supplied or saved API key."""
    provider_key = _validate_provider(provider)
    org_id = await _resolve_authorized_org_id(
        org_id=organization_id,
        current_user=current_user,
        session=session,
        required_roles=ADMINS,
    )

    record = (
        await session.execute(
            select(OrganizationSecret).where(
                OrganizationSecret.organization_id == org_id,
                OrganizationSecret.provider == provider_key,
            )
        )
    ).scalar_one_or_none()

    raw_key = (payload.api_key or "").strip() if payload else ""
    testing_saved = not raw_key
    if testing_saved:
        if not record:
            raise BadRequestException(f"No {provider_key} API key supplied or saved to test.")
        raw_key = decrypt_secret(record.encrypted_api_key)

    valid = False
    message = ""
    if provider_key in AI_PROVIDERS:
        meta = (record.metadata_json or {}) if record else {}
        model_name = (payload.model_name if payload else None) or meta.get("model_name")
        base_url = (payload.base_url if payload else None) or meta.get("base_url")
        ai_provider = AIProviderRegistry.get(
            provider_key,
            api_key=raw_key,
            model_name=model_name,
            base_url=base_url,
        )
        valid, message = await ai_provider.test_connection(model_name=model_name)
    elif provider_key == "resend":
        valid = raw_key.startswith("re_") and len(raw_key) > 10
        message = (
            "Resend API key format looks valid."
            if valid
            else "Resend API keys must start with 're_'."
        )

    verified_at = None
    if valid and testing_saved and record:
        verified_at = utc_now()
        record.last_verified_at = verified_at
        await session.commit()

    return ApiKeyTestResponse(
        provider=provider_key,
        valid=valid,
        message=message,
        verified_at=verified_at,
    )
