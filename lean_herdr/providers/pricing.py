"""Which price holds for one request, what it costs, and the blended price of many -- no I/O.

`rank` ranks by it (spec 6.3 step 5) and part D predicts a request's cost with it (spec 7.2).
Prices come as the `endpoint` table stores them: dollars per TOKEN, already discounted --
OpenRouter's `pricing` carries the discount applied (spec 2.1). The prices inside
`overrides` count as discounted too (spec 10, measurement 7). Blended prices are dollars
per MILLION tokens. Stdlib only (spec 1.3).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from lean_herdr.settings import ProvidersSettings

PRICE_KEYS = ("prompt", "completion", "cache_read", "cache_write")

#: OpenRouter's names, in `pricing` and in every `overrides` entry -> ours.
OPENROUTER_PRICE_KEYS = {
    "prompt": "prompt",
    "completion": "completion",
    "input_cache_read": "cache_read",
    "input_cache_write": "cache_write",
}

#: The conditions an override may carry (spec 2.4). Any other key that is no price
#: makes the entry unreadable, and it does not count (`unknown_override`).
CONDITION_KEYS = ("min_prompt_tokens", "utc_start", "utc_end", "utc_days")

#: Prices an override may carry that no request of ours pays: they neither count nor
#: make the entry unknown. `input_cache_write_1h` opencode does not tell apart (spec 12).
OTHER_PRICE_KEYS = frozenset(
    {
        "input_cache_write_1h",
        "request",
        "image",
        "image_output",
        "audio",
        "input_audio_cache",
        "web_search",
        "internal_reasoning",
        "discount",
    }
)

#: `utc_days` spells the UTC weekday in English, lower case, Monday first (OpenAPI).
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class Request:
    """One request as the price sees it. `output` is output plus reasoning."""

    at: float
    input: int
    cache_read: int
    cache_write: int
    output: int

    @property
    def prompt_tokens(self) -> int:
        return self.input + self.cache_read + self.cache_write

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.output


def as_price(value: Any) -> float | None:
    """OpenRouter's price text (`"0.00000029"`) as a float; negative or unreadable: None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        price = float(value)
    except TypeError, ValueError:
        return None
    return price if price >= 0 else None


def _minutes(value: Any) -> int | None:
    """`"HHMM"` (or the same digits as a number) -> minutes after midnight; `2400` ends the day."""
    if isinstance(value, bool):
        return None
    text = f"{value:04d}" if isinstance(value, int) else str(value)
    if len(text) != 4 or not text.isdigit():
        return None
    hours, minutes = int(text[:2]), int(text[2:])
    if minutes > 59 or hours > 24 or (hours == 24 and minutes):
        return None
    return hours * 60 + minutes


def _applies(entry: Mapping[str, Any], req: Request) -> bool | None:
    """Whether every condition of `entry` holds for `req`; None when one cannot be read."""
    known = {*CONDITION_KEYS, *OPENROUTER_PRICE_KEYS, *OTHER_PRICE_KEYS}
    if any(key not in known for key in entry):
        return None
    when = datetime.fromtimestamp(req.at, UTC)
    holds = True
    if "min_prompt_tokens" in entry:
        floor = entry["min_prompt_tokens"]
        if isinstance(floor, bool) or not isinstance(floor, (int, float)):
            return None
        holds = holds and req.prompt_tokens > floor
    if "utc_start" in entry or "utc_end" in entry:
        start = _minutes(entry.get("utc_start", "0000"))
        end = _minutes(entry.get("utc_end", "2400"))
        if start is None or end is None:
            return None
        minute = when.hour * 60 + when.minute
        inside = start <= minute < end if start <= end else (minute >= start or minute < end)
        holds = holds and inside
    if "utc_days" in entry:
        days = entry["utc_days"]
        if not isinstance(days, list) or not all(isinstance(day, str) for day in days):
            return None
        holds = holds and DAYS[when.weekday()] in {day.lower() for day in days}
    return holds


