"""Two-stage / continuation flow + calculator phase.

The continuation flow runs AFTER the initial crypto data task and EXA search
complete. Two trigger conditions (either is sufficient):

  1. **Generic query**: the user asked for a category ("top AI coins") without
     naming specific coins. Search results mentioned concrete tokens — we
     extract them and fetch API data for those.
  2. **Calculation required**: the user wants math (average, sum, ratio) that
     the search results don't already compute.

When triggered, this module runs Phase 2A (API tool calls for extracted coins)
and/or Phase 2B (calculator). Results merge into the final response context as
`second_stage_context`.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

import structlog
from openai import AsyncOpenAI

from sera import config
from sera.emitter import ConsoleEmitter
from sera.prompts.continuation_prompts import (
    CLASSIFY_SYSTEM_PROMPT,
    build_classify_user_prompt,
    build_extract_user_prompt,
)
from sera.prompts.data_fetcher import (
    CALCULATOR_PHASE_SYSTEM_PROMPT,
    DATA_FETCHER_PROMPT,
    SECOND_STAGE_TOOL_CALLER_PREFIX,
)
from sera.schema import function_to_schema
from sera.tools import ToolRegistry

logger = structlog.stdlib.get_logger(__name__)


# ---------------------------------------------------------------------------
# Tool schemas used by the LLM-as-classifier and LLM-as-coin-extractor calls
# ---------------------------------------------------------------------------
_CLASSIFICATION_TOOL = {
    "type": "function",
    "function": {
        "name": "classify_second_stage",
        "description": "Classify whether to enable the 2nd stage (continuation flow) based on query analysis",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "enable_second_stage": {
                    "type": "boolean",
                    "description": "True if either condition is met (generic query OR calculation needed)",
                },
                "is_generic": {
                    "type": "boolean",
                    "description": "True if query is generic (asks for 'top X', 'best', category without specific coins)",
                },
                "can_fetch_api_data": {
                    "type": "boolean",
                    "description": "True if search results mention specific coins that can be fetched from APIs",
                },
                "needs_calculation": {
                    "type": "boolean",
                    "description": "True if query requires mathematical calculation not available in search results",
                },
                "confidence": {
                    "type": "number",
                    "description": "Confidence score from 0.0 to 1.0",
                },
                "reasoning": {
                    "type": "string",
                    "description": (
                        "Detailed step-by-step reasoning: (1) what user asks, "
                        "(2) what data exists, (3) what's missing/needs computation. "
                        "If calculation needed, list ALL calculation components explicitly."
                    ),
                },
                "category": {
                    "type": "string",
                    "enum": ["ai_coins", "defi", "gaming", "meme", "nft", "layer1", "layer2", "general"],
                    "description": "Category of the cryptocurrency query",
                },
            },
            "required": [
                "enable_second_stage",
                "is_generic",
                "can_fetch_api_data",
                "needs_calculation",
                "confidence",
                "reasoning",
                "category",
            ],
            "additionalProperties": False,
        },
    },
}

_EXTRACTION_TOOL = {
    "type": "function",
    "function": {
        "name": "extract_coins",
        "description": "Extract cryptocurrency names that directly answer the user's query from search evidence",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "coins": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of coin symbols or names that answer the user's query (e.g., ['BTC', 'ETH', 'SOL'])",
                },
                "confidence": {
                    "type": "number",
                    "description": "Confidence score from 0.0 to 1.0",
                },
                "reasoning": {
                    "type": "string",
                    "description": "Brief explanation of which coins were selected and why they answer the query",
                },
            },
            "required": ["coins", "confidence", "reasoning"],
            "additionalProperties": False,
        },
    },
}


@dataclass
class ContinuationDeps:
    """Bundle the things continuation flow needs from the agent (avoids tight coupling)."""

    llm: AsyncOpenAI
    emitter: ConsoleEmitter
    tool_map: Mapping[str, Callable]
    rag_select: Callable[[str], Any]  # async (query) -> Mapping[str, Callable]
    safe_call_args: Callable[[Callable, dict], dict]
    call_one_tool: Callable[..., Any]  # async (tool_call) -> dict
    classify_model: str = field(default_factory=lambda: config.LLM.final_response_model)
    extract_model: str = field(default_factory=lambda: config.LLM.final_response_model)
    fetch_model: str = field(default_factory=lambda: config.LLM.model)


# ---------------------------------------------------------------------------
# Helpers — context assembly
# ---------------------------------------------------------------------------
def _summarize_tool_context(tool_call_context: list, max_items: int = 10, chars: int = 500) -> list[str]:
    """Pull successful tool results out of a chat-completion context list."""
    summary: list[str] = []
    for message in tool_call_context:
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
        response = tool_result.get("response", tool_result)
        if response:
            summary.append(f"- {tool_name}: {json.dumps(response, default=str, ensure_ascii=False)[:chars]}")
        if len(summary) >= max_items:
            break
    return summary


def _evidence_text(search_result: dict[str, Any], cap: int = 20000) -> str:
    """Extract the raw text from an EXA / sentient search response."""
    if search_result.get("has_evidence") and search_result.get("evidence"):
        return str(search_result["evidence"])[:cap]
    return str(search_result.get("response", {}).get("final_response", ""))[:cap]


# ---------------------------------------------------------------------------
# Phase 0: classification
# ---------------------------------------------------------------------------
async def classify_second_stage(
    user_query: str,
    search_result: dict[str, Any],
    crypto_result: dict[str, Any],
    deps: ContinuationDeps,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """LLM-as-classifier — decides whether to enable the 2nd stage."""
    await deps.emitter.emit_plan("Analyzing query requirements...")

    context_parts: list[str] = []
    evidence = _evidence_text(search_result)
    if evidence:
        context_parts.append("## Search Results:\n" + evidence)

    summary = _summarize_tool_context(crypto_result.get("tool_call_context", []) or crypto_result.get("tool_call_results", []))
    if summary:
        context_parts.append("\n## API Data (from initial crypto task):\n" + "\n".join(summary))

    resolved = crypto_result.get("coin_resolution", {}).get("resolved_coins", {}) or {}
    if resolved:
        coin_info = [
            f"- {d.get('name', '?')} ({(d.get('symbol') or '?').upper()}) - ID: {d.get('id', '?')}"
            for d in resolved.values()
        ]
        context_parts.append("\n## Identified Coins:\n" + "\n".join(coin_info))

    full_context = "\n".join(context_parts)

    classification_prompt = build_classify_user_prompt(user_query, full_context)

    try:
        completion = await deps.llm.chat.completions.create(
            model=deps.classify_model,
            messages=[
                {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
                {"role": "user", "content": classification_prompt},
            ],
            temperature=temperature,
            tools=[_CLASSIFICATION_TOOL],
            tool_choice={"type": "function", "function": {"name": "classify_second_stage"}},
            max_tokens=5000,
        )
        tool_calls = completion.choices[0].message.tool_calls or []
        if not tool_calls:
            raise ValueError("No tool call returned from classification")
        raw = (tool_calls[0].function.arguments or "{}").replace("<|call|>", "").strip()
        classification = json.loads(raw)
        logger.info(
            "second-stage classification",
            enable=classification.get("enable_second_stage"),
            is_generic=classification.get("is_generic"),
            needs_calc=classification.get("needs_calculation"),
            confidence=classification.get("confidence"),
        )
        return classification
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("classification failed; defaulting to no 2nd stage", error=str(e))
        return {
            "enable_second_stage": False,
            "is_generic": False,
            "can_fetch_api_data": False,
            "needs_calculation": False,
            "confidence": 0.0,
            "reasoning": f"Classification failed: {e}",
            "category": "general",
        }


# ---------------------------------------------------------------------------
# Phase 0.5: coin extraction from search
# ---------------------------------------------------------------------------
async def extract_coins_from_search(
    user_query: str,
    search_result: dict[str, Any],
    category: str,
    deps: ContinuationDeps,
    max_coins: int = 5,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """LLM-as-extractor — pulls coin tickers/names from search evidence."""
    evidence = _evidence_text(search_result)
    if not evidence:
        return {"coins": [], "confidence": 0.0, "reasoning": "No search evidence"}

    extraction_prompt = build_extract_user_prompt(user_query, category, evidence, max_coins)

    try:
        completion = await deps.llm.chat.completions.create(
            model=deps.extract_model,
            messages=[{"role": "user", "content": extraction_prompt}],
            temperature=temperature,
            tools=[_EXTRACTION_TOOL],
            tool_choice={"type": "function", "function": {"name": "extract_coins"}},
            max_tokens=1500,
        )
        tool_calls = completion.choices[0].message.tool_calls or []
        if not tool_calls:
            raise ValueError("No tool call returned from extraction")
        raw = (tool_calls[0].function.arguments or "{}").replace("<|call|>", "").strip()
        result = json.loads(raw)
        coins = result.get("coins", [])
        logger.info("extracted coins from search", count=len(coins), coins=coins[:5])
        return result
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("coin extraction failed", error=str(e))
        return {"coins": [], "confidence": 0.0, "reasoning": f"Extraction failed: {e}"}


# ---------------------------------------------------------------------------
# Phase 2B: calculator phase
# ---------------------------------------------------------------------------
async def execute_calculator_phase(
    user_query: str,
    classification: dict[str, Any],
    search_result: dict[str, Any],
    phase1_crypto_result: dict[str, Any],
    phase2_crypto_result: dict[str, Any] | None,
    deps: ContinuationDeps,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Phase 2B: forced calculator tool call using accumulated data context."""
    await deps.emitter.emit_step("Performing calculation", "calculator")

    calculator_fn = ToolRegistry.calculator_tool()
    calc_schema = function_to_schema(calculator_fn, strict=True)

    context_parts: list[str] = [f'**User Query:** "{user_query}"']
    if classification.get("reasoning"):
        context_parts.append(f"\n**2nd Stage Analysis (Why Calculator Is Needed):**\n{classification['reasoning']}")

    evidence = _evidence_text(search_result)
    if evidence:
        context_parts.append("\n## Search Results:\n" + evidence)

    combined: list[str] = []
    for result in (phase1_crypto_result, phase2_crypto_result):
        if not result:
            continue
        combined.extend(_summarize_tool_context(result.get("tool_call_context", []), max_items=20, chars=1000))
    if combined:
        context_parts.append("\n## API Data (All Available Data):\n" + "\n".join(combined[:20]))

    coins_info: list[str] = []
    for result in (phase1_crypto_result, phase2_crypto_result):
        if not result:
            continue
        for data in (result.get("coin_resolution", {}).get("resolved_coins", {}) or {}).values():
            coins_info.append(
                f"- {data.get('name', '?')} ({(data.get('symbol') or '?').upper()}) - ID: {data.get('id', '?')}"
            )
    if coins_info:
        context_parts.append("\n## Identified Coins:\n" + "\n".join(coins_info))

    full_context = "\n".join(context_parts) + """

**Task:**
Based on the data above, perform the calculation identified in the 2nd stage analysis.

**Instructions:**
1. Review the 2nd Stage Analysis to understand what calculation is needed
2. Extract the relevant numeric values from the API Data section
3. Build the mathematical expression with actual numbers (NOT variables)
4. Call the calculate_expression tool with the complete expression and a reasoning parameter

Remember: The calculator ONLY accepts numeric constants, not variable names."""

    try:
        completion = await deps.llm.chat.completions.create(
            model=deps.classify_model,
            messages=[
                {"role": "system", "content": CALCULATOR_PHASE_SYSTEM_PROMPT},
                {"role": "user", "content": full_context},
            ],
            tools=[calc_schema],
            tool_choice="auto",
            temperature=temperature,
            max_tokens=5000,
        )
        msg = completion.choices[0].message
        tool_calls = msg.tool_calls or []
        if not tool_calls:
            logger.info("calculator phase: LLM declined to call calculator")
            return {"success": True, "tool_call_context": [], "tool_call_results": []}

        tool_context: list[dict] = []
        tool_results: list[dict] = []
        for tc in tool_calls:
            try:
                args = json.loads((tc.function.arguments or "{}").replace("<|call|>", "").strip())
            except json.JSONDecodeError:
                args = {}
            try:
                result = await calculator_fn(**deps.safe_call_args(calculator_fn, args))
            except Exception as e:  # pylint: disable=broad-exception-caught
                result = {"success": False, "error": str(e), "expression": args.get("expression", "")}
            tool_message = {
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(
                    {"tool_name": "calculate_expression", "tool_arguments": args, "tool_result": result},
                    default=str,
                    ensure_ascii=False,
                ),
            }
            tool_context.append(tool_message)
            tool_results.append(tool_message)
            await deps.emitter.emit_tool_call("calculate_expression", args)
            await deps.emitter.emit_tool_result("calculate_expression", bool(result.get("success")))

        return {"success": True, "tool_call_context": tool_context, "tool_call_results": tool_results}

    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("calculator phase failed", error=str(e))
        return {"success": False, "error": str(e), "tool_call_context": [], "tool_call_results": []}


