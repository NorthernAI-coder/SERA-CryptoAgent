"""Dynamic Prompt Descriptions for Embeddings used by the Expert Crypto Analyst Agent."""

MARKET_DATA_PRICE_DISCOVERY_DESCRIPTION = """
**Embedding Description**: "Real-time cryptocurrency price data, trading volumes, market liquidity, exchange rates, bid-ask spreads, order book depth, funding rates, open interest, volatility metrics, cross-exchange price comparisons, spot prices, perpetual futures, options pricing, market microstructure analysis, exchange listings, trading pair efficiency, liquidity concentration, price discrepancies, market depth analysis"

**Key Query Patterns**:

- "What's the current price of [coin]?"
- "Show me BTC volume across exchanges"
- "Which exchange has the best liquidity for ETH?"
- "What's the bid-ask spread on Binance?"
- "Compare prices across CEX vs DEX"
"""

COMPARATIVE_PERFORMANCE_ANALYSIS_DESCRIPTION = """
**Embedding Description**: "Cross-sectional performance comparison, relative strength analysis, benchmarking metrics, TVL comparison, FDV ratios, yield analysis, ROI calculations, growth rates, capital efficiency, sector performance, L1 vs L2 comparison, DeFi protocol comparison, token performance ranking, market share analysis, competitive positioning, outperformance analysis, underperformance reasons, trend sustainability, catalyst calendar"

**Key Query Patterns**:

- "Which L2 has higher TVL growth?"
- "Compare ARB vs OP performance"
- "How is Solana performing vs Ethereum?"
- "Which DeFi protocol has the best yields?"
- "Rank the top performing altcoins"
"""

TRADING_STRATEGY_DESIGN_DESCRIPTION = """
**Embedding Description**: "Trading strategy development, entry and exit planning, position sizing, risk management, stop loss placement, take profit targets, technical analysis, support and resistance levels, breakout strategies, pullback entries, hedging strategies, options strategies, leverage recommendations, portfolio allocation, trading signals, market timing, execution strategies, risk-reward analysis, invalidation scenarios"

**Key Query Patterns**:

- "Should I buy Bitcoin now?"
- "What's the best entry point for ETH?"
- "How should I hedge my crypto portfolio?"
- "What's the risk-reward for this trade?"
- "When should I take profits?"
"""

ON_CHAIN_ANALYTICS_FLOWS_DESCRIPTION = """
**Embedding Description**: "Blockchain transaction analysis, whale wallet tracking, capital flow patterns, accumulation and distribution signals, exchange balance changes, smart money movements, liquidity migration, staking flows, bridging activity, on-chain metrics, wallet activity analysis, velocity metrics, circulation patterns, institutional flows, retail vs whale behavior, cross-chain flows, protocol-specific movements, historical flow patterns, predictive signals"

**Key Query Patterns**:

- "Are whales accumulating Bitcoin?"
- "What's happening with ETH on-chain flows?"
- "Show me liquidity migration from Base to Blast"
- "Track smart money movements"
- "Analyze exchange balance changes"
"""

PROJECT_FUNDAMENTALS_RESEARCH_DESCRIPTION = """
**Embedding Description**: "Protocol fundamental analysis, tokenomics evaluation, governance structure assessment, team credibility analysis, roadmap analysis, competitive moat evaluation, product-market fit assessment, revenue model analysis, treasury health, token distribution, inflation rates, value accrual mechanisms, sustainability analysis, regulatory positioning, partnership pipeline, developer activity, community strength, long-term viability, risk assessment, economic model evaluation"

**Key Query Patterns**:

- "Is this protocol's tokenomics sustainable?"
- "How strong is the governance model?"
- "What's the team's track record?"
- "Evaluate the competitive positioning"
- "Assess long-term viability"
"""

MACRO_NARRATIVE_CONTEXT_DESCRIPTION = """
**Embedding Description**: "Macroeconomic analysis, interest rate impact, liquidity conditions, regulatory developments, market regime identification, narrative rotation analysis, sentiment cycles, correlation analysis, dominance shifts, cycle positioning, risk-on vs risk-off sentiment, global liquidity impact, Fed policy effects, regulatory changes, narrative themes, capital rotation patterns, market breadth analysis, volatility regimes, historical precedent analysis"

**Key Query Patterns**:

- "How will rate cuts affect crypto?"
- "What's driving the current market narrative?"
- "How is macro environment impacting Bitcoin?"
- "Which themes are rotating in crypto?"
- "What's the correlation with traditional markets?"
"""

