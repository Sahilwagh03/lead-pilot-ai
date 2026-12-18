"""Anthropic Claude AI provider adapter via Messages API."""

from typing import TypeVar

from pydantic import BaseModel

from app.core.http import get_http_client
from app.services.ai.providers.base import BaseAIProvider

T = TypeVar("T", bound=BaseModel)


class AnthropicProvider(BaseAIProvider):
    """Adapter for Anthropic Claude models using tool-use JSON schema enforcement."""

    provider_name = "anthropic"
    default_model = "claude-sonnet-4-5-20250929"
    _api_base = "https://api.anthropic.com/v1"

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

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
        schema_json = response_schema.model_json_schema()
        payload = {
            "model": model,
            "max_tokens": max_output_tokens,
            "temperature": temperature,
            "system": system_instruction,
            "messages": [{"role": "user", "content": user_prompt}],
            "tools": [
                {
                    "name": "emit_structured_response",
                    "description": "Return the structured JSON response matching the schema.",
                    "input_schema": schema_json,
                }
            ],
            "tool_choice": {"type": "tool", "name": "emit_structured_response"},
        }
        client = get_http_client()
        res = await client.post(
            f"{self._api_base}/messages",
            headers=self._headers(),
            json=payload,
            timeout=30.0,
        )
        if res.status_code >= 400:
            raise RuntimeError(f"Anthropic HTTP {res.status_code}: {res.text[:300]}")

        data = res.json()
        tool_input = None
        for block in data.get("content") or []:
            if block.get("type") == "tool_use" and block.get("name") == "emit_structured_response":
                tool_input = block.get("input")
                break
        if tool_input is None:
            raise ValueError("Anthropic response did not include expected tool_use output.")

        parsed = response_schema.model_validate(tool_input)
        usage = data.get("usage") or {}
        return parsed, int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)

    async def _call_text_raw(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        temperature: float,
        max_output_tokens: int,
    ) -> tuple[str, int, int]:
        payload = {
            "model": model,
            "max_tokens": max_output_tokens,
            "temperature": temperature,
            "system": system_instruction,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        client = get_http_client()
        res = await client.post(
            f"{self._api_base}/messages",
            headers=self._headers(),
            json=payload,
            timeout=30.0,
        )
        if res.status_code >= 400:
            raise RuntimeError(f"Anthropic HTTP {res.status_code}: {res.text[:300]}")

        data = res.json()
        text_parts = [
            b.get("text", "") for b in (data.get("content") or []) if b.get("type") == "text"
        ]
        usage = data.get("usage") or {}
        return "".join(text_parts).strip(), int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)

    async def test_connection(self, model_name: str | None = None) -> tuple[bool, str]:
        if self.api_key.startswith("mock_"):
            return True, "Mock Anthropic key verified."
        try:
            client = get_http_client()
            res = await client.get(
                f"{self._api_base}/models",
                headers=self._headers(),
                timeout=10.0,
            )
            if res.status_code == 200:
                target = (model_name or self.model_name or self.default_model).strip()
                return True, f"Connected to Anthropic ({target})."
            return False, f"Anthropic verification failed ({res.status_code}): {res.text[:160]}"
        except Exception as exc:
            return False, f"Anthropic verification failed: {str(exc)[:180]}"
