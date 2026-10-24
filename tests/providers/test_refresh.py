"""The switch rule, the generated OPENCODE_CONFIG, and refresh as one reason (spec 6.4, 6.5)."""

import json
import stat
from typing import Any

import pytest

from lean_herdr.adapters import opencode
from lean_herdr.providers import observe, rank, store
from lean_herdr.providers.observe import Measures
from lean_herdr.providers.rank import Candidate, Ranking, should_switch
from lean_herdr.settings import ProvidersSettings
from tests.providers.helpers import (
    KEY_ENV,
    Endpoints,
    consumer_row,
    endpoint_row,
    fixture,
    price_only,
)
from tests.providers.opencode_db import Session, Step, make_opencode_db

DEEPSEEK = "deepseek/deepseek-v3.2"
GLM = "z-ai/glm-4.6"
GEMINI = "google/gemini-3.8-flash"
#: baseten serves it twice under fp4 and twice under fp8 (answer of 2026-09-19).
GLM5 = "z-ai/glm-5.3"
FIXTURES = {
    DEEPSEEK: "deepseek-v3.2-key-2026-09-15.json",
    GLM: "glm-4.6-2026-09-15.json",
    GEMINI: "gemini-3.8-flash-2026-09-15.json",
    GLM5: "glm-5.3-2026-09-19.json",
}
#: gmicloud's blended price for a role's default request, $/M (6061 input, 13939 cache, 202 out).
GMICLOUD_PRICE = (6061 * 0.2088e-6 + 13939 * 0.022e-6 + 202 * 0.2952e-6) / 20202 * 1_000_000


def cand(tag, price, *, tps=50.0, lat=1.0, excluded=None, score=None) -> Candidate:
    return Candidate(
        tag=tag,
        provider_name=None,
        status=0,
        quantization="fp8",
        mix_price=price,
        effective_price=price,
        throughput=tps,
        latency_s=lat,
        excluded=excluded,
        unknown_override=False,
        measures=Measures(),
        endpoint={},
        score=score,
    )


def ranking_of(*candidates, reason=None) -> Ranking:
    return Ranking(reason, list(candidates), {"order": [c.tag for c in candidates]}, {})


TARGET = {"top_tag": "a/fp8"}
CFG = price_only(switch_tolerance=0.25)


@pytest.mark.parametrize(
    ("target", "ranking", "expected"),
    [
        (None, ranking_of(cand("b/fp8", 0.1)), True),
        (TARGET, ranking_of(cand("b/fp8", 0.3), cand("a/fp8", 0.2, excluded="uptime")), True),
        (TARGET, ranking_of(cand("b/fp8", 0.3), cand("a/fp8", 0.2, excluded="degraded")), True),
        (TARGET, ranking_of(cand("b/fp8", 0.3)), True),
        (TARGET, ranking_of(cand("a/fp8", 0.2), cand("b/fp8", 0.3)), False),
        (TARGET, ranking_of(cand("b/fp8", 0.1, tps=40.0, lat=1.2), cand("a/fp8", 0.2)), True),
        (TARGET, ranking_of(cand("b/fp8", 0.1, tps=35.0), cand("a/fp8", 0.2)), False),
        (TARGET, ranking_of(cand("b/fp8", 0.1, lat=1.3), cand("a/fp8", 0.2)), False),
        (TARGET, ranking_of(cand("b/fp8", 0.1, tps=None, lat=None), cand("a/fp8", 0.2)), True),
        (TARGET, ranking_of(cand("b/fp8", 0.2), cand("a/fp8", 0.2)), False),
        (None, ranking_of(cand("b/fp8", 0.1), reason="no_key"), False),
    ],
    ids=[
        "no-row-is-written",
        "the-target-top-fails-a-threshold",
        "the-target-top-is-degraded",
        "the-target-top-is-gone",
        "the-target-top-still-leads",
        "cheaper-and-within-tolerance",
        "cheaper-but-too-slow",
        "cheaper-but-too-late",
        "a-missing-measurement-counts-as-met",
        "not-cheaper",
        "no-ranking",
    ],
)
def test_the_switch_rule(target, ranking, expected):
    assert should_switch(target, ranking, CFG) is expected