def _overrides(endpoint: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = endpoint.get("overrides_json")
    if not raw:
        return []
    try:
        entries = json.loads(raw)
    except TypeError, ValueError:
        return []
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _override_price(
    endpoint: Mapping[str, Any], entry: Mapping[str, Any], key: str
) -> float | None:
    """One price out of an override entry, already discounted like the base (measurement 7).

    The one place that reads an override's price: `prices_at` and `ceiling` must agree, or
    `max_price` and the blended price would disagree about the same endpoint.
    """
    return as_price(entry.get(key))


def prices_at(endpoint: Mapping[str, Any], req: Request) -> tuple[dict[str, float | None], bool]:
    """The prices that hold for `req`: the base, then every applying override in order.

    Later entries win per price key, keys an entry lacks keep what held before. The bool
    says an entry was skipped because a condition could not be read.
    """
    prices = {key: as_price(endpoint.get(key)) for key in PRICE_KEYS}
    unknown = False
    for entry in _overrides(endpoint):
        verdict = _applies(entry, req)
        if verdict is None:
            unknown = True
            continue
        if not verdict:
            continue
        for theirs, ours in OPENROUTER_PRICE_KEYS.items():
            price = _override_price(endpoint, entry, theirs)
            if price is not None:
                prices[ours] = price
    return prices, unknown


def request_cost(prices: Mapping[str, float | None], req: Request) -> float | None:
    """Dollars for `req`; a missing cache price costs the prompt price (spec 6.3 step 5)."""
    prompt, completion = prices.get("prompt"), prices.get("completion")
    if prompt is None or completion is None:
        return None
    cache_read = prices.get("cache_read")
    cache_write = prices.get("cache_write")
    return (
        req.input * prompt
        + req.cache_read * (prompt if cache_read is None else cache_read)
        + req.cache_write * (prompt if cache_write is None else cache_write)
        + req.output * completion
    )


def mix_price(
    endpoint: Mapping[str, Any], requests: Sequence[Request]
) -> tuple[float | None, bool]:
    """Sum of the costs over the sum of the tokens, in dollars per million tokens."""
    cost = 0.0
    tokens = 0
    unknown = False
    for req in requests:
        prices, odd = prices_at(endpoint, req)
        unknown = unknown or odd
        one = request_cost(prices, req)
        if one is None:
            return None, unknown
        cost += one
        tokens += req.tokens
    if tokens <= 0:
        return None, unknown
    return cost / tokens * 1_000_000, unknown


def default_request(cfg: ProvidersSettings, *, llm: bool, at: float) -> Request:
    """The one request that stands in when nothing was observed (spec 6.3 step 4)."""
    prompt = cfg.default_prompt_tokens
    if llm:
        output = round(prompt * cfg.llm_mix_output / cfg.llm_mix_input)
        return Request(at=at, input=prompt, cache_read=0, cache_write=0, output=output)
    shares = cfg.mix_input + cfg.mix_cache_read + cfg.mix_cache_write
    cache_read = round(prompt * cfg.mix_cache_read / shares)
    cache_write = round(prompt * cfg.mix_cache_write / shares)
    return Request(
        at=at,
        input=prompt - cache_read - cache_write,
        cache_read=cache_read,
        cache_write=cache_write,
        output=round(prompt * cfg.mix_output / shares),
    )


def ceiling(endpoint: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """The dearest prompt and completion price, base and every override (spec 6.3 step 7)."""
    found: dict[str, list[float]] = {"prompt": [], "completion": []}
    for key, prices in found.items():
        base = as_price(endpoint.get(key))
        if base is not None:
            prices.append(base)
        for entry in _overrides(endpoint):
            price = _override_price(endpoint, entry, key)
            if price is not None:
                prices.append(price)
    return (
        max(found["prompt"]) if found["prompt"] else None,
        max(found["completion"]) if found["completion"] else None,
    )
