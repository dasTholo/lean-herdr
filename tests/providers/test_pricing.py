"""Which price holds for one request, what it costs, and the blended price of many (spec 6.3)."""

import json
from datetime import UTC, datetime

import pytest

from lean_herdr.providers.pricing import (
    Request,
    as_price,
    ceiling,
    default_request,
    mix_price,
    prices_at,
    request_cost,
)
from lean_herdr.settings import ProvidersSettings
from tests.providers.helpers import endpoint_row

#: qwen/qwen3-coder at alibaba/opensource, measured 2026-09-15 (spec 2.4): base 0.975/4.875 $/M,
#: above 32 000 prompt tokens 1.755/8.775, above 128 000 2.925/14.625.
ALIBABA_2026_09_15 = endpoint_row(
    "alibaba/opensource",
    quantization="unknown",
    prompt=0.000000975,
    completion=0.000004875,
    overrides_json=json.dumps(
        [
            {"min_prompt_tokens": 32000, "prompt": "0.000001755", "completion": "0.000008775"},
            {"min_prompt_tokens": 128000, "prompt": "0.000002925", "completion": "0.000014625"},
        ]
    ),
)


def at(day: int, hour: int, minute: int = 0) -> float:
    """Epoch seconds of 2026-09-<day> hh:mm UTC. The 19th is a Saturday, the 21st a Monday."""
    return datetime(2026, 9, day, hour, minute, tzinfo=UTC).timestamp()


def test_the_calendar_the_tests_rely_on():
    assert datetime(2026, 9, 19, tzinfo=UTC).strftime("%A") == "Saturday"
    assert datetime(2026, 9, 21, tzinfo=UTC).strftime("%A") == "Monday"


def req(prompt: int = 1000, output: int = 100, when: float | None = None, **rest) -> Request:
    return Request(
        at=at(21, 12) if when is None else when,
        input=prompt,
        cache_read=rest.get("cache_read", 0),
        cache_write=rest.get("cache_write", 0),
        output=output,
    )


def with_overrides(*entries: dict, **base) -> dict:
    return endpoint_row("p/fp8", overrides_json=json.dumps(list(entries)), **base)


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [(32000, (0.975e-6, 4.875e-6)), (32001, (1.755e-6, 8.775e-6)), (128001, (2.925e-6, 14.625e-6))],
    ids=["at-the-threshold-still-base", "just-above", "above-both-the-later-wins"],
)
def test_min_prompt_tokens_counts_only_when_strictly_above(prompt, expected):
    prices, unknown = prices_at(ALIBABA_2026_09_15, req(prompt=prompt))
    assert (prices["prompt"], prices["completion"]) == pytest.approx(expected)
    assert unknown is False


def test_cached_prompt_tokens_count_towards_the_threshold():
    prices, _ = prices_at(ALIBABA_2026_09_15, req(prompt=100, cache_read=40000))
    assert prices["prompt"] == pytest.approx(1.755e-6)


@pytest.mark.parametrize(
    ("when", "applies"),
    [(at(21, 9, 0), True), (at(21, 16, 59), True), (at(21, 17, 0), False), (at(21, 8, 59), False)],
    ids=["start-included", "last-minute", "end-excluded", "before"],
)
def test_a_utc_window_is_half_open(when, applies):
    endpoint = with_overrides({"utc_start": "0900", "utc_end": "1700", "prompt": "0.00000005"})
    prices, _ = prices_at(endpoint, req(when=when))
    assert prices["prompt"] == pytest.approx(5e-8 if applies else 1e-7)


@pytest.mark.parametrize(
    ("when", "applies"),
    [(at(21, 23, 0), True), (at(22, 5, 59), True), (at(22, 6, 0), False), (at(21, 21, 59), False)],
    ids=["late-evening", "early-morning", "end-excluded", "before-start"],
)
def test_a_utc_window_may_run_over_midnight(when, applies):
    endpoint = with_overrides({"utc_start": "2200", "utc_end": "0600", "prompt": "0.00000005"})
    prices, _ = prices_at(endpoint, req(when=when))
    assert prices["prompt"] == pytest.approx(5e-8 if applies else 1e-7)


def test_utc_days_without_a_window():
    endpoint = with_overrides({"utc_days": ["saturday", "sunday"], "prompt": "0.00000005"})
    assert prices_at(endpoint, req(when=at(19, 12)))[0]["prompt"] == pytest.approx(5e-8)
    assert prices_at(endpoint, req(when=at(21, 12)))[0]["prompt"] == pytest.approx(1e-7)


