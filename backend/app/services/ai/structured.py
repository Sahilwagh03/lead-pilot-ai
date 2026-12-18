"""Small helper for one-shot structured AI calls returning a Pydantic model."""

from typing import TypeVar

from pydantic import BaseModel

from app.core.config import settings
from app.services.ai.providers.gemini import GeminiProvider

T = TypeVar("T", bound=BaseModel)


class AIUnavailable(Exception):
    pass


async def generate_structured(
    schema: type[T],
    system: str,
    prompt: str,
    *,
    max_output_tokens: int = 4000,
    timeout: float = 45.0,
) -> T:
    """Raise AIUnavailable when AI is disabled, unconfigured or failing; callers fall back to rules."""
    if not settings.AI_ENABLED or not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY.startswith("mock"):
        raise AIUnavailable("AI is not configured")
    try:
        provider = GeminiProvider(api_key=settings.GEMINI_API_KEY, model_name=settings.GEMINI_MODEL)
        fallbacks = [settings.GEMINI_FALLBACK_MODEL] if getattr(settings, "GEMINI_FALLBACK_MODEL", None) else []
        result, _ = await provider.generate_structured(
            system_instruction=system,
            user_prompt=prompt,
            response_schema=schema,
            temperature=0.1,
            max_output_tokens=max_output_tokens,
            timeout=timeout,
            fallback_models=fallbacks,
        )
        return result
    except Exception as exc:
        raise AIUnavailable(str(exc)) from exc
