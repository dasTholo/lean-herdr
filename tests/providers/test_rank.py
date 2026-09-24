"""Ranking a consumer's endpoints: fetch, filter, re-price, order (spec 6.3).

Prices and measurements are the fixtures' (dated 2026-09-15). The default request of a role
is 6061 input, 13939 cache-read and 202 output tokens (ProvidersSettings defaults).
"""

import itertools
import json
from typing import Any

import pytest

from lean_herdr.providers import observe, rank, store
from lean_herdr.providers.observe import Measures
from lean_herdr.providers.rank import Ranking
from lean_herdr.settings import ProvidersSettings
from tests.providers.helpers import KEY_ENV, Endpoints, endpoint_row, fixture, price_only
from tests.providers.opencode_db import Session, Step, make_opencode_db

DEEPSEEK = "deepseek/deepseek-v3.2"
QWEN = "qwen/qwen3-coder"
GEMINI = "google/gemini-3.8-flash"
#: The measured fields of an endpoint row -- the ones two deployments behind one tag fold.
FIGURES = ("uptime_30m", "uptime_1d", "throughput_p50", "latency_p50_ms", "perf_requests")


@pytest.fixture
def con(data_dir):
    connection = store.connect()
    yield connection
    connection.close()


def ranked(con, consumer, model, name, *, no_auth, db, cfg=None, now=1_000.0, **kwargs):
    """`rank.rank` against fixture `name` -- or against the `request` a test hands in."""
    request = kwargs.pop("request") if "request" in kwargs else Endpoints({model: fixture(name)})
    return rank.rank(
        con,
        consumer,
        model,
        cfg or price_only(),
        request=request,
        env=kwargs.pop("env", KEY_ENV),
        auth_path=no_auth,
        now=lambda: now,
        db_path=db,
        **kwargs,
    )


def tags(ranking, *, passing=True):
    return [c.tag for c in ranking.candidates if (c.excluded is None) == passing]


def rows_of(payload: Any) -> list[dict[str, Any]]:
    """`parse_endpoints` of a body the test knows to be well-formed."""
    rows = rank.parse_endpoints(payload)
    assert rows is not None
    return rows


def provider_of(ranking: Ranking) -> dict[str, Any]:
    """The provider object of a ranking the test knows to have one."""
    assert ranking.provider is not None
    return ranking.provider


def test_parse_prefers_the_text_generation_workload():
    rows = rows_of(json.loads(fixture("kimi-k2-workload-2026-09-15.json")))
    by_tag = {row["tag"]: row for row in rows}
    assert by_tag["moonshotai/fp8"]["throughput_p50"] == 80.0
    assert by_tag["moonshotai/fp8"]["latency_p50_ms"] == 1200.0
    assert by_tag["moonshotai/fp8"]["perf_requests"] == 5321
    assert by_tag["groq"]["throughput_p50"] == 400.0
    assert by_tag["groq"]["latency_p50_ms"] == 300.0
    assert by_tag["groq"]["perf_requests"] is None
    assert (by_tag["groq"]["tools"], by_tag["groq"]["reasoning"]) == (1, 0)


def test_parse_without_a_key_leaves_latency_and_throughput_empty():
    rows = rows_of(json.loads(fixture("deepseek-v3.2-nokey-2026-09-15.json")))
    gmicloud = next(row for row in rows if row["tag"] == "gmicloud/fp8")
    assert gmicloud["throughput_p50"] is None and gmicloud["latency_p50_ms"] is None
    assert gmicloud["prompt"] == pytest.approx(0.2088e-6)
    assert gmicloud["cache_read"] == pytest.approx(0.022e-6)
    assert gmicloud["cache_write"] is None
    assert gmicloud["discount"] == pytest.approx(0.28)
    assert gmicloud["provider_name"] == "GMICloud"
    assert gmicloud["overrides_json"] is None


