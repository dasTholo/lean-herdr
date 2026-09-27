"""`lean-herdr providers list | check | apply` -- the operator's view of the provider choice.

One JSON line on stdout, exit ALWAYS 0, like `models` (spec 6.6). Every command walks this
project's consumers (spec 6.2); rows of other projects stay untouched. Only the operator runs
it: no allowlist names this verb, so no agent can rank or apply.

`list` and `check` write no target order -- a stale stock of endpoints is refreshed as on
every ranking. `apply` refreshes every consumer with a forced fetch, whatever `auto` says;
running panes reload at their next reuse (spec 6.5).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from lean_herdr.adapters import openrouter
from lean_herdr.adapters.bus import BusError, canonical_root
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.providers import hooks, observe, rank, store
from lean_herdr.providers.hooks import Consumer
from lean_herdr.providers.rank import Candidate, Ranking
from lean_herdr.settings import (
    SETTINGS_PATH,
    ProvidersSettings,
    SettingsError,
    providers_settings,
    read_settings,
)
from lean_herdr.workers.dispatch import UsageError, _Parser

#: What `list` says about each endpoint (spec 7.4).
ENDPOINT_FIELDS = (
    "tag",
    "provider_name",
    "status",
    "quantization",
    "excluded",
    "mix_price",
    "effective_price",
    "score",
    "cost_factor",
    "n_cost",
    "tps_openrouter",
    "perf_requests",
    "tps_own",
    "n_tps",
    "fallback_share",
    "discount",
    "discount_since",
    "unknown_override",
    "throughput",
    "latency_s",
    "uptime_30m",
    "uptime_1d",
)


#: The reasons of a refresh that did its job -- anything else makes `apply` not `ok` (spec B 7).
APPLIED = ("switched", "reordered", "repriced", "unchanged")


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="lean-herdr providers",
        description="Rank, check or apply the OpenRouter endpoints of this project's consumers.",
    )
    p.add_argument("command", choices=("list", "check", "apply"))
    return p


def _endpoint(candidate: Candidate) -> dict[str, Any]:
    row, measured = candidate.endpoint, candidate.measures
    return {
        "tag": candidate.tag,
        "provider_name": candidate.provider_name,
        "status": candidate.status,
        "quantization": candidate.quantization,
        "excluded": candidate.excluded,
        "mix_price": candidate.mix_price,
        "effective_price": candidate.effective_price,
        "score": candidate.score,
        "cost_factor": measured.cost_factor,
        "n_cost": measured.n_cost,
        "tps_openrouter": row.get("throughput_p50"),
        "perf_requests": row.get("perf_requests"),
        "tps_own": measured.tps_own,
        "n_tps": measured.n_tps,
        "fallback_share": measured.fallback_share,
        "discount": row.get("discount"),
        "discount_since": measured.discount_since,
        "unknown_override": candidate.unknown_override,
        "throughput": candidate.throughput,
        "latency_s": candidate.latency_s,
        "uptime_30m": row.get("uptime_30m"),
        "uptime_1d": row.get("uptime_1d"),
    }


def _top(ranking: Ranking) -> str | None:
    return ranking.candidates[0].tag if ranking.provider is not None else None


def _collect(
    cfg: ProvidersSettings,
    *,
    request: Any,
    env: Any,
    now: Callable[[], float],
    db_path: Path | None,
) -> str | None:
    """`observe.collect` with `/activity`, before every command (spec 6.6) -- its status."""
    con = store.connect()
    try:
        return observe.collect(
            con, cfg, with_activity=True, request=request, env=env, now=now, db_path=db_path
        )
    finally:
        con.close()


def _observed(
    con: sqlite3.Connection,
    consumer: Consumer,
    cfg: ProvidersSettings,
    activity: str | None,
    *,
    now: Callable[[], float],
    db_path: Path | None,
) -> dict[str, Any]:
    """A consumer's warnings and the `/activity` status (spec 7.4)."""
    found = observe.warnings(
        con, consumer.consumer, consumer.model, consumer.role, cfg, now=now, db_path=db_path
    )
    return {"warnings": found, "activity": activity}


def _list_view(
    con: sqlite3.Connection, consumer: Consumer, ranking: Ranking, observed: dict[str, Any]
) -> dict[str, Any]:
    target = store.consumer_row(con, consumer.consumer, consumer.model)
    view = {
        "consumer": consumer.consumer,
        "model": consumer.model,
        "reason": ranking.reason,
        "top": _top(ranking),
        "target": None if target is None else target["top_tag"],
        "speed_weight": ranking.weight,
        "mix": ranking.mix,
        "endpoints": [_endpoint(candidate) for candidate in ranking.candidates],
        "warnings": [],
        "activity": None,
    }
    view.update(observed)
    return view