@pytest.mark.parametrize(
    ("top", "expected"),
    [
        (cand("b/fp8", 0.2, score=0.7), True),
        (cand("b/fp8", 0.2, score=0.75), True),
        (cand("b/fp8", 0.2, score=0.9), False),
        (cand("b/fp8", 0.3, score=0.5, tps=10.0, lat=3.0), True),
        (cand("b/fp8", 0.2), False),
    ],
    ids=[
        "30-percent-better",
        "exactly-the-tolerance-better",
        "10-percent-better",
        "a-better-score-although-dearer-and-later",
        "no-score",
    ],
)
def test_above_a_weight_of_zero_the_score_decides_the_switch(top, expected):
    """`score_new <= (1 - switch_tolerance) * score_current`, latency aside (spec B 4)."""
    current = cand("a/fp8", 0.2, score=1.0)
    ranking = Ranking(None, [top, current], {"order": [top.tag, current.tag]}, {}, 1.0)
    assert should_switch(TARGET, ranking, CFG) is expected


def refreshed(consumer, model, *, no_auth, db, cfg=None, env=KEY_ENV, now=1_000.0):
    return rank.refresh(
        consumer,
        model,
        cfg or price_only(),
        request=Endpoints({model: fixture(FIXTURES[model])}),
        env=env,
        auth_path=no_auth,
        now=lambda: now,
        db_path=db,
    )


def config(role: str) -> dict:
    return json.loads(opencode.config_path(role).read_text(encoding="utf-8"))


def stored(consumer: str, model: str) -> dict[str, Any] | None:
    """The target order of (consumer, model) -- None when none was written."""
    con = store.connect()
    try:
        return store.consumer_row(con, consumer, model)
    finally:
        con.close()


def target_row(consumer: str, model: str) -> dict[str, Any]:
    """The target order of (consumer, model) the test knows was written."""
    row = stored(consumer, model)
    assert row is not None
    return row


def test_a_first_refresh_writes_the_row_and_the_roles_config(data_dir, no_auth, no_opencode_db):
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "switched"
    row = target_row("builder", DEEPSEEK)
    assert row["top_tag"] == "gmicloud/fp8"
    assert row["written_at"] == 1_000.0
    assert row["predicted_price"] == pytest.approx(GMICLOUD_PRICE)
    assert json.loads(row["mix_json"])["source"] == "default"
    written = config("builder")
    assert list(written) == ["providers"]
    block = written["providers"]["openrouter"]["models"][DEEPSEEK][rank.PROVIDER_SLOT]["provider"]
    assert block == json.loads(row["provider_json"])
    assert block["order"][0] == "gmicloud/fp8" and block["allow_fallbacks"] is True
    assert stat.S_IMODE(opencode.config_path("builder").stat().st_mode) == 0o600
    assert stat.S_IMODE(opencode.files_dir().stat().st_mode) == 0o700


def test_the_same_ranking_twice_writes_nothing(data_dir, no_auth, no_opencode_db):
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    before = opencode.config_path("builder").read_bytes()
    assert (
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, now=2_000.0)
        == "unchanged"
    )
    assert target_row("builder", DEEPSEEK)["written_at"] == 1_000.0
    assert opencode.config_path("builder").read_bytes() == before


def test_a_model_with_a_tag_served_twice_is_written(data_dir, no_auth, no_opencode_db):
    assert refreshed("builder", GLM5, no_auth=no_auth, db=no_opencode_db) == "switched"
    order = json.loads(target_row("builder", GLM5)["provider_json"])["order"]
    assert len(order) == len(set(order))


def test_a_changed_block_that_keeps_the_top_rewrites_its_provider_object(
    data_dir, no_auth, no_opencode_db
):
    """Stricter quantizations, same top: the order drops the tag, the file follows (spec 6.4)."""
    refreshed("builder", GEMINI, no_auth=no_auth, db=no_opencode_db)
    strict = price_only(quantizations=("unknown",))
    assert (
        refreshed("builder", GEMINI, no_auth=no_auth, db=no_opencode_db, cfg=strict, now=2_000.0)
        == "reordered"
    )
    row = target_row("builder", GEMINI)
    assert (row["top_tag"], row["written_at"]) == ("google-vertex/global", 1_000.0), (
        "the top is the target since the first write"
    )
    provider = json.loads(row["provider_json"])
    # google-vertex/global/flex: 84 % over a day, degraded (spec B 5)
    assert provider["order"] == ["google-vertex/global", "google-ai-studio"]
    assert provider["quantizations"] == ["unknown"]
    assert config("builder")["providers"]["openrouter"]["models"][GEMINI][rank.PROVIDER_SLOT] == {
        "provider": provider
    }


