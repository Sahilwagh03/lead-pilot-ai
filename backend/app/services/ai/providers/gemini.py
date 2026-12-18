"""Google Gemini AI provider adapter using google-genai SDK."""

from typing import Any, TypeVar

from pydantic import BaseModel

from app.core.config import settings
from app.services.ai.providers.base import BaseAIProvider

T = TypeVar("T", bound=BaseModel)


class GeminiProvider(BaseAIProvider):
    """Adapter for Google Gemini generative AI models."""

    provider_name = "gemini"
    default_model = settings.GEMINI_MODEL
    _genai_clients: dict[str, Any] = {}

    def _get_client(self) -> Any:
        if self.api_key not in self._genai_clients:
            from google import genai

            self._genai_clients[self.api_key] = genai.Client(api_key=self.api_key)
        return self._genai_clients[self.api_key]

    async def _call_structured_raw(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        response_schema: type[T],
        temperature: float,
        max_output_tokens: int,
    ) -> tuple[T, int, int]:
        from google.genai import types

        client = self._get_client()
        response = await client.aio.models.generate_content(
            model=model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=response_schema,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
            ),
        )
        raw_text = response.text or "{}"
        parsed = response_schema.model_validate_json(raw_text)
        in_tok = getattr(response.usage_metadata, "prompt_token_count", 0) or 0
        out_tok = getattr(response.usage_metadata, "candidates_token_count", 0) or 0
        return parsed, in_tok, out_tok

    async def _call_text_raw(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        temperature: float,
        max_output_tokens: int,
    ) -> tuple[str, int, int]:
        from google.genai import types

        client = self._get_client()
        response = await client.aio.models.generate_content(
            model=model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
            ),
        )
        in_tok = getattr(response.usage_metadata, "prompt_token_count", 0) or 0
        out_tok = getattr(response.usage_metadata, "candidates_token_count", 0) or 0
        return (response.text or "").strip(), in_tok, out_tok

    async def test_connection(self, model_name: str | None = None) -> tuple[bool, str]:
        if self.api_key == "mock_gemini_api_key":
            return True, "Mock Gemini key verified."
        target_model = (model_name or self.model_name or self.default_model).strip()
        try:
            client = self._get_client()
            await client.aio.models.get(model=target_model)
            return True, f"Connected to Gemini ({target_model})."
        except Exception as exc:
            return False, f"Gemini verification failed: {str(exc)[:180]}"
