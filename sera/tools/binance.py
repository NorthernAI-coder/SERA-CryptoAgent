"""Binance public market-data tools.

Uses Binance public REST endpoints — no API key required for read-only
market data. Symbol resolution: tools accept either a coin symbol
(e.g., "BTC") and auto-append USDT, or a full pair (e.g., "BTCUSDT").
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from sera import config

logger = structlog.stdlib.get_logger(__name__)

_BASE = config.TOOL_PROVIDERS["binance"].base_url
_client = httpx.AsyncClient(timeout=15.0)


def _to_symbol(coin_or_pair: str) -> str:
    s = coin_or_pair.strip().upper()
    if "USDT" in s or "USDC" in s or "USD" in s or "BTC" in s and len(s) > 3:
        return s
    return f"{s}USDT"


async def _get(path: str, params: dict | None = None) -> dict[str, Any]:
    url = f"{_BASE}{path}"
    try:
        r = await _client.get(url, params=params)
        r.raise_for_status()
        return {"success": True, "response": r.json()}
    except httpx.HTTPStatusError as e:
        return {
            "success": False,
            "error": f"HTTP {e.response.status_code}",
            "response": e.response.text[:300],
        }
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("binance request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


async def bn_book_ticker(coin: str) -> dict[str, Any]:
    """Get the best bid and ask price/quantity for a coin pair on Binance.

    Args:
        coin: Coin symbol (e.g., "BTC") or full pair (e.g., "BTCUSDT"). REQUIRED.
    """
    return await _get("/api/v3/ticker/bookTicker", {"symbol": _to_symbol(coin)})


async def get_24hr_ticker_stats(coin: str) -> dict[str, Any]:
    """Get 24hr ticker price-change statistics for a coin pair on Binance.

    Returns open/high/low/close, price change %, volume in quote and base assets.

    Args:
        coin: Coin symbol (e.g., "BTC") or full pair (e.g., "BTCUSDT"). REQUIRED.
    """
    return await _get("/api/v3/ticker/24hr", {"symbol": _to_symbol(coin)})


async def get_current_price(coin: str) -> dict[str, Any]:
    """Get the current spot price for a coin on Binance.

    Args:
        coin: Coin symbol (e.g., "BTC") or full pair (e.g., "BTCUSDT"). REQUIRED.
    """
    return await _get("/api/v3/ticker/price", {"symbol": _to_symbol(coin)})


async def get_order_book(coin: str, limit: int = 100) -> dict[str, Any]:
    """Get the live order book (bids and asks) for a coin pair on Binance.

    Args:
        coin: Coin symbol or full pair. REQUIRED.
        limit: Depth (5, 10, 20, 50, 100, 500, 1000, 5000).
    """
    return await _get(
        "/api/v3/depth", {"symbol": _to_symbol(coin), "limit": limit}
    )


async def get_recent_trades(coin: str, limit: int = 100) -> dict[str, Any]:
    """Get recent trades for a coin pair on Binance.

    Args:
        coin: Coin symbol or full pair. REQUIRED.
        limit: Number of trades to return (max 1000).
    """
    return await _get(
        "/api/v3/trades", {"symbol": _to_symbol(coin), "limit": limit}
    )
