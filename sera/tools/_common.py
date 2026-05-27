"""Shared helpers for tool implementations."""

from __future__ import annotations

import functools
import os
from typing import Any, Awaitable, Callable

import structlog

logger = structlog.stdlib.get_logger(__name__)


def is_plan_forbidden(result: dict[str, Any]) -> bool:
    """True when the API key is valid but the endpoint is not on the caller's plan."""
    if result.get("status_code") == 403:
        return True
    err = str(result.get("error", ""))
    return "403" in err and "Forbidden" in err


def requires_env(*env_vars: str) -> Callable:
    """Mark a tool as requiring certain env vars to function.

    If any env var is missing/empty, the tool returns a structured
    "unavailable" response instead of trying the HTTP call. The
    ToolRegistry uses the `_required_env` attribute to filter the
    tool out of the RAG pool at startup so the LLM never picks it.

    Tools wrapped with this decorator preserve their __name__, __doc__,
    and __annotations__ so `function_to_schema()` still produces an
    identical OpenAI tool schema.
    """

    def decorator(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            missing = [v for v in env_vars if not os.getenv(v)]
            if missing:
                return {
                    "success": False,
                    "error": "API_KEY_MISSING",
                    "missing_env_vars": missing,
                    "tool": fn.__name__,
                }
            return await fn(*args, **kwargs)

        wrapper._required_env = env_vars  # type: ignore[attr-defined]
        return wrapper

    return decorator
