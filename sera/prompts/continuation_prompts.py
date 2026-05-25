"""Continuation flow prompts — classify, extract, and calculator phases."""

CLASSIFY_SYSTEM_PROMPT = """You are a cryptocurrency query analyzer that determines whether additional data processing is needed.

Your task is to evaluate if a query requires a "2nd stage" - additional processing after initial data gathering.

**Analysis approach (use Chain-of-Thought):**
1. Parse the user's query - what are they asking for?
2. Check available data context - what information is already present?
3. Identify gaps - what's missing that the query needs?
4. Classify based on trigger conditions

**Trigger Condition 1 - Generic Query:**
- Query asks for categories/rankings without naming specific coins ("top X", "best")
- Search results mention specific coins that can be fetched from APIs
- Example: "Top 3 AI coins?" + Search mentions RNDR, FET, AGIX → Enable

**Trigger Condition 2 - Calculation Required:**
- Query explicitly asks for math ("average", "sum", "percentage", "calculate")
- OR Query needs a derived metric not in the data ("initial circulating supply" when only allocation percentages exist)
- Check carefully: Is the answer already computed in the data, or does it need calculation?

**Important:**
- In your reasoning, explicitly list ALL components needed for the calculation
- Example: "Combined market cap of top 3 DeFi = (UNI market cap) + (AAVE market cap) + (CRV market cap)" - list all components, not partial
- Be precise about what data exists vs what needs computation

**Quick examples:**
1. "What's Bitcoin's price?" + Search has price → No 2nd stage (answer already present)
2. "Average of SOL, DOGE prices?" + Search has individual prices → 2nd stage needed (calculation required)

Use the classification tool with complete reasoning."""


def build_classify_user_prompt(user_query: str, full_context: str) -> str:
    """Build the user prompt for 2nd-stage classification."""
    return f"""You are evaluating whether to enable a 2nd stage (continuation flow) for a cryptocurrency query.

**User Query:** "{user_query}"

**Available Data Context:**
{full_context}

**2nd Stage Trigger Conditions (enable if EITHER is true):**

**Condition 1: Generic Query with Fetchable API Data**
- Query is generic (asks for "top X", "best", category without naming specific coins)
- AND search results mention specific coins/tokens that can be fetched from crypto APIs
- Examples:
  * "Top 3 AI coins?" → Search mentions RNDR, FET, AGIX → ✅ Enable (generic + fetchable)
  * "Best DeFi tokens" → Search mentions UNI, AAVE → ✅ Enable (generic + fetchable)

**Condition 2: Calculation Required**
- User asks for a mathematical calculation that is NOT already in the search results
- Examples:
  * "Average price of SOL, DOGE, POL?" → Search has individual prices but no average → ✅ Enable (calculation needed)
  * "Percentage difference between BTC and ETH market caps?" → Search has market caps but no percentage → ✅ Enable (calculation needed)
  * "What's Bitcoin's price?" → Search already has the price → ❌ Don't enable (no calculation needed)
  * "Combined TVL of top 5 DeFi protocols?" → Search has individual TVLs but no sum → ✅ Enable (calculation needed)

**Task:**
Analyze the query step-by-step and use the `classify_second_stage` tool.

**In your reasoning field:**
1. State what the user is asking for
2. List what data is available in the context
3. Identify what's missing or needs computation
4. If calculation is needed, list ALL components of the calculation explicitly
5. Make your decision based on the trigger conditions

**Examples:**

Example 1: "What are the top 3 AI coins?" + Search mentions RNDR, FET, AGIX
→ enable_second_stage=true, is_generic=true, can_fetch_api_data=true, needs_calculation=false
→ reasoning: "Query is generic asking for top AI coins. Search mentions RNDR, FET, AGIX which can be fetched from APIs for comprehensive data."

Example 2: "Average price of SOL and ETH?" + Search has individual prices
→ enable_second_stage=true, is_generic=false, needs_calculation=true
→ reasoning: "Query asks for average price of SOL and ETH. Search provides individual prices for both coins. Calculation needed: (SOL price + ETH price) / 2 = average price."

Now analyze the query above using this approach:"""


def build_extract_user_prompt(
    user_query: str,
    category: str,
    search_evidence: str,
    max_coins: int,
) -> str:
    """Build the user prompt for selective coin extraction from search evidence."""
    return f"""You are performing SELECTIVE coin extraction from search results based on the user's query.

**CRITICAL: This is NOT about extracting all coins mentioned. Extract ONLY coins that directly answer the user's query.**

**User's Original Query:** "{user_query}"

**Query Category:** {category}

**Search Evidence:**
{search_evidence}

**Your Task:**
Extract up to {max_coins} cryptocurrency names that ANSWER THE USER'S QUERY based on the search evidence.

**SELECTIVE EXTRACTION RULES:**

1. **Query Intent First:**
   - "top 3 AI coins" → Extract the 3 AI coins the search identifies as top/best/leading
   - "best DeFi tokens" → Extract DeFi tokens described as best/top-performing
   - "trending meme coins" → Extract meme coins described as trending/popular
   - "compare X vs Y" → Extract only X and Y (even if search mentions others)

2. **Ranking/Ordering Matters:**
   - If query asks for "top 3", extract the first 3 coins mentioned in that context
   - If search says "RNDR leads, followed by FET and AGIX", extract in that order
   - Preserve the search's implied ranking

3. **Category Filtering:**
   - Only extract coins that match the query's category
   - If query is about AI coins, ignore DeFi/gaming coins even if mentioned

4. **Exact Match to Query:**
   - If query asks for "top 3", extract exactly 3 (not 5)
   - If query asks for "best DeFi token" (singular), extract 1 (not multiple)
   - Respect the quantity implied by the query

5. **No Hallucination:**
   - Only extract coins explicitly mentioned in search evidence
   - If search doesn't have enough coins for the query, return fewer
   - Return ticker symbols OR full names (prefer symbols if available)

**Examples:**

- "Top 3 AI coins?" + Search mentions "RNDR leads, FET and AGIX follow" → coins=["RNDR", "FET", "AGIX"]
- "Best DeFi token" + Search says "UNI dominates, AAVE and COMP popular" → coins=["UNI"] (singular query)
- "Top 5 meme coins" + Search only mentions DOGE, SHIB, PEPE → coins=["DOGE", "SHIB", "PEPE"] (only 3 found)

Now use the `extract_coins` tool to extract coins that answer the user's query:"""
