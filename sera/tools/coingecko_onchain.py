"""CoinGecko on-chain (GeckoTerminal) tools.

Uses CoinGecko's on-chain DEX/pool endpoints. Public endpoints work without
a key; pro endpoints work with COINGECKO_API_KEY.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from sera import config
from sera.tools import _filters

logger = structlog.stdlib.get_logger(__name__)

_BASE = config.TOOL_PROVIDERS["coingecko_onchain"].base_url
_BASE_V3 = _BASE.removesuffix("/onchain")
_KEY = config.TOOL_PROVIDERS["coingecko_onchain"].api_key
_KEY_HEADER = config.TOOL_PROVIDERS["coingecko_onchain"].api_key_header
_client = httpx.AsyncClient(timeout=30.0)


def _headers() -> dict:
    h = {"accept": "application/json"}
    if _KEY and _KEY_HEADER:
        h[_KEY_HEADER] = _KEY
    return h


async def _get(path: str, params: dict | None = None) -> dict[str, Any]:
    url = f"{_BASE}/{path.lstrip('/')}"
    try:
        r = await _client.get(url, params=params, headers=_headers())
        r.raise_for_status()
        return {"success": True, "response": r.json()}
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("coingecko-onchain request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


async def _get_v3(path: str, params: dict | None = None) -> dict[str, Any]:
    url = f"{_BASE_V3}/{path.lstrip('/')}"
    try:
        r = await _client.get(url, params=params, headers=_headers())
        r.raise_for_status()
        return {"success": True, "response": r.json()}
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("coingecko request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


async def get_top_dex_pools(network: str = "eth", limit: int = 10) -> dict[str, Any]:
    """Get top DEX liquidity pools on a given network sorted by volume.

    Args:
        network: Network slug (e.g., "eth" for Ethereum, "solana", "polygon_pos", "base", "arbitrum").
        limit: Max pools to return (default 10).
    """
    res = await _get(f"networks/{network}/pools", {"include": "base_token,quote_token,dex"})
    if not res.get("success"):
        return res
    res["response"] = _filters.filter_dex_pools(res["response"], limit=limit)
    return res


async def search_dex_pools_by_token(token: str, network: str = "eth", limit: int = 10) -> dict[str, Any]:
    """Find DEX pools that contain a specific token.

    Args:
        token: Token symbol, address, or name. REQUIRED.
        network: Network slug.
        limit: Max pools to return (default 10).
    """
    res = await _get(
        "search/pools",
        {"query": token, "network": network, "include": "base_token,quote_token,dex"},
    )
    if not res.get("success"):
        return res
    res["response"] = _filters.filter_dex_pools(res["response"], limit=limit)
    return res


async def get_token_platforms() -> dict[str, Any]:
    """Get the list of supported blockchain networks for on-chain queries."""
    return await _get("networks")


async def get_token_holders_distribution(network: str, address: str) -> dict[str, Any]:
    """Get the holder distribution for a token (top holders by balance).

    Args:
        network: Network slug. REQUIRED.
        address: Token contract address. REQUIRED.
    """
    res = await _get(f"networks/{network}/tokens/{address}/info")
    if not res.get("success"):
        return res
    res["response"] = _filters.filter_token_info(res["response"])
    return res


async def get_trending_coins() -> dict[str, Any]:
    """Get currently trending coins on CoinGecko (search and watchlist trending)."""
    res = await _get_v3("search/trending")
    if not res.get("success"):
        return res
    res["response"] = _filters.filter_trending_coins(res["response"])
    return res


async def get_coin_market_chart_range(
    coin_id: str,
    vs_currency: str = "usd",
    from_ts: int = 0,
    to_ts: int = 0,
) -> dict[str, Any]:
    """Get historical OHLC/price data for a coin between two UNIX timestamps.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
        vs_currency: Quote currency (default 'usd').
        from_ts: Start UNIX timestamp (seconds). REQUIRED.
        to_ts: End UNIX timestamp (seconds). REQUIRED.
    """
    res = await _get_v3(
        f"coins/{coin_id}/market_chart/range",
        {"vs_currency": vs_currency, "from": from_ts, "to": to_ts},
    )
    if not res.get("success"):
        return res
    res["response"] = _filters.sample_market_chart(res["response"])
    return res


async def get_exchange_data_by_id(exchange_id: str) -> dict[str, Any]:
    """Get detailed data for a specific centralized exchange (volume, year est., trust score).

    Args:
        exchange_id: Exchange id as used by CoinGecko (e.g., "binance", "coinbase"). REQUIRED.
    """
    res = await _get_v3(f"exchanges/{exchange_id}")
    if not res.get("success"):
        return res
    data = _filters.strip_fields(res["response"])
    if isinstance(data, dict) and isinstance(data.get("tickers"), list):
        data["tickers"] = _filters.format_exchange_tickers(data["tickers"])
    res["response"] = data
    return res


async def get_coin_trading_data_on_exchange(coin_id: str, exchange_id: str) -> dict[str, Any]:
    """Get trading data (pairs, volumes) for a specific coin on a specific exchange.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
        exchange_id: Exchange id (e.g., "binance"). REQUIRED.
    """
    res = await _get_v3(f"coins/{coin_id}/tickers", {"exchange_ids": exchange_id})
    if not res.get("success"):
        return res
    resp = res["response"]
    res["response"] = {
        "name": resp.get("name"),
        "top_10_tickers": _filters.format_exchange_tickers(resp.get("tickers", [])),
    }
    return res