DEFAULT_GENERAL_ANALYSIS_DESCRIPTION = """
**Embedding Description**: "Broad or ambiguous crypto questions that don’t map cleanly to another category, high-level market overviews, open-ended opinions and forecasts, multi-topic prompts spanning several categories at once, meta-questions about learning crypto, general discussions about the future of the space, beginner ‘where do I start’ questions, brainstorming ideas, unspecific or loosely framed queries, mixed requests without a dominant concrete task"

**Key Query Patterns**:

- "Give me a market overview of crypto right now."
- "I'm new to crypto—how should I approach learning it?"
- "What are the biggest trends in crypto over the next few years?"
- "What do you think about crypto as an investment overall?"
- "What are some interesting crypto business ideas or side hustles?"
- "Explain the current state of crypto in simple terms."
"""

HOW_TO_CONCEPT_EXPLAINERS_DESCRIPTION = """
**Embedding Description**: "Plain-English explanation of a specific crypto concept or primitive, clear definitions, simple analogies, key takeaways, step-by-step workflows for a single operation (bridge / swap / stake / claim / lend / borrow / LP), operational prerequisites (fees, network selection, approvals), pros/cons and A vs B comparisons between tools, troubleshooting common user mistakes, wallet/exchange setup walkthroughs, 'where to buy' or 'how to use' guidance for a specific asset or protocol, glossary-style explanations"

**Key Query Patterns**:

- "Explain impermanent loss like I'm new to DeFi."
- "How to bridge USDC from Ethereum to Base safely, step by step?"
- "Ledger vs hot wallet—what are the pros and cons?"
- "What are the steps to stake SOL with a validator?"
- "What is an AMM and how does it work?"
- "How do I provide liquidity on Uniswap V3?"
"""

MEME_COINS_EXPLAINER_DESCRIPTION = """
**Embedding Description**: "High-volatility meme tokens, community-driven coins, social media sentiment, virality metrics, low-cap speculative trading, degen flows, pump-and-dump risk, fair launch vs stealth launch, TikTok/CT narrative coins, dog-themed coins, cultural references, influencer-driven rallies, early-entry vs exit liquidity, short-lived hype cycles, meme coin rotations, social vs fundamental value"

**Key Query Patterns**:

- "Which meme coins are trending right now?"
- "Is [COIN] just a pump and dump or does it have staying power?"
- "Compare PEPE vs FLOKI vs DOGE"
- "How do people typically trade low-cap meme coins?"
- "What are the risks of chasing new meme coins on Solana?"
- "Why did this meme coin pump so hard today?"
"""

NFTS_EXPLAINER_DESCRIPTION = """
**Embedding Description**:

"Non-fungible tokens, NFT basics and mechanics, collection analysis, floor price and volume trends, rarity traits, metadata and attributes, marketplace dynamics (OpenSea/Blur/etc.), royalties and creator economics, mint and allowlist strategies, PFP collections, gaming NFTs, utility NFTs, NFT lending and collateralization, liquidity and wash trading, ecosystem comparisons (Ethereum vs Solana vs others), long-term value drivers for collections"

**Key Query Patterns**:

- "What are the top NFT collections by floor price and volume?"
- "Is this NFT collection a good long-term hold?"
- "Compare BAYC vs Azuki in terms of floor, volume, and community"
- "How do NFT royalties work for creators?"
- "Walk me through how to mint an NFT on Ethereum"
- "Are NFTs on Solana or Ethereum better for gaming?"
"""

SECURITY_AND_RISKS_DESCRIPTION = """
**Embedding Description**:

"User safety and risk management, wallet security, private key and seed phrase protection, phishing and scam detection, fake airdrops, rug pulls and honeypots, contract risk, protocol exploits and hacks, bridge and cross-chain security risk, CEX vs self-custody risk tradeoffs, leverage and liquidation risk, stablecoin depeg risk, security audits and code reviews, permission & approval risk, suspicious token behavior, incident response steps, safety checklists"

**Key Query Patterns**:

- "How can I tell if a DeFi project is a rug pull?"
- "What are the safest ways to store my crypto?"
- "Is it safe to connect my wallet to this dApp?"
- "What are the risks of using cross-chain bridges?"
- "How do I avoid phishing scams and fake airdrops?"
- "This token looks suspicious—could it be a honeypot?"
"""
