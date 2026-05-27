"""SERAAgent — the standalone crypto agent.

Pipeline:
  - DATA FETCHER system prompt for Round 1 tool-calling
  - Forced LLM coin resolution
  - Parallel EXA web-search + crypto data tasks (with retry)
  - Flat asyncio.gather tool execution
  - Two-stage continuation flow + calculator phase for generic / calculation queries
  - Final response: BASE_PROMPT + category prompt + response construction guidelines
  - Deterministic citation post-processing (fix `[src_N]`, `(src_N)`, `<src_N>`,
    bare `src_N` -> `<Citation id="src_N" />`; normalize unicode spaces) on the
    buffered synthesis output, before the format-pass LLM call
  - Post-stream _format_final_response() pass for spacing / LaTeX / table fixes
  - Langfuse tracing across each phase
"""

from __future__ import annotations

import asyncio
import datetime
import inspect
import json
from typing import Any, AsyncIterator, Callable, Mapping

import numpy as np
import structlog
from openai.types.chat import ChatCompletionMessageToolCall

from sera import config, continuation, tracing
from sera.api_providers import API_PROVIDER_INFO, get_api_provider_for_tool
from sera.citation import fix_citation_formatting, fix_space_formatting, strip_citations
from sera.continuation import ContinuationDeps
from sera.embeddings import get_fireworks_embeddings_client
from sera.emitter import ConsoleEmitter
from sera.history import build_openai_history
from sera.llm import get_llm_client
from sera.prompts.coin_resolution import COIN_RESOLUTION_SYSTEM_PROMPT
from sera.prompts.data_fetcher import DATA_FETCHER_PROMPT
from sera.prompts.dynamic_prompts import BASE_PROMPT
from sera.prompts.final_response import RESPONSE_CONSTRUCTION_GUIDELINES
from sera.prompts.prompts_util import get_prompts_util
from sera.prompts.tool_result_formatter import process_tool_result
from sera.rephraser import FollowUpRephraser
from sera.schema import function_to_schema
from sera.search import get_search_client
from sera.session import ChatSession
from sera.tools import ToolRegistry, _filters

logger = structlog.stdlib.get_logger(__name__)


# Module-level tool-embedding cache (shared across SERAAgent instances)
_TOOL_EMBEDDINGS: dict[str, np.ndarray] = {}
_TOOL_EMBEDDINGS_LOCK = asyncio.Lock()


FORMAT_PASS_SYSTEM_PROMPT = """You are a response formatter. Your job is to fix formatting issues and ensure the response matches what the user asked for.

**CORE PRINCIPLE: Minimal changes. Only fix what's clearly broken or mismatched.**

**1. Formatting Fixes (Always Apply):**

- **Spacing Issues:**
  - Compressed dates: "22Jan2026" → "22 Jan 2026"
  - Compressed times: "7:00AMET" → "7:00 AM ET"
  - Missing spaces before units: "687MBTC" → "687M BTC"
  - Compressed ranges: "over4-6years" → "over 4-6 years"

- **LaTeX Removal:**
  - Remove ALL LaTeX: `\\text{}`, `\\times`, `\\div`, `\\frac{}{}`, etc.
  - Convert to plain text: "34.36B × 0.152 = 5.22B BTC"

- **Bullet Point Fixes:**
  - Use consistent bullet style (`-` for unordered)
  - Fix broken indentation
  - Ensure spacing after bullet markers

- **Table Fixes:**
  - Fix malformed markdown tables
  - Align cells properly

**2. Instruction Following (Only If Clearly Mismatched):**

Check the user query. ONLY restructure if there's a clear format mismatch:
- **MCQ/Options requested** → Ensure response has labeled options (A, B, C, D)
- **"List top N..."** → Ensure exactly N numbered items
- **Direct question** → If the direct answer is buried deep, move it to the start

**3. STRICT RULES:**
- **PRESERVE** all citations and section headings exactly as-is
- **PRESERVE** all <Citation /> and <CitationGroup /> components exactly as-is — do not remove, rename, or convert them
- **PRESERVE** existing wording — do not paraphrase
- **DO NOT** add new information
- **DO NOT** restructure unless clearly necessary
- **REUSE** existing content verbatim when restructuring

**If the response is already acceptable, return it with only minor formatting fixes.**

Output the formatted response directly."""


