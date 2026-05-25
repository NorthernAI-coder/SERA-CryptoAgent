"""Map categories to their corresponding prompts and descriptions."""

from sera.prompts.dynamic_prompts import (
    BASE_PROMPT,
    MARKET_DATA_PRICE_DISCOVERY_PROMPT,
    COMPARATIVE_PERFORMANCE_ANALYSIS_PROMPT,
    TRADING_STRATEGY_DESIGN_PROMPT,
    ON_CHAIN_ANALYTICS_FLOWS_PROMPT,
    PROJECT_FUNDAMENTALS_RESEARCH_PROMPT,
    MACRO_NARRATIVE_CONTEXT_PROMPT,
    DEFAULT_GENERAL_ANALYSIS_PROMPT,
    HOW_TO_CONCEPT_EXPLAINERS_PROMPT,
    MEME_COINS_EXPLAINER_PROMPT,
    NFTS_EXPLAINER_PROMPT,
    SECURITY_AND_RISKS_PROMPT
)

from sera.prompts.prompt_descriptions import (
    MARKET_DATA_PRICE_DISCOVERY_DESCRIPTION,
    COMPARATIVE_PERFORMANCE_ANALYSIS_DESCRIPTION,
    TRADING_STRATEGY_DESIGN_DESCRIPTION,
    ON_CHAIN_ANALYTICS_FLOWS_DESCRIPTION,
    PROJECT_FUNDAMENTALS_RESEARCH_DESCRIPTION,
    MACRO_NARRATIVE_CONTEXT_DESCRIPTION,
    DEFAULT_GENERAL_ANALYSIS_DESCRIPTION,
    HOW_TO_CONCEPT_EXPLAINERS_DESCRIPTION,
    MEME_COINS_EXPLAINER_DESCRIPTION,
    NFTS_EXPLAINER_DESCRIPTION,
    SECURITY_AND_RISKS_DESCRIPTION
)


# Category to Prompt + Description mapping
CATEGORY_PROMPTS_MAP = {
    "market_data_price_discovery": {
        "prompt": MARKET_DATA_PRICE_DISCOVERY_PROMPT,
        "description": MARKET_DATA_PRICE_DISCOVERY_DESCRIPTION,
        "category_name": "Market Data & Price Discovery",
    },
    "comparative_performance_analysis": {
        "prompt": COMPARATIVE_PERFORMANCE_ANALYSIS_PROMPT,
        "description": COMPARATIVE_PERFORMANCE_ANALYSIS_DESCRIPTION,
        "category_name": "Comparative & Performance Analysis",
    },
    "trading_strategy_design": {
        "prompt": TRADING_STRATEGY_DESIGN_PROMPT,
        "description": TRADING_STRATEGY_DESIGN_DESCRIPTION,
        "category_name": "Trading Strategy & Design",
    },
    "on_chain_analytics_flows": {
        "prompt": ON_CHAIN_ANALYTICS_FLOWS_PROMPT,
        "description": ON_CHAIN_ANALYTICS_FLOWS_DESCRIPTION,
        "category_name": "On-Chain Analytics & Flows",
    },
    "project_fundamentals_research": {
        "prompt": PROJECT_FUNDAMENTALS_RESEARCH_PROMPT,
        "description": PROJECT_FUNDAMENTALS_RESEARCH_DESCRIPTION,
        "category_name": "Project Fundamentals & Research",
    },
    "macro_narrative_context": {
        "prompt": MACRO_NARRATIVE_CONTEXT_PROMPT,
        "description": MACRO_NARRATIVE_CONTEXT_DESCRIPTION,
        "category_name": "Macro & Narrative Context",
    },
    "default_general_analysis": {
        "prompt": DEFAULT_GENERAL_ANALYSIS_PROMPT,
        "description": DEFAULT_GENERAL_ANALYSIS_DESCRIPTION,
        "category_name": "General Analysis",
    },
    "how_to_concept_explainers": {
        "prompt": HOW_TO_CONCEPT_EXPLAINERS_PROMPT,
        "description": HOW_TO_CONCEPT_EXPLAINERS_DESCRIPTION,
        "category_name": "How-To & Concept Explainers",
    },
    "meme_coins_explainer": {
        "prompt": MEME_COINS_EXPLAINER_PROMPT,
        "description": MEME_COINS_EXPLAINER_DESCRIPTION,
        "category_name": "Meme Coins Explainer",
    },
    "nfts_explainer": {
        "prompt": NFTS_EXPLAINER_PROMPT,
        "description": NFTS_EXPLAINER_DESCRIPTION,
        "category_name": "NFTs Explainer",
    },
    "security_and_risks": {
        "prompt": SECURITY_AND_RISKS_PROMPT,
        "description": SECURITY_AND_RISKS_DESCRIPTION,
        "category_name": "Security & Risks",
    },
}


def get_prompt_by_category(category: str) -> str:
    """
    Get the prompt for a given category.

    Args:
        category: Category key (e.g., "market_data_price_discovery")

    Returns:
        The prompt string for the category, or default prompt if not found.
    """
    category_data = CATEGORY_PROMPTS_MAP.get(
        category, CATEGORY_PROMPTS_MAP["default_general_analysis"]
    )
    return category_data["prompt"]


def get_full_prompt(category: str) -> str:
    """
    Get the complete prompt including base prompt and category-specific prompt.

    Args:
        category: Category key (e.g., "market_data_price_discovery")

    Returns:
        Complete prompt combining BASE_PROMPT and category-specific prompt.
    """
    category_prompt = get_prompt_by_category(category)
    return f"{BASE_PROMPT}\n\n{category_prompt}"


def get_all_categories() -> list[str]:
    """
    Get a list of all available category keys.

    Returns:
        List of category keys.
    """
    return list(CATEGORY_PROMPTS_MAP.keys())
