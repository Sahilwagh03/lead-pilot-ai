"""Small helper for one-shot Gemini calls that must return a Pydantic model (JSON Schema mode)."""

import asyncio
from typing import TypeVar

from pydantic import BaseModel

from app.core.config import settings
from app.core.logging import logger

T = TypeVar("T", bound=BaseModel)
_clients: dict[str, object] = {}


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
        from google import genai
        from google.genai import types

        key = settings.GEMINI_API_KEY
        if key not in _clients:
            _clients[key] = genai.Client(api_key=key)
        client = _clients[key]
        models = [settings.GEMINI_MODEL] + (
            [settings.GEMINI_FALLBACK_MODEL] if getattr(settings, "GEMINI_FALLBACK_MODEL", None) else []
        )
        last_exc: Exception | None = None
        for model in models:
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(  # type: ignore[attr-defined]
                        model=model,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system,
                            response_mime_type="application/json",
                            response_json_schema=schema.model_json_schema(),
                            temperature=0.1,
                            max_output_tokens=max_output_tokens,
                        ),
                    ),
                    timeout=timeout,
                )
                return schema.model_validate_json(response.text or "{}")
            except Exception as exc:  # try the fallback model
                last_exc = exc
                logger.warning("Structured AI call failed on %s: %s", model, exc)
        raise AIUnavailable(str(last_exc))
    except AIUnavailable:
        raise
    except Exception as exc:
        raise AIUnavailable(str(exc)) from exc
