"""What was observed: a role's requests out of opencode.db, and the measures that correct a rank.

Part C reads opencode.db for a role's token mix (spec 6.3 step 4) and answers NEUTRAL measures --
cost factor 1, no own tok/s (spec 1.1). Part D fills `measures` and `llm_requests` and adds the
collection (spec 7). opencode.db is read `mode=ro`, without `immutable` so that the newest steps
in its WAL count, and never written (spec 1.2 D13).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lean_herdr import export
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


def opencode_requests(
    role: str, model: str, *, sessions: int, db_path: Path | None = None
) -> list[Request] | None:
    """The requests of `role`'s last `sessions` sessions on `model`: one per finished step.

    None is `no_sessions`: opencode.db is missing, locked, or lacks the tables and
    columns read here -- the caller prices a default request instead (spec 8).
    """
    path = Path(db_path) if db_path is not None else export.OPENCODE_DB
    if not path.is_file():
        return None
    try:
        con = sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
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
    con: sqlite3.Connection, consumer: str, model: str, cfg: ProvidersSettings
) -> list[Request]:
    """The observed requests of an `llm:` consumer -- none until part D records them."""
    return []


def measures(con: sqlite3.Connection, model: str, tag: str, cfg: ProvidersSettings) -> Measures:
    """Own measurements of one endpoint -- neutral until part D collects them."""
    return Measures()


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
