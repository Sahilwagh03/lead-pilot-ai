"""Plug-and-play AI Client facade with structured Pydantic schema validation."""

import time
from collections.abc import Sequence
from typing import Any

from app.core.config import settings
from app.core.logging import logger
from app.models.ai_run import AIRunStatus
from app.models.knowledge import KnowledgeEntry
from app.schemas.ai import AIAnalysisResult
from app.services.ai.prompt import AIPromptBuilder
from app.services.ai.providers.base import BaseAIProvider
from app.services.ai.providers.gemini import GeminiProvider


class GeminiAIClient:
    """Backwards-compatible AI client facade delegating to any BaseAIProvider."""

    _genai_clients = GeminiProvider._genai_clients
    _semaphores = BaseAIProvider._semaphores

    def __init__(
        self,
        api_key: str = settings.GEMINI_API_KEY,
        model_name: str = settings.GEMINI_MODEL,
        mock_mode: bool = False,
        provider: BaseAIProvider | None = None,
        fallback_models: list[str] | None = None,
    ):
        self.api_key = api_key
        self.model_name = model_name
        self.mock_mode = mock_mode or (api_key == "mock_gemini_api_key")
        self.provider = provider
        self.fallback_models = (
            fallback_models
            if fallback_models is not None
            else ([settings.GEMINI_FALLBACK_MODEL] if settings.GEMINI_FALLBACK_MODEL else [])
        )

    @classmethod
    async def for_organization(
        cls,
        organization_id: Any,
        session: Any,
    ) -> "GeminiAIClient":
        """Resolve an org's active AI provider (Gemini, Claude, OpenAI, or compatible) with fallback."""
        from app.services.ai.factory import AIProviderFactory

        provider = await AIProviderFactory.for_organization(organization_id, session)
        is_mock = provider.api_key == "mock_gemini_api_key"
        return cls(
            api_key=provider.api_key,
            model_name=provider.model_name,
            mock_mode=is_mock,
            provider=provider,
            fallback_models=None if provider.provider_name == "gemini" else [],
        )

    def _get_client(self) -> Any:
        if self.api_key not in self._genai_clients:
            from google import genai

            self._genai_clients[self.api_key] = genai.Client(api_key=self.api_key)
        return self._genai_clients[self.api_key]

    def _resolve_provider(self) -> BaseAIProvider:
        if self.provider is not None:
            return self.provider
        prov = GeminiProvider(api_key=self.api_key, model_name=self.model_name)
        prov._get_client = self._get_client  # type: ignore[method-assign]
        return prov

    async def generate_reply_and_analysis(
        self,
        context: dict[str, Any],
        latest_message: str,
        knowledge_entries: Sequence[KnowledgeEntry],
        allowed_tags: list[str],
    ) -> tuple[AIAnalysisResult, dict[str, Any]]:
        """Generate structured AI response grounded in legacy knowledge entries (v1 context engine)."""
        start_time = time.time()
        system_instruction = AIPromptBuilder.build_system_instruction(knowledge_entries, allowed_tags)
        user_prompt = AIPromptBuilder.build_user_prompt(context, latest_message)
        return await self._execute_gemini_call(
            system_instruction=system_instruction,
            user_prompt=user_prompt,
            latest_message=latest_message,
            allowed_tags=allowed_tags,
            start_time=start_time,
        )

    async def generate_with_playbook(
        self,
        runtime_context: Any,
        playbook_version: Any,
        allowed_tags: list[str],
    ) -> tuple[AIAnalysisResult, dict[str, Any]]:
        """Generate structured AI response grounded in the published Business Playbook (v2 context engine)."""
        from app.services.ai.context_builder import RuntimeContextBuilder
        from app.services.playbook.compiler import PromptCompilerService

        start_time = time.time()
        system_instruction = PromptCompilerService.compile_system_prompt(playbook_version, allowed_tags)
        user_prompt = RuntimeContextBuilder.format_user_prompt(runtime_context)
        return await self._execute_gemini_call(
            system_instruction=system_instruction,
            user_prompt=user_prompt,
            latest_message=runtime_context.latest_customer_message,
            allowed_tags=allowed_tags,
            start_time=start_time,
        )

    async def _execute_gemini_call(
        self,
        system_instruction: str,
        user_prompt: str,
        latest_message: str,
        allowed_tags: list[str],
        start_time: float,
    ) -> tuple[AIAnalysisResult, dict[str, Any]]:
        """Common execution, JSON schema validation, timeout, and fallback handling."""
        if self.mock_mode:
            logger.info("[MOCK] AI generating response for: %s", latest_message[:50])
            mock_result, metrics = self._generate_mock_response(
                latest_message=latest_message,
                allowed_tags=allowed_tags,
                start_time=start_time,
            )
            return mock_result, metrics

        provider = self._resolve_provider()
        return await provider.generate_structured(
            system_instruction=system_instruction,
            user_prompt=user_prompt,
            response_schema=AIAnalysisResult,
            model_name=self.model_name,
            fallback_models=self.fallback_models,
        )

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        return BaseAIProvider.is_transient_error(exc)

    def _generate_mock_response(
        self,
        latest_message: str,
        allowed_tags: list[str],
        start_time: float,
    ) -> tuple[AIAnalysisResult, dict[str, Any]]:
        """Produce realistic mock responses for testing Hindi, English, and handoff flows."""
        msg_lower = latest_message.lower()
        latency = round(time.time() - start_time, 3)

        # Check for Hindi/Hinglish indicators
        is_hindi = any(word in msg_lower for word in ["namaste", "chahiye", "kya", "bhai", "hai", "mujhe", "kitna"])
        is_handoff = any(word in msg_lower for word in ["human", "agent", "person", "call me", "phone karo", "baat karni"])
        is_website = any(word in msg_lower for word in ["website", "site", "web"])
        is_marketing = any(word in msg_lower for word in ["marketing", "ad", "meta", "seo", "google ad"])

        # Determine language
        detected_lang = "hi" if is_hindi else "en"

        # Determine reply
        if is_handoff:
            reply = (
                "Main hamare senior specialist se aapki baat karwa deta hoon. Hamari team jald hi aapse sampark karegi."
                if is_hindi
                else "I am connecting you with one of our senior specialists. Someone from our team will contact you shortly."
            )
            result = AIAnalysisResult(
                reply=reply,
                detected_language=detected_lang,
                intent="high",
                callback_requested=True,
                human_handoff_requested=True,
                suggested_tags=[t for t in allowed_tags if "assistance" in t.lower() or "callback" in t.lower()][:2],
                conversation_summary="Customer requested human agent assistance.",
                confidence=0.95,
            )
        elif is_website or is_marketing:
            service_name = "Website Development" if is_website else "Digital Marketing"
            reply = (
                f"Hum modern {service_name} provide karte hain. Kya aapka koi specific monthly budget hai?"
                if is_hindi
                else f"We provide results-driven {service_name} services. Do you have a preferred monthly budget or timeline?"
            )
            result = AIAnalysisResult(
                reply=reply,
                detected_language=detected_lang,
                intent="high",
                interested_service=service_name,
                suggested_tags=[t for t in allowed_tags if service_name.lower() in t.lower()][:1],
                conversation_summary=f"Customer inquired about {service_name}.",
                confidence=0.90,
            )
        else:
            reply = (
                "Dhanyavaad! Hamari team aapki request check karke jald hi aapse sampark karegi. Kya aap apni requirement thodi detail me share kar sakte hain?"
                if is_hindi
                else "Thank you for reaching out! Could you please share a few more details about what you're looking for so I can assist you or connect you with our team?"
            )
            result = AIAnalysisResult(
                reply=reply,
                detected_language=detected_lang,
                intent="medium",
                conversation_summary="Customer initiated conversation.",
                confidence=0.85,
            )

        metrics = {
            "model": self.model_name,
            "input_tokens": 120,
            "output_tokens": 45,
            "latency": max(latency, 0.05),
            "status": AIRunStatus.SUCCESS,
        }
        return result, metrics
