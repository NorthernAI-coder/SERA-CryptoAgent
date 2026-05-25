"""Embeddings client for RAG tool selection and dynamic prompt selection.

Returns shape: {"status": "success" | "error", "result": {...}} so the
prompts_util module can consume it unchanged.

Supports Fireworks or OpenAI-compatible endpoints based on sera.config.EMBEDDING.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from sera import config

logger = structlog.stdlib.get_logger(__name__)


class EmbeddingsClient:
    """OpenAI-compatible embeddings client.

    Returns:
        On success: {"status": "success", "result": {"data": [{"embedding": [...]}, ...]}}
        On failure: {"status": "error", "error_message": str}
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        default_model: str | None = None,
    ):
        self._base_url = (base_url or config.EMBEDDING.base_url).rstrip("/")
        self._api_key = api_key or config.EMBEDDING.api_key
        self._default_model = default_model or config.EMBEDDING.model
        self._client = httpx.AsyncClient(timeout=60.0)

    async def get_embeddings(
        self,
        query: list[str] | str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        try:
            url = f"{self._base_url}/embeddings"
            payload = {
                "model": model or self._default_model,
                "input": query,
            }
            headers = {
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            }
            resp = await self._client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            return {"status": "success", "result": resp.json()}
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.error("Embedding request failed", error=str(e), exc_info=True)
            return {"status": "error", "error_message": str(e)}


_GLOBAL_EMBEDDINGS_CLIENT: EmbeddingsClient | None = None


def get_fireworks_embeddings_client() -> EmbeddingsClient:
    """Return the singleton embeddings client.

    Name kept for compatibility with prompts_util.py. The actual provider
    is determined by sera.config.EMBEDDING.
    """
    global _GLOBAL_EMBEDDINGS_CLIENT
    if _GLOBAL_EMBEDDINGS_CLIENT is None:
        _GLOBAL_EMBEDDINGS_CLIENT = EmbeddingsClient()
    return _GLOBAL_EMBEDDINGS_CLIENT
