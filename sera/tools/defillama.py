"""DefiLlama tools.

Public API, no key required. Returns structured TVL / fees / pool data.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from sera import config

logger = structlog.stdlib.get_logger(__name__)

_BASE = config.TOOL_PROVIDERS["defillama"].base_url
_client = httpx.AsyncClient(timeout=30.0)


async def _get(host: str, path: str, params: dict | None = None) -> dict[str, Any]:
    url = f"{host.rstrip('/')}{path}"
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
        logger.warning("defillama request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


async def get_chain_data(chain: str) -> dict[str, Any]:
    """Get current TVL data for a specific blockchain.

    Args:
        chain: Chain slug as used by DefiLlama (e.g., "ethereum", "solana", "arbitrum"). REQUIRED.
    """
    res = await _get(_BASE, "/v2/chains")
    if not res["success"]:
        return res
    needle = chain.lower()
    match = next(
        (
            c
            for c in res["response"]
            if c.get("name", "").lower() == needle
            or str(c.get("chainId", "")).lower() == needle
            or c.get("gecko_id", "").lower() == needle
        ),
        None,
    )
    if not match:
        return {"success": False, "error": f"chain '{chain}' not found"}
    return {"success": True, "response": match}


async def get_historical_chain_tvl_and_revenue(chain: str) -> dict[str, Any]:
    """Get the historical TVL time series for a specific chain.

    Args:
        chain: Chain slug (e.g., "ethereum"). REQUIRED.
    """
    return await _get(_BASE, f"/v2/historicalChainTvl/{chain}")


async def get_top_pools(chain: str = "", min_tvl: float = 1_000_000.0) -> dict[str, Any]:
    """Get top yield-bearing pools across DeFi protocols.

    Args:
        chain: Optional chain filter (e.g., "ethereum"). Empty = all chains.
        min_tvl: Minimum TVL filter in USD.
    """
    res = await _get("https://yields.llama.fi", "/pools")
    if not res["success"]:
        return res
    pools = res["response"].get("data", [])
    filtered = [
        p
        for p in pools
        if p.get("tvlUsd", 0) >= min_tvl
        and (not chain or p.get("chain", "").lower() == chain.lower())
    ]
    filtered.sort(key=lambda x: x.get("apy", 0), reverse=True)
    return {"success": True, "response": filtered[:25]}


async def get_protocol_data(protocol: str) -> dict[str, Any]:
    """Get detailed protocol data: TVL history, chain breakdown, token info.

    Args:
        protocol: Protocol slug as used by DefiLlama (e.g., "aave", "uniswap"). REQUIRED.
    """
    return await _get(_BASE, f"/protocol/{protocol}")


async def get_top_protocols(chain: str = "", limit: int = 20) -> dict[str, Any]:
    """Get top DeFi protocols by TVL.

    Args:
        chain: Optional chain filter (e.g., "ethereum"). Empty = all chains.
        limit: Max number of protocols to return.
    """
    res = await _get(_BASE, "/protocols")
    if not res["success"]:
        return res
    protocols = res["response"]
    if chain:
        protocols = [p for p in protocols if chain.lower() in [c.lower() for c in p.get("chains", [])]]
    protocols.sort(key=lambda x: x.get("tvl", 0) or 0, reverse=True)
    slim = [
        {
            "name": p.get("name"),
            "slug": p.get("slug"),
            "tvl": p.get("tvl"),
            "change_1d": p.get("change_1d"),
            "change_7d": p.get("change_7d"),
            "chains": p.get("chains"),
            "category": p.get("category"),
        }
        for p in protocols[:limit]
    ]
    return {"success": True, "response": slim}


async def get_historical_protocol_metrics(protocol: str) -> dict[str, Any]:
    """Get the historical TVL time series for a specific protocol.

    Args:
        protocol: Protocol slug. REQUIRED.
    """
    return await _get(_BASE, f"/protocol/{protocol}")
