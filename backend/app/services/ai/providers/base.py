"""Base AI provider abstraction with shared concurrency, retry, fallback, and metrics."""

import asyncio
import hashlib
import random
import time
from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from typing import Any, TypeVar

from pydantic import BaseModel

from app.core.config import settings
from app.core.exceptions import AIError
from app.core.logging import logger
from app.models.ai_run import AIRunStatus

T = TypeVar("T", bound=BaseModel)


class BaseAIProvider(ABC):
    """Abstract base class for plug-and-play AI providers (Gemini, Claude, OpenAI, etc.)."""

    provider_name: str = "base"
    default_model: str = ""
    _semaphores: dict[tuple[int, str], asyncio.Semaphore] = {}

    def __init__(
        self,
        api_key: str,
        model_name: str | None = None,
        base_url: str | None = None,
    ):
        self.api_key = (api_key or "").strip()
        self.model_name = (model_name or self.default_model).strip()
        self.base_url = (base_url or "").strip() or None

    @asynccontextmanager
    async def _concurrency_slot(self):
        """Limit concurrent outbound LLM calls per event loop and API key."""
        limit = settings.GEMINI_MAX_CONCURRENT_CALLS
        if limit <= 0:
            yield
            return
        loop_id = id(asyncio.get_running_loop())
        key_hash = hashlib.sha256(f"{self.provider_name}:{self.api_key}".encode()).hexdigest()[:16]
        sem_key = (loop_id, key_hash)
        sem = self._semaphores.get(sem_key)
        if sem is None:
            sem = asyncio.Semaphore(limit)
            self._semaphores[sem_key] = sem
        async with sem:
            yield

    @staticmethod
    def is_transient_error(exc: Exception) -> bool:
        """Overload, rate limit, retired model, token truncation, or timeout: worth retrying or falling back."""
        err_str = str(exc)
        return (
            "503" in err_str
            or "502" in err_str
            or "500" in err_str
            or "429" in err_str
            or "529" in err_str
            or "UNAVAILABLE" in err_str
            or "RESOURCE_EXHAUSTED" in err_str
            or "404" in err_str
            or "NOT_FOUND" in err_str
            or "max completion tokens" in err_str.lower()
            or "json_validate_failed" in err_str.lower()
            or isinstance(exc, (TimeoutError, asyncio.TimeoutError))
            or "timeout" in err_str.lower()
        )

    @staticmethod
    def _effective_max_tokens(model: str, requested: int) -> int:
        """Give reasoning/thinking models enough headroom for thoughts + structured JSON."""
        m = (model or "").lower()
        reasoning_prefixes = ("gpt-oss", "qwen3", "o1", "o3", "deepseek-r1", "r1", "thinking")
        if any(p in m for p in reasoning_prefixes):
            return max(requested, 2048)
        return requested

    async def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_schema: type[T],
        model_name: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout: float | None = None,
        fallback_models: list[str] | None = None,
    ) -> tuple[T, dict[str, Any]]:
        """Execute a structured JSON-schema generation call with concurrency, retries, and metrics."""
        start_time = time.time()
        primary = (model_name or self.model_name or self.default_model).strip()
        temp = settings.AI_TEMPERATURE if temperature is None else temperature
        max_tok = settings.AI_MAX_OUTPUT_TOKENS if max_output_tokens is None else max_output_tokens
        req_timeout = settings.GEMINI_REQUEST_TIMEOUT_SECONDS if timeout is None else timeout

        candidate_models = [primary, primary]
        for fb in fallback_models or []:
            if fb and fb != primary:
                candidate_models.append(fb)

        unavailable_models: set[str] = set()
        last_exc: Exception | None = None
        token_multiplier = 1

        try:
            for idx, model_to_try in enumerate(candidate_models):
                if model_to_try in unavailable_models:
                    continue
                try:
                    effective_tokens = min(
                        self._effective_max_tokens(model_to_try, max_tok) * token_multiplier,
                        4096,
                    )
                    async with self._concurrency_slot():
                        result, input_tokens, output_tokens = await asyncio.wait_for(
                            self._call_structured_raw(
                                model=model_to_try,
                                system_instruction=system_instruction,
                                user_prompt=user_prompt,
                                response_schema=response_schema,
                                temperature=temp,
                                max_output_tokens=effective_tokens,
                            ),
                            timeout=req_timeout,
                        )
                    latency = time.time() - start_time
                    metrics = {
                        "provider": self.provider_name,
                        "model": model_to_try,
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "latency": latency,
                        "status": AIRunStatus.SUCCESS,
                    }
                    return result, metrics
                except Exception as attempt_exc:
                    last_exc = attempt_exc
                    err_str = str(attempt_exc)
                    if "404" in err_str or "NOT_FOUND" in err_str:
                        unavailable_models.add(model_to_try)
                    if "max completion tokens" in err_str.lower() or "json_validate_failed" in err_str.lower():
                        token_multiplier = max(token_multiplier * 2, 2)
                    if self.is_transient_error(attempt_exc) and idx < len(candidate_models) - 1:
                        delay = 0.5 * (2**idx) + random.uniform(0.1, 0.5)
                        logger.warning(
                            "%s call failed on %s (%s); retrying/falling back in %.2fs...",
                            self.provider_name,
                            model_to_try,
                            err_str[:120],
                            delay,
                        )
                        await asyncio.sleep(delay)
                        continue
                    raise

            if last_exc is not None:
                raise last_exc
            raise RuntimeError("No candidate models available")
        except Exception as exc:
            latency = time.time() - start_time
            logger.error("%s AI generation failed: %s", self.provider_name, exc)
            metrics = {
                "provider": self.provider_name,
                "model": primary,
                "input_tokens": 0,
                "output_tokens": 0,
                "latency": latency,
                "status": AIRunStatus.FAILED,
                "error": str(exc),
                "transient": self.is_transient_error(exc),
            }
            raise AIError(f"{self.provider_name} API error: {exc}", details=metrics) from exc

    async def generate_text(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        model_name: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Execute a plain-text generation call with concurrency guard and metrics."""
        start_time = time.time()
        model = (model_name or self.model_name or self.default_model).strip()
        temp = settings.AI_TEMPERATURE if temperature is None else temperature
        max_tok = settings.AI_MAX_OUTPUT_TOKENS if max_output_tokens is None else max_output_tokens
        req_timeout = settings.GEMINI_REQUEST_TIMEOUT_SECONDS if timeout is None else timeout

        try:
            async with self._concurrency_slot():
                text, input_tokens, output_tokens = await asyncio.wait_for(
                    self._call_text_raw(
                        model=model,
                        system_instruction=system_instruction,
                        user_prompt=user_prompt,
                        temperature=temp,
                        max_output_tokens=max_tok,
                    ),
                    timeout=req_timeout,
                )
            metrics = {
                "provider": self.provider_name,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "latency": time.time() - start_time,
                "status": AIRunStatus.SUCCESS,
            }
            return text, metrics
        except Exception as exc:
            metrics = {
                "provider": self.provider_name,
                "model": model,
                "input_tokens": 0,
                "output_tokens": 0,
                "latency": time.time() - start_time,
                "status": AIRunStatus.FAILED,
                "error": str(exc),
                "transient": self.is_transient_error(exc),
            }
            raise AIError(f"{self.provider_name} API error: {exc}", details=metrics) from exc

    @abstractmethod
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
        """Provider-specific structured call returning (validated_model, input_tokens, output_tokens)."""

    @abstractmethod
    async def _call_text_raw(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        temperature: float,
        max_output_tokens: int,
    ) -> tuple[str, int, int]:
        """Provider-specific text call returning (text, input_tokens, output_tokens)."""

    @abstractmethod
    async def test_connection(self, model_name: str | None = None) -> tuple[bool, str]:
        """Lightweight connectivity check for the configured API key and model."""