def test_parse_keeps_the_overrides_as_delivered():
    rows = rows_of(json.loads(fixture("qwen3-coder-2026-09-15.json")))
    alibaba = next(row for row in rows if row["tag"] == "alibaba/opensource")
    assert json.loads(alibaba["overrides_json"])[0] == {
        "min_prompt_tokens": 32000,
        "prompt": "0.000001755",
        "completion": "0.000008775",
    }
    turbo = next(row for row in rows if row["tag"] == "deepinfra/turbo")
    assert (turbo["quantization"], turbo["status"]) == ("fp4", -2)


@pytest.mark.parametrize(
    "payload",
    [{"data": []}, [], {"data": {"endpoints": "none"}}, {"error": {"code": 404}}],
)
def test_a_body_of_another_shape_is_no_endpoints(payload):
    assert rank.parse_endpoints(payload) is None


def test_an_endpoint_without_a_tag_is_left_out():
    payload = {"data": {"endpoints": [{"provider_name": "x"}, {"tag": "y/fp8", "pricing": {}}]}}
    assert [row["tag"] for row in rows_of(payload)] == ["y/fp8"]


def test_parse_folds_a_tag_served_twice_into_one_row_with_the_weaker_figures():
    """baseten serves glm-5.3 twice under fp4 and twice under fp8 (answer of 2026-09-19)."""
    rows = rows_of(json.loads(fixture("glm-5.3-2026-09-19.json")))
    found = [row["tag"] for row in rows]
    assert len(found) == 32 and len(set(found)) == 32
    assert (found.index("baseten/fp4"), found.index("baseten/fp8")) == (19, 31)
    by_tag = {row["tag"]: row for row in rows}
    fp8 = [by_tag["baseten/fp8"][key] for key in FIGURES]
    assert fp8 == pytest.approx([98.54014598540147, 97.21513369577278, 96.0, 812.0, 439])
    fp4 = [by_tag["baseten/fp4"][key] for key in FIGURES]
    # uptime_30m: one deployment has no value for the window, which is not the worse one
    assert fp4 == pytest.approx([100.0, 99.76111723631018, 56.0, 1777.5, 827])


def test_folding_keeps_the_first_entrys_prices_and_leaves_an_unmeasured_field_empty():
    first = {"tag": "x/fp8", "pricing": {"prompt": "0.000001"}, "uptime_last_1d": 99.0}
    second = {
        "tag": "x/fp8",
        "pricing": {"prompt": "0.000002"},
        "uptime_last_1d": None,
        "throughput_last_30m": {"p50": 40},
    }
    rows = rows_of({"data": {"endpoints": [first, {"tag": "y/fp8"}, second]}})
    assert [row["tag"] for row in rows] == ["x/fp8", "y/fp8"]
    assert rows[0]["prompt"] == pytest.approx(1e-6)
    assert [rows[0][key] for key in FIGURES] == [None, 99.0, 40.0, None, None]


def test_a_tag_served_twice_fills_the_store_and_is_ranked(con, no_auth, no_opencode_db):
    rows = rows_of(json.loads(fixture("glm-5.3-2026-09-19.json")))
    with store.transaction(con):
        store.replace_endpoints(con, "z-ai/glm-5.3", rows, fetched_at=900.0)
    stock = {row["tag"]: row for row in store.endpoints(con, "z-ai/glm-5.3")}
    assert len(stock) == 32 and stock["baseten/fp8"]["latency_p50_ms"] == 812.0
    ranking = ranked(
        con,
        "builder",
        "z-ai/glm-5.3",
        "glm-5.3-2026-09-19.json",
        no_auth=no_auth,
        db=no_opencode_db,
        force_fetch=True,
    )
    assert ranking.reason is None and len(ranking.candidates) == 32