def _check_view(
    con: sqlite3.Connection,
    consumer: Consumer,
    ranking: Ranking,
    cfg: ProvidersSettings,
    running: set[str] | None,
    observed: dict[str, Any],
) -> dict[str, Any]:
    target = store.consumer_row(con, consumer.consumer, consumer.model)
    pending: list[dict[str, Any]] = []
    price_now = score_target = None
    if target is not None:
        current = next((c for c in ranking.candidates if c.tag == target["top_tag"]), None)
        if current is not None:
            price_now, score_target = current.effective_price, current.score
        if consumer.role is not None:
            for row in store.open_loads(con, consumer.role, consumer.model):
                if running is not None and row["loader"] not in running:
                    continue
                if row["top_tag"] != target["top_tag"]:
                    pending.append(
                        {
                            "agent": row["loader"],
                            "loaded": row["top_tag"],
                            "target": target["top_tag"],
                        }
                    )
    view = {
        "consumer": consumer.consumer,
        "model": consumer.model,
        "reason": ranking.reason,
        "target": None if target is None else target["top_tag"],
        "candidate": _top(ranking),
        "would_switch": rank.should_switch(target, ranking, cfg),
        "predicted_price": None if target is None else target["predicted_price"],
        "price_now": price_now,
        # `would_switch` follows the score once the speed weight is above 0 (spec B 4).
        "score_target": score_target,
        "score_candidate": ranking.candidates[0].score if ranking.provider is not None else None,
        "reload_pending": pending,
        "warnings": [],
        "activity": None,
    }
    view.update(observed)
    return view


def _stored(consumer: Consumer) -> dict[str, Any] | None:
    """The consumer's target order as stored now -- on a connection of its own.

    None both when there is no row yet and when the read itself fails: a busy or otherwise
    unusable store must not abort the whole `apply` over a read that only feeds `from`, `to`
    and `predicted_price` -- `refresh` already has its own reason for this consumer.
    """
    try:
        con = store.connect()
    except store.StoreError:
        return None
    try:
        return store.consumer_row(con, consumer.consumer, consumer.model)
    except store.StoreError:
        return None
    finally:
        con.close()


def _applied(consumer: Consumer, cfg: ProvidersSettings, **seams: Any) -> dict[str, Any]:
    """One consumer refreshed with a forced fetch, and what that did (spec B 7).

    Both reads sit outside `refresh`'s transaction: enough for the operator's view, and a
    refresh that runs at the same time may show through. Either can fail on its own (a busy
    or unusable store) without losing `refresh`'s own reason: `from`, `to` and
    `predicted_price` just go null.
    """
    before = _stored(consumer)
    reason = rank.refresh(consumer.consumer, consumer.model, cfg, force_fetch=True, **seams)
    after = _stored(consumer)
    entry = {
        "consumer": consumer.consumer,
        "model": consumer.model,
        "reason": reason,
        "predicted_price": None if after is None else after["predicted_price"],
    }
    if reason == "switched":
        entry["from"] = None if before is None else before["top_tag"]
        entry["to"] = None if after is None else after["top_tag"]
    return entry


def _running(herdr: Herdr | None) -> set[str] | None:
    """The agent names Herdr lists now -- None when no Herdr answers: then every open row counts.

    A RAW `agent list`, not `agent_list()`: that method flattens "no answer" and "no agents"
    onto the same `[]`, and only the raw reply tells them apart -- no `result.agents` list
    when nothing answered, the binary on PATH or not.
    """
    client = herdr if herdr is not None else Herdr()
    listing = client.run("agent", "list").get("result")
    agents = listing.get("agents") if isinstance(listing, dict) else None
    if not isinstance(agents, list):
        return None
    return {str(agent.get("name")) for agent in agents if isinstance(agent, dict)}


def run(
    command: str,
    *,
    root: Path,
    data: dict[str, Any],
    cfg: ProvidersSettings,
    request: Any = openrouter.request,
    env: Any = None,
    auth_path: Any = None,
    herdr: Herdr | None = None,
    db_path: Path | None = None,
    now: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """One command over this project's consumers. Raises `StoreError` for an unusable store."""
    found = hooks.consumers(root, data)
    activity = _collect(cfg, request=request, env=env, now=now, db_path=db_path)
    if command == "apply":
        seams = {"request": request, "env": env, "auth_path": auth_path, "now": now}
        applied = [_applied(c, cfg, db_path=db_path, **seams) for c in found]
        ok = all(entry["reason"] in APPLIED for entry in applied)
        return {"ok": ok, "command": command, "consumers": applied}
    running = _running(herdr) if command == "check" else None
    con = store.connect()
    try:
        views = []
        for c in found:
            ranking = rank.rank(
                con,
                c.consumer,
                c.model,
                cfg,
                request=request,
                env=env,
                auth_path=auth_path,
                now=now,
                db_path=db_path,
            )
            observed = _observed(con, c, cfg, activity, now=now, db_path=db_path)
            views.append(
                _list_view(con, c, ranking, observed)
                if command == "list"
                else _check_view(con, c, ranking, cfg, running, observed)
            )
    finally:
        con.close()
    return {"ok": True, "command": command, "consumers": views}


def main(argv: list[str] | None = None) -> int:
    """Output: one JSON line on stdout. Exit ALWAYS 0."""
    result: dict[str, Any]
    try:
        args = build_parser().parse_args(argv)
        root = canonical_root()
        data = read_settings(root / SETTINGS_PATH)
        result = run(args.command, root=root, data=data, cfg=providers_settings(data))
    except UsageError as exc:
        result = {"ok": False, "error": f"usage_error: {exc}"}
    except SettingsError as exc:
        result = {"ok": False, "error": f"config_error: {exc}"}
    except store.StoreVersion as exc:
        result = {"ok": False, "error": f"store_version: {exc}"}
    except store.StoreError as exc:
        result = {"ok": False, "error": f"store_error: {exc}"}
    except BusError as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        result = {"ok": False, "error": f"providers_crashed: {exc}"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0
