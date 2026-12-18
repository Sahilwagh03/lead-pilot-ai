"""Plug-and-play AI provider adapters and registry."""

from app.services.ai.providers.anthropic import AnthropicProvider
from app.services.ai.providers.base import BaseAIProvider
from app.services.ai.providers.gemini import GeminiProvider
from app.services.ai.providers.openai import OpenAIProvider
from app.services.ai.providers.openai_compat import OpenAICompatibleProvider
from app.services.ai.providers.registry import AIProviderRegistry

AIProviderRegistry.register("gemini", GeminiProvider)
AIProviderRegistry.register("anthropic", AnthropicProvider)
AIProviderRegistry.register("openai", OpenAIProvider)
AIProviderRegistry.register("openai_compatible", OpenAICompatibleProvider)

__all__ = [
    "AIProviderRegistry",
    "AnthropicProvider",
    "BaseAIProvider",
    "GeminiProvider",
    "OpenAICompatibleProvider",
    "OpenAIProvider",
]