def _safe_call_args(fn: Callable, args: dict) -> dict:
    """Filter `args` to keys accepted by `fn`'s signature."""
    sig = inspect.signature(inspect.unwrap(fn))
    valid = {
        n
        for n, p in sig.parameters.items()
        if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    return {k: v for k, v in args.items() if k in valid}


def _utc_now_strings() -> tuple[str, str]:
    now = datetime.datetime.now(datetime.timezone.utc)
    return now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")


class SERAAgent:
    """The crypto agent. One instance per process is enough."""

    def __init__(self, emitter: ConsoleEmitter | None = None):
        self.emitter = emitter or ConsoleEmitter()
        self.llm = get_llm_client()
        self.embeddings = get_fireworks_embeddings_client()
        self.prompts_util = get_prompts_util()
        self.search = get_search_client()
        self.rephraser = FollowUpRephraser(self.llm)
        self.tool_map: Mapping[str, Callable] = ToolRegistry.build()
        self.coin_res_tools: Mapping[str, Callable] = ToolRegistry.coin_resolution_tools()
        self._tools_access_filtered = False

    async def _ensure_tool_access(self) -> None:
        """Drop plan-forbidden (HTTP 403) tools once before the first query."""
        if self._tools_access_filtered:
            return
        self.tool_map = await ToolRegistry.build_async()
        self._tools_access_filtered = True

    # ------------------------------------------------------------------
    # RAG-based tool selection
    # ------------------------------------------------------------------
    async def _init_tool_embeddings(self) -> None:
        if _TOOL_EMBEDDINGS:
            return
        async with _TOOL_EMBEDDINGS_LOCK:
            if _TOOL_EMBEDDINGS:
                return
            names = list(self.tool_map.keys())
            descs = [f"{n}: {(self.tool_map[n].__doc__ or '').strip()[:600]}" for n in names]
            resp = await self.embeddings.get_embeddings(query=descs, model=config.EMBEDDING.model)
            if resp["status"] != "success":
                logger.error("tool embeddings failed", error=resp.get("error_message"))
                return
            for idx, name in enumerate(names):
                vec = np.array(resp["result"]["data"][idx]["embedding"])
                _TOOL_EMBEDDINGS[name] = vec
            logger.info("tool embeddings initialized", count=len(_TOOL_EMBEDDINGS))

    async def _get_tools_using_rag(
        self, query: str, top_k: int | None = None, threshold: float | None = None
    ) -> Mapping[str, Callable]:
        await self._init_tool_embeddings()
        if not _TOOL_EMBEDDINGS:
            return self.tool_map
        top_k = top_k or config.AGENT.rag_top_k
        threshold = threshold or config.AGENT.rag_threshold
        prefixed = f"Find the best Crypto data API to answer: {query}"
        resp = await self.embeddings.get_embeddings(query=prefixed, model=config.EMBEDDING.model)
        if resp["status"] != "success":
            return self.tool_map
        q_vec = np.array(resp["result"]["data"][0]["embedding"])
        q_norm = q_vec / (np.linalg.norm(q_vec) + 1e-9)
        scored: list[tuple[str, float]] = []
        for name, v in _TOOL_EMBEDDINGS.items():
            v_norm = v / (np.linalg.norm(v) + 1e-9)
            scored.append((name, float(np.dot(q_norm, v_norm))))
        scored.sort(key=lambda x: x[1], reverse=True)
        selected = [n for n, s in scored[:top_k] if s >= threshold]
        return {n: self.tool_map[n] for n in selected}

    # ------------------------------------------------------------------
    # Coin resolution
    # ------------------------------------------------------------------
    async def _resolve_coin_info(self, query: str) -> dict[str, Any]:
        # Base schema, then mutate in-place to add ambiguity fields.
        tool_schema = function_to_schema(self.coin_res_tools["get_coin_info"], strict=True)
        params = tool_schema["function"]["parameters"]
        params["properties"]["is_ambiguous_query"] = {
            "type": "boolean",
            "description": (
                "True if the query is too ambiguous to resolve coins "
                "(e.g., 'price of coin', 'What was the public sale FDV?' "
                "without specifying which project)"
            ),
        }
        params["properties"]["ambiguity_reason"] = {
            "type": "string",
            "description": (
                "If is_ambiguous_query=true, explain what specific information is "
                "missing (e.g., 'No specific coin/project mentioned', "
                "'Unclear which token is being referred to')"
            ),
        }
        params["required"].extend(["is_ambiguous_query", "ambiguity_reason"])

        messages = [
            {"role": "system", "content": COIN_RESOLUTION_SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ]
        try:
            completion = await self.llm.chat.completions.create(
                model=config.LLM.model,
                messages=messages,
                tools=[tool_schema],
                tool_choice="required",
                temperature=0.0,
                max_tokens=1024,
            )
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.warning("coin resolution failed", error=str(e))
            return {
                "status": "no-coins-mentioned",
                "resolved_coins": {},
                "unresolved_coins": {},
                "query_type": "plain_answer",
                "is_ambiguous_query": False,
                "ambiguity_reason": "",
            }

        msg = completion.choices[0].message
        if not msg.tool_calls:
            return {
                "status": "no-coins-mentioned",
                "resolved_coins": {},
                "unresolved_coins": {},
                "query_type": "plain_answer",
                "is_ambiguous_query": False,
                "ambiguity_reason": "",
            }
        tc = msg.tool_calls[0]
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        query_type = args.get("query_type", "plain_answer")
        is_ambiguous_query = bool(args.get("is_ambiguous_query", False))
        ambiguity_reason = args.get("ambiguity_reason", "") or ""
        if is_ambiguous_query:
            logger.info("ambiguous query detected", reason=ambiguity_reason)
        if not args.get("coin_names"):
            return {
                "status": "no-coins-mentioned",
                "resolved_coins": {},
                "unresolved_coins": {},
                "query_type": query_type,
                "is_ambiguous_query": is_ambiguous_query,
                "ambiguity_reason": ambiguity_reason,
            }

        result = await self.coin_res_tools["get_coin_info"](
            **_safe_call_args(self.coin_res_tools["get_coin_info"], args)
        )
        resolved: dict[str, dict[str, Any]] = {}
        unresolved: dict[str, dict[str, Any]] = {}
        if result.get("success"):
            response = result.get("response", {})
            res_map = response.get("result", {}) or {}
            for input_name, info in res_map.items():
                if isinstance(info, dict) and info.get("id"):
                    sym = (info.get("symbol") or input_name).upper()
                    resolved[sym] = {"id": info["id"], "symbol": sym, "name": info.get("name")}
            # get_coin_info now splits unresolved entries into a separate dict;
            # carry them through so Round 1 can surface them to the LLM.
            unresolved = response.get("unresolved_coins", {}) or {}
        status = "coins-resolved" if resolved else "no-coins-mentioned"
        return {
            "status": status,
            "resolved_coins": resolved,
            "unresolved_coins": unresolved,
            "query_type": query_type,
            "is_ambiguous_query": is_ambiguous_query,
            "ambiguity_reason": ambiguity_reason,
        }

    # ------------------------------------------------------------------
    # Tool execution — flat parallel asyncio.gather
    # ------------------------------------------------------------------
    async def _call_one_tool(self, tc: ChatCompletionMessageToolCall) -> dict[str, Any]:
        name = tc.function.name
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        fn = self.tool_map.get(name)
        if fn is None:
            return {
                "role": "tool",
                "tool_call_id": tc.id,
                "name": name,
                "content": json.dumps({"tool_name": name, "tool_result": {"success": False, "error": f"Tool not found: {name}"}}, ensure_ascii=False),
            }
        with tracing.span(
            f"tool:{name}",
            **{
                "openinference.span.kind": "tool",
                "tool.name": name,
                "input.value": json.dumps(args, default=str)[:2000],
            },
        ) as tool_span:
            await self.emitter.emit_tool_call(name, args)
            try:
                result = await fn(**_safe_call_args(fn, args))
            except Exception as e:  # pylint: disable=broad-exception-caught
                result = {"success": False, "error": str(e)}
            try:
                result = process_tool_result(result)
            except Exception:  # pylint: disable=broad-exception-caught
                pass
            # Generic fallback: structurally bound any response still huge after
            # per-tool filtering (e.g. un-ported tools), preserving shape.
            try:
                response = result.get("response")
                if response is not None and len(json.dumps(response, default=str)) > 100000:
                    result["response"] = _filters.truncate_for_context(response)
                    result["_truncated"] = True
            except Exception:  # pylint: disable=broad-exception-caught
                pass
            await self.emitter.emit_tool_result(name, bool(result.get("success")))
            tracing.set_output(
                tool_span,
                json.dumps({"success": result.get("success"), "result": result}, default=str),
                max_len=2000,
            )
        return {
            "role": "tool",
            "tool_call_id": tc.id,
            "name": name,
            "content": json.dumps(
                {"tool_name": name, "tool_arguments": args, "tool_result": result},
                default=str,
                ensure_ascii=False,
            ),
        }

    async def _process_tool_calls(
        self,
        tool_calls: list[ChatCompletionMessageToolCall],
        context: list[dict],
    ) -> list[dict]:
        """Dispatch every tool call in one parallel batch."""
        await self.emitter.emit_info(f"Dispatching {len(tool_calls)} tool call(s) in parallel")
        results = await asyncio.gather(*(self._call_one_tool(tc) for tc in tool_calls))
        context.extend(results)
        return results

    # ------------------------------------------------------------------
    # Search (EXA)
    # ------------------------------------------------------------------
    async def _execute_search_task(self, query: str) -> dict[str, Any]:
        await self.emitter.emit_step("Searching the web", "EXA")
        return await self.search.answer_query(query)

    # ------------------------------------------------------------------
    # Crypto data task (Round 1: DATA FETCHER prompt + flat tool calls)
    # ------------------------------------------------------------------
    async def _execute_crypto_data_task_once(
        self, query: str, coin_resolution: dict[str, Any]
    ) -> dict[str, Any]:
        rag_tools = await self._get_tools_using_rag(query)
        if not rag_tools:
            return {"success": False, "error": "No relevant tools selected", "tool_call_context": [], "tool_call_results": []}
        tool_schemas = [function_to_schema(rag_tools[n], strict=True) for n in rag_tools]

        current_date, current_time = _utc_now_strings()
        # Narrative coin-resolution block. Exchange-ID and TVL-Pro
        # native-chain resolution require clients not wired into SERA.
        resolved = coin_resolution.get("resolved_coins") or {}
        if resolved:
            lines = [
                f"• **{sym}** → {d.get('name', sym)} "
                f"(coin_id: '{d.get('id', '')}', symbol: {d.get('symbol', sym)})"
                for sym, d in resolved.items()
            ]
            coin_block = (
                "\n\n## RESOLVED CRYPTOCURRENCY INFORMATION:\n"
                "The following cryptocurrencies have been identified:\n\n"
                + "\n".join(lines)
                + "\n\nIMPORTANT: When calling tools that require 'id' or 'coin_id' "
                  "parameters, use the exact coin_id values provided above."
            )
        else:
            coin_block = ""

        # Unresolved coins section. SERA has no `exchanges_wrapper`,
        # so the `possible_exchanges` enrichment is omitted.
        unresolved = coin_resolution.get("unresolved_coins") or {}
        if unresolved:
            coin_block += "\n\n## UNRESOLVED COINS (Not found in CoinGecko):\n"
            for symbol_key, coin_data in unresolved.items():
                sym = coin_data.get("symbol")
                symbol_info = f"({sym.upper()})" if sym else ""
                name = coin_data.get("name", "Unknown")
                coin_block += f"• **{symbol_key}** {symbol_info} - {name}\n"
            coin_block += (
                "Note: These coins couldn't be resolved in CoinGecko. "
                "Consider using alternative data sources (DefiLlama, on-chain "
                "DEX tools, search-derived data).\n"
            )
        system_prompt = (
            DATA_FETCHER_PROMPT
            + f"\n\n##Current UTC date: {current_date}\n##Current UTC time: {current_time}"
            + coin_block
        )
        context: list[dict] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
        ]

        try:
            completion = await self.llm.chat.completions.create(
                model=config.LLM.model,
                messages=context,
                tools=tool_schemas,
                tool_choice="auto",
                temperature=config.LLM.temperature,
                max_tokens=config.LLM.max_tokens,
            )
        except Exception as e:  # pylint: disable=broad-exception-caught
            await self.emitter.emit_error(f"Round 1 LLM call failed: {e}")
            return {"success": False, "error": str(e), "tool_call_context": [], "tool_call_results": []}

        msg = completion.choices[0].message
        results: list[dict] = []
        if msg.tool_calls:
            context.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                        }
                        for tc in msg.tool_calls
                    ],
                }
            )
            results = await self._process_tool_calls(msg.tool_calls, context)

        return {
            "success": True,
            "coin_resolution": coin_resolution,
            "tool_call_context": context[2:],  # drop system + user
            "tool_call_results": results,
        }

    async def _execute_crypto_data_task(
        self, query: str, coin_resolution: dict[str, Any]
    ) -> dict[str, Any]:
        """Wrapper with retry."""
        await self.emitter.emit_step("Fetching crypto API data", "Round 1")
        retries = config.AGENT.crypto_task_retries
        last: dict[str, Any] | None = None
        for attempt in range(retries):
            last = await self._execute_crypto_data_task_once(query, coin_resolution)
            if last.get("success"):
                return last
            if attempt < retries - 1:
                logger.warning(
                    "crypto data task failed; retrying",
                    attempt=attempt + 1,
                    error=last.get("error"),
                )
                await asyncio.sleep(1)
        return last or {"success": False, "tool_call_context": [], "tool_call_results": []}

    # ------------------------------------------------------------------
    # Continuation deps factory
    # ------------------------------------------------------------------
    def _continuation_deps(self) -> ContinuationDeps:
        return ContinuationDeps(
            llm=self.llm,
            emitter=self.emitter,
            tool_map=self.tool_map,
            rag_select=self._get_tools_using_rag,
            safe_call_args=_safe_call_args,
            call_one_tool=self._call_one_tool,
        )

    # ------------------------------------------------------------------
    # Final response synthesis
    # ------------------------------------------------------------------
    async def _build_final_context(
        self,
        query: str,
        search_result: dict[str, Any],
        crypto_result: dict[str, Any],
        continuation_result: dict[str, Any] | None,
    ) -> list[dict]:
        current_date, current_time = _utc_now_strings()
        category_prompt = await self.prompts_util.get_category_prompt(query)
        sys_prompt = (
            f"{BASE_PROMPT}\n\n{category_prompt}"
            f"\n\nCurrent UTC date: {current_date}\nCurrent UTC time: {current_time}"
            f"{RESPONSE_CONSTRUCTION_GUIDELINES}"
        )
        if not config.AGENT.enable_citations:
            sys_prompt += (
                "\n\n## CITATION OVERRIDE (highest priority)\n"
                "Do NOT emit any citation markup in your response. Specifically:\n"
                "- Do NOT use `<Citation id=\"src_N\" />`, `<CitationGroup citations={...} />`,"
                " or `<Citation type=\"link\" ... />` components.\n"
                "- Do NOT use bracketed source tokens like `[src_N]`, `(src_N)`, or `<src_N>`.\n"
                "- Integrate any search-derived information as plain prose without source markers.\n"
                "This overrides the citation framework defined earlier in this prompt."
            )

        coin_resolution = crypto_result.get("coin_resolution", {})
        coins_mentioned = [
            {"id": d.get("id"), "symbol": d.get("symbol"), "name": d.get("name")}
            for d in (coin_resolution.get("resolved_coins", {}) or {}).values()
        ]
        if continuation_result:
            for d in (continuation_result.get("coin_resolution", {}).get("resolved_coins", {}) or {}).values():
                coins_mentioned.append({"id": d.get("id"), "symbol": d.get("symbol"), "name": d.get("name")})

        # Merge all tool-call contexts (Round 1 + continuation Phase 2A + Phase 2B)
        merged_tool_context: list[dict] = list(crypto_result.get("tool_call_context", []) or [])
        if continuation_result:
            merged_tool_context.extend(continuation_result.get("tool_call_context", []) or [])

        successful_data: dict[str, dict] = {}
        calculator_results: dict[str, dict] = {}
        for message in merged_tool_context:
            if message.get("role") != "tool":
                continue
            try:
                content = json.loads(message.get("content", "{}"))
            except json.JSONDecodeError:
                continue
            tool_result = content.get("tool_result", {})
            if not tool_result.get("success"):
                continue
            tool_name = content.get("tool_name", "")
            args = content.get("tool_arguments", {})
            tool_call_id = message.get("tool_call_id", "")
            provider_meta = API_PROVIDER_INFO.get(get_api_provider_for_tool(tool_name), {})
            if tool_name == "calculate_expression":
                calculator_results[f"{tool_name}_{tool_call_id}"] = {
                    "tool_name": tool_name,
                    "parameters": args,
                    "response": {
                        "result": tool_result.get("result"),
                        "expression": tool_result.get("expression"),
                        "formatted_result": tool_result.get("formatted_result"),
                    },
                    "api_provider_data": provider_meta,
                }
            else:
                response = tool_result.get("response", {})
                if response:
                    successful_data[f"{tool_name}_{tool_call_id}"] = {
                        "tool_name": tool_name,
                        "parameters": args,
                        "response": response,
                        "api_provider_data": provider_meta,
                    }

        if continuation_result and continuation_result.get("second_stage_context"):
            stage_block = (
                "\n\n---\n## Agent Execution Architecture\n\n"
                "This query was processed using a **Two-Stage Execution Flow**:\n\n"
                "### Stage 1: Initial Data Gathering (Completed)\n"
                "- API Data Fetching: market data, prices, volumes, metrics\n"
                "- Search/News Data: gathered via EXA\n\n"
                "### Stage 2: Enhanced Processing (Triggered)\n"
                f"**Why Stage 2 was triggered:** {continuation_result['second_stage_context']}\n\n"
                "**Use ALL available data sources below. DO NOT call more tools — they have already been executed.**\n---\n"
            )
        else:
            stage_block = (
                "\n\n---\n## Agent Execution Architecture\n\n"
                "This query was processed using a **Single-Stage Execution Flow**:\n"
                "- API Data Fetching + Search/News Data complete.\n"
                "- All required data is available below. Do NOT call more tools.\n---\n"
            )

        search_payload = search_result.get("response", {}) if isinstance(search_result, dict) else {}
        sources = search_payload.get("sources", []) if isinstance(search_payload, dict) else []

        user_prompt = f"""# Query Context
**Original Query:** "{query}"
{stage_block}
# Coin Context
**Coins Mentioned:** {json.dumps(coins_mentioned, default=str, ensure_ascii=False)}

# Quantitative Data Sources

## API Data (Live)
```json
{json.dumps(successful_data, indent=2, default=str, ensure_ascii=False)[:120000]}
```
"""
        if calculator_results:
            user_prompt += f"""
## 🧮 CALCULATOR RESULTS (2nd Stage Computation)
```json
{json.dumps(calculator_results, indent=2, default=str, ensure_ascii=False)}
```
"""
        user_prompt += f"""
# Web Search Evidence (EXA)
{search_payload.get('final_response', '(no search results)')}

# Sources
{json.dumps(sources, default=str, ensure_ascii=False)[:5000]}

Now synthesize a comprehensive, well-cited answer using the data above.
Follow the response architecture and citation rules from the system prompt.
"""
        return [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ]

    async def _format_final_response_stream(
        self, content: str, user_query: str
    ) -> AsyncIterator[str]:
        """Stream the format-pass output.

        If the format pass fails or produces no content, yields nothing — the
        caller falls back to streaming `content` directly.
        """
        if not content.strip():
            return
        try:
            stream = await self.llm.chat.completions.create(
                model=config.LLM.final_response_model,
                messages=[
                    {"role": "system", "content": FORMAT_PASS_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": (
                            f"USER QUERY: {user_query}\n\nRESPONSE:\n{content}\n\n"
                            "Fix formatting issues. Only restructure if clearly needed to match the user's expected format."
                        ),
                    },
                ],
                temperature=0.0,
                max_tokens=16000,
                stream=True,
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.warning("format pass failed; falling back to raw", error=str(e))
            return

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    async def run(self, query: str, session: ChatSession) -> AsyncIterator[str]:
        """Process a query end-to-end and yield streamed text chunks."""
        await self._ensure_tool_access()
        with tracing.trace_session(
            session.chat_id,
            trace_name="sera.assist",
            input_value=query,
        ) as root_span:
            # 1. Follow-up rephrasing
            history = build_openai_history(session, config.SESSION.max_interactions)
            working_query = query
            if history:
                rephrased = await self.rephraser.rephrase(query, history)
                if rephrased and rephrased != query:
                    await self.emitter.emit_plan(f"Rephrased: {rephrased}")
                    working_query = rephrased

            # 2. Coin resolution
            coin_resolution = await self._resolve_coin_info(working_query)
            await self.emitter.emit_info(
                f"Coin resolution: {len(coin_resolution.get('resolved_coins', {}))} coins"
            )

            # 3. Parallel: search + crypto data
            # Enhance the EXA query with detected coin names so search results
            # surface the right tickers. Crypto data task still receives the
            # raw rephrased query unchanged.
            resolved = coin_resolution.get("resolved_coins") or {}
            if resolved:
                coin_names = ", ".join(
                    f"{d.get('name', '?')} ({(d.get('symbol') or '?').upper()})"
                    for d in resolved.values()
                )
                search_query = (
                    f"User query: {working_query}\n"
                    f"Cryptocurrencies detected in user's query: {coin_names}"
                )
            else:
                search_query = working_query
            search_task = asyncio.create_task(self._execute_search_task(search_query))
            crypto_task = asyncio.create_task(
                self._execute_crypto_data_task(working_query, coin_resolution)
            )
            search_result, crypto_result = await asyncio.gather(
                search_task, crypto_task, return_exceptions=True
            )

            if isinstance(search_result, Exception):
                logger.warning("search task crashed", error=str(search_result))
                search_result = {
                    "success": False,
                    "response": {"final_response": "", "evidence": "", "sources": []},
                }
            if isinstance(crypto_result, Exception):
                logger.warning("crypto task crashed", error=str(crypto_result))
                crypto_result = {
                    "success": False,
                    "tool_call_context": [],
                    "tool_call_results": [],
                    "coin_resolution": coin_resolution,
                }

            sources = search_result.get("response", {}).get("sources", [])
            if sources:
                await self.emitter.emit_sources(sources)

            # 4. Second-stage continuation flow (classify → maybe extract + fetch + calculate)
            continuation_result: dict[str, Any] | None = None
            if config.AGENT.enable_continuation_flow:
                # 4a. Short-circuit if search failed / has no evidence.
                search_resp = (
                    search_result.get("response", {}) if isinstance(search_result, dict) else {}
                )
                search_ok = (
                    isinstance(search_result, dict)
                    and search_result.get("success")
                    and (search_resp.get("final_response") or search_resp.get("evidence"))
                )
                if search_ok:
                    deps = self._continuation_deps()
                    classification = await continuation.classify_second_stage(
                        user_query=working_query,
                        search_result=search_result,
                        crypto_result=crypto_result,
                        deps=deps,
                    )
                    # 4b. Tighten gate: enable_second_stage AND confidence >= 0.7.
                    if (
                        classification.get("enable_second_stage")
                        and float(classification.get("confidence", 0)) >= 0.7
                    ):
                        await self.emitter.emit_step("Running 2nd-stage continuation", "Phase 2")
                        # 4c. Always extract — no is_generic gate.
                        extracted = await continuation.extract_coins_from_search(
                            user_query=working_query,
                            search_result=search_result,
                            category=classification.get("category", "general"),
                            deps=deps,
                        )
                        has_coins = bool(extracted.get("coins"))
                        needs_calc = bool(classification.get("needs_calculation"))
                        # 4d. Proceed even with empty coins when calculator is wanted.
                        if has_coins or needs_calc:
                            continuation_result = await continuation.execute_continuation_flow(
                                extracted_coins_result=extracted,
                                search_result=search_result,
                                classification=classification,
                                user_query=working_query,
                                base_crypto_result=crypto_result,
                                deps=deps,
                            )

            # 5. Final response — silently buffer the first LLM call. Output
            # is streamed to the user through the format pass below so they
            # only ever see one (formatted) response.
            final_context = await self._build_final_context(
                working_query, search_result, crypto_result, continuation_result
            )
            buffer: list[str] = []
            stream = await self.llm.chat.completions.create(
                model=config.LLM.final_response_model,
                messages=final_context,
                temperature=config.LLM.temperature,
                tool_choice="none",
                max_tokens=16000,
                stream=True,
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    buffer.append(delta)
            raw = "".join(buffer)

            # 5b. Deterministic citation + space post-processing.
            # When citations are disabled, strip all citation markup so the
            # format-pass LLM (and the user) never see it. Otherwise normalize
            # broken citation syntax to canonical `<Citation />` form.
            if not config.AGENT.enable_citations:
                raw = strip_citations(raw)
                raw = fix_space_formatting(raw)
            elif config.AGENT.enable_citation_postprocessing:
                raw = fix_citation_formatting(raw)
                raw = fix_space_formatting(raw)

            # 6. Format pass — stream the formatted output to the user.
            await self.emitter.emit_step("Polishing response", "Format pass")
            formatted_chunks: list[str] = []
            async for delta in self._format_final_response_stream(raw, working_query):
                formatted_chunks.append(delta)
                yield delta
            formatted = "".join(formatted_chunks)

            if formatted.strip():
                final_text = formatted
            else:
                # Format pass failed / returned empty — stream raw in chunks
                # so the user still sees the answer.
                chunk_size = 64
                for i in range(0, len(raw), chunk_size):
                    yield raw[i:i + chunk_size]
                final_text = raw

            # 7. Persist the interaction
            tracing.set_trace_output(root_span, final_text)
            session.add_interaction(query, final_text)