def undercut(cfg: ProvidersSettings, *, no_auth, db) -> str:
    """`builder` on DEEPSEEK at 2 000 s: streamlake undercuts gmicloud, but misses the tolerance."""
    payload = json.loads(fixture(FIXTURES[DEEPSEEK]))
    streamlake = next(e for e in payload["data"]["endpoints"] if e["tag"] == "streamlake/fp8")
    streamlake["pricing"]["input_cache_read"] = "0.00000001"
    return rank.refresh(
        "builder",
        DEEPSEEK,
        cfg,
        force_fetch=True,
        request=Endpoints({DEEPSEEK: json.dumps(payload)}),
        env=KEY_ENV,
        auth_path=no_auth,
        now=lambda: 2_000.0,
        db_path=db,
    )


def test_a_cheaper_but_slower_endpoint_keeps_the_top_first(data_dir, no_auth, no_opencode_db):
    """No flapping (spec 6.4): the ranking leads with streamlake, the target keeps gmicloud."""
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    assert undercut(price_only(), no_auth=no_auth, db=no_opencode_db) == "unchanged"
    row = target_row("builder", DEEPSEEK)
    assert row["top_tag"] == "gmicloud/fp8"
    assert json.loads(row["provider_json"])["order"][:2] == ["gmicloud/fp8", "streamlake/fp8"]


def test_a_rewrite_under_another_leader_carries_the_kept_tops_price(
    data_dir, no_auth, no_opencode_db
):
    """`predicted_price` is the target top's, not the price of whoever leads the ranking."""
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    capped = price_only(max_price_factor=1.5)
    assert undercut(capped, no_auth=no_auth, db=no_opencode_db) == "reordered"
    row = target_row("builder", DEEPSEEK)
    assert (row["top_tag"], row["written_at"]) == ("gmicloud/fp8", 1_000.0)
    assert row["predicted_price"] == pytest.approx(GMICLOUD_PRICE)


def test_a_new_mix_alone_writes_nothing(data_dir, no_auth, no_opencode_db, tmp_path):
    """The role's own requests move gmicloud's price by 0.72 %, under 1 %: `unchanged`."""
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    own = Step(at_ms=1, input=6000, cache_read=14000, output=200)
    db = make_opencode_db(
        tmp_path / "opencode.db", [Session("ses_1", "builder", DEEPSEEK, updated_ms=1, steps=[own])]
    )
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=db, now=2_000.0) == "unchanged"
    row = target_row("builder", DEEPSEEK)
    assert json.loads(row["mix_json"])["source"] == "default", "the first write's mix stays"
    assert row["predicted_price"] == pytest.approx(GMICLOUD_PRICE)


def test_a_new_mix_that_moves_the_price_is_repriced(data_dir, no_auth, no_opencode_db, tmp_path):
    """The plan reviewer's row kept 0.419 while 0.323 held in the FastAPI run -- no more (B 7)."""
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    before = opencode.config_path("builder").read_bytes()
    own = Step(at_ms=1, input=8000, cache_read=11800, output=200)
    db = make_opencode_db(
        tmp_path / "opencode.db", [Session("ses_1", "builder", DEEPSEEK, updated_ms=1, steps=[own])]
    )
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=db, now=2_000.0) == "repriced"
    row = target_row("builder", DEEPSEEK)
    assert (row["top_tag"], row["written_at"]) == ("gmicloud/fp8", 1_000.0)
    assert json.loads(row["mix_json"])["source"] == "opencode"
    price = (8000 * 0.2088e-6 + 11800 * 0.022e-6 + 200 * 0.2952e-6) / 20000 * 1_000_000
    assert row["predicted_price"] == pytest.approx(price)
    assert opencode.config_path("builder").read_bytes() == before, "the order stands"


