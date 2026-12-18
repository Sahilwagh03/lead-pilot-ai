"""Registry for plug-and-play AI provider adapters."""

from typing import Any

from app.services.ai.providers.base import BaseAIProvider


class AIProviderRegistry:
    """Central registry mapping provider identifiers (e.g. 'gemini', 'anthropic') to adapter classes."""

    _providers: dict[str, type[BaseAIProvider]] = {}

    @classmethod
    def register(cls, name: str, provider_cls: type[BaseAIProvider]) -> None:
        cls._providers[name.strip().lower()] = provider_cls

    @classmethod
    def get(
        cls,
        name: str,
        *,
        api_key: str,
        model_name: str | None = None,
        base_url: str | None = None,
        **kwargs: Any,
    ) -> BaseAIProvider:
        key = name.strip().lower()
        provider_cls = cls._providers.get(key)
        if not provider_cls:
            supported = ", ".join(sorted(cls._providers.keys()))
            raise ValueError(f"Unknown AI provider '{name}'. Registered providers: {supported}")
        return provider_cls(api_key=api_key, model_name=model_name, base_url=base_url, **kwargs)

    @classmethod
    def list_providers(cls) -> list[str]:
        return sorted(cls._providers.keys())