def test_utc_days_with_a_window_take_the_day_of_the_request():
    """Monday 23:00 is inside; Tuesday 01:00 is the same night but a Tuesday."""
    endpoint = with_overrides(
        {"utc_days": ["monday"], "utc_start": "2200", "utc_end": "0600", "prompt": "0.00000005"}
    )
    assert prices_at(endpoint, req(when=at(21, 23)))[0]["prompt"] == pytest.approx(5e-8)
    assert prices_at(endpoint, req(when=at(22, 1)))[0]["prompt"] == pytest.approx(1e-7)


def test_later_entries_win_per_key_and_missing_keys_inherit():
    endpoint = with_overrides(
        {"min_prompt_tokens": 0, "prompt": "0.000001", "completion": "0.000002"},
        {"min_prompt_tokens": 0, "prompt": "0.000003"},
        cache_read=5e-8,
    )
    prices, _ = prices_at(endpoint, req())
    assert prices["prompt"] == pytest.approx(3e-6)
    assert prices["completion"] == pytest.approx(2e-6)
    assert prices["cache_read"] == pytest.approx(5e-8)


@pytest.mark.parametrize(
    "entry",
    [
        {"min_prompt_tokens": 0, "gpu_region": "eu", "prompt": "0.000009"},
        {"utc_start": "2500", "prompt": "0.000009"},
        {"utc_days": "monday", "prompt": "0.000009"},
        {"min_prompt_tokens": "many", "prompt": "0.000009"},
    ],
    ids=["unknown-condition", "bad-hour", "days-not-a-list", "threshold-not-a-number"],
)
def test_an_entry_with_a_condition_nobody_can_read_does_not_count(entry):
    prices, unknown = prices_at(with_overrides(entry), req())
    assert prices["prompt"] == pytest.approx(1e-7)
    assert unknown is True


def test_price_keys_nobody_pays_neither_count_nor_make_an_entry_unknown():
    endpoint = with_overrides({"min_prompt_tokens": 0, "request": "0.01", "prompt": "0.000002"})
    prices, unknown = prices_at(endpoint, req())
    assert prices["prompt"] == pytest.approx(2e-6)
    assert unknown is False


def test_a_missing_cache_price_costs_the_prompt_price():
    prices = {"prompt": 1e-6, "completion": 2e-6, "cache_read": None, "cache_write": 4e-6}
    cost = request_cost(prices, req(prompt=100, output=10, cache_read=1000, cache_write=50))
    assert cost == pytest.approx(100 * 1e-6 + 1000 * 1e-6 + 50 * 4e-6 + 10 * 2e-6)


def test_without_a_prompt_or_completion_price_there_is_no_cost():
    assert request_cost({"prompt": None, "completion": 1e-6}, req()) is None
    assert request_cost({"prompt": 1e-6, "completion": None}, req()) is None


def test_the_mix_price_is_the_sum_of_costs_over_the_sum_of_tokens_in_dollars_per_million():
    requests = [req(prompt=20000, output=1000), req(prompt=40000, output=1000)]
    price, unknown = mix_price(ALIBABA_2026_09_15, requests)
    base = 20000 * 0.975e-6 + 1000 * 4.875e-6
    above = 40000 * 1.755e-6 + 1000 * 8.775e-6
    assert price == pytest.approx((base + above) / 62000 * 1_000_000)
    assert unknown is False


def test_no_tokens_or_no_price_is_no_mix_price():
    assert mix_price(ALIBABA_2026_09_15, [])[0] is None
    assert mix_price(ALIBABA_2026_09_15, [req(prompt=0, output=0)])[0] is None
    assert mix_price(endpoint_row("p/fp8", prompt=None), [req()])[0] is None


def test_the_default_request_of_a_role_splits_the_prompt_by_the_shares():
    request = default_request(ProvidersSettings(), llm=False, at=5.0)
    assert request == Request(at=5.0, input=6061, cache_read=13939, cache_write=0, output=202)


def test_the_default_request_of_an_llm_model_is_input_and_output_only():
    request = default_request(ProvidersSettings(), llm=True, at=5.0)
    assert request == Request(at=5.0, input=20000, cache_read=0, cache_write=0, output=619)


def test_the_ceiling_takes_every_override_price_into_account():
    prompt, completion = ceiling(ALIBABA_2026_09_15)
    assert (prompt, completion) == pytest.approx((2.925e-6, 14.625e-6))
    assert ceiling(endpoint_row("p/fp8")) == pytest.approx((1e-7, 2e-7))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0.000001", 1e-6),
        (0, 0.0),
        (2e-7, 2e-7),
        ("-1", None),
        (None, None),
        (True, None),
        ("x", None),
    ],
)
def test_as_price_reads_openrouters_text(raw, expected):
    assert as_price(raw) == (expected if expected is None else pytest.approx(expected))