def test_the_cache_price_decides_a_roles_default_mix(con, no_auth, no_opencode_db):
    """gmicloud's cache read at 0.022 $/M beats every lower prompt price (spec 2.1)."""
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
    )
    assert ranking.reason is None
    assert tags(ranking) == ["gmicloud/fp8", "streamlake/fp8", "novita/fp8", "atlas-cloud/fp8"]
    # venice/fp8: 92.0 % over 30 minutes, under HEALTHY_UPTIME (spec B 5)
    assert [(c.tag, c.excluded) for c in ranking.candidates if c.excluded] == [
        ("deepinfra/fp4", "quantization"),
        ("venice/fp8", "degraded"),
    ]
    top = ranking.candidates[0]
    expected = (6061 * 0.2088e-6 + 13939 * 0.022e-6 + 202 * 0.2952e-6) / 20202 * 1_000_000
    assert top.mix_price == pytest.approx(expected)
    assert top.effective_price == pytest.approx(expected)
    assert (top.throughput, top.latency_s) == (38.0, 1.35)
    assert ranking.mix == {
        "no_sessions": True,
        "source": "default",
        "requests": 1,
        "input": 0.3,
        "cache_read": 0.69,
        "cache_write": 0.0,
        "output": 0.01,
    }


def test_the_fetch_runs_only_when_the_stock_is_older_than_max_age(con, no_auth, no_opencode_db):
    seen = Endpoints({DEEPSEEK: fixture("deepseek-v3.2-key-2026-09-15.json")})
    cfg = price_only(max_age_min=10.0)
    for now in (1_000.0, 1_599.0):
        ranked(
            con,
            "builder",
            DEEPSEEK,
            "",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=cfg,
            now=now,
            request=seen,
        )
    assert len(seen.urls) == 1
    ranked(
        con,
        "builder",
        DEEPSEEK,
        "",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=cfg,
        now=1_600.0,
        request=seen,
    )
    assert len(seen.urls) == 2
    ranked(
        con,
        "builder",
        DEEPSEEK,
        "",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=cfg,
        now=1_601.0,
        request=seen,
        force_fetch=True,
    )
    assert len(seen.urls) == 3
    assert seen.urls[0] == "https://openrouter.ai/api/v1/models/deepseek/deepseek-v3.2/endpoints"
    assert seen.headers[0] == {"Authorization": "Bearer sk-test"}


def test_without_a_key_nothing_is_fetched_and_the_reason_is_no_key(con, no_auth, no_opencode_db):
    seen = Endpoints({DEEPSEEK: fixture("deepseek-v3.2-key-2026-09-15.json")})
    ranking = ranked(
        con, "builder", DEEPSEEK, "", no_auth=no_auth, db=no_opencode_db, env={}, request=seen
    )
    assert ranking.reason == "no_key"
    assert seen.urls == []


def test_a_failed_fetch_keeps_the_stock(con, no_auth, no_opencode_db):
    ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
    )
    later = ranked(
        con,
        "builder",
        DEEPSEEK,
        "",
        no_auth=no_auth,
        db=no_opencode_db,
        now=99_999.0,
        request=Endpoints({DEEPSEEK: None}),
    )
    assert later.reason is None
    assert tags(later)[0] == "gmicloud/fp8"
    assert store.last_fetch(con, DEEPSEEK) == 1_000.0


def test_no_stock_and_a_failed_fetch_is_no_endpoints(con, no_auth, no_opencode_db):
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "",
        no_auth=no_auth,
        db=no_opencode_db,
        request=Endpoints({DEEPSEEK: "<html>rate limited</html>"}),
    )
    assert ranking.reason == "no_endpoints"
    assert ranking.candidates == [] and ranking.provider is None


@pytest.mark.parametrize(
    ("cfg", "out", "why"),
    [
        (price_only(min_uptime=95.0), "venice/fp8", "uptime"),
        (price_only(max_latency_p50_s=2.0), "streamlake/fp8", "latency"),
        (price_only(min_throughput_p50=30.0), "streamlake/fp8", "throughput"),
    ],
    ids=["uptime", "latency-in-seconds", "throughput"],
)
def test_a_threshold_excludes_whoever_misses_it(con, no_auth, no_opencode_db, cfg, out, why):
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=cfg,
    )
    assert out not in tags(ranking)
    assert next(c.excluded for c in ranking.candidates if c.tag == out) == why


def test_a_threshold_without_a_measurement_is_not_passed(con, no_auth, no_opencode_db):
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-nokey-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=price_only(min_throughput_p50=10.0),
    )
    assert ranking.reason == "no_candidate"
    assert ranking.provider is None
    assert {c.excluded for c in ranking.candidates} == {"throughput"}


