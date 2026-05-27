#!/usr/bin/env python3
"""Run 5 demo queries through SERA end-to-end.

Exercises EXA (search), CoinGecko (market data), and CryptoRank (funds/tokenomics),
with Langfuse tracing enabled.

Usage:
    python scripts/demo_e2e.py              # run all 5 queries
    python scripts/demo_e2e.py --preflight  # API + Langfuse checks only
    python scripts/demo_e2e.py --query 1    # run a single query by id (1-5)
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import os
import sys
from dataclasses import dataclass, field
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from sera import config  # noqa: E402
from sera.agent import SERAAgent  # noqa: E402
from sera.api_providers import get_api_provider_for_tool  # noqa: E402
from sera.emitter import ConsoleEmitter  # noqa: E402
from sera.session import ChatSession  # noqa: E402
from sera.tools import ToolRegistry, coingecko  # noqa: E402
from sera.search.exa import ExaSearchClient  # noqa: E402
from sera.tracing import init_tracing, shutdown_tracing  # noqa: E402

PROVIDER_LABELS = {
    "coingecko": "CoinGecko",
    "search_agent": "EXA",
    "cryptorank": "CryptoRank",
}


@dataclass
class DemoQuery:
    id: int
    query: str
    targets: list[str]


DEMO_QUERIES: list[DemoQuery] = [
    DemoQuery(
        1,
        "What is Bitcoin's current price, market cap, and 24-hour trading volume?",
        ["CoinGecko"],
    ),
    DemoQuery(
        2,
        "Summarize the latest news about SEC crypto regulation from the past week.",
        ["EXA"],
    ),
    DemoQuery(
        3,
        "List the top 10 crypto venture capital funds ranked by total investments.",
        ["CryptoRank"],
    ),
    DemoQuery(
        4,
        "What is Ethereum's current price, and what major ecosystem news happened recently?",
        ["CoinGecko", "EXA"],
    ),
    DemoQuery(
        5,
        "What funding rounds and founding team does Solana have?",
        ["CryptoRank", "CoinGecko"],
    ),
]


@dataclass
class QueryResult:
    demo: DemoQuery
    tools_called: list[str] = field(default_factory=list)
    providers_used: set[str] = field(default_factory=set)
    response_chars: int = 0
    error: str | None = None


class TrackingEmitter(ConsoleEmitter):
    """Console emitter that records tool calls for the demo summary."""

    def __init__(self, verbose: bool = True):
        super().__init__(verbose=verbose)
        self.tools_called: list[str] = []

    async def emit_tool_call(self, name: str, args: dict[str, Any]) -> None:
        self.tools_called.append(name)
        await super().emit_tool_call(name, args)


def _langfuse_headers() -> dict[str, str]:
    pk = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip('"')
    sk = os.getenv("LANGFUSE_SECRET_KEY", "").strip('"')
    auth = base64.b64encode(f"{pk}:{sk}".encode()).decode()
    return {"Authorization": f"Basic {auth}"}


async def check_exa() -> tuple[bool, str]:
    client = ExaSearchClient()
    result = await client.answer_query("bitcoin price")
    if result.get("success"):
        return True, "search ok"
    return False, result.get("error", "search failed")


async def check_coingecko() -> tuple[bool, str]:
    result = await coingecko.cg_global_data()
    if result.get("success"):
        return True, "global data ok"
    return False, result.get("error", "request failed")


async def check_cryptorank() -> tuple[bool, str]:
    if not os.getenv("CRYPTORANK_API_KEY"):
        return False, "CRYPTORANK_API_KEY not set"
    tools = await ToolRegistry.build_async()
    count = sum(1 for name in tools if get_api_provider_for_tool(name) == "cryptorank")
    if count:
        return True, f"{count} tool(s) on plan"
    return True, "key ok; all CryptoRank tools plan-blocked (403) — disabled"


async def check_langfuse() -> tuple[bool, str]:
    if not (config.TRACING.langfuse_public_key and config.TRACING.langfuse_secret_key):
        return False, "LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not set"

    import httpx

    host = config.TRACING.langfuse_host.rstrip("/")
    async with httpx.AsyncClient(timeout=20) as client:
        health = await client.get(
            f"{host}/api/public/health",
            headers=_langfuse_headers(),
        )
        if health.status_code != 200:
            return False, f"health HTTP {health.status_code}"

    return True, "health ok"


async def run_preflight() -> bool:
    print("=== Preflight checks ===\n")
    checks = [
        ("EXA", check_exa()),
        ("CoinGecko", check_coingecko()),
        ("CryptoRank", check_cryptorank()),
        ("Langfuse", check_langfuse()),
    ]
    all_ok = True
    for name, coro in checks:
        ok, detail = await coro
        status = "OK" if ok else "FAIL"
        print(f"  {name:12} {status:4}  {detail}")
        all_ok = all_ok and ok

    if not config.LLM.api_key:
        print("  LLM          FAIL  LLM_API_KEY not set")
        all_ok = False
    else:
        print("  LLM          OK    key set")

    print()
    return all_ok


def _providers_from_tools(tools: list[str]) -> set[str]:
    used: set[str] = set()
    for tool in tools:
        provider = get_api_provider_for_tool(tool)
        label = PROVIDER_LABELS.get(provider)
        if label:
            used.add(label)
    return used


async def run_query(demo: DemoQuery, session: ChatSession, verbose: bool) -> QueryResult:
    result = QueryResult(demo=demo)
    emitter = TrackingEmitter(verbose=verbose)
    agent = SERAAgent(emitter=emitter)
    chunks: list[str] = []

    print(f"\n{'=' * 72}")
    print(f"Query {demo.id}: {demo.query}")
    print(f"Expected providers: {', '.join(demo.targets)}")
    print(f"{'=' * 72}\n")

    try:
        async for chunk in agent.run(query=demo.query, session=session):
            chunks.append(chunk)
            if verbose:
                print(chunk, end="", flush=True)
        if verbose:
            print()
    except Exception as e:  # pylint: disable=broad-exception-caught
        result.error = str(e)
        print(f"\n[error] {e}", file=sys.stderr)

    result.tools_called = emitter.tools_called
    result.providers_used = _providers_from_tools(emitter.tools_called)
    result.response_chars = sum(len(c) for c in chunks)
    return result


def print_summary(results: list[QueryResult]) -> None:
    print(f"\n{'=' * 72}")
    print("Summary")
    print(f"{'=' * 72}\n")

    all_providers: set[str] = set()
    for r in results:
        all_providers |= r.providers_used
        tools = ", ".join(r.tools_called) if r.tools_called else "(none logged)"
        providers = ", ".join(sorted(r.providers_used)) or "(none)"
        status = "ERROR" if r.error else "OK"
        print(f"Query {r.demo.id} [{status}]")
        print(f"  Providers used : {providers}")
        print(f"  Tools called   : {tools}")
        print(f"  Response size  : {r.response_chars} chars")
        if r.error:
            print(f"  Error          : {r.error}")
        print()

    expected = {"EXA", "CoinGecko", "CryptoRank"}
    missing = expected - all_providers
    print(f"Providers hit across all queries: {', '.join(sorted(all_providers)) or '(none)'}")
    if missing:
        print(f"Providers NOT hit: {', '.join(sorted(missing))}")
    else:
        print("All three data providers (EXA, CoinGecko, CryptoRank) were used.")

    host = config.TRACING.langfuse_host.rstrip("/")
    print(f"\nLangfuse dashboard: {host}")


async def amain() -> int:
    parser = argparse.ArgumentParser(description="SERA end-to-end demo runner")
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Run API and Langfuse checks only (no agent queries)",
    )
    parser.add_argument(
        "--query",
        type=int,
        choices=[1, 2, 3, 4, 5],
        help="Run a single demo query by id",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress streamed response text (still shows tool calls)",
    )
    args = parser.parse_args()

    if not await run_preflight():
        print("Preflight failed — fix the issues above before running demo queries.")
        return 1

    if args.preflight:
        return 0

    if not init_tracing():
        print("[warn] Langfuse tracing could not be initialized; continuing without traces.")

    session = ChatSession()
    print(f"Langfuse session_id (chat_id): {session.chat_id}\n")

    queries = DEMO_QUERIES
    if args.query:
        queries = [q for q in DEMO_QUERIES if q.id == args.query]

    results: list[QueryResult] = []
    try:
        for demo in queries:
            results.append(await run_query(demo, session, verbose=not args.quiet))
    finally:
        shutdown_tracing()
        await asyncio.sleep(2)

    print_summary(results)
    print(f"Langfuse session_id (chat_id): {session.chat_id}")
    return 0


def main() -> int:
    try:
        return asyncio.run(amain())
    except KeyboardInterrupt:
        shutdown_tracing()
        return 130


if __name__ == "__main__":
    sys.exit(main())
