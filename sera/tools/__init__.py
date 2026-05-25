"""Tool registry — assembles all tools and filters by API-key availability.

Public:
    ToolRegistry.build() -> Mapping[str, Callable]
    ToolRegistry.coin_resolution_tools() -> Mapping[str, Callable]
"""

from __future__ import annotations

import os
from types import MappingProxyType
from typing import Callable, Mapping

import structlog

from sera.tools import (
    arkham,
    binance,
    calculator,
    coingecko,
    coingecko_onchain,
    coinglass,
    cryptorank,
    defillama,
)

logger = structlog.stdlib.get_logger(__name__)


# calculate_expression is exposed separately via ToolRegistry.calculator_tool();
# it is added only during the calculator phase and is never in the main RAG pool.
_ALL_TOOLS: dict[str, Callable] = {
    # CoinGecko (general)
    "cg_markets_data": coingecko.cg_markets_data,
    "cg_top_gainers_losers": coingecko.cg_top_gainers_losers,
    "cg_global_data": coingecko.cg_global_data,
    "cg_contract_price": coingecko.cg_contract_price,
    "cg_volatility": coingecko.cg_volatility,
    "cg_year_return": coingecko.cg_year_return,
    "cg_historical_price": coingecko.cg_historical_price,
    # Binance (public market data)
    "bn_book_ticker": binance.bn_book_ticker,
    "get_24hr_ticker_stats": binance.get_24hr_ticker_stats,
    "get_order_book": binance.get_order_book,
    "get_recent_trades": binance.get_recent_trades,
    "get_current_price": binance.get_current_price,
    # DefiLlama (public)
    "get_chain_data": defillama.get_chain_data,
    "get_historical_chain_tvl_and_revenue": defillama.get_historical_chain_tvl_and_revenue,
    "get_top_pools": defillama.get_top_pools,
    "get_protocol_data": defillama.get_protocol_data,
    "get_top_protocols": defillama.get_top_protocols,
    "get_historical_protocol_metrics": defillama.get_historical_protocol_metrics,
    # Arkham (key required)
    "get_wallet_balances": arkham.get_wallet_balances,
    "get_token_transfers": arkham.get_token_transfers,
    "get_token_holders": arkham.get_token_holders,
    # Coinglass (key required)
    "get_open_interest_data": coinglass.get_open_interest_data,
    "get_funding_rate_on_date": coinglass.get_funding_rate_on_date,
    "get_funding_rate_trend": coinglass.get_funding_rate_trend,
    "get_current_funding_rates": coinglass.get_current_funding_rates,
    "get_arbitrage_opportunities": coinglass.get_arbitrage_opportunities,
    "get_futures_coin_price": coinglass.get_futures_coin_price,
    "get_exchange_balance": coinglass.get_exchange_balance,
    "get_taker_buy_sell_volume": coinglass.get_taker_buy_sell_volume,
    "get_liquidations_by_exchange": coinglass.get_liquidations_by_exchange,
    # CryptoRank (key required)
    "get_token_allocations": cryptorank.get_token_allocations,
    "get_token_unlock_schedule": cryptorank.get_token_unlock_schedule,
    "get_token_funding_rounds": cryptorank.get_token_funding_rounds,
    "get_token_team": cryptorank.get_token_team,
    "get_top_funds": cryptorank.get_top_funds,
    "get_fund_data": cryptorank.get_fund_data,
    "get_drophunting_activities": cryptorank.get_drophunting_activities,
    # CoinGecko on-chain (DEX pools, trending)
    "get_top_dex_pools": coingecko_onchain.get_top_dex_pools,
    "search_dex_pools_by_token": coingecko_onchain.search_dex_pools_by_token,
    "get_token_platforms": coingecko_onchain.get_token_platforms,
    "get_token_holders_distribution": coingecko_onchain.get_token_holders_distribution,
    "get_trending_coins": coingecko_onchain.get_trending_coins,
    "get_coin_market_chart_range": coingecko_onchain.get_coin_market_chart_range,
    "get_exchange_data_by_id": coingecko_onchain.get_exchange_data_by_id,
    "get_coin_trading_data_on_exchange": coingecko_onchain.get_coin_trading_data_on_exchange,
}


class ToolRegistry:
    """Builds the live tool map after filtering by API-key availability."""

    @staticmethod
    def build() -> Mapping[str, Callable]:
        """Return a frozen map of tool_name -> async callable.

        Tools whose `_required_env` env vars are missing are filtered out.
        The LLM will never see them in the RAG candidate pool.
        """
        available: dict[str, Callable] = {}
        skipped: list[tuple[str, list[str]]] = []
        for name, fn in _ALL_TOOLS.items():
            required = getattr(fn, "_required_env", ())
            missing = [v for v in required if not os.getenv(v)]
            if missing:
                skipped.append((name, missing))
                continue
            available[name] = fn
        if skipped:
            for name, missing in skipped:
                logger.info("tool disabled (missing key)", tool=name, missing=missing)
        logger.info(
            "tool registry built",
            available=len(available),
            skipped=len(skipped),
            total=len(_ALL_TOOLS),
        )
        return MappingProxyType(available)

    @staticmethod
    def coin_resolution_tools() -> Mapping[str, Callable]:
        """Returns just the get_coin_info tool used in the coin-resolution phase."""
        return MappingProxyType({"get_coin_info": coingecko.get_coin_info})

    @staticmethod
    def calculator_tool() -> Callable:
        """Returns the calculator tool, added only during the calculator phase."""
        return calculator.calculate_expression
