"""Google Gemini AI Client with structured Pydantic schema validation."""

import asyncio
import time
from collections.abc import Sequence
from typing import Any

from app.core.config import settings
from app.core.exceptions import AIError
from app.core.logging import logger
from app.models.ai_run import AIRunStatus
from app.models.knowledge import KnowledgeEntry
from app.schemas.ai import AIAnalysisResult
from app.services.ai.prompt import AIPromptBuilder


class GeminiAIClient:
    """Client for Google Gemini generative AI API."""

    _genai_clients: dict[str, Any] = {}

    def __init__(
        self,
        api_key: str = settings.GEMINI_API_KEY,
        model_name: str = settings.GEMINI_MODEL,
        mock_mode: bool = False,
    ):
        self.api_key = api_key
        self.model_name = model_name
        self.mock_mode = mock_mode or (api_key == "mock_gemini_api_key")

    def _get_client(self) -> Any:
        if self.api_key not in self._genai_clients:
            from google import genai
            self._genai_clients[self.api_key] = genai.Client(api_key=self.api_key)
        return self._genai_clients[self.api_key]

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
        """Common execution, JSON schema validation, timeout, and fallback handling for Gemini API."""
        if self.mock_mode:
            logger.info("[MOCK] Gemini AI generating response for: %s", latest_message[:50])
            mock_result, metrics = self._generate_mock_response(
                latest_message=latest_message,
                allowed_tags=allowed_tags,
                start_time=start_time,
            )
            return mock_result, metrics

        try:
            from google.genai import types

            client = self._get_client()
            # Primary twice (overload spikes are often momentary), then the configured
            # backup model. A retired model (404) skips straight to the next model.
            candidate_models = [self.model_name, self.model_name]
            fallback_model = settings.GEMINI_FALLBACK_MODEL
            if fallback_model and fallback_model != self.model_name:
                candidate_models.append(fallback_model)

            response = None
            used_model = self.model_name
            last_exc: Exception | None = None
            unavailable_models: set[str] = set()

            for idx, model_to_try in enumerate(candidate_models):
                if model_to_try in unavailable_models:
                    continue
                try:
                    used_model = model_to_try
                    response = await asyncio.wait_for(
                        client.aio.models.generate_content(
                            model=model_to_try,
                            contents=user_prompt,
                            config=types.GenerateContentConfig(
                                system_instruction=system_instruction,
                                response_mime_type="application/json",
                                response_schema=AIAnalysisResult,
                                temperature=settings.AI_TEMPERATURE,
                                max_output_tokens=settings.AI_MAX_OUTPUT_TOKENS,
                            ),
                        ),
                        timeout=20.0,
                    )
                    break
                except Exception as attempt_exc:
                    last_exc = attempt_exc
                    err_str = str(attempt_exc)
                    if "404" in err_str or "NOT_FOUND" in err_str:
                        # Retired/unknown model: retrying the same name is pointless.
                        unavailable_models.add(model_to_try)
                    if self._is_transient_error(attempt_exc) and idx < len(candidate_models) - 1:
                        logger.warning(
                            "Gemini call failed on %s (%s); retrying/falling back...",
                            model_to_try,
                            err_str[:120],
                        )
                        await asyncio.sleep(0.6)
                        continue
                    raise

            if response is None and last_exc is not None:
                raise last_exc

            latency = time.time() - start_time
            raw_text = response.text or "{}"
            result = AIAnalysisResult.model_validate_json(raw_text)

            input_tokens = getattr(response.usage_metadata, "prompt_token_count", 0) or 0
            output_tokens = getattr(response.usage_metadata, "candidates_token_count", 0) or 0

            metrics = {
                "model": used_model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "latency": latency,
                "status": AIRunStatus.SUCCESS,
            }
            return result, metrics

        except Exception as exc:
            latency = time.time() - start_time
            logger.error("Gemini AI generation failed: %s", exc)
            # Never answer with a canned reply here: a generic message sent mid-conversation
            # (e.g. right after "5 pm") derails the customer. Raise instead, so the worker
            # retries the job with backoff once Gemini recovers.
            metrics = {
                "model": self.model_name,
                "input_tokens": 0,
                "output_tokens": 0,
                "latency": latency,
                "status": AIRunStatus.FAILED,
                "error": str(exc),
                "transient": self._is_transient_error(exc),
            }
            raise AIError(f"Gemini API error: {exc}", details=metrics) from exc

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        """Overload, rate limit, retired model or timeout: worth retrying later or elsewhere."""
        err_str = str(exc)
        return (
            "503" in err_str
            or "429" in err_str
            or "UNAVAILABLE" in err_str
            or "RESOURCE_EXHAUSTED" in err_str
            or "404" in err_str
            or isinstance(exc, (TimeoutError, asyncio.TimeoutError))
            or "timeout" in err_str.lower()
        )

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
