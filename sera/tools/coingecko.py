"""CoinGecko tools.

Uses the public CoinGecko API (free, no key required) by default, or the
Pro endpoint if COINGECKO_API_KEY is set.
"""

from __future__ import annotations

from typing import Any, Mapping

import httpx
import structlog

from sera import config
from sera.tools import _filters

logger = structlog.stdlib.get_logger(__name__)

_BASE = config.TOOL_PROVIDERS["coingecko"].base_url
_KEY = config.TOOL_PROVIDERS["coingecko"].api_key
_KEY_HEADER = config.TOOL_PROVIDERS["coingecko"].api_key_header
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
    except httpx.HTTPStatusError as e:
        return {
            "success": False,
            "error": f"HTTP {e.response.status_code}",
            "response": e.response.text[:500],
        }
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("coingecko request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


# ----------------------------------------------------------------------
# Coin resolution (used in the coin-resolution phase BEFORE the main flow)
# ----------------------------------------------------------------------
async def get_coin_info(coin_names: str = "", query_type: str = "plain_answer") -> dict:
    """Get coin information and classify query intent.

    Args:
        coin_names: Comma-separated list of coin names/symbols to identify
            (e.g., "bitcoin,ethereum,solana").
        query_type: Either 'show_chart_and_report' or 'plain_answer' to
            indicate whether visual charts and detailed reports should be shown.

    Returns:
        On success:
            {
                "success": true,
                "response": {
                    "result": {
                        "<input_coin_name>": {
                            "id": "<coingecko-id>",
                            "name": "<full name>",
                            "symbol": "<symbol>"
                        }
                    },
                    "unresolved_coins": {
                        "<input_coin_name>": {"name": ..., "symbol": ..., "error": ...}
                    }
                },
                "query_type": "<query_type>"
            }
    """
    if not coin_names.strip():
        return {"success": False, "error": "No coin names provided"}
    names = [n.strip().lower() for n in coin_names.split(",") if n.strip()]
    result: dict[str, Any] = {}
    unresolved: dict[str, Any] = {}
    for name in names:
        s = await _get("search", {"query": name})
        if not s["success"]:
            unresolved[name] = {"name": name, "symbol": None, "error": s.get("error")}
            continue
        coins = s["response"].get("coins", [])
        if not coins:
            unresolved[name] = {"name": name, "symbol": None, "error": f"No match for {name}"}
            continue
        top = coins[0]
        result[name] = {
            "id": top.get("id"),
            "name": top.get("name"),
            "symbol": (top.get("symbol") or "").upper(),
        }
    return {
        "success": True,
        "response": {"result": result, "unresolved_coins": unresolved},
        "query_type": query_type,
    }


# ----------------------------------------------------------------------
# Wave 1: market & price
# ----------------------------------------------------------------------
async def cg_markets_data(
    vs_currency: str = "usd",
    coin_ids: str = "",
    category: str = "",
    order: str = "market_cap_desc",
    per_page: int = 10,
    page: int = 1,
    price_change_percentage: str = "24h",
) -> Mapping[str, Any]:
    """Get cryptocurrency market data for comparing prices, market caps, and supply.

    Returns current_price, price changes (1h/24h/7d/30d), high_24h, low_24h,
    market_cap, volume, ATH/ATL, and supply metrics across many coins.

    Args:
        vs_currency: Quote currency (default 'usd').
        coin_ids: Comma-separated CoinGecko coin IDs (e.g., "bitcoin,ethereum").
        category: Category filter (e.g., "layer-1").
        order: Sort order (market_cap_desc, market_cap_asc, volume_desc, ...).
        per_page: Number of results per page (max 250).
        page: Page number.
        price_change_percentage: e.g., "1h,24h,7d,30d".
    """
    params = {
        "vs_currency": vs_currency,
        "order": order,
        "per_page": per_page,
        "page": page,
        "price_change_percentage": price_change_percentage,
    }
    if coin_ids:
        params["ids"] = coin_ids
    if category:
        params["category"] = category
    res = await _get("coins/markets", params)
    if not res.get("success"):
        return res
    res["response"] = _filters.strip_fields(res["response"])
    return res


async def cg_top_gainers_losers(
    vs_currency: str = "usd",
    duration: str = "24h",
    top_coins: str = "1000",
) -> Mapping[str, Any]:
    """Get top gainers and losers from CoinGecko (Pro endpoint).

    Args:
        vs_currency: Quote currency.
        duration: Time window — "1h", "24h", "7d", "14d", "30d", "60d", "1y".
        top_coins: Number of top coins to consider — "300", "500", "1000".
    """
    res = await _get(
        "coins/top_gainers_losers",
        {"vs_currency": vs_currency, "duration": duration, "top_coins": top_coins},
    )
    if not res.get("success"):
        return res
    res["response"] = _filters.strip_fields(res["response"])
    return res


async def cg_global_data() -> Mapping[str, Any]:
    """Get global cryptocurrency market data: total market cap, total volume,
    BTC/ETH dominance, number of active cryptocurrencies, ongoing ICOs, etc.
    """
    res = await _get("global", None)
    if not res.get("success"):
        return res
    res["response"] = _filters.filter_global(res["response"])
    return res


async def cg_contract_price(
    chain: str,
    contract_address: str,
    vs_currencies: str = "usd",
) -> Mapping[str, Any]:
    """Get the current price of a token by smart contract address on a given chain.

    Args:
        chain: Asset platform id (e.g., "ethereum", "polygon-pos", "binance-smart-chain").
        contract_address: Token contract address (0x...).
        vs_currencies: Comma-separated quote currencies (default 'usd').
    """
    return await _get(
        f"simple/token_price/{chain}",
        {
            "contract_addresses": contract_address,
            "vs_currencies": vs_currencies,
            "include_market_cap": "true",
            "include_24hr_vol": "true",
            "include_24hr_change": "true",
        },
    )


# ----------------------------------------------------------------------
# Wave 2: needs coin_id from resolution
# ----------------------------------------------------------------------
async def cg_volatility(coin_id: str, days: str = "30") -> Mapping[str, Any]:
    """Compute realized volatility (standard deviation of daily returns) for a coin.

    Args:
        coin_id: CoinGecko coin id (e.g., "bitcoin"). REQUIRED.
        days: Lookback in days as a string (e.g., "7", "30", "90", "180", "365").
    """
    chart = await _get(
        f"coins/{coin_id}/market_chart",
        {"vs_currency": "usd", "days": days},
    )
    if not chart["success"]:
        return chart
    prices = [p[1] for p in chart["response"].get("prices", []) if p and p[1] > 0]
    if len(prices) < 2:
        return {"success": False, "error": "Not enough price points"}
    import math

    returns = [
        math.log(prices[i] / prices[i - 1]) for i in range(1, len(prices)) if prices[i - 1] > 0
    ]
    if not returns:
        return {"success": False, "error": "Could not compute returns"}
    mean_r = sum(returns) / len(returns)
    var = sum((r - mean_r) ** 2 for r in returns) / len(returns)
    stddev = math.sqrt(var)
    annualized = stddev * math.sqrt(365)
    return {
        "success": True,
        "response": {
            "coin_id": coin_id,
            "days": days,
            "daily_volatility": stddev,
            "annualized_volatility": annualized,
            "samples": len(returns),
        },
    }


async def cg_year_return(coin_id: str) -> Mapping[str, Any]:
    """Calculate the trailing 365-day return for a coin.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
    """
    chart = await _get(
        f"coins/{coin_id}/market_chart",
        {"vs_currency": "usd", "days": "365"},
    )
    if not chart["success"]:
        return chart
    prices = chart["response"].get("prices", [])
    if len(prices) < 2:
        return {"success": False, "error": "Not enough data"}
    first = prices[0][1]
    last = prices[-1][1]
    if first <= 0:
        return {"success": False, "error": "Invalid start price"}
    return {
        "success": True,
        "response": {
            "coin_id": coin_id,
            "start_price": first,
            "end_price": last,
            "return_pct": (last - first) / first * 100,
        },
    }


async def cg_historical_price(coin_id: str, date: str) -> Mapping[str, Any]:
    """Get the historical price of a coin on a specific date.

    Args:
        coin_id: CoinGecko coin id. REQUIRED.
        date: Date in dd-mm-yyyy format (e.g., "30-12-2024"). REQUIRED.
    """
    res = await _get(f"coins/{coin_id}/history", {"date": date, "localization": "false"})
    if not res.get("success"):
        return res
    res["response"] = _filters.filter_historical_price(res["response"])
    return res
