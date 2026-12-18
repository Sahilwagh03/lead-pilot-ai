"""Unit tests for AI conversation engine, grounding, and language handling."""

import pytest

from app.models.knowledge import KnowledgeCategory, KnowledgeEntry
from app.schemas.ai import AIAnalysisResult
from app.services.ai.client import GeminiAIClient
from app.services.ai.prompt import AIPromptBuilder


def test_ai_prompt_grounding():
    entries = [
        KnowledgeEntry(
            category=KnowledgeCategory.SERVICES,
            title="Custom Website Development",
            content="We build modern Next.js and WordPress websites.",
            question="What web development services do you offer?",
            answer="We offer Next.js and WordPress development.",
            language="en",
        )
    ]
    allowed_tags = ["Website Development", "High Intent", "Callback Requested"]
    system_prompt = AIPromptBuilder.build_system_instruction(entries, allowed_tags)

    assert "APPROVED BUSINESS KNOWLEDGE" in system_prompt
    assert "Custom Website Development" in system_prompt
    assert "STRICT KNOWLEDGE GROUNDING" in system_prompt
    assert "Website Development" in system_prompt


@pytest.mark.asyncio
async def test_gemini_client_mock_english():
    client = GeminiAIClient(mock_mode=True)
    context = {"lead_name": "Aarav", "phone": "919876543210", "history": []}
    result, metrics = await client.generate_reply_and_analysis(
        context=context,
        latest_message="I need a modern ecommerce website for my store",
        knowledge_entries=[],
        allowed_tags=["Website Development", "Ecommerce Website"],
    )

    assert isinstance(result, AIAnalysisResult)
    assert result.detected_language == "en"
    assert "website" in result.reply.lower()
    assert metrics["status"] == "SUCCESS"
    assert metrics["input_tokens"] > 0


@pytest.mark.asyncio
async def test_gemini_client_mock_hindi():
    client = GeminiAIClient(mock_mode=True)
    context = {"lead_name": "Rahul", "phone": "919811122233", "history": []}
    result, metrics = await client.generate_reply_and_analysis(
        context=context,
        latest_message="Namaste, mujhe ek dental clinic ke liye website chahiye",
        knowledge_entries=[],
        allowed_tags=["Website Development"],
    )

    assert isinstance(result, AIAnalysisResult)
    assert result.detected_language == "hi"
    assert "website" in result.reply.lower()
    assert result.interested_service == "Website Development"


@pytest.mark.asyncio
async def test_gemini_client_respects_concurrency_limit(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from app.core.config import settings

    monkeypatch.setattr(settings, "GEMINI_MAX_CONCURRENT_CALLS", 2)
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", "gemini-fallback")
    GeminiAIClient._semaphores.clear()

    active = 0
    peak = 0

    async def fake_generate_content(**_kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.08)
        active -= 1
        return SimpleNamespace(
            text='{"reply": "Hi there", "detected_language": "en", "lead_intent": "inquiry", "qualification_stage": "initial", "confidence_score": 0.9, "suggested_tags": [], "should_handoff": false}',
            usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5),
        )

    fake_client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content)))
    ai = GeminiAIClient(api_key="test-key-concurrency", model_name="gemini-primary", mock_mode=False)
    monkeypatch.setattr(ai, "_get_client", lambda: fake_client)

    await asyncio.gather(
        *[
            ai.generate_reply_and_analysis(
                context={"lead_name": "Test", "phone": "123", "history": []},
                latest_message="Hello",
                knowledge_entries=[],
                allowed_tags=[],
            )
            for _ in range(5)
        ]
    )

    assert peak == 2


@pytest.mark.asyncio
async def test_gemini_client_jittered_retry_and_fallback(monkeypatch):
    from types import SimpleNamespace

    from app.core.config import settings

    monkeypatch.setattr(settings, "GEMINI_MAX_CONCURRENT_CALLS", 5)
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", "gemini-fallback")
    GeminiAIClient._semaphores.clear()

    sleep_delays: list[float] = []
    calls: list[str] = []

    async def fake_sleep(delay: float):
        sleep_delays.append(delay)

    async def fake_generate_content(**kwargs):
        model = kwargs["model"]
        calls.append(model)
        if model == "gemini-primary":
            raise RuntimeError("503 UNAVAILABLE")
        return SimpleNamespace(
            text='{"reply": "Fallback reply", "detected_language": "en", "lead_intent": "inquiry", "qualification_stage": "initial", "confidence_score": 0.9, "suggested_tags": [], "should_handoff": false}',
            usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=6),
        )

    import app.services.ai.providers.base as base_mod

    monkeypatch.setattr(base_mod.asyncio, "sleep", fake_sleep)
    fake_client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content)))
    ai = GeminiAIClient(api_key="test-key-fallback", model_name="gemini-primary", mock_mode=False)
    monkeypatch.setattr(ai, "_get_client", lambda: fake_client)

    result, metrics = await ai.generate_reply_and_analysis(
        context={"lead_name": "Test", "phone": "123", "history": []},
        latest_message="Hello",
        knowledge_entries=[],
        allowed_tags=[],
    )

    assert calls == ["gemini-primary", "gemini-primary", "gemini-fallback"]
    assert result.reply == "Fallback reply"
    assert metrics["model"] == "gemini-fallback"
    assert len(sleep_delays) == 2
    assert all(0.5 < d < 2.0 for d in sleep_delays)