@pytest.mark.parametrize(
    ("baseten", "zai"),
    [(-5, 0), (None, 0), (None, -5)],
    ids=["negative-after-0", "missing-after-0", "missing-after-negative"],
)
def test_status_is_shown_not_filtered_and_breaks_a_price_tie_before_tag(
    con, no_auth, no_opencode_db, baseten, zai
):
    """baseten and z-ai cost the same: the higher status leads, a missing one comes last."""
    payload = json.loads(fixture("glm-4.6-2026-09-15.json"))
    for endpoint in payload["data"]["endpoints"]:
        status = {"baseten/fp8": baseten, "z-ai/fp8": zai}.get(endpoint["tag"], endpoint["status"])
        if status is None:
            del endpoint["status"]
        else:
            endpoint["status"] = status
    ranking = ranked(
        con,
        "builder",
        "z-ai/glm-4.6",
        "",
        no_auth=no_auth,
        db=no_opencode_db,
        request=Endpoints({"z-ai/glm-4.6": json.dumps(payload)}),
    )
    assert tags(ranking) == ["z-ai/fp8", "baseten/fp8", "parasail/fp8"]
    assert [c.status for c in ranking.candidates] == [zai, baseten, -2]
    assert ranking.candidates[0].effective_price == ranking.candidates[1].effective_price


def test_price_alone_is_not_enough(con, no_auth, no_opencode_db):
    """gemini's cheapest tier has 84 % uptime over a day and a 16 s median latency (spec 2.1).

    It leaves the order as `degraded` by default (spec B 5), and as `uptime` under a floor.
    """
    cheap = ranked(
        con,
        "llm:" + GEMINI,
        GEMINI,
        "gemini-3.8-flash-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
    )
    assert tags(cheap) == ["google-ai-studio", "google-vertex/global"]
    excluded = {c.tag: c.excluded for c in cheap.candidates if c.excluded}
    assert excluded == {"deepinfra/fp8": "no_reasoning", "google-vertex/global/flex": "degraded"}
    sound = ranked(
        con,
        "llm:" + GEMINI,
        GEMINI,
        "gemini-3.8-flash-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=price_only(min_uptime=95.0),
    )
    assert tags(sound) == ["google-ai-studio", "google-vertex/global"]
    assert next(c.excluded for c in sound.candidates if c.tag == "google-vertex/global/flex") == (
        "uptime"
    ), "a floor that is set excludes outright"
    assert sound.mix["source"] == "default"
    assert sound.mix["cache_read"] == 0.0


def test_an_opencode_role_needs_tools_not_reasoning(con, no_auth, no_opencode_db):
    ranking = ranked(
        con,
        "builder",
        GEMINI,
        "gemini-3.8-flash-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
    )
    assert "deepinfra/fp8" in tags(ranking)


def test_the_provider_object_carries_order_fallbacks_and_the_set_thresholds(
    con, no_auth, no_opencode_db
):
    cfg = price_only(min_throughput_p50=30.0, max_latency_p50_s=2.0)
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=cfg,
    )
    # venice/fp8: 92.0 % over 30 minutes, under HEALTHY_UPTIME (spec B 5)
    assert ranking.provider == {
        "order": ["gmicloud/fp8", "novita/fp8", "atlas-cloud/fp8"],
        "allow_fallbacks": True,
        "quantizations": ["fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown"],
        "preferred_min_throughput": {"p50": 30.0},
        "preferred_max_latency": {"p50": 2.0},
    }


def test_max_price_is_off_by_default_and_takes_the_dearest_price_with_overrides(
    con, no_auth, no_opencode_db
):
    plain = ranked(
        con, "builder", QWEN, "qwen3-coder-2026-09-15.json", no_auth=no_auth, db=no_opencode_db
    )
    assert "max_price" not in provider_of(plain)
    assert "preferred_max_latency" not in provider_of(plain)
    capped = ranked(
        con,
        "builder",
        QWEN,
        "qwen3-coder-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=price_only(max_price_factor=1.5),
    )
    assert provider_of(capped)["max_price"] == {
        "prompt": pytest.approx(2.925 * 1.5),
        "completion": pytest.approx(14.625 * 1.5),
    }


