"""Arkham Intelligence tools (wallet flows, transfers, holders).

Requires ARKHAM_API_KEY. Tools degrade gracefully when key is missing.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from sera import config
from sera.tools._common import requires_env

logger = structlog.stdlib.get_logger(__name__)

_BASE = config.TOOL_PROVIDERS["arkham"].base_url
_KEY = config.TOOL_PROVIDERS["arkham"].api_key
_client = httpx.AsyncClient(timeout=30.0)


def _headers() -> dict:
    return {"API-Key": _KEY, "accept": "application/json"}


async def _get(path: str, params: dict | None = None) -> dict[str, Any]:
    url = f"{_BASE}/{path.lstrip('/')}"
    try:
        r = await _client.get(url, params=params, headers=_headers())
        r.raise_for_status()
        return {"success": True, "response": r.json()}
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("arkham request failed", url=url, error=str(e))
        return {"success": False, "error": str(e)}


@requires_env("ARKHAM_API_KEY")
async def get_wallet_balances(address: str, chain: str = "") -> dict[str, Any]:
    """Get the current portfolio holdings of a blockchain address.

    Returns token balances with USD values and counterparty labels (CEX, DeFi protocol, etc).

    Args:
        address: Wallet address (0x... for EVM, base58 for Solana, etc). REQUIRED.
        chain: Optional chain filter (e.g., "ethereum", "bitcoin", "solana").
    """
    params: dict = {"address": address}
    if chain:
        params["chain"] = chain
    return await _get("portfolio", params)


@requires_env("ARKHAM_API_KEY")
async def get_token_transfers(
    address: str = "",
    token: str = "",
    chain: str = "",
    limit: int = 50,
) -> dict[str, Any]:
    """Get recent on-chain token transfers, optionally filtered by address/token/chain.

    Args:
        address: Filter by wallet address.
        token: Filter by token symbol or contract address.
        chain: Filter by chain (e.g., "ethereum").
        limit: Max number of transfers to return (default 50).
    """
    params: dict = {"limit": limit}
    if address:
        params["base"] = address
    if token:
        params["tokens"] = token
    if chain:
        params["chains"] = chain
    return await _get("transfers", params)


@requires_env("ARKHAM_API_KEY")
async def get_token_holders(token: str, chain: str = "ethereum") -> dict[str, Any]:
    """Get top holders of a specific token by on-chain balance.

    Returns wallet addresses, balances, balance USD value, and labels (CEX, whale, etc).

    Args:
        token: Token symbol or contract address. REQUIRED.
        chain: Chain (default "ethereum"). e.g., "ethereum", "bsc", "solana".
    """
    return await _get(
        "token/holders",
        {"id": token, "chain": chain},
    )
