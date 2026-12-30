"""lean-herdr's own SQLite store: endpoints, target orders, and what each loader loaded.

One file, `lean_ctx_data_dir()/lean-herdr/lean-herdr.db`, and `path()` is the only
resolution of it (spec 3). lean-herdr writes into neither opencode.db nor lean-ctx's own
stores (spec 1.2 D13).

Stdlib and `orderlog` only: `llm.py` imports this module on the commit path, and
`import lean_herdr.providers.store` pulls nothing else of the package (spec 1.3).

Every access opens a short connection. The write functions open NO transaction of their
own -- the caller brackets them with `transaction()`, so a row and the file written
beside it land together or not at all. Every `sqlite3.Error` leaves as a `StoreError`.
A schema newer than this code makes the file unusable: every reader takes its fallback.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import time
from collections.abc import Generator, Mapping, Sequence
from pathlib import Path
from typing import Any

from lean_herdr.orders.orderlog import lean_ctx_data_dir

SCHEMA_VERSION = 1
DB_NAME = "lean-herdr.db"

#: How long a writer waits for another one (spec 3).
WRITER_BUSY_MS = 2000

#: How long `llm.py` waits: a commit must not stall on the store (spec 3, measurement 3).
LLM_BUSY_MS = 200

#: Parts C and D in one version -- v1.0 was never shipped (spec 3, 7.1). All REAL
#: timestamps are epoch seconds UTC; `ingested_until` alone is milliseconds.
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS endpoint (
      model TEXT NOT NULL, tag TEXT NOT NULL,
      provider_name TEXT, quantization TEXT, status INTEGER,
      prompt REAL, completion REAL, cache_read REAL, cache_write REAL, discount REAL,
      overrides_json TEXT,
      uptime_30m REAL, uptime_1d REAL, throughput_p50 REAL, latency_p50_ms REAL,
      perf_requests INTEGER,
      tools INTEGER NOT NULL, reasoning INTEGER NOT NULL, context_length INTEGER,
      fetched_at REAL NOT NULL,
      PRIMARY KEY (model, tag)
    )""",
    """CREATE TABLE IF NOT EXISTS consumer_provider (
      consumer TEXT NOT NULL,
      model TEXT NOT NULL,
      top_tag TEXT NOT NULL,
      provider_json TEXT NOT NULL,
      mix_json TEXT NOT NULL,
      predicted_price REAL NOT NULL,
      written_at REAL NOT NULL,
      PRIMARY KEY (consumer, model)
    )""",
    """CREATE TABLE IF NOT EXISTS price_log (
      model TEXT NOT NULL, tag TEXT NOT NULL,
      first_seen REAL NOT NULL, last_seen REAL NOT NULL,
      prompt REAL, completion REAL, cache_read REAL, cache_write REAL,
      discount REAL, overrides_json TEXT,
      PRIMARY KEY (model, tag, first_seen)
    )""",
    """CREATE TABLE IF NOT EXISTS load_log (
      loader TEXT NOT NULL,
      role TEXT,
      model TEXT NOT NULL,
      top_tag TEXT,
      loaded_at REAL NOT NULL,
      ended_at REAL,
      PRIMARY KEY (loader, loaded_at)
    )""",
    """CREATE TABLE IF NOT EXISTS session_bind (
      session_id TEXT PRIMARY KEY,
      agent TEXT NOT NULL,
      bound_at REAL NOT NULL,
      ingested_until INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS request_obs (
      source TEXT NOT NULL,
      ref TEXT NOT NULL,
      loader TEXT NOT NULL,
      model TEXT NOT NULL,
      tag TEXT,
      provider_name TEXT,
      at REAL NOT NULL,
      input INTEGER, cache_read INTEGER, cache_write INTEGER, output INTEGER,
      tps REAL,
      predicted_cost REAL,
      actual_cost REAL,
      PRIMARY KEY (source, ref)
    )""",
    """CREATE TABLE IF NOT EXISTS activity_day (
      date TEXT NOT NULL, model TEXT NOT NULL, provider_name TEXT NOT NULL,
      requests INTEGER, usage REAL, fetched_at REAL NOT NULL,
      PRIMARY KEY (date, model, provider_name)
    )""",
)