def test_a_roles_own_requests_are_priced_with_their_overrides(con, no_auth, tmp_path):
    """40 000 prompt tokens per request: alibaba's first override holds, not its base."""
    db = make_opencode_db(
        tmp_path / "opencode.db",
        [
            Session(
                "ses_1",
                "builder",
                QWEN,
                updated_ms=1,
                steps=[Step(at_ms=1, input=40000, output=1000)],
            )
        ],
    )
    ranking = ranked(con, "builder", QWEN, "qwen3-coder-2026-09-15.json", no_auth=no_auth, db=db)
    alibaba = next(c for c in ranking.candidates if c.tag == "alibaba/opensource")
    assert alibaba.mix_price == pytest.approx(
        (40000 * 1.755e-6 + 1000 * 8.775e-6) / 41000 * 1_000_000
    )
    assert ranking.mix["source"] == "opencode" and ranking.mix["requests"] == 1
    assert "no_sessions" not in ranking.mix


def test_an_override_nobody_can_read_is_flagged(con, no_auth, no_opencode_db):
    payload = json.loads(fixture("qwen3-coder-2026-09-15.json"))
    alibaba = payload["data"]["endpoints"][-1]
    alibaba["pricing"]["overrides"].append({"gpu_region": "eu", "prompt": "0.000009"})
    ranking = ranked(
        con,
        "builder",
        QWEN,
        "",
        no_auth=no_auth,
        db=no_opencode_db,
        request=Endpoints({QWEN: json.dumps(payload)}),
    )
    assert next(c.unknown_override for c in ranking.candidates if c.tag == "alibaba/opensource")
    assert not next(c.unknown_override for c in ranking.candidates if c.tag == "venice/fp8")


def test_the_effective_price_carries_the_capped_cost_factor(
    con, no_auth, no_opencode_db, monkeypatch
):
    """Observed three times the predicted cost at gmicloud: capped at 2 and ranked by it."""

    def measured(_con, _model, tag, _cfg, **_kwargs):
        return Measures(cost_factor=3.0, n_cost=20) if tag == "gmicloud/fp8" else Measures()

    monkeypatch.setattr(observe, "measures", measured)
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
    )
    gmicloud = next(c for c in ranking.candidates if c.tag == "gmicloud/fp8")
    assert gmicloud.mix_price is not None
    assert gmicloud.effective_price == pytest.approx(gmicloud.mix_price * 2.0)
    assert tags(ranking)[:2] == ["streamlake/fp8", "gmicloud/fp8"]


def test_the_throughput_threshold_takes_own_samples_once_there_are_enough(
    con, no_auth, no_opencode_db, monkeypatch
):
    def measured(_con, _model, tag, _cfg, **_kwargs):
        return Measures(tps_own=35.0, n_tps=20) if tag == "streamlake/fp8" else Measures()

    monkeypatch.setattr(observe, "measures", measured)
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=price_only(min_throughput_p50=30.0),
    )
    assert "streamlake/fp8" in tags(ranking)
    assert next(c.throughput for c in ranking.candidates if c.tag == "streamlake/fp8") == 35.0


@pytest.mark.parametrize(
    ("min_uptime", "out"),
    [(99.0, "gmicloud/fp8"), (93.0, "venice/fp8")],
    ids=["the-day-is-worse", "the-half-hour-is-worse"],
)
def test_the_worse_uptime_window_decides(con, no_auth, no_opencode_db, min_uptime, out):
    """gmicloud: 99.1 % over 30 min, 98.7 % over a day; venice: 92.0 % and 93.5 %."""
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        cfg=price_only(min_uptime=min_uptime),
    )
    assert next(c.excluded for c in ranking.candidates if c.tag == out) == "uptime"


def stocked(con, rows, *, no_auth, db, cfg=None):
    """`rank.rank` for `builder` over `rows` as a stock fetched at this moment -- no fetch."""
    with store.transaction(con):
        store.replace_endpoints(con, "x/model", rows, fetched_at=1_000.0)
    return ranked(
        con, "builder", "x/model", "", no_auth=no_auth, db=db, cfg=cfg, request=Endpoints({})
    )


