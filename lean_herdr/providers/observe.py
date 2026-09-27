"""What was observed: requests out of opencode.db and llm.py, and the measures that correct a rank.

Part C reads opencode.db for a role's token mix (spec 6.3 step 4). Part D collects: a bound
session's requests with their tok/s, the tag each request ran under and the cost predicted for
it, and OpenRouter's `/activity` bill -- and draws the measures and warnings from them (spec 7).
opencode.db is read `mode=ro`, without `immutable` so that the newest steps in its WAL count,
and never written (spec 1.2 D13).
"""

from __future__ import annotations

import itertools
import json
import os
import re
import sqlite3
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lean_herdr.adapters import export, opencode, openrouter
from lean_herdr.providers import pricing, store
from lean_herdr.providers.pricing import Request

if TYPE_CHECKING:
    from lean_herdr.settings import ProvidersSettings

#: A role's recent requests: the finished `assistant` entries -- one step, one request -- of its
#: newest sessions with this model over OpenRouter, oldest first (spec 2.6, 6.3 step 4). A step
#: still running has no `time.completed`, a failed one may have no `tokens.input`.
_REQUESTS_SQL = """
SELECT m.time_created, m.data
FROM session_message AS m
JOIN (
    SELECT id FROM session_v2
    WHERE agent = ?
      AND json_extract(model, '$.id') = ?
      AND json_extract(model, '$.providerID') = 'openrouter'
    ORDER BY time_updated DESC
    LIMIT ?
) AS s ON m.session_id = s.id
WHERE m.type = 'assistant'
  AND json_extract(m.data, '$.time.completed') IS NOT NULL
  AND json_extract(m.data, '$.tokens.input') IS NOT NULL
ORDER BY m.time_created
"""

#: A bound session's finished steps past its watermark, oldest first (spec 7.2 step 1): one
#: `assistant` entry each. A step still running has no `time.completed` yet and waits.
_STEPS_SQL = """
SELECT id, time_created, data
FROM session_message
WHERE session_id = ?
  AND type = 'assistant'
  AND time_created > ?
  AND json_extract(data, '$.time.completed') IS NOT NULL
  AND json_extract(data, '$.tokens.input') IS NOT NULL
ORDER BY time_created, seq
"""

#: Below this many output tokens or this many seconds a step's tok/s says nothing (spec 7.2).
MIN_TPS_TOKENS = 20
MIN_TPS_SECONDS = 0.2

DAY_S = 86_400.0

#: `/activity` wants the management key -- from the environment only, never a file (spec 6.1).
MANAGEMENT_KEY_ENV = "OPENROUTER_MANAGEMENT_KEY"
ACTIVITY_TIMEOUT_S = 3.0


@dataclass(frozen=True)
class Measures:
    """What own observations say about one endpoint (spec 7.3). Part C: always neutral."""

    tps_own: float | None = None
    n_tps: int = 0
    cost_factor: float | None = None
    n_cost: int = 0
    fallback_share: float | None = None
    discount_since: float | None = None


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _request(created_ms: Any, raw: Any) -> Request | None:
    try:
        data = json.loads(raw)
    except TypeError, ValueError:
        return None
    tokens = data.get("tokens") if isinstance(data, dict) else None
    if not isinstance(tokens, dict) or not isinstance(created_ms, int):
        return None
    cache = tokens.get("cache")
    cache = cache if isinstance(cache, dict) else {}
    return Request(
        at=created_ms / 1000,
        input=_count(tokens.get("input")),
        cache_read=_count(cache.get("read")),
        cache_write=_count(cache.get("write")),
        output=_count(tokens.get("output")) + _count(tokens.get("reasoning")),
    )


def _open_opencode(db_path: Path | None) -> sqlite3.Connection | None:
    """opencode.db read-only -- None when it is missing or will not open (spec 8, `no_sessions`).

    `mode=ro` without `immutable`: opencode keeps its newest steps in the WAL.
    """
    path = Path(db_path) if db_path is not None else export.OPENCODE_DB
    if not path.is_file():
        return None
    try:
        return sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return None