#: An endpoint row besides `model` and `fetched_at`, in table order.
ENDPOINT_COLUMNS = (
    "tag",
    "provider_name",
    "quantization",
    "status",
    "prompt",
    "completion",
    "cache_read",
    "cache_write",
    "discount",
    "overrides_json",
    "uptime_30m",
    "uptime_1d",
    "throughput_p50",
    "latency_p50_ms",
    "perf_requests",
    "tools",
    "reasoning",
    "context_length",
)

CONSUMER_COLUMNS = (
    "consumer",
    "model",
    "top_tag",
    "provider_json",
    "mix_json",
    "predicted_price",
    "written_at",
)

#: What `price_log` keeps per change (spec 7.1): a fetch that repeats them moves `last_seen` only.
PRICE_COLUMNS = ("prompt", "completion", "cache_read", "cache_write", "discount", "overrides_json")

#: One observed request (spec 7.1), in table order.
OBSERVATION_COLUMNS = (
    "source",
    "ref",
    "loader",
    "model",
    "tag",
    "provider_name",
    "at",
    "input",
    "cache_read",
    "cache_write",
    "output",
    "tps",
    "predicted_cost",
    "actual_cost",
)

#: The SQLite header: magic, and `user_version` at bytes 60-63, big-endian.
_MAGIC = b"SQLite format 3\x00"


class StoreError(Exception):
    """The store cannot be used: unreadable, unwritable or broken."""


class StoreBusy(StoreError):
    """Another writer held the file past the busy timeout."""


class StoreVersion(StoreError):
    """The file carries a schema newer than this code knows."""


def path() -> Path:
    """The one resolution of the database file (spec 3)."""
    return lean_ctx_data_dir() / "lean-herdr" / DB_NAME


def _error(exc: sqlite3.Error) -> StoreError:
    text = str(exc)
    return StoreBusy(text) if "locked" in text or "busy" in text else StoreError(text)


@contextlib.contextmanager
def _guard() -> Generator[None]:
    try:
        yield
    except sqlite3.Error as exc:
        raise _error(exc) from exc


@contextlib.contextmanager
def transaction(con: sqlite3.Connection) -> Generator[sqlite3.Connection]:
    """BEGIN IMMEDIATE ... COMMIT, ROLLBACK on any raise; busy past the timeout: StoreBusy."""
    with _guard():
        con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        with contextlib.suppress(sqlite3.Error):
            con.execute("ROLLBACK")
        raise
    try:
        con.execute("COMMIT")
    except sqlite3.Error as exc:
        with contextlib.suppress(sqlite3.Error):
            con.execute("ROLLBACK")
        raise _error(exc) from exc


def connect(*, busy_ms: int = WRITER_BUSY_MS) -> sqlite3.Connection:
    """A short connection; the directory, the file and the whole schema on first use.

    A directory this creates is 0700 (spec 3). The file is created 0600 BEFORE sqlite
    opens it, so it never exists with wider rights; the `-wal` and `-shm` files sqlite
    adds take its mode.
    """
    target = path()
    try:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(target, os.O_CREAT | os.O_WRONLY, 0o600))
    except OSError as exc:
        raise StoreError(f"{target}: {exc}") from exc
    with _guard():
        con = sqlite3.connect(target, timeout=busy_ms / 1000, isolation_level=None)
    try:
        with _guard():
            con.row_factory = sqlite3.Row
            con.execute(f"PRAGMA busy_timeout = {int(busy_ms)}")
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise StoreVersion(
                    f"{target} has schema version {version}, this lean-herdr knows {SCHEMA_VERSION}"
                )
            if version < SCHEMA_VERSION:
                con.execute("PRAGMA journal_mode = WAL")
                with transaction(con):
                    for statement in SCHEMA:
                        con.execute(statement)
                    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    except BaseException:
        con.close()
        raise
    return con


def _rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(row) for row in cursor.fetchall()]


