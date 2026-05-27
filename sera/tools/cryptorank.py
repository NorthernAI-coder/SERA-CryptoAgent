"""CryptoRank tools (tokenomics, funding, funds, drophunting).

Requires CRYPTORANK_API_KEY. Tools degrade gracefully when key is missing.

Uses CryptoRank's v2 API. Endpoints are keyed by CryptoRank's own numeric
currency/fund id, so coin_id and fund_slug are resolved to those ids via the
cached v2/currencies/map and v2/funds/map.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import structlog

from sera import config
from sera.tools import _filters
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
        # Drop avatar/logo/social bloat from every CryptoRank response.
        return {"success": True, "response": _filters.strip_fields(r.json())}
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("cryptorank request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


# ---------------------------------------------------------------------------
# v2 id resolution: CoinGecko coin_id / fund slug -> CryptoRank numeric id.
# The maps are small and stable; fetched once and cached for the process.
# ---------------------------------------------------------------------------
_currency_map: dict[str, int] = {}
_fund_map: dict[str, int] = {}
_map_lock = asyncio.Lock()


async def _raw_get(path: str, params: dict | None = None) -> dict[str, Any]:
    r = await _client.get(f"{_BASE}/{path.lstrip('/')}", params=params or {}, headers=_headers())
    r.raise_for_status()
    return r.json()


async def _load_maps() -> None:
    """Populate the currency/fund id maps once (key+symbol -> CryptoRank id)."""
    if _currency_map and _fund_map:
        return
    async with _map_lock:
        if not _currency_map:
            try:
                for c in (await _raw_get("v2/currencies/map")).get("data", []) or []:
                    cid = c.get("id")
                    if cid is None:
                        continue
                    if c.get("key"):
                        _currency_map[c["key"].lower()] = cid
                    if c.get("symbol"):
                        _currency_map.setdefault(c["symbol"].lower(), cid)
            except Exception as e:  # pylint: disable=broad-exception-caught
                logger.warning("cryptorank currency map fetch failed", error=str(e))
        if not _fund_map:
            try:
                for f in (await _raw_get("v2/funds/map")).get("data", []) or []:
                    fid = f.get("id")
                    if fid is None:
                        continue
                    if f.get("key"):
                        _fund_map[f["key"].lower()] = fid
                    if f.get("name"):
                        _fund_map.setdefault(f["name"].lower(), fid)
            except Exception as e:  # pylint: disable=broad-exception-caught
                logger.warning("cryptorank funds map fetch failed", error=str(e))


async def _currency_id(coin_id: str) -> int | None:
    await _load_maps()
    return _currency_map.get(coin_id.lower())


async def _fund_id(slug: str) -> int | None:
    await _load_maps()
    return _fund_map.get(slug.lower())


def _not_found(kind: str, value: str) -> dict[str, Any]:
    return {"success": False, "error": f"CryptoRank {kind} id not found for '{value}'"}


@requires_env("CRYPTORANK_API_KEY")
async def get_token_allocations(coin_id: str) -> dict[str, Any]:
    """Get token allocation breakdown (team, investors, ecosystem, public sale, etc).

    Args:
        coin_id: CoinGecko coin id (mapped internally to CryptoRank's id). REQUIRED.
    """
    cid = await _currency_id(coin_id)
    return await _get(f"v2/currencies/{cid}/vesting") if cid else _not_found("currency", coin_id)


@requires_env("CRYPTORANK_API_KEY")
async def get_token_unlock_schedule(coin_id: str) -> dict[str, Any]:
    """Get the token unlock schedule (cliffs, vesting, upcoming unlocks) for a coin.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
    """
    cid = await _currency_id(coin_id)
    if not cid:
        return _not_found("currency", coin_id)
    return await _get(f"v2/currencies/{cid}/vesting/chart", {"interval": "1m"})


@requires_env("CRYPTORANK_API_KEY")
async def get_token_funding_rounds(coin_id: str) -> dict[str, Any]:
    """Get funding rounds raised by a project (seed/series/strategic/public, $ amount, investors).

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
    """
    cid = await _currency_id(coin_id)
    return (
        await _get(f"v2/currencies/{cid}/funding-rounds") if cid else _not_found("currency", coin_id)
    )


@requires_env("CRYPTORANK_API_KEY")
async def get_token_team(coin_id: str) -> dict[str, Any]:
    """Get information about a project's founding team and key members.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
    """
    cid = await _currency_id(coin_id)
    return await _get(f"v2/currencies/{cid}/team") if cid else _not_found("currency", coin_id)


@requires_env("CRYPTORANK_API_KEY")
async def get_top_funds(limit: int = 20) -> dict[str, Any]:
    """Get top crypto VC funds by investment activity.

    Args:
        limit: Max number of funds (default 20).
    """
    return await _get("v2/funds", {"limit": limit, "sortBy": "retailRoi", "sortDirection": "DESC"})


@requires_env("CRYPTORANK_API_KEY")
async def get_fund_data(fund_slug: str) -> dict[str, Any]:
    """Get detailed data on a specific VC fund (portfolio, total investments, recent rounds).

    Args:
        fund_slug: Slug of the fund (e.g., "paradigm", "a16z-crypto"). REQUIRED.
    """
    fid = await _fund_id(fund_slug)
    return await _get(f"v2/funds/{fid}/full-metadata") if fid else _not_found("fund", fund_slug)


@requires_env("CRYPTORANK_API_KEY")
async def get_drophunting_activities(limit: int = 20) -> dict[str, Any]:
    """Get list of active airdrop/drophunting opportunities.

    Args:
        limit: Max number of activities to return.
    """
    return await _get("v2/drophunting/activities", {"limit": limit})