def test_an_endpoint_under_95_percent_uptime_leaves_the_order(con, no_auth, no_opencode_db):
    """openai/flex led the plan reviewer at 73 % uptime in the FastAPI run (spec B 5)."""
    rows = [endpoint_row("flex/fp8", prompt=1e-8, uptime_30m=73.0), endpoint_row("sound/fp8")]
    ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db)
    assert [(c.tag, c.excluded) for c in ranking.candidates] == [
        ("sound/fp8", None),
        ("flex/fp8", "degraded"),
    ]
    assert provider_of(ranking)["order"] == ["sound/fp8"]


def test_status_is_no_health_measure(con, no_auth, no_opencode_db):
    """Status -5 at 99 % uptime stays in the order; it only loses a price tie (spec B 5)."""
    rows = [endpoint_row("low/fp8", status=-5), endpoint_row("high/fp8")]
    assert tags(stocked(con, rows, no_auth=no_auth, db=no_opencode_db)) == ["high/fp8", "low/fp8"]


def test_when_every_endpoint_is_degraded_every_one_stays(con, no_auth, no_opencode_db):
    """The soft filter never makes `no_candidate`."""
    rows = [
        endpoint_row("a/fp8", uptime_1d=80.0),
        endpoint_row("b/fp8", uptime_30m=90.0, prompt=2e-7),
    ]
    ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db)
    assert ranking.reason is None
    assert tags(ranking) == ["a/fp8", "b/fp8"]


@pytest.mark.parametrize(
    ("uptimes", "expected"),
    [((None, None), None), ((None, 93.9), "degraded"), ((95.0, None), None)],
    ids=["none-is-healthy", "the-known-window-decides", "95-is-healthy"],
)
def test_a_missing_uptime_is_no_evidence(con, no_auth, no_opencode_db, uptimes, expected):
    half_hour, day = uptimes
    rows = [endpoint_row("new/fp8", uptime_30m=half_hour, uptime_1d=day), endpoint_row("old/fp8")]
    ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db)
    assert next(c.excluded for c in ranking.candidates if c.tag == "new/fp8") == expected


def test_a_threshold_keeps_its_own_reason_before_degraded(con, no_auth, no_opencode_db):
    """The hard filters run first: an endpoint they exclude is never also `degraded`."""
    rows = [endpoint_row("slow/fp8", uptime_30m=73.0, throughput_p50=5.0), endpoint_row("ok/fp8")]
    cfg = price_only(min_throughput_p50=10.0)
    ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=cfg)
    assert next(c.excluded for c in ranking.candidates if c.tag == "slow/fp8") == "throughput"


#: tok/s count fully for every consumer.
SPEED_FIRST = ProvidersSettings(speed_weight=(("default", 1.0), ("llm", 1.0)))


def test_a_weight_of_zero_ranks_by_price_bit_for_bit(con, no_auth, no_opencode_db):
    ranking = ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
    )
    assert ranking.weight == 0.0
    passing = [c for c in ranking.candidates if c.excluded is None]
    assert [c.score for c in passing] == [c.effective_price for c in passing]
    assert all(c.score is None for c in ranking.candidates if c.excluded is not None)


def test_the_faster_endpoint_leads_although_it_costs_a_little_more(con, no_auth, no_opencode_db):
    """The orchestrator of the FastAPI run: 4.8 tok/s led, 1.11 times the price bought 47."""
    rows = [
        endpoint_row("morph/fp8", throughput_p50=4.8),
        endpoint_row("deepinfra/fp8", prompt=1.11e-7, completion=2.22e-7, throughput_p50=47.0),
    ]
    ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=SPEED_FIRST)
    assert ranking.weight == 1.0
    assert tags(ranking) == ["deepinfra/fp8", "morph/fp8"]
    fast, slow = ranking.candidates
    assert fast.effective_price is not None and slow.effective_price is not None
    assert fast.score == pytest.approx(fast.effective_price / 47.0)
    assert fast.effective_price > slow.effective_price, "the price stays a price"