def _log_price(con: sqlite3.Connection, model: str, row: Mapping[str, Any], at: float) -> None:
    """Carry the price history on: the same prices move `last_seen`, others open a row (spec 7.2)."""
    tag = row.get("tag")
    last = con.execute(
        f"SELECT first_seen, {', '.join(PRICE_COLUMNS)} FROM price_log "
        "WHERE model = ? AND tag = ? ORDER BY first_seen DESC LIMIT 1",
        (model, tag),
    ).fetchone()
    if last is not None and all(last[key] == row.get(key) for key in PRICE_COLUMNS):
        con.execute(
            "UPDATE price_log SET last_seen = ? WHERE model = ? AND tag = ? AND first_seen = ?",
            (at, model, tag, last["first_seen"]),
        )
        return
    marks = ", ".join("?" for _ in PRICE_COLUMNS)
    con.execute(
        f"INSERT OR REPLACE INTO price_log (model, tag, first_seen, last_seen, "
        f"{', '.join(PRICE_COLUMNS)}) VALUES (?, ?, ?, ?, {marks})",
        (model, tag, at, at, *(row.get(key) for key in PRICE_COLUMNS)),
    )


def replace_endpoints(
    con: sqlite3.Connection, model: str, rows: Sequence[Mapping[str, Any]], *, fetched_at: float
) -> None:
    """Every endpoint row of `model` replaced by `rows`, the price history carried on (spec 7.2)."""
    columns = ("model", *ENDPOINT_COLUMNS, "fetched_at")
    marks = ", ".join("?" for _ in columns)
    with _guard():
        con.execute("DELETE FROM endpoint WHERE model = ?", (model,))
        con.executemany(
            f"INSERT INTO endpoint ({', '.join(columns)}) VALUES ({marks})",
            [(model, *(row.get(key) for key in ENDPOINT_COLUMNS), fetched_at) for row in rows],
        )
        for row in rows:
            _log_price(con, model, row, fetched_at)


def endpoints(con: sqlite3.Connection, model: str) -> list[dict[str, Any]]:
    with _guard():
        return _rows(con.execute("SELECT * FROM endpoint WHERE model = ? ORDER BY tag", (model,)))


def last_fetch(con: sqlite3.Connection, model: str) -> float | None:
    """When `model`'s endpoints were fetched last -- None when never."""
    with _guard():
        value = con.execute(
            "SELECT MAX(fetched_at) FROM endpoint WHERE model = ?", (model,)
        ).fetchone()[0]
    return None if value is None else float(value)


def consumer_row(con: sqlite3.Connection, consumer: str, model: str) -> dict[str, Any] | None:
    """The target order of (consumer, model) -- None when none was ever written."""
    with _guard():
        row = con.execute(
            "SELECT * FROM consumer_provider WHERE consumer = ? AND model = ?", (consumer, model)
        ).fetchone()
    return None if row is None else dict(row)


def consumer_rows(con: sqlite3.Connection, consumer: str) -> list[dict[str, Any]]:
    """Every model's target order of one consumer -- what `<role>.json` is written from."""
    with _guard():
        return _rows(
            con.execute(
                "SELECT * FROM consumer_provider WHERE consumer = ? ORDER BY model", (consumer,)
            )
        )


def upsert_consumer(con: sqlite3.Connection, row: Mapping[str, Any]) -> None:
    """Write one target order; the consumer's rows for other models stay (spec 3)."""
    marks = ", ".join("?" for _ in CONSUMER_COLUMNS)
    updates = ", ".join(f"{key} = excluded.{key}" for key in CONSUMER_COLUMNS[2:])
    with _guard():
        con.execute(
            f"INSERT INTO consumer_provider ({', '.join(CONSUMER_COLUMNS)}) VALUES ({marks}) "
            f"ON CONFLICT (consumer, model) DO UPDATE SET {updates}",
            tuple(row[key] for key in CONSUMER_COLUMNS),
        )


def open_load(
    con: sqlite3.Connection,
    loader: str,
    role: str | None,
    model: str,
    top_tag: str | None,
    *,
    at: float,
) -> None:
    """Close the loader's open row at `at` and open a new one: what it has loaded now (spec 7.1)."""
    with _guard():
        con.execute(
            "UPDATE load_log SET ended_at = ? WHERE loader = ? AND ended_at IS NULL", (at, loader)
        )
        con.execute(
            "INSERT OR REPLACE INTO load_log (loader, role, model, top_tag, loaded_at, ended_at) "
            "VALUES (?, ?, ?, ?, ?, NULL)",
            (loader, role, model, top_tag, at),
        )


