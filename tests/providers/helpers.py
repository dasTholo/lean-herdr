"""Rows and objects the provider tests build again and again."""

from __future__ import annotations

import json
from typing import Any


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
