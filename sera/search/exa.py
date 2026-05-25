"""EXA search client.

Returns a dict shape consumed by SERAAgent._execute_search_task().
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from sera import config

logger = structlog.stdlib.get_logger(__name__)


class ExaSearchClient:
    """Thin wrapper around exa-py's synchronous SDK."""

    def __init__(self, api_key: str | None = None):
        self._api_key = api_key or config.SEARCH.api_key
        self._exa: Any = None  # lazy — only initialize on first use

    def _ensure_client(self) -> bool:
        if self._exa is not None:
            return True
        try:
            from exa_py import Exa
        except ImportError:
            logger.warning("exa_py not installed — install with: pip install exa-py")
            return False
        self._exa = Exa(self._api_key)
        return True

    async def answer_query(self, query: str) -> dict[str, Any]:
        """Run an EXA answer and return SERA's standard search shape."""
        if not self._api_key:
            return {
                "success": False,
                "response": {"final_response": "", "evidence": "", "sources": []},
                "error": "EXA_API_KEY not set",
            }
        if not self._ensure_client():
            return {
                "success": False,
                "response": {"final_response": "", "evidence": "", "sources": []},
                "error": "exa-py package not installed",
            }
        try:
            # exa-py is synchronous — run in a worker thread so asyncio.gather() stays parallel.
            result = await asyncio.to_thread(
                self._exa.answer, query, text=True
            )
            answer_text = getattr(result, "answer", "") or ""
            citations = getattr(result, "citations", None) or []
            sources = []
            for c in citations:
                sources.append(
                    {
                        "url": getattr(c, "url", ""),
                        "title": getattr(c, "title", "") or "",
                        "snippet": (getattr(c, "text", "") or "")[:500],
                    }
                )
            return {
                "success": True,
                "response": {
                    "final_response": answer_text,
                    "evidence": answer_text,
                    "sources": sources,
                },
            }
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.warning("EXA search failed", error=str(e))
            return {
                "success": False,
                "response": {
                    "final_response": "",
                    "evidence": "",
                    "sources": [],
                },
                "error": str(e),
            }
