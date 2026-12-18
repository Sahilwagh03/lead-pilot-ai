"""OpenAI-compatible AI provider adapter (Groq, OpenRouter, Together, Ollama/vLLM)."""

from app.services.ai.providers.openai import OpenAIProvider


class OpenAICompatibleProvider(OpenAIProvider):
    """Adapter for any OpenAI-compatible Chat Completions endpoint."""

    provider_name = "openai_compatible"
    default_model = "llama-3.3-70b-versatile"
    default_base_url = "https://api.groq.com/openai/v1"
    use_json_object_mode = True
