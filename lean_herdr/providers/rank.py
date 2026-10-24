"""Rank a consumer's OpenRouter endpoints: fetch, filter, re-price, order (spec 6.3).

Deterministic -- one GET per model and a comparison of numbers, no server tool and no model in
between (spec 1.2 D1). The fetch runs at most every `max_age_min` per model; the ranking itself
is built from the stock on every call (D8). Without an OpenRouter key nothing is fetched and
nothing is written (D3), but the stock is still ranked for `providers list`.
"""

from __future__ import annotations

import json
import operator
import os
import sqlite3
import tempfile
import time
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from lean_herdr.adapters import opencode, openrouter
from lean_herdr.providers import observe, pricing, store
from lean_herdr.providers.observe import Measures
from lean_herdr.providers.pricing import Request
from lean_herdr.settings import ProvidersSettings

FETCH_TIMEOUT_S = 3.0

#: The consumer name of an `[llm]` model: `llm:<slug>` (spec 6.2).
LLM_PREFIX = "llm:"

#: Under this uptime in percent -- the worse of the two windows -- an endpoint is `degraded`
#: and leaves the order while a healthier one is left (spec B 5). Deliberately no setting.
HEALTHY_UPTIME = 95.0


#: A kept top's price moved at least this share: its row is `repriced` (spec B 7). Every new
#: session shifts the mix a little -- without a floor nearly every `auto` dispatch would write.
REPRICE_SHARE = 0.01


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
    #: `effective_price / throughput ** weight` -- a passing candidate's only (spec B 1).
    score: float | None = None


@dataclass(frozen=True)
class Ranking:
    """The passing candidates in rank order, then the excluded ones by tag.

    `weight` is the speed weight the scores were built with: the consumer's, or 0 when no
    passing candidate has a throughput (spec B 3).
    """

    reason: str | None
    candidates: list[Candidate]
    provider: dict[str, Any] | None
    mix: dict[str, Any]
    weight: float = 0.0


def required_parameter(consumer: str) -> str:
    """`reasoning` for an `llm:` consumer, `tools` for an opencode role (spec 6.2)."""
    return "reasoning" if consumer.startswith(LLM_PREFIX) else "tools"


def speed_weight(consumer: str, cfg: ProvidersSettings) -> float:
    """How much tok/s count in `consumer`'s score: its role's weight, `llm` for an `llm:`
    consumer, else `default` (spec B 2)."""
    table = dict(cfg.speed_weight)
    key = "llm" if consumer.startswith(LLM_PREFIX) else consumer
    return table.get(key, table.get("default", 0.0))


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


#: How the figures of two deployments behind one tag fold: the weaker one's, the requests of both.
_WEAKER: dict[str, Callable[[Any, Any], Any]] = {
    "uptime_30m": min,
    "uptime_1d": min,
    "throughput_p50": min,
    "latency_p50_ms": max,
    "perf_requests": operator.add,
}


