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
