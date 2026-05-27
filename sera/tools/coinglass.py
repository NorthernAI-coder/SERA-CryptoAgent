"""Coinglass derivatives tools (open interest, funding rates, liquidations).

Requires COINGLASS_API_KEY. Tools degrade gracefully when key is missing.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import structlog

from sera import config
from sera.tools import _filters
from sera.tools._common import requires_env

logger = structlog.stdlib.get_logger(__name__)

_BASE = config.TOOL_PROVIDERS["coinglass"].base_url
_KEY = config.TOOL_PROVIDERS["coinglass"].api_key
_client = httpx.AsyncClient(timeout=30.0)


def _headers() -> dict:
    return {"CG-API-KEY": _KEY, "accept": "application/json"}


async def _get(path: str, params: dict | None = None) -> dict[str, Any]:
    url = f"{_BASE}/{path.lstrip('/')}"
    try:
        r = await _client.get(url, params=params, headers=_headers())
        r.raise_for_status()
        return {"success": True, "response": r.json()}
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("coinglass request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


# Coinglass `range` params differ by endpoint; "1d" is accepted by callers but not by the API.
_OI_RANGES = frozenset({"1m", "15m", "1h", "4h", "12h", "all"})
_VOLUME_RANGES = frozenset({"5m", "15m", "30m", "1h", "4h", "12h", "24h"})


def _oi_range(interval: str) -> str:
    """Map caller interval to open-interest chart `range` values."""
    if interval in ("1d", "24h"):
        return "12h"
    return interval if interval in _OI_RANGES else "12h"


def _volume_range(interval: str) -> str:
    """Map caller interval to taker/liquidation `range` values."""
    if interval == "1d":
        return "24h"
    return interval if interval in _VOLUME_RANGES else "24h"


@requires_env("COINGLASS_API_KEY")
async def get_open_interest_data(symbol: str = "BTC", interval: str = "1d") -> dict[str, Any]:
    """Get aggregated futures open interest (OI) across exchanges for a coin.

    Open interest measures total outstanding futures contracts — rising OI with rising
    price suggests bullish conviction; rising OI with falling price suggests bearish
    conviction. Use to gauge leverage and trend strength.

    Args:
        symbol: Coin symbol (e.g., "BTC", "ETH"). REQUIRED.
        interval: Time range — "1h", "4h", "1d" ("1d" maps to "12h" on the API).
    """
    return await _get(
        "futures/open-interest/exchange-history-chart",
        {"symbol": symbol, "range": _oi_range(interval)},
    )


@requires_env("COINGLASS_API_KEY")
async def get_funding_rate_on_date(symbol: str = "BTC", target_date: str = "") -> dict[str, Any]:
    """Get the OI-weighted futures funding rate for a coin on a specific date (UTC).

    Funding rates are periodic payments between long/short futures traders. Positive
    rates mean longs pay shorts (bullish sentiment / overleveraged longs); negative
    means shorts pay longs (bearish / overleveraged shorts).

    Args:
        symbol: Cryptocurrency symbol (e.g., "BTC", "ETH"). Default: "BTC".
        target_date: Target date in YYYY-MM-DD or full ISO format. Empty = today UTC.
    """
    if target_date:
        try:
            dt = datetime.fromisoformat(target_date.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            dt = datetime.now(timezone.utc)
    else:
        dt = datetime.now(timezone.utc)
    start = int(dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
    end = int((dt.replace(hour=23, minute=59, second=59) + timedelta(seconds=1)).timestamp() * 1000)
    res = await _get(
        "futures/funding-rate/oi-weight-history",
        {"symbol": symbol, "interval": "1h", "start_time": start, "end_time": end},
    )
    if not res.get("success"):
        return res
    res["response"] = _filters.funding_rate_closest_to_midday(res["response"])
    return res


@requires_env("COINGLASS_API_KEY")
async def get_funding_rate_trend(symbol: str = "BTC", interval: str = "1d") -> dict[str, Any]:
    """Get historical funding-rate trend for a coin (OI-weighted across exchanges).

    Args:
        symbol: Cryptocurrency symbol. Default "BTC".
        interval: Candle interval — "1h", "4h", "1d", "1w".
    """
    res = await _get(
        "futures/funding-rate/oi-weight-history",
        {"symbol": symbol, "interval": interval, "limit": 100},
    )
    if not res.get("success"):
        return res
    res["response"] = _filters.sample_ohlc(res["response"], max_points=52)
    return res


@requires_env("COINGLASS_API_KEY")
async def get_current_funding_rates(symbol: str = "BTC") -> dict[str, Any]:
    """Get the latest funding rates across exchanges (returns all symbols).

    Args:
        symbol: Cryptocurrency symbol (informational; the endpoint returns all symbols).
    """
    return await _get("futures/funding-rate/exchange-list")


@requires_env("COINGLASS_API_KEY")
async def get_arbitrage_opportunities(symbol: str = "") -> dict[str, Any]:
    """Find funding-rate arbitrage opportunities across exchanges.

    Args:
        symbol: Unused — the endpoint returns opportunities for all symbols.
    """
    return await _get("futures/funding-rate/arbitrage")


@requires_env("COINGLASS_API_KEY")
async def get_exchange_balance(symbol: str = "BTC") -> dict[str, Any]:
    """Get aggregated exchange balance (reserves) for a cryptocurrency.

    Args:
        symbol: Cryptocurrency symbol. REQUIRED.
    """
    return await _get("exchange/balance/list", {"symbol": symbol})


@requires_env("COINGLASS_API_KEY")
async def get_taker_buy_sell_volume(symbol: str = "BTC", interval: str = "1d") -> dict[str, Any]:
    """Get taker-side buy-vs-sell volume (aggressor flows) for futures.

    Args:
        symbol: Cryptocurrency symbol. REQUIRED.
        interval: Time range — "1h", "4h", "1d" ("1d" maps to "24h" on the API).
    """
    return await _get(
        "futures/taker-buy-sell-volume/exchange-list",
        {"symbol": symbol, "range": _volume_range(interval)},
    )


@requires_env("COINGLASS_API_KEY")
async def get_liquidations_by_exchange(symbol: str = "BTC", interval: str = "1d") -> dict[str, Any]:
    """Get liquidation data (longs liquidated, shorts liquidated) by exchange.

    Args:
        symbol: Cryptocurrency symbol. REQUIRED.
        interval: Time range — "1h", "4h", "1d" ("1d" maps to "24h" on the API).
    """
    return await _get(
        "futures/liquidation/exchange-list",
        {"symbol": symbol, "range": _volume_range(interval)},
    )