def _fold(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per tag, at the place of its first entry (spec 6.3 step 1).

    OpenRouter lists a tag once per deployment of a provider. Prices, status and the rest are
    the first entry's; each figure in `_WEAKER` takes the weaker deployment's value, and a
    missing one is no value -- the field stays empty only when every deployment lacks it.
    """
    folded: dict[str, dict[str, Any]] = {}
    for row in rows:
        kept = folded.setdefault(row["tag"], row)
        if kept is row:
            continue
        for key, weaker in _WEAKER.items():
            ours, theirs = kept[key], row[key]
            kept[key] = theirs if ours is None else ours if theirs is None else weaker(ours, theirs)
    return list(folded.values())


def parse_endpoints(payload: Any) -> list[dict[str, Any]] | None:
    """`data.endpoints[]` as table rows; None when the body is not that shape at all.

    Latency and throughput come from `perf_last_30m_by_workload.text_generation` when it is
    there, else from `latency_last_30m`/`throughput_last_30m` (spec 3, D17). A tag listed
    more than once is one row (`_fold`).
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    found = data.get("endpoints") if isinstance(data, dict) else None
    if not isinstance(found, list):
        return None
    return _fold(
        [
            _row(endpoint)
            for endpoint in found
            if isinstance(endpoint, dict) and isinstance(endpoint.get("tag"), str)
        ]
    )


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
        found: list[Request] | None = observe.llm_requests(
            con, consumer, model, cfg, now=lambda: at
        )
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
    # 0 only for `default_prompt_tokens = 0`: an empty default request, which prices no
    # endpoint (`no_price`), so the ranking ends `no_candidate` -- never a division by zero.
    total = sum(request.tokens for request in found)
    mix["source"] = source
    mix["requests"] = len(found)
    for key in ("input", "cache_read", "cache_write", "output"):
        share = sum(getattr(request, key) for request in found) / total if total else 0.0
        mix[key] = round(share, 4)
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


def _degraded(row: Mapping[str, Any]) -> bool:
    """The worse known uptime is under `HEALTHY_UPTIME` -- no uptime at all is no evidence."""
    uptimes = [
        float(value) for value in (row.get("uptime_30m"), row.get("uptime_1d")) if value is not None
    ]
    return bool(uptimes) and min(uptimes) < HEALTHY_UPTIME


def _candidate(
    con: sqlite3.Connection,
    row: Mapping[str, Any],
    model: str,
    requests: Sequence[Request],
    cfg: ProvidersSettings,
    required: str,
    *,
    now: Callable[[], float],
    db_path: Path | None,
) -> Candidate:
    measured = observe.measures(con, model, row["tag"], cfg, now=now, db_path=db_path)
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


def _scored(passing: Sequence[Candidate], weight: float) -> tuple[list[Candidate], float]:
    """The passing candidates with their score, and the weight it was built with (spec B 1, B 3).

    A missing or non-positive throughput counts as the lowest one known among them. With none
    known, or a weight of 0, the score is the price itself, bit for bit, and the weight 0.
    """
    known = [c.throughput for c in passing if c.throughput is not None and c.throughput > 0]
    if not known or weight == 0:
        return [replace(c, score=c.effective_price) for c in passing], 0.0
    floor = min(known)

    def score(c: Candidate) -> float | None:
        tps = c.throughput if c.throughput is not None and c.throughput > 0 else floor
        return None if c.effective_price is None else c.effective_price / tps**weight

    return [replace(c, score=score(c)) for c in passing], weight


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
    candidates = [
        _candidate(con, row, model, requests, cfg, required, now=lambda: stamp, db_path=db_path)
        for row in stock
    ]
    # The soft health filter (spec B 5): a degraded endpoint leaves the order only while a
    # healthy one is left, so it never makes `no_candidate`; OpenRouter may still fall back to it.
    if any(c.excluded is None and not _degraded(c.endpoint) for c in candidates):
        candidates = [
            replace(c, excluded="degraded") if c.excluded is None and _degraded(c.endpoint) else c
            for c in candidates
        ]
    scored, weight = _scored(
        [c for c in candidates if c.excluded is None], speed_weight(consumer, cfg)
    )
    # An equal score goes by OpenRouter's `status`, higher first and a missing one last -- only
    # its order counts, its meaning is undocumented (spec 2.1) -- then by tag (spec 6.3 step 7).
    passing = sorted(
        scored,
        key=lambda c: (c.score, float("inf") if c.status is None else -c.status, c.tag),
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
    return Ranking(reason, [*passing, *excluded], provider, mix, weight)


def should_switch(
    target: Mapping[str, Any] | None, ranking: Ranking, cfg: ProvidersSettings
) -> bool:
    """Whether the ranking's top replaces the target order (spec 6.4, D9, B 4).

    No row: write. The target top failing a filter or threshold, degraded, or gone: switch.
    Else, with a speed weight above 0, only a candidate whose score is at least
    `switch_tolerance` better -- tok/s are in the score, latency does not count. With a weight
    of 0, only a candidate that is cheaper AND at most `switch_tolerance` slower in throughput
    and in latency -- a missing measurement counts as met, both passed the thresholds already.
    """
    if ranking.reason is not None or not ranking.candidates:
        return False
    top = ranking.candidates[0]
    if top.excluded is not None:
        return False
    if target is None:
        return True
    current = next((c for c in ranking.candidates if c.tag == target["top_tag"]), None)
    if current is None or current.excluded is not None:
        return True
    if current.tag == top.tag:
        return False
    t = cfg.switch_tolerance
    if ranking.weight > 0:
        if top.score is None or current.score is None:
            return False
        return top.score <= (1 - t) * current.score
    if top.effective_price is None or current.effective_price is None:
        return False
    fast = (
        top.throughput is None
        or current.throughput is None
        or top.throughput >= (1 - t) * current.throughput
    )
    quick = (
        top.latency_s is None
        or current.latency_s is None
        or top.latency_s <= (1 + t) * current.latency_s
    )
    return top.effective_price < current.effective_price and fast and quick


#: Where opencode 2.1 takes OpenRouter's routing block inside a model entry (plan opencode-v2, M5).
PROVIDER_SLOT = "settings"


def _stale_file(consumer: str) -> bool:
    """A role whose `<role>.json` is missing or not yet in opencode 2's shape (spec opencode-v2, 4).

    An `llm:` consumer writes no file. An unreadable file counts as stale: rewriting it is
    the repair, and a write that fails is `store_error` like any other.
    """
    if consumer.startswith(LLM_PREFIX):
        return False
    try:
        data = json.loads(opencode.config_path(consumer).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return True
    return not (isinstance(data, dict) and "providers" in data)


def write_config(role: str, rows: Sequence[Mapping[str, Any]]) -> None:
    """`<role>.json` written WHOLE out of every target order of the role (spec 3, D14).

    Nothing but `providers` blocks, opencode 2's shape, one per model -- `permission` and `mcp` belong to lean-ctx's
    configs and are never touched. A temp file of this writer's own and `os.replace`, as
    `catalog.write_overlay`; `mkstemp` creates it 0600.
    """
    models = {
        row["model"]: {PROVIDER_SLOT: {"provider": json.loads(row["provider_json"])}}
        for row in rows
    }
    body = {"providers": {"openrouter": {"models": models}}}
    target = opencode.config_path(role)
    directory = opencode.ensure_files_dir()
    fd, name = tempfile.mkstemp(dir=directory, prefix=f".tmp-{target.name}.")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(body, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, target)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _moved(old: float | None, new: float | None) -> bool:
    """Whether a stored `predicted_price` is stale -- it never divides by 0."""
    if not old:
        return new != old
    return new is not None and abs(new - old) / old >= REPRICE_SHARE


def _change(target: Mapping[str, Any] | None, top: Candidate, provider: str) -> str:
    """What a refresh does to the row, checked in this order (spec B 7)."""
    if target is None or target["top_tag"] != top.tag:
        return "switched"
    if target["provider_json"] != provider:
        return "reordered"
    if _moved(target["predicted_price"], top.effective_price):
        return "repriced"
    return "unchanged"


def refresh(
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
) -> str:
    """Rank, compare, and write what changed -- one reason, never a raise (spec 6.4, 6.5, 8, B 7).

    `switched`: no row yet, or the switch rule moved the top. Without a switch the target top
    stays first, and the provider object is still rewritten when it differs from the stored one
    -- a changed `[providers]` block, a tag that dropped out, the places behind the top --
    `reordered`, with the row's `written_at` kept. Order and top as stored, but the top's price
    moved by `REPRICE_SHARE` or more: `repriced`, the row's price and mix alone, no load row.
    Else `unchanged`, and nothing is written. A role's `<role>.json` that is missing or not in
    opencode 2's shape is rewritten under `unchanged` and `repriced` too, with the reason kept. The row and, for a role, `<role>.json` out of
    ALL its rows land in ONE write transaction: two refreshes at once lose no block. An `llm:`
    consumer has no file; its switch moves its `load_log` row instead, because nothing else
    reloads `llm.py`. No running instance is touched. A store or a config file that cannot be
    used, or a row of the role that is no JSON, is `store_error` -- `providers apply` calls
    this directly and must get a reason.
    """
    try:
        con = store.connect(busy_ms=store.WRITER_BUSY_MS)
    except store.StoreVersion:
        return "store_version"
    except store.StoreBusy:
        return "store_busy"
    except store.StoreError:
        return "store_error"
    try:
        observe.collect(con, cfg, with_activity=False, now=now, db_path=db_path)
        ranking = rank(
            con,
            consumer,
            model,
            cfg,
            force_fetch=force_fetch,
            request=request,
            env=env,
            auth_path=auth_path,
            now=now,
            db_path=db_path,
        )
        if ranking.reason is not None:
            return ranking.reason
        with store.transaction(con):
            target = store.consumer_row(con, consumer, model)
            stamp = now()
            if target is None or should_switch(target, ranking, cfg):
                top, since = ranking.candidates[0], stamp
            else:
                # No switch: the target top stays first -- it passed every filter, or
                # `should_switch` had said switch -- and keeps the moment it became the target.
                top = next(c for c in ranking.candidates if c.tag == target["top_tag"])
                since = target["written_at"]
            rest = [c for c in ranking.candidates if c.excluded is None and c is not top]
            provider = json.dumps(_provider([top, *rest], cfg), sort_keys=True)
            reason = _change(target, top, provider)
            if reason == "unchanged":
                if _stale_file(consumer):
                    write_config(consumer, store.consumer_rows(con, consumer))
                return reason
            store.upsert_consumer(
                con,
                {
                    "consumer": consumer,
                    "model": model,
                    "top_tag": top.tag,
                    "provider_json": provider,
                    "mix_json": json.dumps(ranking.mix, sort_keys=True),
                    "predicted_price": top.effective_price,
                    "written_at": since,
                },
            )
            if reason == "repriced":
                # the order stands: no load row -- but a v1 or missing file is brought along
                if _stale_file(consumer):
                    write_config(consumer, store.consumer_rows(con, consumer))
                return reason
            if not consumer.startswith(LLM_PREFIX):
                write_config(consumer, store.consumer_rows(con, consumer))
            elif reason == "switched":
                store.open_load(con, consumer, None, model, top.tag, at=stamp)
        return reason
    except store.StoreBusy:
        return "store_busy"
    except store.StoreError, OSError, ValueError:
        # ValueError: another row of the role whose `provider_json` is no JSON --
        # `write_config` reads them all. The transaction rolled back; nothing moved.
        return "store_error"
    finally:
        con.close()
