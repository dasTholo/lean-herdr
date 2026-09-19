"""Rank a consumer's OpenRouter endpoints: fetch, filter, re-price, order (spec 6.3).

Deterministic -- one GET per model and a comparison of numbers, no server tool and no model in
between (spec 1.2 D1). The fetch runs at most every `max_age_min` per model; the ranking itself
is built from the stock on every call (D8). Without an OpenRouter key nothing is fetched and
nothing is written (D3), but the stock is still ranked for `providers list`.
"""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr import openrouter
from lean_herdr.providers import observe, pricing, store
from lean_herdr.providers.observe import Measures
from lean_herdr.providers.pricing import Request
from lean_herdr.settings import ProvidersSettings

FETCH_TIMEOUT_S = 3.0

#: The consumer name of an `[llm]` model: `llm:<slug>` (spec 6.2).
LLM_PREFIX = "llm:"


@dataclass(frozen=True)
class Candidate:
    """One endpoint as ranked for one consumer. Prices in dollars per million tokens."""

    tag: str
    provider_name: str | None
    status: int | None
    quantization: str | None
    mix_price: float | None
    effective_price: float | None
    throughput: float | None
    latency_s: float | None
    excluded: str | None
    unknown_override: bool
    measures: Measures
    endpoint: dict[str, Any]


@dataclass(frozen=True)
class Ranking:
    """The passing candidates in rank order, then the excluded ones by tag."""

    reason: str | None
    candidates: list[Candidate]
    provider: dict[str, Any] | None
    mix: dict[str, Any]


def required_parameter(consumer: str) -> str:
    """`reasoning` for an `llm:` consumer, `tools` for an opencode role (spec 6.2)."""
    return "reasoning" if consumer.startswith(LLM_PREFIX) else "tools"


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _p50(block: Any) -> float | None:
    return _number(block.get("p50")) if isinstance(block, dict) else None


def _row(endpoint: Mapping[str, Any]) -> dict[str, Any]:
    """One endpoint of the answer as a row of the `endpoint` table (spec 3)."""
    pricing_ = endpoint.get("pricing")
    prices = pricing_ if isinstance(pricing_, dict) else {}
    overrides = prices.get("overrides")
    workloads = endpoint.get("perf_last_30m_by_workload")
    text = workloads.get("text_generation") if isinstance(workloads, dict) else None
    if isinstance(text, dict):
        throughput, latency = _p50(text.get("throughput")), _p50(text.get("latency"))
        count = text.get("request_count")
        requests = count if isinstance(count, int) and not isinstance(count, bool) else None
    else:
        throughput = _p50(endpoint.get("throughput_last_30m"))
        latency = _p50(endpoint.get("latency_last_30m"))
        requests = None
    params = endpoint.get("supported_parameters")
    params = params if isinstance(params, list) else []
    name, quant = endpoint.get("provider_name"), endpoint.get("quantization")
    status, context = endpoint.get("status"), endpoint.get("context_length")
    return {
        "tag": endpoint["tag"],
        "provider_name": name if isinstance(name, str) else None,
        "quantization": quant if isinstance(quant, str) else None,
        "status": status if isinstance(status, int) and not isinstance(status, bool) else None,
        "prompt": pricing.as_price(prices.get("prompt")),
        "completion": pricing.as_price(prices.get("completion")),
        "cache_read": pricing.as_price(prices.get("input_cache_read")),
        "cache_write": pricing.as_price(prices.get("input_cache_write")),
        "discount": _number(prices.get("discount")),
        "overrides_json": json.dumps(overrides)
        if isinstance(overrides, list) and overrides
        else None,
        "uptime_30m": _number(endpoint.get("uptime_last_30m")),
        "uptime_1d": _number(endpoint.get("uptime_last_1d")),
        "throughput_p50": throughput,
        "latency_p50_ms": latency,
        "perf_requests": requests,
        "tools": int("tools" in params),
        "reasoning": int("reasoning" in params),
        "context_length": context
        if isinstance(context, int) and not isinstance(context, bool)
        else None,
    }