def test_a_missing_or_zero_throughput_counts_as_the_lowest_known(con, no_auth, no_opencode_db):
    rows = [
        endpoint_row("none/fp8", throughput_p50=None),
        endpoint_row("zero/fp8", throughput_p50=0.0),
        endpoint_row("slow/fp8", throughput_p50=20.0),
        endpoint_row("fast/fp8", throughput_p50=80.0),
    ]
    ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=SPEED_FIRST)
    scores = {c.tag: c.score for c in ranking.candidates}
    assert scores["none/fp8"] == scores["zero/fp8"] == scores["slow/fp8"]
    assert tags(ranking) == ["fast/fp8", "none/fp8", "slow/fp8", "zero/fp8"]


def test_without_any_throughput_the_price_decides_alone(con, no_auth, no_opencode_db):
    rows = [
        endpoint_row("dear/fp8", prompt=2e-7, throughput_p50=None),
        endpoint_row("cheap/fp8", throughput_p50=None),
    ]
    ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=SPEED_FIRST)
    assert ranking.weight == 0.0
    assert tags(ranking) == ["cheap/fp8", "dear/fp8"]
    assert [c.score for c in ranking.candidates] == [c.effective_price for c in ranking.candidates]


@pytest.mark.parametrize(
    ("consumer", "expected"),
    [
        ("orchestrator", 1.0),
        ("reviewer", 1.0),
        ("builder", 0.5),
        ("llm:z-ai/glm-5.3", 0.25),
    ],
    ids=["built-in-role", "own-role", "default", "llm"],
)
def test_the_speed_weight_goes_by_role_then_llm_then_default(consumer, expected):
    from lean_herdr.settings import providers_settings

    cfg = providers_settings({"providers": {"speed_weight": {"reviewer": 1.0, "llm": 0.25}}})
    assert rank.speed_weight(consumer, cfg) == expected


def test_rank_hands_its_clock_and_opencode_db_to_the_measures(
    con, no_auth, no_opencode_db, monkeypatch
):
    seen: list[tuple[float, object]] = []

    def measured(_con, _model, _tag, _cfg, *, now, db_path):
        seen.append((now(), db_path))
        return Measures()

    monkeypatch.setattr(observe, "measures", measured)
    ranked(
        con,
        "builder",
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
        now=1_234.0,
    )
    assert seen and set(seen) == {(1_234.0, no_opencode_db)}


def test_every_measure_of_one_ranking_sees_its_one_moment(
    con, no_auth, no_opencode_db, monkeypatch
):
    """The clock moves on while the endpoints are measured: the ranking's moment holds."""
    seen: list[float] = []
    clock = itertools.count(1_234.0)

    def measured(_con, _model, _tag, _cfg, *, now, db_path):
        seen.append(now())
        return Measures()

    monkeypatch.setattr(observe, "measures", measured)
    rank.rank(
        con,
        "builder",
        DEEPSEEK,
        price_only(),
        request=Endpoints({DEEPSEEK: fixture("deepseek-v3.2-key-2026-09-15.json")}),
        env=KEY_ENV,
        auth_path=no_auth,
        now=lambda: next(clock),
        db_path=no_opencode_db,
    )
    assert len(seen) > 1 and set(seen) == {1_234.0}


def test_an_llm_consumer_is_priced_by_its_requests_in_the_window(con, no_auth, no_opencode_db):
    """Recorded `llm` requests replace the default request (spec 6.2)."""
    with store.transaction(con):
        store.add_observation(
            con,
            {
                "source": "llm",
                "ref": "gen-1",
                "loader": "llm:" + DEEPSEEK,
                "model": DEEPSEEK,
                "at": 900.0,
                "input": 3000,
                "cache_read": 0,
                "cache_write": 0,
                "output": 1000,
            },
        )
    ranking = ranked(
        con,
        "llm:" + DEEPSEEK,
        DEEPSEEK,
        "deepseek-v3.2-key-2026-09-15.json",
        no_auth=no_auth,
        db=no_opencode_db,
    )
    mix = ranking.mix
    assert (mix["source"], mix["requests"], mix["output"]) == ("llm", 1, 0.25)
