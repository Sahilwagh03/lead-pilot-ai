"""Unit tests for plug-and-play Anthropic, OpenAI, and OpenAI-compatible AI providers."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.schemas.ai import AIAnalysisResult
from app.services.ai.providers import AIProviderRegistry


@pytest.mark.asyncio
async def test_anthropic_provider_structured_output(monkeypatch):
    fake_json = {
        "content": [
            {
                "type": "tool_use",
                "name": "emit_structured_response",
                "input": {
                    "reply": "Hello from Claude!",
                    "detected_language": "en",
                    "intent": "high",
                    "confidence": 0.92,
                },
            }
        ],
        "usage": {"input_tokens": 110, "output_tokens": 35},
    }
    fake_res = SimpleNamespace(status_code=200, json=lambda: fake_json, text="")
    fake_http = SimpleNamespace(post=AsyncMock(return_value=fake_res))
    monkeypatch.setattr("app.services.ai.providers.anthropic.get_http_client", lambda: fake_http)

    provider = AIProviderRegistry.get("anthropic", api_key="sk-ant-test")
    result, metrics = await provider.generate_structured(
        system_instruction="Be helpful.",
        user_prompt="Hi",
        response_schema=AIAnalysisResult,
    )

    assert result.reply == "Hello from Claude!"
    assert metrics["provider"] == "anthropic"
    assert metrics["input_tokens"] == 110
    assert metrics["output_tokens"] == 35


@pytest.mark.asyncio
async def test_openai_provider_structured_output(monkeypatch):
    fake_json = {
        "choices": [
            {
                "message": {
                    "content": '{"reply": "Hello from GPT!", "detected_language": "en", "intent": "medium", "confidence": 0.88}'
                }
            }
        ],
        "usage": {"prompt_tokens": 95, "completion_tokens": 28},
    }
    fake_res = SimpleNamespace(status_code=200, json=lambda: fake_json, text="")
    fake_http = SimpleNamespace(post=AsyncMock(return_value=fake_res))
    monkeypatch.setattr("app.services.ai.providers.openai.get_http_client", lambda: fake_http)

    provider = AIProviderRegistry.get("openai", api_key="sk-openai-test", model_name="gpt-4o-mini")
    result, metrics = await provider.generate_structured(
        system_instruction="Be helpful.",
        user_prompt="Hi",
        response_schema=AIAnalysisResult,
    )

    assert result.reply == "Hello from GPT!"
    assert metrics["provider"] == "openai"
    assert metrics["model"] == "gpt-4o-mini"
    assert metrics["input_tokens"] == 95
    assert metrics["output_tokens"] == 28


@pytest.mark.asyncio
async def test_openai_compatible_uses_custom_base_url(monkeypatch):
    captured_urls: list[str] = []

    async def fake_post(url, **_kwargs):
        captured_urls.append(url)
        return SimpleNamespace(
            status_code=200,
            json=lambda: {
                "choices": [{"message": {"content": '{"reply": "Hi from Groq!", "detected_language": "en"}'}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 15},
            },
            text="",
        )

    fake_http = SimpleNamespace(post=fake_post)
    monkeypatch.setattr("app.services.ai.providers.openai.get_http_client", lambda: fake_http)

    provider = AIProviderRegistry.get(
        "openai_compatible",
        api_key="gsk_test",
        model_name="llama-3.3-70b-versatile",
        base_url="https://api.groq.com/openai/v1/",
    )
    result, metrics = await provider.generate_structured(
        system_instruction="Be helpful.",
        user_prompt="Hi",
        response_schema=AIAnalysisResult,
    )

    assert captured_urls == ["https://api.groq.com/openai/v1/chat/completions"]
    assert result.reply == "Hi from Groq!"
    assert metrics["provider"] == "openai_compatible"


@pytest.mark.asyncio
async def test_reasoning_model_scales_max_tokens_and_retries_on_truncation(monkeypatch):
    seen_max_tokens: list[int] = []

    async def fake_post(_url, **kwargs):
        max_tok = kwargs["json"]["max_tokens"]
        seen_max_tokens.append(max_tok)
        if len(seen_max_tokens) == 1:
            return SimpleNamespace(
                status_code=400,
                text='{"error":{"code":"json_validate_failed","message":"max completion tokens reached before generating a valid document"}}',
                json=lambda: {},
            )
        return SimpleNamespace(
            status_code=200,
            json=lambda: {
                "choices": [{"message": {"content": '{"reply": "Done!", "detected_language": "en"}'}}],
                "usage": {"prompt_tokens": 60, "completion_tokens": 20},
            },
            text="",
        )

    monkeypatch.setattr("app.services.ai.providers.openai.get_http_client", lambda: SimpleNamespace(post=fake_post))

    provider = AIProviderRegistry.get(
        "openai_compatible",
        api_key="gsk_test",
        model_name="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
    )
    result, _ = await provider.generate_structured(
        system_instruction="Be helpful.",
        user_prompt="Hi",
        response_schema=AIAnalysisResult,
        max_output_tokens=500,
    )

    assert result.reply == "Done!"
    assert seen_max_tokens == [2048, 4096]