def parse_endpoints(payload: Any) -> list[dict[str, Any]] | None:
    """`data.endpoints[]` as table rows; None when the body is not that shape at all.

    Latency and throughput come from `perf_last_30m_by_workload.text_generation` when it is
    there, else from `latency_last_30m`/`throughput_last_30m` (spec 3, D17).
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    found = data.get("endpoints") if isinstance(data, dict) else None
    if not isinstance(found, list):
        return None
    return [
        _row(endpoint)
        for endpoint in found
        if isinstance(endpoint, dict) and isinstance(endpoint.get("tag"), str)
    ]


def _key(env: Any, auth_path: Any) -> str | None:
    """The OpenRouter key, or None -- also for one that would inject a header (as llm.complete)."""
    key = openrouter.api_key(env, auth_path)
    if not key or any(char in key for char in '"\\\n\r'):
        return None
    return key


def fetch(
    model: str, key: str, *, request: Any = openrouter.request
) -> list[dict[str, Any]] | None:
    """`GET /models/<slug>/endpoints` with the key, 3 s -- rows, or None. Never raises."""
    url = f"{openrouter.BASE_URL}/models/{urllib.parse.quote(model, safe='/:')}/endpoints"
    try:
        raw = request(url, headers={"Authorization": f"Bearer {key}"}, timeout_s=FETCH_TIMEOUT_S)
    except OSError, ValueError:
        return None
    if raw is None:
        return None
    try:
        payload = json.loads(raw)
    except ValueError:
        return None
    return parse_endpoints(payload)


def _requests(
    con: sqlite3.Connection,
    consumer: str,
    model: str,
    cfg: ProvidersSettings,
    *,
    at: float,
    db_path: Path | None,
) -> tuple[list[Request], dict[str, Any]]:
    """The requests to re-price, and the mix they make (spec 6.3 step 4)."""
    llm = consumer.startswith(LLM_PREFIX)
    mix: dict[str, Any] = {}
    if llm:
        found: list[Request] | None = observe.llm_requests(con, consumer, model, cfg)
        source = "llm"
    else:
        found = observe.opencode_requests(
            consumer, model, sessions=cfg.mix_sessions, db_path=db_path
        )
        source = "opencode"
        if found is None:
            mix["no_sessions"] = True
    if not found or sum(request.tokens for request in found) <= 0:
        found = [pricing.default_request(cfg, llm=llm, at=at)]
        source = "default"
    total = sum(request.tokens for request in found)
    mix["source"] = source
    mix["requests"] = len(found)
    for key in ("input", "cache_read", "cache_write", "output"):
        mix[key] = round(sum(getattr(request, key) for request in found) / total, 4)
    return found, mix


def _excluded(
    row: Mapping[str, Any],
    cfg: ProvidersSettings,
    required: str,
    throughput: float | None,
    latency_s: float | None,
    price: float | None,
) -> str | None:
    """Why this endpoint does not pass -- None when it does (spec 6.3 steps 2-3)."""
    if not row.get(required):
        return f"no_{required}"
    if (row.get("quantization") or "unknown") not in cfg.quantizations:
        return "quantization"
    if cfg.min_uptime > 0:
        uptimes = [
            float(value)
            for value in (row.get("uptime_30m"), row.get("uptime_1d"))
            if value is not None
        ]
        if not uptimes or min(uptimes) < cfg.min_uptime:
            return "uptime"
    if cfg.min_throughput_p50 > 0 and (throughput is None or throughput < cfg.min_throughput_p50):
        return "throughput"
    if cfg.max_latency_p50_s > 0 and (latency_s is None or latency_s > cfg.max_latency_p50_s):
        return "latency"
    if price is None:
        return "no_price"
    return None


def _candidate(
    con: sqlite3.Connection,
    row: Mapping[str, Any],
    model: str,
    requests: Sequence[Request],
    cfg: ProvidersSettings,
    required: str,
) -> Candidate:
    measured = observe.measures(con, model, row["tag"], cfg)
    mix, unknown = pricing.mix_price(row, requests)
    effective = None if mix is None else mix * observe.cost_factor(measured, cfg)
    throughput = observe.effective_throughput(measured, row, cfg)
    latency_ms = row.get("latency_p50_ms")
    latency_s = None if latency_ms is None else latency_ms / 1000.0
    return Candidate(
        tag=row["tag"],
        provider_name=row.get("provider_name"),
        status=row.get("status"),
        quantization=row.get("quantization"),
        mix_price=mix,
        effective_price=effective,
        throughput=throughput,
        latency_s=latency_s,
        excluded=_excluded(row, cfg, required, throughput, latency_s, effective),
        unknown_override=unknown,
        measures=measured,
        endpoint=dict(row),
    )


def _provider(passing: Sequence[Candidate], cfg: ProvidersSettings) -> dict[str, Any]:
    """The `provider` object as sent (spec 6.3 step 7). Latency in SECONDS, prices in $/M."""
    provider: dict[str, Any] = {
        "order": [candidate.tag for candidate in passing],
        "allow_fallbacks": True,
        "quantizations": list(cfg.quantizations),
    }
    if cfg.min_throughput_p50 > 0:
        provider["preferred_min_throughput"] = {"p50": cfg.min_throughput_p50}
    if cfg.max_latency_p50_s > 0:
        provider["preferred_max_latency"] = {"p50": cfg.max_latency_p50_s}
    if cfg.max_price_factor > 0:
        ceilings = [pricing.ceiling(candidate.endpoint) for candidate in passing]
        prompts = [prompt for prompt, _ in ceilings if prompt is not None]
        completions = [completion for _, completion in ceilings if completion is not None]
        if prompts and completions:
            provider["max_price"] = {
                "prompt": round(max(prompts) * 1_000_000 * cfg.max_price_factor, 6),
                "completion": round(max(completions) * 1_000_000 * cfg.max_price_factor, 6),
            }
    return provider


def rank(
    con: sqlite3.Connection,
    consumer: str,
    model: str,
    cfg: ProvidersSettings,
    *,
    force_fetch: bool = False,
    request: Any = openrouter.request,
    env: Any = None,
    auth_path: Any = None,
    now: Callable[[], float] = time.time,
    db_path: Path | None = None,
) -> Ranking:
    """The ranking of `model` for `consumer` (spec 6.3). Raises only `StoreError`."""
    stamp = now()
    key = _key(env, auth_path)
    if key is not None:
        last = store.last_fetch(con, model)
        if force_fetch or last is None or stamp - last >= cfg.max_age_min * 60:
            rows = fetch(model, key, request=request)
            if rows is not None:
                with store.transaction(con):
                    store.replace_endpoints(con, model, rows, fetched_at=stamp)
    stock = store.endpoints(con, model)
    requests, mix = _requests(con, consumer, model, cfg, at=stamp, db_path=db_path)
    required = required_parameter(consumer)
    candidates = [_candidate(con, row, model, requests, cfg, required) for row in stock]
    passing = sorted(
        (c for c in candidates if c.excluded is None),
        key=lambda c: (c.effective_price, c.tag),
    )
    excluded = sorted((c for c in candidates if c.excluded is not None), key=lambda c: c.tag)
    if key is None:
        reason: str | None = "no_key"
    elif not stock:
        reason = "no_endpoints"
    elif not passing:
        reason = "no_candidate"
    else:
        reason = None
    provider = _provider(passing, cfg) if passing else None
    return Ranking(reason, [*passing, *excluded], provider, mix)
