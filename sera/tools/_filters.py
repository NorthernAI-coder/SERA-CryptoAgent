"""Tool-response filters.

SERA's tools call public APIs directly and would otherwise return the entire
raw response. These transforms reduce each response to a small, LLM-ready shape:
required chain/coin filters, top-N list limiting, field stripping (images /
socials / non-USD currencies), JSON-API denormalization, and time-series
downsampling.

Each transform is a pure function of the raw JSON body (what `r.json()` returns)
and produces the reduced payload that goes into
`{"success": True, "response": <reduced>}`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

# ---------------------------------------------------------------------------
# Shared pure helpers (ported from agents/crypto/data/utils.py)
# ---------------------------------------------------------------------------

# Image / social fields that bloat responses without helping analysis.
_NOISE_FIELDS = {
    "image_url",
    "image",
    "images",
    "thumb",
    "small",
    "large",
    "websites",
    "discord_url",
    "telegram_handle",
    "twitter_handle",
    "sparkline_in_7d",
    "sparkline",
}


def unix_to_iso8601(timestamp: int | float) -> str:
    """Convert a Unix timestamp (seconds) to an ISO 8601 UTC string."""
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def sample_data_points(data_list: list, max_points: int) -> list:
    """Downsample a series to <= max_points, preserving first, last, and trend.

    Always keeps the first and last point and evenly distributes the rest.
    Works on lists of dicts or lists of ``[timestamp, value]`` pairs since it
    only indexes.
    """
    if len(data_list) <= max_points:
        return data_list
    if max_points <= 2:
        return [data_list[0], data_list[-1]]

    total_items = len(data_list)
    points_to_distribute = max_points - 2
    step = (total_items - 2) / points_to_distribute

    sampled = [data_list[0]]
    for i in range(1, points_to_distribute):
        index = int(i * step) + 1
        if index < total_items - 1:
            sampled.append(data_list[index])
    sampled.append(data_list[-1])
    return sampled


def strip_fields(obj: Any, fields: set[str] = _NOISE_FIELDS) -> Any:
    """Recursively drop noise fields (images/socials/sparklines) from a payload."""
    if isinstance(obj, dict):
        return {k: strip_fields(v, fields) for k, v in obj.items() if k not in fields}
    if isinstance(obj, list):
        return [strip_fields(v, fields) for v in obj]
    return obj


def truncate_for_context(data: Any, max_items: int = 5) -> Any:
    """Structure-aware truncation fallback for un-ported / oversized responses.

    Caps lists to ``max_items`` (with an "N more items" marker), dicts to
    ``max_items*2`` keys, and strings to 5000 chars. Used as a last resort when a
    tool response is still huge after per-tool filtering, so the structure is
    preserved instead of cut mid-object.
    """
    if isinstance(data, list):
        if len(data) <= max_items:
            return data
        return data[:max_items] + [f"... ({len(data) - max_items} more items)"]
    if isinstance(data, dict):
        if len(data) <= max_items * 2:
            return data
        keys = list(data.keys())
        truncated = {k: data[k] for k in keys[:max_items]}
        truncated["_truncated_keys"] = f"... ({len(keys) - max_items} more keys)"
        return truncated
    if isinstance(data, str) and len(data) > 5000:
        return data[:5000] + f"... (truncated from {len(data)} chars)"
    return data


def _usd_only(price_changes: Any) -> Any:
    """Keep only the USD entry of a per-currency price-change map."""
    if isinstance(price_changes, dict):
        return {"usd": price_changes.get("usd")}
    return price_changes


# ---------------------------------------------------------------------------
# CoinGecko on-chain (GeckoTerminal) transforms
# ---------------------------------------------------------------------------


def filter_dex_pools(raw_json: dict[str, Any], limit: int = 10, page: int = 1) -> dict[str, Any]:
    """Denormalize a JSON-API DEX-pools response into flat pool objects.

    Builds lookup maps from the ``included`` array, dereferences each pool's
    relationships, keeps ~25 named fields, and slices to ``limit``. Requires the
    request to include ``include=base_token,quote_token,dex`` so ``included`` is
    present (otherwise token/dex/network fields resolve to ``None``).
    """
    token_map: dict[str, dict[str, Any]] = {}
    dex_map: dict[str, dict[str, Any]] = {}
    network_map: dict[str, dict[str, Any]] = {}

    for item in raw_json.get("included", []) or []:
        item_type = item.get("type")
        item_id = item.get("id")
        attributes = item.get("attributes", {})
        if item_type == "token":
            token_map[item_id] = {
                "name": attributes.get("name"),
                "symbol": attributes.get("symbol"),
                "address": attributes.get("address"),
                "decimals": attributes.get("decimals"),
                "coingecko_id": attributes.get("coingecko_coin_id"),
            }
        elif item_type == "dex":
            dex_map[item_id] = {"name": attributes.get("name")}
        elif item_type == "network":
            network_map[item_id] = {
                "name": attributes.get("name"),
                "coingecko_asset_platform_id": attributes.get("coingecko_asset_platform_id"),
            }

    pools = []
    for pool in raw_json.get("data", []) or []:
        attributes = pool.get("attributes", {})
        relationships = pool.get("relationships", {})

        base_token_id = relationships.get("base_token", {}).get("data", {}).get("id")
        quote_token_id = relationships.get("quote_token", {}).get("data", {}).get("id")
        dex_id = relationships.get("dex", {}).get("data", {}).get("id")
        network_id = relationships.get("network", {}).get("data", {}).get("id")

        transactions = attributes.get("transactions", {})
        volume_usd = attributes.get("volume_usd", {})
        price_changes = attributes.get("price_change_percentage", {})

        pools.append(
            {
                "id": pool.get("id"),
                "name": attributes.get("name"),
                "address": attributes.get("address"),
                "dex_id": dex_id,
                "dex_name": dex_map.get(dex_id, {}).get("name") if dex_id else None,
                "network_id": network_id,
                "network_name": network_map.get(network_id, {}).get("name") if network_id else None,
                "base_token_id": base_token_id,
                "base_token": token_map.get(base_token_id) if base_token_id else None,
                "quote_token_id": quote_token_id,
                "quote_token": token_map.get(quote_token_id) if quote_token_id else None,
                "base_token_price_usd": attributes.get("base_token_price_usd"),
                "quote_token_price_usd": attributes.get("quote_token_price_usd"),
                "fdv_usd": attributes.get("fdv_usd"),
                "market_cap_usd": attributes.get("market_cap_usd"),
                "reserve_in_usd": attributes.get("reserve_in_usd"),
                "pool_created_at": attributes.get("pool_created_at"),
                "price_changes": {
                    "5_minutes": price_changes.get("m5"),
                    "1_hour": price_changes.get("h1"),
                    "6_hours": price_changes.get("h6"),
                    "24_hours": price_changes.get("h24"),
                },
                "volume_usd": {
                    "1_hour": volume_usd.get("h1"),
                    "6_hours": volume_usd.get("h6"),
                    "24_hours": volume_usd.get("h24"),
                },
                "transactions": {
                    "1_hour": transactions.get("h1"),
                    "6_hours": transactions.get("h6"),
                    "24_hours": transactions.get("h24"),
                },
            }
        )

    return {"pools": pools[:limit], "page": page}


def filter_token_info(raw_json: dict[str, Any]) -> dict[str, Any]:
    """Strip images/socials from a token-info response."""
    return strip_fields(raw_json)


def filter_trending_coins(raw_json: dict[str, Any]) -> dict[str, Any]:
    """Strip images and keep USD-only price changes from trending coins."""
    coins = []
    for coin in raw_json.get("coins", []) or []:
        filtered = {k: v for k, v in coin.items() if k not in _NOISE_FIELDS}
        item = coin.get("item")
        if isinstance(item, dict):
            filtered_item = {}
            for key, value in item.items():
                if key in _NOISE_FIELDS:
                    continue
                if key == "data" and isinstance(value, dict):
                    filtered_item[key] = {
                        k: (_usd_only(v) if k == "price_change_percentage_24h" else v)
                        for k, v in value.items()
                        if k not in _NOISE_FIELDS
                    }
                else:
                    filtered_item[key] = value
            filtered["item"] = filtered_item
        coins.append(filtered)
    return {"coins": coins}


def format_exchange_tickers(tickers: list[dict], limit: int = 10) -> list[dict]:
    """Keep the top-N tickers with only the trading fields."""
    out = []
    for ticker in (tickers or [])[:limit]:
        out.append(
            {
                "pair": f"{ticker.get('base')}/{ticker.get('target')}",
                "price": ticker.get("last"),
                "volume": ticker.get("volume"),
                "target": ticker.get("target"),
                "trust_score": ticker.get("trust_score"),
                "bid_ask_spread": ticker.get("bid_ask_spread_percentage"),
                "converted_prices": ticker.get("converted_last", {}),
                "converted_volume": ticker.get("converted_volume", {}),
                "is_anomaly": ticker.get("is_anomaly"),
                "is_stale": ticker.get("is_stale"),
                "trade_url": ticker.get("trade_url"),
                "last_traded_at": ticker.get("last_traded_at"),
            }
        )
    return out


def sample_market_chart(raw_json: dict[str, Any], max_points: int = 100) -> dict[str, Any]:
    """Downsample CoinGecko market_chart arrays (prices/market_caps/total_volumes)."""
    out = {}
    for key in ("prices", "market_caps", "total_volumes"):
        series = raw_json.get(key)
        if isinstance(series, list):
            out[key] = sample_data_points(series, max_points)
        elif series is not None:
            out[key] = series
    return out or raw_json


# ---------------------------------------------------------------------------
# CoinGecko (general / v3) transforms
# ---------------------------------------------------------------------------


def filter_global(raw_json: dict[str, Any]) -> dict[str, Any]:
    """Extract the useful global-market fields, USD-only."""
    d = raw_json.get("data", {}) or {}
    return {
        "active_cryptocurrencies": d.get("active_cryptocurrencies"),
        "upcoming_icos": d.get("upcoming_icos"),
        "ongoing_icos": d.get("ongoing_icos"),
        "ended_icos": d.get("ended_icos"),
        "markets": d.get("markets"),
        "total_market_cap_usd": (d.get("total_market_cap") or {}).get("usd"),
        "total_volume_usd": (d.get("total_volume") or {}).get("usd"),
        "market_cap_percentage": d.get("market_cap_percentage"),
        "market_cap_change_percentage_24h_usd": d.get("market_cap_change_percentage_24h_usd"),
        "updated_at": d.get("updated_at"),
    }


def filter_historical_price(raw_json: dict[str, Any], vs_currency: str = "usd") -> dict[str, Any]:
    """Keep id/symbol/name + single-currency market_data."""
    md = raw_json.get("market_data") or {}
    out: dict[str, Any] = {
        "id": raw_json.get("id"),
        "symbol": raw_json.get("symbol"),
        "name": raw_json.get("name"),
    }
    if md:
        out["market_data"] = {
            "current_price": {vs_currency: (md.get("current_price") or {}).get(vs_currency)},
            "market_cap": {vs_currency: (md.get("market_cap") or {}).get(vs_currency)},
            "total_volume": {vs_currency: (md.get("total_volume") or {}).get(vs_currency)},
        }
    return out


# ---------------------------------------------------------------------------
# Arkham transforms
#
# These operate on Arkham's native field names (arkhamEntity, usd, balance,
# historicalUSD, ...). Each transform degrades gracefully (returns
# strip_fields(raw) when the expected keys are absent) rather than producing an
# empty result.
# ---------------------------------------------------------------------------


def filter_wallet_balances(
    raw_json: dict[str, Any], limit: int = 40, sort_by: str = "usd_value"
) -> dict[str, Any]:
    """Top-N non-zero token holdings with allocation % and a summary."""
    if not isinstance(raw_json, dict) or "balances" not in raw_json:
        return strip_fields(raw_json)

    limit = min(limit, 40)

    address_info: dict[str, Any] = {"entity_name": None, "entity_type": None, "entity_id": None}
    for _chain, addresses in (raw_json.get("addresses") or {}).items():
        if isinstance(addresses, dict):
            for _addr, addr_data in addresses.items():
                entity = (addr_data or {}).get("arkhamEntity") or {}
                if entity:
                    address_info.update(
                        {
                            "entity_name": entity.get("name", "Unknown"),
                            "entity_type": entity.get("type", ""),
                            "entity_id": entity.get("id", ""),
                        }
                    )
                    break

    all_tokens = []
    total_usd_value = 0.0
    for chain, tokens in (raw_json.get("balances") or {}).items():
        for token in tokens or []:
            balance = token.get("balance", 0) or 0
            if balance > 0:
                usd_value = token.get("usd", 0) or 0
                all_tokens.append(
                    {
                        "chain": chain,
                        "symbol": token.get("symbol", ""),
                        "name": token.get("name", ""),
                        "balance": balance,
                        "usd_value": usd_value,
                        "price": token.get("price", 0),
                        "price_change_24h_percent": token.get("priceChange24hPercent", 0),
                    }
                )
                total_usd_value += usd_value

    for token in all_tokens:
        token["allocation_percentage"] = (
            token["usd_value"] / total_usd_value * 100 if total_usd_value > 0 else 0
        )

    key = "price" if sort_by == "price" else "usd_value"
    top_tokens = sorted(all_tokens, key=lambda x: x.get(key, 0), reverse=True)[:limit]
    top_usd = sum(t["usd_value"] for t in top_tokens)

    return {
        "address_info": address_info,
        "top_tokens": top_tokens,
        "sort_criteria": sort_by,
        "summary": {
            "total_usd_value": total_usd_value,
            "top_tokens_usd_value": top_usd,
            "total_tokens_count": len(all_tokens),
            "chains_with_tokens": len({t["chain"] for t in all_tokens}),
            "top_tokens_percentage": (top_usd / total_usd_value * 100 if total_usd_value > 0 else 0),
        },
    }


def _entity_name(addr_info: Any) -> str | None:
    """Resolve an Arkham address object to a readable 'Name: addr' label."""
    if not isinstance(addr_info, dict):
        return None
    data = addr_info["address"] if isinstance(addr_info.get("address"), dict) else addr_info
    name = (data.get("arkhamEntity") or {}).get("name") or (data.get("arkhamLabel") or {}).get("name")
    addr = data.get("address") if isinstance(data.get("address"), str) else None
    if name and addr:
        return f"{name}: {addr}"
    return name or addr


def _entities(single: Any, multiple: Any) -> list[str]:
    out: list[str] = []
    if isinstance(multiple, list):
        for a in multiple:
            n = _entity_name(a)
            if n:
                out.append(n)
    elif single is not None:
        n = _entity_name(single)
        if n:
            out.append(n)
    return out[:3]


def filter_transfers(raw_json: dict[str, Any], limit: int = 40) -> dict[str, Any]:
    """Top-N transfers with key fields + resolved entity names."""
    transfers = raw_json.get("transfers") if isinstance(raw_json, dict) else None
    if not isinstance(transfers, list):
        return strip_fields(raw_json)

    out = []
    for tx in transfers[:limit]:
        historical_usd = float(tx.get("historicalUSD", 0) or 0)
        unit_value = float(tx.get("unitValue", 0) or 0)
        out.append(
            {
                "usd_value": historical_usd,
                "token_symbol": tx.get("tokenSymbol", tx.get("tokenId", tx.get("chain", ""))),
                "volume": unit_value,
                "price_per_unit": historical_usd / unit_value if unit_value > 0 else 0,
                "from_entities": _entities(tx.get("fromAddress"), tx.get("fromAddresses")),
                "to_entities": _entities(tx.get("toAddress"), tx.get("toAddresses")),
                "timestamp": tx.get("blockTimestamp"),
                "chain": tx.get("chain"),
            }
        )
    return {"top_transactions": out}


# ---------------------------------------------------------------------------
# Coinglass transforms (data points use time/open/high/low/close)
# ---------------------------------------------------------------------------


def _ohlc_points(raw_json: dict[str, Any]) -> list[dict]:
    """Pull the list of OHLC points out of a Coinglass response."""
    data = raw_json.get("data") if isinstance(raw_json, dict) else None
    return data if isinstance(data, list) else []


def funding_rate_closest_to_midday(raw_json: dict[str, Any]) -> dict[str, Any]:
    """Pick the funding-rate point nearest midday."""
    points = _ohlc_points(raw_json)
    if not points:
        return raw_json
    target = None
    for p in points:
        ts = p.get("time")
        if ts is None:
            continue
        dt = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
        noon_delta = abs(dt.hour - 12)
        if target is None or noon_delta < target[0]:
            target = (noon_delta, p, dt)
    if target is None:
        return raw_json
    _, p, dt = target
    return {
        "closest_match": {
            "date": dt.isoformat(),
            "timestamp_ms": p.get("time"),
            "funding_rate": float(p.get("close", 0) or 0),
            "open": float(p.get("open", 0) or 0),
            "high": float(p.get("high", 0) or 0),
            "low": float(p.get("low", 0) or 0),
            "close": float(p.get("close", 0) or 0),
        }
    }


def sample_ohlc(raw_json: dict[str, Any], max_points: int = 52) -> dict[str, Any]:
    """Downsample a Coinglass OHLC `data` array, preserving trend (funding trend)."""
    points = _ohlc_points(raw_json)
    if not points:
        return raw_json
    out = dict(raw_json)
    out["data"] = sample_data_points(points, max_points)
    return out
