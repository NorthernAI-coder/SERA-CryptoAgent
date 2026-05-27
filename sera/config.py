"""Central configuration for SERA.

Single source of truth for every tunable. Edit this file to change models,
endpoints, agent behavior, tool providers, sessions, tracing.

API keys (secrets) come from .env; everything else is set here.
"""

import os
from dataclasses import dataclass
from typing import Dict

from dotenv import load_dotenv

load_dotenv()


# ============================================================
# LLM
# ============================================================
@dataclass(frozen=True)
class LLMConfig:
    provider: str = "fireworks"  # fireworks | openai | openrouter | custom
    model: str = "accounts/fireworks/models/minimax-m2p5"
    final_response_model: str = "accounts/fireworks/models/gpt-oss-120b"
    rephrase_model: str = "accounts/fireworks/models/gpt-oss-120b"
    base_url: str = "https://api.fireworks.ai/inference/v1"
    api_key: str = os.getenv("LLM_API_KEY", "")
    temperature: float = 0.0
    max_tokens: int = 8000


LLM = LLMConfig()


# ============================================================
# Embeddings (RAG tool selection + dynamic prompt selection)
# ============================================================
@dataclass(frozen=True)
class EmbeddingConfig:
    provider: str = "fireworks"  # fireworks | openai
    model: str = "accounts/fireworks/models/qwen3-embedding-8b"
    base_url: str = "https://api.fireworks.ai/inference/v1"
    api_key: str = os.getenv("EMBEDDING_API_KEY") or os.getenv("LLM_API_KEY", "")


EMBEDDING = EmbeddingConfig()


# ============================================================
# Search
# ============================================================
@dataclass(frozen=True)
class SearchConfig:
    provider: str = "exa"  # exa (only one implemented; pluggable via search/base.py)
    api_key: str = os.getenv("EXA_API_KEY", "")
    model: str = "exa"  # exa | exa-pro
    max_results: int = 10


SEARCH = SearchConfig()


# ============================================================
# Agent behavior
# ============================================================
@dataclass(frozen=True)
class AgentConfig:
    rag_top_k: int = 15
    rag_threshold: float = 0.3
    enable_continuation_flow: bool = True
    crypto_task_retries: int = 2
    enable_citation_postprocessing: bool = True
    # Master switch: when False, the LLM is instructed not to emit citation
    # markup and any leftover <Citation />, <CitationGroup />, or [src_N]
    # tokens are deterministically stripped from the response.
    enable_citations: bool = False


AGENT = AgentConfig()


# ============================================================
# Tool providers — toggle on/off and supply keys
# Tools whose api_key is empty are auto-disabled at startup.
# ============================================================
@dataclass(frozen=True)
class ToolProviderConfig:
    enabled: bool = True
    api_key: str = ""
    base_url: str = ""
    api_key_header: str = ""


_CG_KEY = os.getenv("COINGECKO_API_KEY", "")
_CG_TIER = os.getenv("COINGECKO_API_TIER", "demo").lower()
_CG_PUBLIC_BASE = "https://api.coingecko.com/api/v3"
_CG_BASE = (
    "https://pro-api.coingecko.com/api/v3"
    if _CG_KEY and _CG_TIER == "pro"
    else _CG_PUBLIC_BASE
)
_CG_HEADER = (
    "x-cg-pro-api-key"
    if _CG_TIER == "pro"
    else "x-cg-demo-api-key"
    if _CG_KEY
    else ""
)

# Coinglass, Arkham, and CryptoRank are key-gated and each have a single
# official API endpoint (no free/demo split — unlike CoinGecko above). Plan
# access is determined by the key itself. Optionally route them through a
# sentient data-API proxy with DATA_API_PROXY_URL.
_DATA_API_PROXY = os.getenv("DATA_API_PROXY_URL", "").rstrip("/")


def _provider_base(proxy_slug: str, base: str) -> str:
    return f"{_DATA_API_PROXY}/{proxy_slug}" if _DATA_API_PROXY else base


TOOL_PROVIDERS: Dict[str, ToolProviderConfig] = {
    "coingecko": ToolProviderConfig(
        api_key=_CG_KEY,
        base_url=_CG_BASE if _CG_KEY else _CG_PUBLIC_BASE,
        api_key_header=_CG_HEADER,
    ),
    "binance": ToolProviderConfig(
        base_url="https://api.binance.com",
    ),
    "defillama": ToolProviderConfig(
        base_url="https://api.llama.fi",
    ),
    "arkham": ToolProviderConfig(
        api_key=os.getenv("ARKHAM_API_KEY", ""),
        base_url=_provider_base("arkham", "https://api.arkm.com"),
        api_key_header="API-Key",
    ),
    "coinglass": ToolProviderConfig(
        api_key=os.getenv("COINGLASS_API_KEY", ""),
        base_url=_provider_base("coinglass", "https://open-api-v4.coinglass.com/api"),
        api_key_header="CG-API-KEY",
    ),
    "cryptorank": ToolProviderConfig(
        api_key=os.getenv("CRYPTORANK_API_KEY", ""),
        base_url=_provider_base("cryptorank", "https://api.cryptorank.io"),
        api_key_header="x-api-key",
    ),
    "coingecko_onchain": ToolProviderConfig(
        api_key=_CG_KEY,
        base_url=f"{_CG_BASE}/onchain" if _CG_KEY else f"{_CG_PUBLIC_BASE}/onchain",
        api_key_header=_CG_HEADER,
    ),
    "calculator": ToolProviderConfig(),
}


# ============================================================
# Sessions & follow-ups
# ============================================================
@dataclass(frozen=True)
class SessionConfig:
    persist: bool = True
    storage_dir: str = ".sera_sessions"
    max_interactions: int = 5


SESSION = SessionConfig()


# ============================================================
# Tracing (Langfuse via OpenTelemetry)
# ============================================================
@dataclass(frozen=True)
class TracingConfig:
    enabled: bool = True
    service_name: str = "sera-crypto-agent"
    langfuse_public_key: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    langfuse_secret_key: str = os.getenv("LANGFUSE_SECRET_KEY", "")
    langfuse_host: str = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")


TRACING = TracingConfig()


# ============================================================
# Logging
# ============================================================
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