def current_load(con: sqlite3.Connection, loader: str) -> dict[str, Any] | None:
    """The loader's open row -- None when it never loaded anything."""
    with _guard():
        row = con.execute(
            "SELECT * FROM load_log WHERE loader = ? AND ended_at IS NULL "
            "ORDER BY loaded_at DESC LIMIT 1",
            (loader,),
        ).fetchone()
    return None if row is None else dict(row)


def open_loads(con: sqlite3.Connection, role: str, model: str) -> list[dict[str, Any]]:
    """The open rows of every agent of `role` that loaded `model` (`providers check`)."""
    with _guard():
        return _rows(
            con.execute(
                "SELECT * FROM load_log WHERE role = ? AND model = ? AND ended_at IS NULL "
                "ORDER BY loader",
                (role, model),
            )
        )


def stored_version() -> int | None:
    """`user_version` straight out of the file header -- None without a file or a header.

    Read as bytes, not through sqlite: `workspace check` writes nothing, and opening a WAL
    database may create its `-shm` file.
    """
    try:
        with path().open("rb") as handle:
            head = handle.read(100)
    except OSError:
        return None
    if len(head) < 100 or not head.startswith(_MAGIC):
        return None
    return int.from_bytes(head[60:64], "big")


def read_provider(consumer: str, model: str) -> dict[str, Any] | None:
    """The `provider` object for `llm.py` -- or None, and never a raise (spec 3, 6.5).

    `mode=rw` WITHOUT `c`: the commit path never creates the file. A missing, locked,
    broken or foreign-version file, or a row that is no JSON object, is None: the
    request goes out without `provider`, as it did before this module existed.
    """
    try:
        con = sqlite3.connect(
            f"{path().absolute().as_uri()}?mode=rw", uri=True, timeout=LLM_BUSY_MS / 1000
        )
    except Exception:  # noqa: BLE001 -- the commit path never raises
        return None
    try:
        con.execute(f"PRAGMA busy_timeout = {LLM_BUSY_MS}")
        if con.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            return None
        row = con.execute(
            "SELECT provider_json FROM consumer_provider WHERE consumer = ? AND model = ?",
            (consumer, model),
        ).fetchone()
        provider = None if row is None else json.loads(row[0])
    except Exception:  # noqa: BLE001 -- the commit path never raises
        return None
    finally:
        con.close()
    return provider if isinstance(provider, dict) else None


def price_log(con: sqlite3.Connection, model: str, tag: str) -> list[dict[str, Any]]:
    """One endpoint's price history, oldest first (spec 7.1)."""
    with _guard():
        return _rows(
            con.execute(
                "SELECT * FROM price_log WHERE model = ? AND tag = ? ORDER BY first_seen",
                (model, tag),
            )
        )


def price_at(con: sqlite3.Connection, model: str, tag: str, at: float) -> dict[str, Any] | None:
    """The price row that held at `at`: the newest with `first_seen <= at` (spec 7.2 step 3)."""
    with _guard():
        row = con.execute(
            "SELECT * FROM price_log WHERE model = ? AND tag = ? AND first_seen <= ? "
            "ORDER BY first_seen DESC LIMIT 1",
            (model, tag, at),
        ).fetchone()
    return None if row is None else dict(row)


def load_at(con: sqlite3.Connection, loader: str, model: str, at: float) -> dict[str, Any] | None:
    """The loader's load row of `model` that contains `at` -- None when none does (spec 7.2)."""
    with _guard():
        row = con.execute(
            "SELECT * FROM load_log WHERE loader = ? AND model = ? AND loaded_at <= ? "
            "AND (ended_at IS NULL OR ended_at > ?) ORDER BY loaded_at DESC LIMIT 1",
            (loader, model, at, at),
        ).fetchone()
    return None if row is None else dict(row)


