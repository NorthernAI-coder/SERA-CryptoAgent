"""Search backend protocol.

Implement this protocol to plug a different search provider into SERA.
The return shape must match the contract documented in `answer_query()`
below so the agent code path stays unchanged.
"""

from __future__ import annotations

from typing import Any, Protocol


class SearchClient(Protocol):
    async def answer_query(self, query: str) -> dict[str, Any]:
        """Run a web search and return:

        {
            "success": bool,
            "response": {
                "final_response": str,   # markdown-ish synthesized answer
                "evidence": str,         # raw evidence used downstream
                "sources": [{"url": str, "title": str, "snippet": str}, ...]
            }
        }
        """
        ...
