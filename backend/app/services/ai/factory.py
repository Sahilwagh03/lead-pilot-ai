"""Factory resolving per-organization active and fallback AI providers."""

from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.core.exceptions import AIError
from app.core.logging import logger
from app.models.organization_secret import OrganizationSecret
from app.services.ai.providers import AIProviderRegistry, BaseAIProvider

T = TypeVar("T", bound=BaseModel)
AI_PROVIDER_NAMES = ("gemini", "anthropic", "openai", "openai_compatible")


class FallbackAIProvider(BaseAIProvider):
    """Wraps a primary AI provider with an optional secondary fallback provider on transient errors."""

    def __init__(self, primary: BaseAIProvider, fallback: BaseAIProvider | None = None):
        super().__init__(api_key=primary.api_key, model_name=primary.model_name, base_url=primary.base_url)
        self.primary = primary
        self.fallback = fallback
        self.provider_name = primary.provider_name

    async def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_schema: type[T],
        model_name: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout: float | None = None,
        fallback_models: list[str] | None = None,
    ) -> tuple[T, dict[str, Any]]:
        try:
            return await self.primary.generate_structured(
                system_instruction=system_instruction,
                user_prompt=user_prompt,
                response_schema=response_schema,
                model_name=model_name,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                timeout=timeout,
                fallback_models=fallback_models,
            )
        except AIError as primary_err:
            is_transient = bool((primary_err.details or {}).get("transient", True))
            if self.fallback is not None and is_transient:
                logger.warning(
                    "Primary AI provider '%s' failed (%s); failing over to '%s'.",
                    self.primary.provider_name,
                    primary_err,
                    self.fallback.provider_name,
                )
                return await self.fallback.generate_structured(
                    system_instruction=system_instruction,
                    user_prompt=user_prompt,
                    response_schema=response_schema,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    timeout=timeout,
                )
            raise

    async def _call_structured_raw(self, **kwargs: Any) -> tuple[Any, int, int]:
        return await self.primary._call_structured_raw(**kwargs)

    async def _call_text_raw(self, **kwargs: Any) -> tuple[str, int, int]:
        return await self.primary._call_text_raw(**kwargs)

    async def test_connection(self, model_name: str | None = None) -> tuple[bool, str]:
        return await self.primary.test_connection(model_name=model_name)


class AIProviderFactory:
    """Resolves the active and fallback BaseAIProvider for an organization."""

    @classmethod
    async def for_organization(
        cls,
        organization_id: Any,
        session: AsyncSession,
        prefer_provider: str | None = None,
    ) -> BaseAIProvider:
        rows = list(
            (
                await session.execute(
                    select(OrganizationSecret).where(
                        OrganizationSecret.organization_id == organization_id,
                        OrganizationSecret.provider.in_(AI_PROVIDER_NAMES),
                        OrganizationSecret.is_active.is_(True),
                    )
                )
            ).scalars().all()
        )

        resolved: dict[str, tuple[BaseAIProvider, dict[str, Any]]] = {}
        for row in rows:
            try:
                api_key = decrypt_secret(row.encrypted_api_key)
                meta = row.metadata_json or {}
                prov = AIProviderRegistry.get(
                    row.provider,
                    api_key=api_key,
                    model_name=meta.get("model_name") or None,
                    base_url=meta.get("base_url") or None,
                )
                resolved[row.provider] = (prov, meta)
            except Exception as exc:
                logger.warning("Failed to load %s key for org %s: %s", row.provider, organization_id, exc)

        primary: BaseAIProvider | None = None
        if prefer_provider and prefer_provider in resolved:
            primary = resolved[prefer_provider][0]
        if primary is None:
            for prov, meta in resolved.values():
                if meta.get("is_default_ai") is True:
                    primary = prov
                    break
        if primary is None and "gemini" in resolved:
            primary = resolved["gemini"][0]
        if primary is None and resolved:
            primary = next(iter(resolved.values()))[0]

        platform_gemini = AIProviderRegistry.get(
            "gemini",
            api_key=settings.GEMINI_API_KEY,
            model_name=settings.GEMINI_MODEL,
        )
        if primary is None:
            return platform_gemini

        # Optional cross-provider fallback: if primary isn't Gemini and platform Gemini is live, use it as backup
        fallback: BaseAIProvider | None = None
        if primary.provider_name != "gemini":
            if "gemini" in resolved:
                fallback = resolved["gemini"][0]
            elif settings.GEMINI_API_KEY and not settings.GEMINI_API_KEY.startswith("mock"):
                fallback = platform_gemini

        return FallbackAIProvider(primary=primary, fallback=fallback) if fallback else primary
