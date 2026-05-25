"""API provider registry — citation / source metadata for SERA's tools.

Used by SERAAgent._build_final_context to attach `api_provider_data` to
every tool result so the final-response LLM can cite sources.
"""

API_PROVIDER_INFO: dict[str, dict[str, str]] = {
    "coingecko": {
        "name": "CoinGecko API",
        "link": "https://www.coingecko.com/en/api",
        "description": (
            "CoinGecko provides a fundamental analysis of the crypto market. "
            "In addition to tracking price, volume, and market capitalization, "
            "CoinGecko tracks community growth, open-source code development, "
            "major events, and on-chain metrics."
        ),
    },
    "binance": {
        "name": "Binance API",
        "link": "https://binance-docs.github.io/apidocs/spot/en/",
        "description": (
            "Binance is one of the largest cryptocurrency exchanges in the world. "
            "The Binance API provides access to real-time market data, account "
            "information, and trading functionalities."
        ),
    },
    "defillama": {
        "name": "DefiLlama API",
        "link": "https://defillama.com/docs/api",
        "description": (
            "DefiLlama is a leading DeFi analytics platform that provides "
            "comprehensive data on DeFi protocols, chains, pools, TVL (Total "
            "Value Locked), fees, and revenue."
        ),
    },
    "arkham": {
        "name": "Arkham API",
        "link": "https://arkhamintelligence.com/api",
        "description": (
            "Arkham Intelligence provides blockchain data and analytics services, "
            "including wallet balances, token transfers, top traded tokens, "
            "token holders, and supported chains."
        ),
    },
    "coinglass": {
        "name": "Coinglass API",
        "link": "https://www.coinglass.com/",
        "description": (
            "Coinglass provides comprehensive cryptocurrency futures and "
            "derivatives market data, including open interest, funding rates, "
            "liquidations, and long/short ratios across major exchanges."
        ),
    },
    "cryptorank": {
        "name": "CryptoRank API",
        "link": "https://api.cryptorank.io/v2/docs",
        "description": (
            "Crypto Rank provides detailed information about tokens like funding "
            "rounds, token unlocks, and team allocations, providing insights into "
            "the tokenomics and project background of various cryptocurrencies."
        ),
    },
    "search_agent": {
        "name": "EXA Web Search",
        "link": "https://exa.ai/",
        "description": (
            "EXA provides high-quality web search results used for sourcing "
            "recent news, project context, and on-the-record commentary not "
            "available via market-data APIs."
        ),
    },
    "calculator": {
        "name": "Internal Calculator",
        "link": "",
        "description": (
            "Safe arithmetic evaluator used to compute averages, ratios, "
            "totals, and other expressions derived from API/search data."
        ),
    },
}


# Tool-name → provider key. Names mirror SERA's _ALL_TOOLS.
TOOL_TO_PROVIDER: dict[str, str] = {
    # CoinGecko (general)
    "cg_markets_data": "coingecko",
    "cg_top_gainers_losers": "coingecko",
    "cg_global_data": "coingecko",
    "cg_contract_price": "coingecko",
    "cg_volatility": "coingecko",
    "get_coin_info": "coingecko",
    # CoinGecko on-chain
    "get_top_dex_pools": "coingecko",
    "search_dex_pools_by_token": "coingecko",
    "get_token_platforms": "coingecko",
    "get_token_holders_distribution": "coingecko",
    "get_trending_coins": "coingecko",
    "get_coin_market_chart_range": "coingecko",
    "get_exchange_data_by_id": "coingecko",
    "get_coin_trading_data_on_exchange": "coingecko",
    # Binance
    "bn_book_ticker": "binance",
    "get_24hr_ticker_stats": "binance",
    "get_order_book": "binance",
    "get_recent_trades": "binance",
    # DefiLlama
    "get_chain_data": "defillama",
    "get_historical_chain_tvl_and_revenue": "defillama",
    "get_top_pools": "defillama",
    "get_protocol_data": "defillama",
    "get_top_protocols": "defillama",
    "get_historical_protocol_metrics": "defillama",
    # Arkham
    "get_wallet_balances": "arkham",
    "get_token_transfers": "arkham",
    "get_token_holders": "arkham",
    # Coinglass
    "get_open_interest_data": "coinglass",
    "get_funding_rate_on_date": "coinglass",
    "get_funding_rate_trend": "coinglass",
    "get_current_funding_rates": "coinglass",
    "get_arbitrage_opportunities": "coinglass",
    "get_futures_coin_price": "coinglass",
    "get_exchange_balance": "coinglass",
    "get_taker_buy_sell_volume": "coinglass",
    "get_liquidations_by_exchange": "coinglass",
    # CryptoRank
    "get_token_allocations": "cryptorank",
    "get_token_unlock_schedule": "cryptorank",
    "get_token_funding_rounds": "cryptorank",
    "get_token_team": "cryptorank",
    "get_top_funds": "cryptorank",
    "get_fund_data": "cryptorank",
    "get_drophunting_activities": "cryptorank",
    # Special
    "calculate_expression": "calculator",
    "answer_query": "search_agent",
}


def get_api_provider_for_tool(tool_name: str) -> str:
    """Return the provider key for a tool, or 'unknown' if unmapped."""
    return TOOL_TO_PROVIDER.get(tool_name, "unknown")
