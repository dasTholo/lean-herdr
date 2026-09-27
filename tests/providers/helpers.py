"""Rows and objects the provider tests build again and again."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from lean_herdr.adapters import openrouter
from lean_herdr.settings import ProvidersSettings

#: `[providers].speed_weight` at 0 for every consumer: the ranking by price alone (spec B 1).
PRICE_ONLY = (("default", 0.0), ("llm", 0.0), ("orchestrator", 0.0))


def price_only(**settings: Any) -> ProvidersSettings:
    """`ProvidersSettings` that rank by price alone, as before tok/s counted (spec B 1)."""
    return ProvidersSettings(speed_weight=PRICE_ONLY, **settings)


def endpoint_row(tag: str, **rest: Any) -> dict[str, Any]:
    """One row of the `endpoint` table, prices in dollars per token."""
    return {
        "tag": tag,
        "provider_name": tag.split("/")[0],
        "quantization": "fp8",
        "status": 0,
        "prompt": 1e-7,
        "completion": 2e-7,
        "cache_read": None,
        "cache_write": None,
        "discount": 0.0,
        "overrides_json": None,
        "uptime_30m": 99.0,
        "uptime_1d": 99.0,
        "throughput_p50": 50.0,
        "latency_p50_ms": 800.0,
        "perf_requests": None,
        "tools": 1,
        "reasoning": 1,
        "context_length": 131072,
        **rest,
    }


def consumer_row(consumer: str, model: str, top: str, **rest: Any) -> dict[str, Any]:
    """One row of `consumer_provider`, its `provider_json` ordering `top` first."""
    provider = {"order": [top], "allow_fallbacks": True}
    return {
        "consumer": consumer,
        "model": model,
        "top_tag": top,
        "provider_json": json.dumps(provider, sort_keys=True),
        "mix_json": json.dumps({"source": "default"}, sort_keys=True),
        "predicted_price": 0.1,
        "written_at": 1_789_000_000.0,
        **rest,
    }


FIXTURES = Path(__file__).parent / "fixtures"

#: A key that exists only in here; `auth_path` points at no file.
KEY_ENV = {openrouter.KEY_ENV: "sk-test"}


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class Endpoints:
    """Stands in for `openrouter.request`: answers per model slug, records every call."""

    def __init__(self, answers: dict[str, str | None]) -> None:
        self.answers = answers
        self.urls: list[str] = []
        self.headers: list[dict[str, str]] = []

    def __call__(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: str | None = None,
        timeout_s: float,
    ) -> str | None:
        self.urls.append(url)
        self.headers.append(dict(headers or {}))
        for slug, answer in self.answers.items():
            if url.endswith(f"/models/{slug}/endpoints"):
                return answer
        return None