def write_v1(role: str) -> None:
    """`<role>.json` in opencode 1's shape -- what a refresh before plan opencode-v2 left behind."""
    models = config(role)["providers"]["openrouter"]["models"]
    old = {m: {"options": entry[rank.PROVIDER_SLOT]} for m, entry in models.items()}
    opencode.config_path(role).write_text(
        json.dumps({"provider": {"openrouter": {"models": old}}}), encoding="utf-8"
    )


def assert_v2(role: str, model: str) -> None:
    written = config(role)
    assert list(written) == ["providers"]
    block = written["providers"]["openrouter"]["models"][model][rank.PROVIDER_SLOT]["provider"]
    assert block == json.loads(target_row(role, model)["provider_json"])


def test_an_unchanged_refresh_rewrites_a_v1_file(data_dir, no_auth, no_opencode_db):
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    write_v1("builder")
    assert (
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, now=2_000.0)
        == "unchanged"
    ), "the reason stays"
    assert_v2("builder", DEEPSEEK)
    assert target_row("builder", DEEPSEEK)["written_at"] == 1_000.0


def test_an_unchanged_refresh_writes_a_missing_file(data_dir, no_auth, no_opencode_db):
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    opencode.config_path("builder").unlink()
    assert (
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, now=2_000.0)
        == "unchanged"
    )
    assert_v2("builder", DEEPSEEK)


def test_a_repriced_refresh_rewrites_a_v1_file_and_opens_no_load_row(
    data_dir, no_auth, no_opencode_db, tmp_path
):
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    write_v1("builder")
    own = Step(at_ms=1, input=8000, cache_read=11800, output=200)
    db = make_opencode_db(
        tmp_path / "opencode.db", [Session("ses_1", "builder", DEEPSEEK, updated_ms=1, steps=[own])]
    )
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=db, now=2_000.0) == "repriced"
    assert_v2("builder", DEEPSEEK)
    con = store.connect()
    try:
        assert store.current_load(con, "builder") is None, "no new load row"
    finally:
        con.close()


@pytest.mark.parametrize(
    ("old", "new", "moved"),
    [
        (None, 0.3, True),
        (0.0, 0.3, True),
        (0.0, 0.0, False),
        (0.419, 0.323, True),
        (1.0, 1.009, False),
        (1.0, 0.99, True),
    ],
    ids=[
        "no-price-yet",
        "a-price-of-zero",
        "zero-stays-zero",
        "the-fastapi-run",
        "under-one-percent",
        "one-percent",
    ],
)
def test_a_price_has_moved_from_one_percent_on(old, new, moved):
    assert rank._moved(old, new) is moved


def test_a_degraded_target_top_is_switched_away_from(data_dir, no_auth, no_opencode_db):
    """venice/fp8 stands at 92.0 % over 30 minutes: the stored top leaves (spec B 5)."""
    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("builder", DEEPSEEK, "venice/fp8"))
    con.close()
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "switched"
    assert target_row("builder", DEEPSEEK)["top_tag"] == "gmicloud/fp8"


def test_an_llm_consumers_rewrite_without_a_new_top_keeps_its_load_row(
    data_dir, no_auth, no_opencode_db
):
    """`llm.py` reads the row on every call; its load row moves only with the top."""
    consumer = "llm:" + GEMINI
    refreshed(consumer, GEMINI, no_auth=no_auth, db=no_opencode_db)
    capped = price_only(max_price_factor=1.5)
    assert (
        refreshed(consumer, GEMINI, no_auth=no_auth, db=no_opencode_db, cfg=capped, now=2_000.0)
        == "reordered"
    )
    assert "max_price" in json.loads(target_row(consumer, GEMINI)["provider_json"])
    con = store.connect()
    loaded = store.current_load(con, consumer)
    con.close()
    assert loaded is not None
    # the cheaper google-vertex/global/flex is degraded (spec B 5)
    assert (loaded["top_tag"], loaded["loaded_at"]) == ("google-ai-studio", 1_000.0)


