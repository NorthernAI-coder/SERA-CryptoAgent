"""LLM client factory.

Returns an `openai.AsyncOpenAI` client configured for the provider
selected in `sera.config.LLM`. Works with Fireworks, OpenAI, OpenRouter,
or any OpenAI-compatible endpoint.
"""

from __future__ import annotations

from openai import AsyncOpenAI

from sera import config

_GLOBAL_LLM_CLIENT: AsyncOpenAI | None = None


def get_llm_client() -> AsyncOpenAI:
    """Return a singleton AsyncOpenAI client pointed at the configured endpoint."""
    global _GLOBAL_LLM_CLIENT
    if _GLOBAL_LLM_CLIENT is None:
        _GLOBAL_LLM_CLIENT = AsyncOpenAI(
            base_url=config.LLM.base_url,
            api_key=config.LLM.api_key,
        )
    return _GLOBAL_LLM_CLIENT