def opencode_requests(
    role: str, model: str, *, sessions: int, db_path: Path | None = None
) -> list[Request] | None:
    """The requests of `role`'s last `sessions` sessions on `model`: one per finished step.

    None is `no_sessions`: opencode.db is missing, locked, or lacks the tables and
    columns read here -- the caller prices a default request instead (spec 8).
    """
    con = _open_opencode(db_path)
    if con is None:
        return None
    try:
        rows = con.execute(_REQUESTS_SQL, (role, model, sessions)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    found = [_request(created, raw) for created, raw in rows]
    return [request for request in found if request is not None]


def llm_requests(
    con: sqlite3.Connection,
    consumer: str,
    model: str,
    cfg: ProvidersSettings,
    *,
    now: Callable[[], float] = time.time,
) -> list[Request]:
    """The recorded requests of an `llm:` consumer over `history_days` (spec 6.2, 7.2)."""
    since = now() - cfg.history_days * DAY_S
    return [
        _as_request(row)
        for row in store.observations(con, model, since=since)
        if row["source"] == "llm" and row["loader"] == consumer
    ]


def measures(
    con: sqlite3.Connection,
    model: str,
    tag: str,
    cfg: ProvidersSettings,
    *,
    now: Callable[[], float] = time.time,
    db_path: Path | None = None,
) -> Measures:
    """Own measurements of one endpoint over the last `history_days` (spec 7.3).

    Only a top ever has any: a request carries the tag its pane or `llm:` consumer had loaded.
    Clean days set `/activity`'s bill against that day's predictions; every other day counts
    the `llm` rows alone, whose cost OpenRouter answered exactly.
    """
    stamp = now()
    since = stamp - cfg.history_days * DAY_S
    history = store.price_log(con, model, tag)
    if not store.observed(con, model, tag, since=since):
        # Never a top in the window: nothing measured -- no reason to read every request of
        # the model (`rank` asks for every endpoint on every refresh) or to open opencode.db.
        return Measures(discount_since=discount_since(history))
    rows = store.observations(con, model, since=since)
    by_day: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_day.setdefault(_day(row["at"]), []).append(row)
    billing = store.activity(con, model)
    billed = {row["date"] for row in billing}
    clean = _clean_days(con, model, by_day, billed, today=_day(stamp), since=since, db_path=db_path)
    days = [day for day, day_tag in clean.items() if day_tag == tag]
    loose = [
        row
        for row in rows
        if row["source"] == "llm" and row["tag"] == tag and _day(row["at"]) not in clean
    ]
    actual = sum(row["usage"] or 0.0 for row in billing if row["date"] in days)
    predicted = sum(row["predicted_cost"] for day in days for row in by_day[day])
    n_cost = sum(len(by_day[day]) for day in days)
    for row in loose:
        if row["actual_cost"] is not None and row["predicted_cost"] is not None:
            actual += row["actual_cost"]
            predicted += row["predicted_cost"]
            n_cost += 1
    own = [row["tps"] for row in rows if row["tag"] == tag and row["tps"] is not None]
    return Measures(
        tps_own=statistics.median(own) if own else None,
        n_tps=len(own),
        cost_factor=actual / predicted if predicted > 0 else None,
        n_cost=n_cost,
        fallback_share=_fallback_share(con, model, tag, billing, days, loose),
        discount_since=discount_since(history),
    )


def effective_throughput(
    m: Measures, endpoint: Mapping[str, Any], cfg: ProvidersSettings
) -> float | None:
    """Own tok/s from `min_samples` on, OpenRouter's p50 before (spec 7.3)."""
    if m.tps_own is not None and m.n_tps >= cfg.min_samples:
        return m.tps_own
    value = endpoint.get("throughput_p50")
    return None if value is None else float(value)


def cost_factor(m: Measures, cfg: ProvidersSettings) -> float:
    """The observed/predicted cost ratio from `min_samples` on, held in [1/cap, cap]; else 1."""
    if m.cost_factor is None or m.n_cost < cfg.min_samples:
        return 1.0
    cap = cfg.cost_factor_cap
    return min(max(m.cost_factor, 1.0 / cap), cap)


def _data(raw: Any) -> dict[str, Any]:
    """A JSON object out of a column or an answer -- {} for anything else."""
    try:
        data = json.loads(raw)
    except TypeError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _as_request(row: Mapping[str, Any]) -> Request:
    """A `request_obs` row as the price sees it."""
    return Request(
        at=row["at"],
        input=row["input"] or 0,
        cache_read=row["cache_read"] or 0,
        cache_write=row["cache_write"] or 0,
        output=row["output"] or 0,
    )


def _moment(value: Any) -> int | None:
    """A moment in opencode's milliseconds -- None for anything else."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _times(content: Any, kind: str, key: str) -> list[int]:
    """`time.<key>` of each item of `kind` in a step's `content`."""
    items = content if isinstance(content, list) else []
    spans = [
        item.get("time") for item in items if isinstance(item, dict) and item.get("type") == kind
    ]
    found = [_moment(span.get(key)) for span in spans if isinstance(span, dict)]
    return [moment for moment in found if moment is not None]


def _tps(data: Mapping[str, Any], output: int) -> float | None:
    """Output tokens over the span a step produced them (spec 7.2 step 1) -- pace, no latency.

    Begin: the earliest `time.created` of its reasoning items, else the step's `time.streamed`;
    without either the step has no tok/s. End: the latest `time.completed` of its reasoning
    items and `time.created` of its tool items -- without a tool item the step's
    `time.completed`, which with one includes the tools' run (spec 2.6).
    """
    content, when = data.get("content"), data.get("time")
    step = when if isinstance(when, dict) else {}
    starts, tools = _times(content, "reasoning", "created"), _times(content, "tool", "created")
    begin = min(starts) if starts else _moment(step.get("streamed"))
    if tools:
        end = max(_times(content, "reasoning", "completed") + tools)
    else:
        end = _moment(step.get("completed"))
    if begin is None or end is None:
        return None
    seconds = (end - begin) / 1000
    if output < MIN_TPS_TOKENS or seconds < MIN_TPS_SECONDS:
        return None
    return output / seconds


def _ingest(con: sqlite3.Connection, oc: sqlite3.Connection, bound: Mapping[str, Any]) -> None:
    """One bound session's new finished steps into `request_obs` (spec 7.2 step 1).

    A step is one `assistant` entry of `session_message`, and one request, dated by its begin.
    The tag is the top the agent's pane had loaded for this model then (D20). The watermark
    moves to the newest step taken over, so none is taken twice; a step still running is its
    session's newest and stays past the watermark until a later call finds it finished.
    """
    session, agent, until = bound["session_id"], bound["agent"], bound["ingested_until"]
    head = oc.execute("SELECT model FROM session_v2 WHERE id = ?", (session,)).fetchone()
    model = _data(head[0]) if head is not None else {}
    slug = model.get("id")
    if model.get("providerID") != "openrouter" or not isinstance(slug, str):
        return
    for message, created, raw in oc.execute(_STEPS_SQL, (session, until)).fetchall():
        until = max(until, created)
        request = _request(created, raw)
        if request is None:
            continue
        load = store.load_at(con, agent, slug, request.at)
        store.add_observation(
            con,
            {
                "source": "opencode",
                "ref": message,
                "loader": agent,
                "model": slug,
                "tag": None if load is None else load["top_tag"],
                "at": request.at,
                "input": request.input,
                "cache_read": request.cache_read,
                "cache_write": request.cache_write,
                "output": request.output,
                "tps": _tps(_data(raw), request.output),
            },
        )
    store.set_ingested(con, session, until)


def _complete(con: sqlite3.Connection) -> None:
    """A tag for each `llm` row, a predicted cost for each tagged row (spec 7.2 steps 2-3).

    The tag is the top of the loader's load row of this model that contains the request; the
    prediction prices the request at the `price_log` row that held then. Without either the
    row waits -- it counts for no measure and makes its day unclean (spec 8).
    """
    for row in store.pending_observations(con):
        tag = row["tag"]
        if tag is None:
            load = store.load_at(con, row["loader"], row["model"], row["at"])
            tag = None if load is None else load["top_tag"]
        if tag is None:
            continue
        price = store.price_at(con, row["model"], tag, row["at"])
        predicted = None
        if price is not None:
            request = _as_request(row)
            predicted = pricing.request_cost(pricing.prices_at(price, request)[0], request)
        store.complete_observation(
            con, row["source"], row["ref"], tag=tag, predicted_cost=predicted
        )


def _day(at: float) -> str:
    """The UTC date of `at`, spelled as `/activity` spells it."""
    return time.strftime("%Y-%m-%d", time.gmtime(at))


def _activity_rows(raw: str | None, names: Mapping[str, str]) -> list[dict[str, Any]] | None:
    """`/activity`'s `data[]` summed per date, model and tag -- None for any other body.

    One row there per endpoint, named by its tag in `provider_name` (spec v1.6); endpoints
    that share a tag are summed into one row (spec 7.2 step 4). `names` renames a model to
    the slug the rest of the store uses.
    """
    found = _data(raw).get("data") if raw is not None else None
    if not isinstance(found, list):
        return None
    summed: dict[tuple[str, str, str], dict[str, Any]] = {}
    for item in found:
        if not isinstance(item, dict):
            continue
        date, model, name = item.get("date"), item.get("model"), item.get("provider_name")
        if not (isinstance(date, str) and isinstance(model, str) and isinstance(name, str)):
            continue
        model = names.get(model, model)
        key = (date[:10], model, name)
        row = summed.setdefault(
            key,
            {"date": key[0], "model": model, "provider_name": name, "requests": 0, "usage": 0.0},
        )
        row["requests"] += _count(item.get("requests"))
        usage = item.get("usage")
        if isinstance(usage, (int, float)) and not isinstance(usage, bool):
            row["usage"] += float(usage)
    return list(summed.values())


def _activity(
    con: sqlite3.Connection, stamp: float, *, request: Any, env: Mapping[str, str] | None
) -> str:
    """`GET /activity` at most once per UTC day, with the management key only (spec 7.2 step 4).

    The day's check is the newest `fetched_at` in `activity_day`: an answer without a single
    row leaves none, and the next call asks again. A failure keeps the stock.
    """
    environ = os.environ if env is None else env
    key = (environ.get(MANAGEMENT_KEY_ENV) or "").strip()
    if not key or any(char in key for char in '"\\\n\r'):
        return "no_management_key"
    last = store.last_activity_fetch(con)
    if last is not None and _day(last) >= _day(stamp):
        return "ok"
    try:
        raw = request(
            f"{openrouter.BASE_URL}/activity",
            headers={"Authorization": f"Bearer {key}"},
            timeout_s=ACTIVITY_TIMEOUT_S,
        )
    except OSError, ValueError:
        raw = None
    rows = _activity_rows(raw, {})
    if rows is None:
        return "activity_failed"
    with store.transaction(con):
        store.replace_activity(con, rows, fetched_at=stamp)
    return "ok"


def _forget_files(cutoff: float) -> None:
    """Password and session files untouched for `history_days` -- their panes are long gone.

    Spec 3 and 7.2 step 5. A pane that still runs takes the path without its server from then
    on (spec 5), and its next order's session is captured anew. A role's `<role>.json` stays.
    """
    try:
        folder = opencode.files_dir()
        files = [*folder.glob("*.secret"), *folder.glob("*.session")]
    except OSError, RuntimeError:
        return
    for path in files:
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            continue


def collect(
    con: sqlite3.Connection,
    cfg: ProvidersSettings,
    *,
    with_activity: bool,
    request: Any = openrouter.request,
    env: Mapping[str, str] | None = None,
    now: Callable[[], float] = time.time,
    db_path: Path | None = None,
) -> str | None:
    """What happened since the last call, into the store (spec 7.2). Raises only `StoreError`.

    The requests of every bound session out of opencode.db, a tag for every `llm` row, a
    predicted cost for every tagged one. With `with_activity` OpenRouter's `/activity` too --
    `refresh` runs without it, so a dispatch never waits for that call. Answers the
    `/activity` status: `ok`, `no_management_key`, `activity_failed`; None without
    `with_activity`.
    """
    stamp = now()
    with store.transaction(con):
        sessions = store.bound_sessions(con)
        oc = _open_opencode(db_path) if sessions else None
        if oc is not None:
            try:
                for bound in sessions:
                    _ingest(con, oc, bound)
            except sqlite3.Error:
                # opencode.db without the tables or columns read here: nothing is taken over (spec 8).
                pass
            finally:
                oc.close()
        _complete(con)
    status = _activity(con, stamp, request=request, env=env) if with_activity else None
    cutoff = stamp - cfg.history_days * DAY_S
    with store.transaction(con):
        store.cleanup(con, cutoff=cutoff)
    _forget_files(cutoff)
    return status


#: The opencode sessions of a model over OpenRouter with a request since a moment (spec 7.4):
#: a finished `assistant` step, as `_STEPS_SQL` reads it.
_DAY_SESSIONS_SQL = """
SELECT m.session_id, m.time_created
FROM session_message AS m
JOIN session_v2 AS s ON s.id = m.session_id
WHERE json_extract(s.model, '$.id') = ?
  AND json_extract(s.model, '$.providerID') = 'openrouter'
  AND m.type = 'assistant'
  AND json_extract(m.data, '$.time.completed') IS NOT NULL
  AND json_extract(m.data, '$.tokens.input') IS NOT NULL
  AND m.time_created >= ?
"""


def _provider_key(name: str | None) -> str:
    """A provider's name compared loosely: `GMICloud`, `gmicloud`, `GMI Cloud` (measurement 11)."""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _unbound_days(
    model: str, bound: set[str], since: float, db_path: Path | None
) -> set[str] | None:
    """The days an opencode session of `model` ran unbound -- None when opencode.db is unreadable."""
    oc = _open_opencode(db_path)
    if oc is None:
        return None
    try:
        found = oc.execute(_DAY_SESSIONS_SQL, (model, int(since * 1000))).fetchall()
    except sqlite3.Error:
        return None
    finally:
        oc.close()
    return {_day(created / 1000) for session, created in found if session not in bound}


def _clean_days(
    con: sqlite3.Connection,
    model: str,
    by_day: Mapping[str, list[dict[str, Any]]],
    billed: set[str],
    *,
    today: str,
    since: float,
    db_path: Path | None,
) -> dict[str, str]:
    """The clean UTC days of `model`, each with the one tag its requests ran under (spec 7.4).

    Clean: `/activity` billed it (so never today), every request that day is tagged and
    predicted under one tag, and every opencode session of the model that day is bound -- an
    unbound one, the orchestrator's or an interactive one, would hide inside the bill. The
    first day of the window is partial and never clean: `since` is no midnight, so its early
    requests are gone while its bill is whole.
    """
    first = _day(since)
    found: dict[str, str] = {}
    for day, day_rows in by_day.items():
        tags = {row["tag"] for row in day_rows}
        predicted = all(row["predicted_cost"] is not None for row in day_rows)
        inside = first < day < today
        if inside and day in billed and len(tags) == 1 and None not in tags and predicted:
            found[day] = next(iter(tags))
    if not found:
        return {}
    bound = {row["session_id"] for row in store.bound_sessions(con)}
    unbound = _unbound_days(model, bound, since, db_path)
    if unbound is None:
        return {}
    return {day: tag for day, tag in found.items() if day not in unbound}


def _fallback_share(
    con: sqlite3.Connection,
    model: str,
    tag: str,
    billing: Sequence[Mapping[str, Any]],
    days: Sequence[str],
    loose: Sequence[Mapping[str, Any]],
) -> float | None:
    """The share of requests another provider served (spec 7.3).

    Billed requests on the tag's clean days, `llm` rows that name who served on every other
    day. A name that belongs to no endpoint of the model counts as another provider (spec 8).
    `/activity` names the endpoint's tag (spec v1.6), so a billed row is the top by its tag or
    by its provider's name.
    """
    home = next(
        (row["provider_name"] for row in store.endpoints(con, model) if row["tag"] == tag), None
    )
    if not home:
        return None
    key = _provider_key(home)
    other = total = 0
    for row in billing:
        if row["date"] in days:
            requests = row["requests"] or 0
            total += requests
            other += (
                0
                if row["provider_name"] == tag or _provider_key(row["provider_name"]) == key
                else requests
            )
    for row in loose:
        if row["provider_name"] is not None:
            total += 1
            other += 0 if _provider_key(row["provider_name"]) == key else 1
    return other / total if total else None


def discount_since(history: Sequence[Mapping[str, Any]]) -> float | None:
    """Since when the endpoint's current discount holds: the start of its unbroken run (spec 7.3).

    OpenRouter says neither when a discount started nor when it ends; `price_log` says when it
    was first seen. None when there is no discount now.
    """
    if not history or not (history[-1]["discount"] or 0) > 0:
        return None
    current, since = history[-1]["discount"], history[-1]["first_seen"]
    for row in reversed(history[:-1]):
        if row["discount"] != current:
            break
        since = row["first_seen"]
    return since


def discount_ended(history: Sequence[Mapping[str, Any]], since: float) -> bool:
    """Whether a price row after `since` carries a smaller discount than the row before it."""
    return any(
        row["first_seen"] > since and (row["discount"] or 0) < (before["discount"] or 0)
        for before, row in itertools.pairwise(history)
    )


def warnings(
    con: sqlite3.Connection,
    consumer: str,
    model: str,
    role: str | None,
    cfg: ProvidersSettings,
    *,
    now: Callable[[], float] = time.time,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """What drifted for one consumer's tops (spec 7.4) -- only `providers list` and `check` show it.

    The tops are the target top and every top its loaders had over `history_days`: a role's
    agents (same `role`), or the `llm:` loader itself; same model either way. Warnings change
    neither a ranking nor `ok` (D23).
    """
    since = now() - cfg.history_days * DAY_S
    target = store.consumer_row(con, consumer, model)
    if role is not None:
        loads = store.loads_since(con, model, since, role=role)
    else:
        loads = store.loads_since(con, model, since, loader=consumer)
    tags = [target["top_tag"]] if target is not None else []
    tags += [row["top_tag"] for row in loads if row["top_tag"]]
    tags = list(dict.fromkeys(tags))
    p50 = {row["tag"]: row["throughput_p50"] for row in store.endpoints(con, model)}
    found: list[dict[str, Any]] = []
    for tag in tags:
        m = measures(con, model, tag, cfg, now=now, db_path=db_path)
        if (
            m.n_cost >= cfg.min_samples
            and m.cost_factor is not None
            and abs(m.cost_factor - 1) > cfg.drift_warn
        ):
            found.append(
                {
                    "warning": "cost_drift",
                    "tag": tag,
                    "value": round(m.cost_factor, 4),
                    "n": m.n_cost,
                }
            )
        p50_tag = p50.get(tag)
        if m.n_tps >= cfg.min_samples and m.tps_own is not None and p50_tag:
            ratio = m.tps_own / p50_tag
            if abs(ratio - 1) > cfg.drift_warn:
                found.append(
                    {"warning": "tps_drift", "tag": tag, "value": round(ratio, 4), "n": m.n_tps}
                )
        if m.fallback_share is not None and m.fallback_share > cfg.fallback_warn:
            found.append(
                {"warning": "fallback_share", "tag": tag, "value": round(m.fallback_share, 4)}
            )
    if target is not None and discount_ended(
        store.price_log(con, model, target["top_tag"]), target["written_at"]
    ):
        found.append({"warning": "discount_ended", "tag": target["top_tag"]})
    return found
