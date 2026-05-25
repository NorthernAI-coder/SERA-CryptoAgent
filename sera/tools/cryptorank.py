"""CryptoRank tools (tokenomics, funding, funds, drophunting).

Requires CRYPTORANK_API_KEY. Tools degrade gracefully when key is missing.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from sera import config
from sera.tools._common import requires_env

logger = structlog.stdlib.get_logger(__name__)

_BASE = config.TOOL_PROVIDERS["cryptorank"].base_url
_KEY = config.TOOL_PROVIDERS["cryptorank"].api_key
_client = httpx.AsyncClient(timeout=30.0)


def _headers() -> dict:
    h = {"accept": "application/json"}
    if _KEY:
        h["X-Api-Key"] = _KEY
    return h


async def _get(path: str, params: dict | None = None) -> dict[str, Any]:
    url = f"{_BASE}/{path.lstrip('/')}"
    try:
        r = await _client.get(url, params=params or {}, headers=_headers())
        r.raise_for_status()
        return {"success": True, "response": r.json()}
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("cryptorank request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


@requires_env("CRYPTORANK_API_KEY")
async def get_token_allocations(coin_id: str) -> dict[str, Any]:
    """Get token allocation breakdown (team, investors, ecosystem, public sale, etc).

    Args:
        coin_id: CoinGecko coin id (mapped internally to CryptoRank's id). REQUIRED.
    """
    return await _get(f"currencies/{coin_id}/vesting", None)


@requires_env("CRYPTORANK_API_KEY")
async def get_token_unlock_schedule(coin_id: str) -> dict[str, Any]:
    """Get the token unlock schedule (cliffs, vesting, upcoming unlocks) for a coin.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
    """
    return await _get(f"currencies/{coin_id}/vesting", None)


@requires_env("CRYPTORANK_API_KEY")
async def get_token_funding_rounds(coin_id: str) -> dict[str, Any]:
    """Get funding rounds raised by a project (seed/series/strategic/public, $ amount, investors).

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
    """
    return await _get(f"currencies/{coin_id}/funding-rounds", None)


@requires_env("CRYPTORANK_API_KEY")
async def get_token_team(coin_id: str) -> dict[str, Any]:
    """Get information about a project's founding team and key members.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
    """
    return await _get(f"currencies/{coin_id}/team", None)


@requires_env("CRYPTORANK_API_KEY")
async def get_top_funds(limit: int = 20) -> dict[str, Any]:
    """Get top crypto VC funds by investment activity.

    Args:
        limit: Max number of funds (default 20).
    """
    return await _get("funds", {"limit": limit})


@requires_env("CRYPTORANK_API_KEY")
async def get_fund_data(fund_slug: str) -> dict[str, Any]:
    """Get detailed data on a specific VC fund (portfolio, total investments, recent rounds).

    Args:
        fund_slug: Slug of the fund (e.g., "paradigm", "a16z-crypto"). REQUIRED.
    """
    return await _get(f"funds/{fund_slug}", None)


@requires_env("CRYPTORANK_API_KEY")
async def get_drophunting_activities(limit: int = 20) -> dict[str, Any]:
    """Get list of active airdrop/drophunting opportunities.

    Args:
        limit: Max number of activities to return.
    """
    return await _get("drophunting/activities", {"limit": limit})