# ---------------------------------------------------------------------------
# Phase 2: continuation flow (Phase 2A + Phase 2B orchestration)
# ---------------------------------------------------------------------------
async def execute_continuation_flow(
    extracted_coins_result: dict[str, Any],
    search_result: dict[str, Any],
    classification: dict[str, Any],
    user_query: str,
    base_crypto_result: dict[str, Any],
    deps: ContinuationDeps,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Phase 2A: resolve extracted coins → tool-call for their data.
    Then (optionally) Phase 2B: calculator if `needs_calculation`.
    """
    is_generic = bool(classification.get("is_generic"))
    needs_calc = bool(classification.get("needs_calculation"))
    reasoning = classification.get("reasoning", "")
    confidence = float(classification.get("confidence", 0.0))

    parts = ["**2nd Stage Context:**"]
    if is_generic and needs_calc:
        parts.append("This query requires both API data fetching (for specific coins from search) AND mathematical calculations.")
    elif is_generic:
        parts.append("This query is generic - specific coins were identified from search results and API data needs to be fetched.")
    elif needs_calc:
        parts.append("This query requires mathematical calculations that are not available in the search results.")
    if reasoning:
        parts.append(f"Reasoning: {reasoning}")
    if is_generic and needs_calc:
        parts.append("You should: (1) Use API tools to fetch data for the identified coins, (2) Use calculator for any mathematical operations.")
    elif is_generic:
        parts.append("You should: Use API tools to fetch comprehensive data for the identified coins.")
    elif needs_calc:
        parts.append("You should: Use the calculator tool to perform required mathematical operations on available data.")
    second_stage_context = "\n".join(parts)

    coin_names: list[str] = extracted_coins_result.get("coins", []) if extracted_coins_result else []
    resolved_coins: dict[str, dict] = {}

    # Phase 2A.1: resolve extracted coins via get_coin_info
    if coin_names:
        await deps.emitter.emit_plan(f"Discovered coins from search context: {', '.join(coin_names[:5])}")
        try:
            resolver_fn = ToolRegistry.coin_resolution_tools()["get_coin_info"]
            resolver_result = await resolver_fn(coin_names=",".join(coin_names))
            if resolver_result.get("success"):
                for symbol_key, info in (resolver_result.get("response", {}).get("result", {}) or {}).items():
                    if isinstance(info, dict) and info.get("id"):
                        resolved_coins[symbol_key] = {
                            "id": info["id"],
                            "symbol": info.get("symbol", symbol_key),
                            "name": info.get("name", symbol_key),
                        }
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.warning("coin resolution in continuation failed", error=str(e))

    # Deduplicate against 1st-stage coins
    first_stage_ids = {
        c.get("id")
        for c in (base_crypto_result.get("coin_resolution", {}).get("resolved_coins", {}) or {}).values()
        if c.get("id")
    }
    if first_stage_ids:
        resolved_coins = {k: v for k, v in resolved_coins.items() if v.get("id") not in first_stage_ids}

    # Decide: skip Phase 2A tool calls?
    skip_phase_2a_fetch = (not is_generic) and needs_calc
    phase_2a_context: list[dict] = []

    if resolved_coins and not skip_phase_2a_fetch:
        enhanced_query = (
            f"For {', '.join(c['name'] for c in resolved_coins.values())}, "
            "provide additional market data and metrics"
        )
        try:
            rag_tools = await deps.rag_select(enhanced_query)
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.warning("RAG selection in continuation failed", error=str(e))
            rag_tools = {}

        if rag_tools:
            tool_schemas = [function_to_schema(rag_tools[n], strict=True) for n in rag_tools]
            system_prompt = SECOND_STAGE_TOOL_CALLER_PREFIX + DATA_FETCHER_PROMPT
            user_prompt = f"""# PHASE 1: API Data Fetching for Extracted Coins

{second_stage_context}

**Extracted Coins:**
{json.dumps([{"id": c["id"], "symbol": c["symbol"], "name": c["name"]} for c in resolved_coins.values()], indent=2, ensure_ascii=False)}

**Your Task (Phase 1 - API Data Fetching):**
Fetch comprehensive market data and metrics for the extracted coins listed above.
Use up to 4-6 API tools in parallel to gather all necessary data.
Focus on: prices, market metrics, volume, trading data, and comparative information.

**Note:** This is Phase 1 - data fetching only. If calculations are needed, they will be handled in Phase 2.

**Enhanced Query:** {enhanced_query}"""

            context: list[dict] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            try:
                completion = await deps.llm.chat.completions.create(
                    model=deps.fetch_model,
                    messages=context,
                    tools=tool_schemas,
                    tool_choice="auto",
                    temperature=temperature,
                    max_tokens=4000,
                )
            except Exception as e:  # pylint: disable=broad-exception-caught
                logger.warning("Phase 2A LLM call failed", error=str(e))
                completion = None

            if completion is not None:
                msg = completion.choices[0].message
                if msg.tool_calls:
                    context.append(
                        {
                            "role": "assistant",
                            "content": msg.content or "",
                            "tool_calls": [
                                {
                                    "id": tc.id,
                                    "type": "function",
                                    "function": {
                                        "name": tc.function.name,
                                        "arguments": tc.function.arguments,
                                    },
                                }
                                for tc in msg.tool_calls
                            ],
                        }
                    )
                    results = await asyncio.gather(*(deps.call_one_tool(tc) for tc in msg.tool_calls))
                    context.extend(results)
            phase_2a_context = context[2:]  # drop system + user

    phase_2a_result = {
        "success": True,
        "coin_resolution": {"status": "coins-resolved", "resolved_coins": resolved_coins},
        "tool_call_context": phase_2a_context,
        "tool_call_results": phase_2a_context,
    }

    # Phase 2B: calculator (when needs_calc and confidence high enough)
    phase_2b_context: list[dict] = []
    if needs_calc and confidence >= 0.7:
        calc_result = await execute_calculator_phase(
            user_query=user_query,
            classification=classification,
            search_result=search_result,
            phase1_crypto_result=base_crypto_result,
            phase2_crypto_result=phase_2a_result,
            deps=deps,
            temperature=temperature,
        )
        if calc_result.get("success"):
            phase_2b_context = calc_result.get("tool_call_context", [])

    return {
        "success": True,
        "second_stage_context": second_stage_context,
        "coin_resolution": {"status": "coins-resolved", "resolved_coins": resolved_coins},
        "tool_call_context": phase_2a_context + phase_2b_context,
        "tool_call_results": phase_2a_context + phase_2b_context,
        "source": "continuation",
    }
