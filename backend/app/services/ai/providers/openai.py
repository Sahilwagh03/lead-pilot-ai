"""OpenAI AI provider adapter via Chat Completions API."""

import json
from typing import Any, TypeVar

from pydantic import BaseModel

from app.core.http import get_http_client
from app.services.ai.providers.base import BaseAIProvider

T = TypeVar("T", bound=BaseModel)


class OpenAIProvider(BaseAIProvider):
    """Adapter for OpenAI GPT models using structured JSON schema output."""

    provider_name = "openai"
    default_model = "gpt-4o-mini"
    default_base_url = "https://api.openai.com/v1"
    use_json_object_mode: bool = False

    @property
    def _api_base(self) -> str:
        base = (self.base_url or self.default_base_url).rstrip("/")
        if base.endswith("/chat/completions"):
            base = base[: -len("/chat/completions")].rstrip("/")
        return base

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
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
        sys_prompt = system_instruction
        response_format: dict[str, Any]
        if self.use_json_object_mode:
            sys_prompt = (
                f"{system_instruction}\n\nRespond ONLY with a valid JSON object matching this schema:\n"
                f"{json.dumps(schema_json)}"
            )
            response_format = {"type": "json_object"}
        else:
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": response_schema.__name__,
                    "schema": schema_json,
                    "strict": False,
                },
            }

        payload = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_output_tokens,
            "response_format": response_format,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        client = get_http_client()
        res = await client.post(
            f"{self._api_base}/chat/completions",
            headers=self._headers(),
            json=payload,
            timeout=30.0,
        )
        if res.status_code >= 400:
            raise RuntimeError(f"{self.provider_name} HTTP {res.status_code}: {res.text[:300]}")

        data = res.json()
        choices = data.get("choices") or []
        if not choices:
            raise ValueError(f"{self.provider_name} returned empty choices.")
        raw_text = (choices[0].get("message") or {}).get("content") or "{}"
        parsed = response_schema.model_validate_json(raw_text)
        usage = data.get("usage") or {}
        return parsed, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)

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
            "temperature": temperature,
            "max_tokens": max_output_tokens,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        }
        client = get_http_client()
        res = await client.post(
            f"{self._api_base}/chat/completions",
            headers=self._headers(),
            json=payload,
            timeout=30.0,
        )
        if res.status_code >= 400:
            raise RuntimeError(f"{self.provider_name} HTTP {res.status_code}: {res.text[:300]}")

        data = res.json()
        choices = data.get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
        usage = data.get("usage") or {}
        return text.strip(), int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)

    async def test_connection(self, model_name: str | None = None) -> tuple[bool, str]:
        if self.api_key.startswith("mock_"):
            return True, f"Mock {self.provider_name} key verified."
        try:
            client = get_http_client()
            res = await client.get(
                f"{self._api_base}/models",
                headers=self._headers(),
                timeout=10.0,
            )
            if res.status_code == 200:
                target = (model_name or self.model_name or self.default_model).strip()
                return True, f"Connected to {self.provider_name} ({target})."
            return False, f"{self.provider_name} verification failed ({res.status_code}): {res.text[:160]}"
        except Exception as exc:
            return False, f"{self.provider_name} verification failed: {str(exc)[:180]}"
