"""Follow-up query rephraser.

Given prior conversation history and the user's latest query, emits a
self-contained query that encodes the implicit context.

Uses CRYPTO_REPHRASER_PREFIX + interaction body + CRYPTO_REPHRASER_SUFFIX,
with JSON messages input and JSON rephrased_query output.
"""

from __future__ import annotations

import json
import re
from typing import List

import structlog
from openai import AsyncOpenAI

from sera import config
from sera.prompts.rephrase_prompts import build_rephrase_system_prompt

logger = structlog.stdlib.get_logger(__name__)

REPHRASE_SYSTEM_PROMPT = build_rephrase_system_prompt()


def _prepare_user_prompt(query: str, history: List[dict]) -> str:
    """Serialize prior turns + current query as a JSON messages array."""
    interactions: List[dict] = list(history)
    interactions.append({"role": "user", "content": query})
    return json.dumps(interactions, ensure_ascii=False)


def _parse_json_response(response: str | None) -> str | None:
    """Extract rephrased_query from a JSON LLM response."""
    if not response:
        return None
    try:
        text = response.strip()
        if "<think>" in text:
            json_start = text.find("</think>")
            if json_start != -1:
                text = text[json_start + len("</think>") :].strip()
        json_match = re.search(r'\{[^{}]*"rephrased_query"[^{}]*\}', text, re.DOTALL)
        if json_match:
            text = json_match.group()
        parsed = json.loads(text)
        value = parsed.get("rephrased_query")
        if isinstance(value, str) and value.strip():
            return value.strip()
    except (json.JSONDecodeError, AttributeError, TypeError) as exc:
        logger.warning("rephraser JSON parse failed", error=str(exc))
    return None


def _regex_extract_response(response: str | None) -> str | None:
    """Fallback regex extraction for rephrased_query."""
    if not response:
        return None
    pattern = r'\{\s*"rephrased_query"\s*:\s*"([^"\\]*(\\.[^"\\]*)*)"\s*\}'
    match = re.search(pattern, response, re.DOTALL)
    if match:
        return match.group(1)
    return None


def _extract_rephrased_query(response: str | None, fallback: str) -> str:
    """Parse rephrased query from LLM output; return fallback on failure."""
    rephrased = _parse_json_response(response)
    if not rephrased:
        rephrased = _regex_extract_response(response)
    if rephrased and rephrased.strip():
        return rephrased.strip()
    if response and response.strip() and not response.strip().startswith("{"):
        return response.strip()
    return fallback


class FollowUpRephraser:
    """Uses an LLM to rewrite a follow-up question into a standalone query."""

    def __init__(self, llm: AsyncOpenAI):
        self._llm = llm

    async def rephrase(self, query: str, history: List[dict]) -> str:
        if not history:
            return query
        try:
            user_prompt = _prepare_user_prompt(query, history)
            completion = await self._llm.chat.completions.create(
                model=config.LLM.rephrase_model,
                messages=[
                    {"role": "system", "content": REPHRASE_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0,
                max_tokens=1024,
            )
            raw = completion.choices[0].message.content
            return _extract_rephrased_query(raw, query)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.warning("rephrase failed; using original query", error=str(exc))
            return query