def loads_since(
    con: sqlite3.Connection,
    model: str,
    since: float,
    *,
    role: str | None = None,
    loader: str | None = None,
) -> list[dict[str, Any]]:
    """Load rows of `model` open or ended from `since` on -- a role's agents, or one loader."""
    column, value = ("role", role) if role is not None else ("loader", loader)
    with _guard():
        return _rows(
            con.execute(
                f"SELECT * FROM load_log WHERE {column} = ? AND model = ? "
                "AND (ended_at IS NULL OR ended_at >= ?) ORDER BY loaded_at",
                (value, model, since),
            )
        )


def bind_session(con: sqlite3.Connection, session_id: str, agent: str, *, at: float) -> None:
    """The session belongs to `agent` -- an upsert; how far it was taken over stays (spec 7.2)."""
    with _guard():
        con.execute(
            "INSERT INTO session_bind (session_id, agent, bound_at) VALUES (?, ?, ?) "
            "ON CONFLICT (session_id) DO UPDATE SET agent = excluded.agent, "
            "bound_at = excluded.bound_at",
            (session_id, agent, at),
        )


def bound_sessions(con: sqlite3.Connection) -> list[dict[str, Any]]:
    with _guard():
        return _rows(con.execute("SELECT * FROM session_bind ORDER BY bound_at, session_id"))


def set_ingested(con: sqlite3.Connection, session_id: str, until_ms: int) -> None:
    """The watermark: `session_message.time_created` (ms) of the last request taken over."""
    with _guard():
        con.execute(
            "UPDATE session_bind SET ingested_until = ? WHERE session_id = ?",
            (until_ms, session_id),
        )


def add_observation(con: sqlite3.Connection, row: Mapping[str, Any]) -> None:
    """One observed request; a `(source, ref)` seen before stays as it was."""
    marks = ", ".join("?" for _ in OBSERVATION_COLUMNS)
    with _guard():
        con.execute(
            f"INSERT OR IGNORE INTO request_obs ({', '.join(OBSERVATION_COLUMNS)}) VALUES ({marks})",
            tuple(row.get(key) for key in OBSERVATION_COLUMNS),
        )


def observations(con: sqlite3.Connection, model: str, *, since: float) -> list[dict[str, Any]]:
    """Every observed request of `model` from `since` on, oldest first."""
    with _guard():
        return _rows(
            con.execute(
                "SELECT * FROM request_obs WHERE model = ? AND at >= ? ORDER BY at, ref",
                (model, since),
            )
        )


def observed(con: sqlite3.Connection, model: str, tag: str, *, since: float) -> bool:
    """Whether `tag` ran a request of `model` from `since` on -- one row looked up, not all."""
    with _guard():
        row = con.execute(
            "SELECT 1 FROM request_obs WHERE model = ? AND tag = ? AND at >= ? LIMIT 1",
            (model, tag, since),
        ).fetchone()
    return row is not None


def pending_observations(con: sqlite3.Connection) -> list[dict[str, Any]]:
    """Rows still waiting: `llm` rows without a tag, tagged rows without a prediction (spec 7.2)."""
    with _guard():
        return _rows(
            con.execute(
                "SELECT * FROM request_obs WHERE (tag IS NULL AND source = 'llm') "
                "OR (tag IS NOT NULL AND predicted_cost IS NULL) ORDER BY at, ref"
            )
        )


def complete_observation(
    con: sqlite3.Connection,
    source: str,
    ref: str,
    *,
    tag: str | None,
    predicted_cost: float | None,
) -> None:
    with _guard():
        con.execute(
            "UPDATE request_obs SET tag = ?, predicted_cost = ? WHERE source = ? AND ref = ?",
            (tag, predicted_cost, source, ref),
        )


def replace_activity(
    con: sqlite3.Connection, rows: Sequence[Mapping[str, Any]], *, fetched_at: float
) -> None:
    """`/activity`'s days: every date in `rows` replaced by them (spec 7.2 step 4)."""
    dates = sorted({row["date"] for row in rows})
    with _guard():
        con.executemany("DELETE FROM activity_day WHERE date = ?", [(date,) for date in dates])
        con.executemany(
            "INSERT INTO activity_day (date, model, provider_name, requests, usage, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (r["date"], r["model"], r["provider_name"], r["requests"], r["usage"], fetched_at)
                for r in rows
            ],
        )