def test_a_repriced_llm_consumer_keeps_its_load_row(data_dir, no_auth, no_opencode_db):
    """A recorded answer moves the top's price alone: `llm.py`'s load row is not reopened."""
    consumer = "llm:" + GEMINI
    refreshed(consumer, GEMINI, no_auth=no_auth, db=no_opencode_db)
    con = store.connect()
    before = store.current_load(con, consumer)
    con.close()
    assert before is not None
    # Same prompt/completion rates on google-ai-studio and google-vertex/global (only their
    # cache-read price differs): an output-heavy mix without cache reads moves both by the
    # same amount, so the tie -- and with it the top -- stands.
    answer = json.dumps(
        {
            "id": "gen-repriced-test",
            "provider": "Google AI Studio",
            "model": GEMINI,
            "usage": {"prompt_tokens": 20000, "completion_tokens": 1200},
        }
    )
    store.record_llm_request(GEMINI, answer, at=1_000.0)
    assert (
        refreshed(consumer, GEMINI, no_auth=no_auth, db=no_opencode_db, now=2_000.0) == "repriced"
    )
    row = target_row(consumer, GEMINI)
    assert row["top_tag"] == before["top_tag"] == "google-ai-studio"
    assert json.loads(row["mix_json"])["source"] == "llm"
    con = store.connect()
    after = store.current_load(con, consumer)
    con.close()
    assert after is not None
    assert (after["top_tag"], after["loaded_at"]) == (before["top_tag"], before["loaded_at"])


def test_the_orchestrator_leaves_a_slow_top_for_a_fast_one(data_dir, no_auth, no_opencode_db):
    """The FastAPI run: `orch` sat on 4.8 tok/s beside 47 at 1.11 times the price (spec B 4).

    A weight of 1 is the orchestrator's built-in one; the latency is worse and does not count.
    """
    model = "x/model"
    rows = [
        endpoint_row("morph/fp8", throughput_p50=4.8, latency_p50_ms=500.0),
        endpoint_row(
            "deepinfra/fp8",
            prompt=1.11e-7,
            completion=2.22e-7,
            throughput_p50=47.0,
            latency_p50_ms=1500.0,
        ),
    ]
    con = store.connect()
    with store.transaction(con):
        store.replace_endpoints(con, model, rows, fetched_at=1_000.0)
        store.upsert_consumer(con, consumer_row("orchestrator", model, "morph/fp8"))
    con.close()
    reason = rank.refresh(
        "orchestrator",
        model,
        ProvidersSettings(),
        request=Endpoints({}),
        env=KEY_ENV,
        auth_path=no_auth,
        now=lambda: 1_000.0,
        db_path=no_opencode_db,
    )
    assert reason == "switched"
    assert target_row("orchestrator", model)["top_tag"] == "deepinfra/fp8"


def test_a_better_but_not_tolerant_score_keeps_the_top(data_dir, no_auth, no_opencode_db):
    """A faster candidate scores 0.9 of the target's -- inside `switch_tolerance`: no switch (B 4).

    Default weights, not `price_only()`: `orchestrator`'s built-in speed weight is 1.
    """
    model = "x/model"
    rows = [
        endpoint_row("morph/fp8", throughput_p50=90.0),
        endpoint_row("deepinfra/fp8", throughput_p50=100.0),
    ]
    con = store.connect()
    with store.transaction(con):
        store.replace_endpoints(con, model, rows, fetched_at=1_000.0)
        store.upsert_consumer(
            con, consumer_row("orchestrator", model, "morph/fp8", written_at=1_000.0)
        )
    con.close()
    reason = rank.refresh(
        "orchestrator",
        model,
        ProvidersSettings(),
        request=Endpoints({}),
        env=KEY_ENV,
        auth_path=no_auth,
        now=lambda: 2_000.0,
        db_path=no_opencode_db,
    )
    assert reason == "reordered"
    row = target_row("orchestrator", model)
    assert (row["top_tag"], row["written_at"]) == ("morph/fp8", 1_000.0)


def test_one_role_on_two_models_keeps_two_rows_and_one_file_with_both(
    data_dir, no_auth, no_opencode_db
):
    """Two projects run `builder` on different models (spec 1.2 D24)."""
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    refreshed("builder", GLM, no_auth=no_auth, db=no_opencode_db)
    assert set(config("builder")["providers"]["openrouter"]["models"]) == {DEEPSEEK, GLM}
    assert target_row("builder", DEEPSEEK)["top_tag"] == "gmicloud/fp8"
    assert target_row("builder", GLM)["top_tag"] == "z-ai/fp8"


def test_a_switch_rewrites_the_file_out_of_every_row_of_the_role(data_dir, no_auth, no_opencode_db):
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    refreshed("builder", GLM, no_auth=no_auth, db=no_opencode_db)
    strict = price_only(min_uptime=99.5)
    assert (
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, cfg=strict) == "switched"
    )
    models = config("builder")["providers"]["openrouter"]["models"]
    assert models[DEEPSEEK][rank.PROVIDER_SLOT]["provider"]["order"] == ["novita/fp8"]
    assert models[GLM][rank.PROVIDER_SLOT]["provider"]["order"][0] == "z-ai/fp8"


def test_an_llm_consumer_writes_no_file_and_switches_its_load_row(
    data_dir, no_auth, no_opencode_db
):
    consumer = "llm:" + GEMINI
    assert refreshed(consumer, GEMINI, no_auth=no_auth, db=no_opencode_db) == "switched"
    assert not opencode.config_path(consumer).exists()
    con = store.connect()
    loaded = store.current_load(con, consumer)
    con.close()
    assert loaded is not None
    assert loaded["top_tag"] == "google-ai-studio", "google-vertex/global/flex is degraded"
    assert loaded["role"] is None and loaded["model"] == GEMINI


def test_without_a_key_nothing_is_written(data_dir, no_auth, no_opencode_db):
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, env={}) == "no_key"
    assert stored("builder", DEEPSEEK) is None
    assert not opencode.config_path("builder").exists()


def test_no_candidate_keeps_the_target(data_dir, no_auth, no_opencode_db):
    refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
    impossible = price_only(min_throughput_p50=1_000.0)
    assert (
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, cfg=impossible)
        == "no_candidate"
    )
    assert target_row("builder", DEEPSEEK)["top_tag"] == "gmicloud/fp8"


@pytest.mark.parametrize("consumer", ["builder", "llm:" + DEEPSEEK], ids=["role", "llm"])
def test_zero_default_prompt_tokens_price_nothing_and_raise_nothing(
    data_dir, no_auth, no_opencode_db, consumer
):
    """`default_prompt_tokens = 0` (spec 6.1): an empty default request prices no endpoint."""
    empty = price_only(default_prompt_tokens=0)
    assert (
        refreshed(consumer, DEEPSEEK, no_auth=no_auth, db=no_opencode_db, cfg=empty)
        == "no_candidate"
    )
    assert stored(consumer, DEEPSEEK) is None


def test_a_newer_store_is_store_version(data_dir, no_auth, no_opencode_db):
    import sqlite3

    store.connect().close()
    raw = sqlite3.connect(store.path())
    raw.execute("PRAGMA user_version = 2")
    raw.commit()
    raw.close()
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_version"


def test_a_store_held_by_another_writer_is_store_busy(
    data_dir, no_auth, no_opencode_db, monkeypatch
):
    monkeypatch.setattr(store, "WRITER_BUSY_MS", 50)
    holder = store.connect()
    holder.execute("BEGIN IMMEDIATE")
    try:
        assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_busy"
    finally:
        holder.execute("ROLLBACK")
        holder.close()


def test_a_config_that_cannot_be_written_rolls_the_row_back(
    data_dir, no_auth, no_opencode_db, monkeypatch
):
    def refuse():
        raise OSError("read-only file system")

    monkeypatch.setattr(opencode, "ensure_files_dir", refuse)
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_error"
    assert stored("builder", DEEPSEEK) is None


def test_a_broken_row_of_the_same_role_is_store_error_not_a_raise(
    data_dir, no_auth, no_opencode_db
):
    """`write_config` reads every row of the role; one that is no JSON costs this refresh only."""
    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(
            con, consumer_row("builder", "other/model", "x/fp8", provider_json="{nope")
        )
    con.close()
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_error"
    assert stored("builder", DEEPSEEK) is None
    assert not opencode.config_path("builder").exists()


def test_refresh_collects_without_activity_first(data_dir, no_auth, no_opencode_db, monkeypatch):
    """A dispatch never waits for /activity (spec 7.2)."""
    seen: list[bool] = []
    monkeypatch.setattr(
        observe, "collect", lambda con, cfg, **kwargs: seen.append(kwargs["with_activity"])
    )
    assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "switched"
    assert seen == [False]