def last_activity_fetch(con: sqlite3.Connection) -> float | None:
    """When `/activity` answered last -- None when never (or never with a row)."""
    with _guard():
        value = con.execute("SELECT MAX(fetched_at) FROM activity_day").fetchone()[0]
    return None if value is None else float(value)


def activity(con: sqlite3.Connection, model: str) -> list[dict[str, Any]]:
    """Every stored `/activity` row of `model`, by date and provider."""
    with _guard():
        return _rows(
            con.execute(
                "SELECT * FROM activity_day WHERE model = ? ORDER BY date, provider_name", (model,)
            )
        )


def cleanup(con: sqlite3.Connection, *, cutoff: float) -> None:
    """Everything older than `cutoff` goes (spec 7.2 step 5) -- with three exceptions.

    The newest price row of each endpoint stays: it is what the next fetch compares with. An open
    load row of an agent stays while it has requests; one of `llm:<slug>` always stays, because
    only a switch opens it again.
    """
    day = time.strftime("%Y-%m-%d", time.gmtime(max(cutoff, 0.0)))
    with _guard():
        con.execute("DELETE FROM request_obs WHERE at < ?", (cutoff,))
        con.execute("DELETE FROM activity_day WHERE date < ?", (day,))
        con.execute("DELETE FROM session_bind WHERE bound_at < ?", (cutoff,))
        con.execute("DELETE FROM load_log WHERE ended_at IS NOT NULL AND ended_at < ?", (cutoff,))
        con.execute(
            "DELETE FROM load_log WHERE ended_at IS NULL AND role IS NOT NULL AND loaded_at < ? "
            "AND NOT EXISTS (SELECT 1 FROM request_obs AS r WHERE r.loader = load_log.loader)",
            (cutoff,),
        )
        con.execute(
            "DELETE FROM price_log WHERE last_seen < ? AND first_seen < (SELECT MAX(p.first_seen) "
            "FROM price_log AS p WHERE p.model = price_log.model AND p.tag = price_log.tag)",
            (cutoff,),
        )


def _tokens(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def record_llm_request(model: str, answer: str, *, at: float | None = None) -> None:
    """One `llm.py` answer into `request_obs` -- or nothing, and never a raise (spec 7.2).

    `mode=rw` WITHOUT `c` and `LLM_BUSY_MS`, like `read_provider`: the commit path never
    creates the file and never waits long. What OpenRouter answered is exact -- who served
    (`provider`) and what it cost (`usage.cost`); `tag` and `predicted_cost` follow from
    `observe.collect`. An answer without an `id` has no key and is left out.
    """
    try:
        data = json.loads(answer)
        ref = data.get("id") if isinstance(data, dict) else None
        if not isinstance(ref, str) or not ref:
            return
        usage = data.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        details = usage.get("prompt_tokens_details")
        cached = _tokens(details.get("cached_tokens")) if isinstance(details, dict) else 0
        cost, provider = usage.get("cost"), data.get("provider")
        row = {
            "source": "llm",
            "ref": ref,
            "loader": f"llm:{model}",
            "model": model,
            "provider_name": provider if isinstance(provider, str) and provider else None,
            "at": time.time() if at is None else at,
            "input": max(_tokens(usage.get("prompt_tokens")) - cached, 0),
            "cache_read": cached,
            "cache_write": 0,
            "output": _tokens(usage.get("completion_tokens")),
            "actual_cost": (
                float(cost)
                if isinstance(cost, (int, float)) and not isinstance(cost, bool)
                else None
            ),
        }
        con = sqlite3.connect(
            f"{path().absolute().as_uri()}?mode=rw", uri=True, timeout=LLM_BUSY_MS / 1000
        )
    except Exception:  # noqa: BLE001 -- the commit path never raises
        return
    try:
        con.execute(f"PRAGMA busy_timeout = {LLM_BUSY_MS}")
        if con.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION:
            add_observation(con, row)
            con.commit()
    except Exception:  # noqa: BLE001 -- the commit path never raises
        return
    finally:
        con.close()
