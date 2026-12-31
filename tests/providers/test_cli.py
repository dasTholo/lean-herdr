"""`lean-herdr providers list | check | apply`: one JSON line, this project's consumers (spec 6.6)."""

import json

import pytest

from lean_herdr import cli
from lean_herdr.adapters import opencode, openrouter
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.providers import cli as providers_cli
from lean_herdr.providers import observe, store
from lean_herdr.providers.observe import Measures
from lean_herdr.settings import SETTINGS_PATH, ProvidersSettings
from tests.doubles import Completed, FakeProc, which_stub
from tests.providers.helpers import KEY_ENV, Endpoints, consumer_row, endpoint_row, fixture
from tests.providers.opencode_db import Session, Step, make_opencode_db

DEEPSEEK = "deepseek/deepseek-v3.2"
GEMINI = "google/gemini-3.8-flash"
DATA = {
    "roles": {"builder": {"kind": "opencode", "model": "openrouter/" + DEEPSEEK}},
    "llm": {"provider": "openrouter", "model": GEMINI},
}


def answers() -> Endpoints:
    return Endpoints(
        {
            DEEPSEEK: fixture("deepseek-v3.2-key-2026-09-15.json"),
            GEMINI: fixture("gemini-3.8-flash-2026-09-15.json"),
        }
    )


def run(command, root, no_auth, db, *, cfg=None, request=None, env=KEY_ENV, herdr=None):
    return providers_cli.run(
        command,
        root=root,
        data=DATA,
        cfg=cfg or ProvidersSettings(),
        request=request or answers(),
        env=env,
        auth_path=no_auth,
        herdr=herdr,
        db_path=db,
        now=lambda: 1_000.0,
    )


@pytest.fixture
def herdr_down(monkeypatch):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(False))
    return Herdr(runner=FakeProc())


def test_list_ranks_every_consumer_of_this_project_and_writes_no_target(
    data_dir, tmp_path, no_auth, no_opencode_db
):
    answer = run("list", tmp_path, no_auth, no_opencode_db)
    assert answer["ok"] is True and answer["command"] == "list"
    assert [(c["consumer"], c["model"]) for c in answer["consumers"]] == [
        ("builder", DEEPSEEK),
        ("llm:" + GEMINI, GEMINI),
    ]
    builder = answer["consumers"][0]
    assert builder["top"] == "gmicloud/fp8" and builder["target"] is None
    assert (builder["speed_weight"], answer["consumers"][1]["speed_weight"]) == (0.5, 0.0)
    assert builder["warnings"] == [] and builder["activity"] == "no_management_key"
    first = builder["endpoints"][0]
    assert set(first) == set(providers_cli.ENDPOINT_FIELDS)
    assert (first["tag"], first["tps_openrouter"], first["cost_factor"], first["n_tps"]) == (
        "gmicloud/fp8",
        38.0,
        None,
        0,
    )
    assert first["score"] == pytest.approx(first["effective_price"] / 38.0**0.5)
    # venice/fp8: 92.0 % over 30 minutes, under HEALTHY_UPTIME (spec B 5)
    assert [(e["tag"], e["excluded"]) for e in builder["endpoints"] if e["excluded"]] == [
        ("deepinfra/fp4", "quantization"),
        ("venice/fp8", "degraded"),
    ]
    con = store.connect()
    assert store.consumer_rows(con, "builder") == []
    con.close()
    assert not opencode.config_path("builder").exists()


def test_apply_writes_every_target_whatever_auto_says(data_dir, tmp_path, no_auth, no_opencode_db):
    answer = run("apply", tmp_path, no_auth, no_opencode_db)
    assert (answer["ok"], answer["command"]) == (True, "apply")
    assert [
        (c["consumer"], c["model"], c["reason"], c["from"], c["to"]) for c in answer["consumers"]
    ] == [
        ("builder", DEEPSEEK, "switched", None, "gmicloud/fp8"),
        ("llm:" + GEMINI, GEMINI, "switched", None, "google-ai-studio"),
    ]
    con = store.connect()
    stored = [store.consumer_row(con, c["consumer"], c["model"]) for c in answer["consumers"]]
    con.close()
    assert [c["predicted_price"] for c in answer["consumers"]] == [
        row["predicted_price"] for row in stored if row is not None
    ]
    assert opencode.config_path("builder").exists()


def test_apply_names_the_top_it_switched_from(data_dir, tmp_path, no_auth, no_opencode_db):
    """Only novita/fp8 clears 99.5 % over both windows: gmicloud/fp8 has to go (spec B 7)."""
    run("apply", tmp_path, no_auth, no_opencode_db)
    answer = run("apply", tmp_path, no_auth, no_opencode_db, cfg=ProvidersSettings(min_uptime=99.5))
    builder = answer["consumers"][0]
    assert (builder["reason"], builder["from"], builder["to"]) == (
        "switched",
        "gmicloud/fp8",
        "novita/fp8",
    )


def test_apply_fetches_even_a_fresh_stock(data_dir, tmp_path, no_auth, no_opencode_db):
    seen = answers()
    run("list", tmp_path, no_auth, no_opencode_db, request=seen)
    assert len(seen.urls) == 2
    run("apply", tmp_path, no_auth, no_opencode_db, request=seen)
    assert len(seen.urls) == 4


def test_apply_without_a_key_is_not_ok(data_dir, tmp_path, no_auth, no_opencode_db):
    answer = run("apply", tmp_path, no_auth, no_opencode_db, env={})
    assert answer["ok"] is False
    assert {c["reason"] for c in answer["consumers"]} == {"no_key"}


def test_check_names_a_running_pane_whose_loaded_order_differs(
    data_dir, tmp_path, no_auth, no_opencode_db, monkeypatch
):
    run("apply", tmp_path, no_auth, no_opencode_db)
    con = store.connect()
    with store.transaction(con):
        store.open_load(con, "builder-feat", "builder", DEEPSEEK, "novita/fp8", at=5.0)
        store.open_load(con, "builder-gone", "builder", DEEPSEEK, "novita/fp8", at=5.0)
        store.open_load(con, "builder-same", "builder", DEEPSEEK, "gmicloud/fp8", at=5.0)
    con.close()
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    proc = FakeProc(
        replies={
            ("agent", "list"): {
                "result": {"agents": [{"name": "builder-feat"}, {"name": "builder-same"}]}
            }
        }
    )
    answer = run("check", tmp_path, no_auth, no_opencode_db, herdr=Herdr(runner=proc))
    builder = answer["consumers"][0]
    assert (builder["target"], builder["candidate"], builder["would_switch"]) == (
        "gmicloud/fp8",
        "gmicloud/fp8",
        False,
    )
    assert builder["predicted_price"] == pytest.approx(builder["price_now"])
    assert builder["score_target"] is not None
    assert builder["score_target"] == builder["score_candidate"]
    assert builder["reload_pending"] == [
        {"agent": "builder-feat", "loaded": "novita/fp8", "target": "gmicloud/fp8"}
    ]
    assert builder["warnings"] == [] and builder["activity"] == "no_management_key"
    assert answer["consumers"][1]["reload_pending"] == []


def test_check_writes_no_target_even_when_it_would_switch(
    data_dir, tmp_path, no_auth, no_opencode_db, herdr_down
):
    run("apply", tmp_path, no_auth, no_opencode_db)
    before = opencode.config_path("builder").read_bytes()
    answer = run(
        "check",
        tmp_path,
        no_auth,
        no_opencode_db,
        cfg=ProvidersSettings(min_uptime=99.5),
        herdr=herdr_down,
    )
    builder = answer["consumers"][0]
    assert (builder["would_switch"], builder["candidate"], builder["target"]) == (
        True,
        "novita/fp8",
        "gmicloud/fp8",
    )
    assert opencode.config_path("builder").read_bytes() == before


def test_main_turns_a_broken_block_into_one_config_error_line(monkeypatch, tmp_path, capsys):
    (tmp_path / SETTINGS_PATH).parent.mkdir(parents=True)
    (tmp_path / SETTINGS_PATH).write_text("[providers]\nauto = 1\n", encoding="utf-8")
    monkeypatch.setattr("lean_herdr.providers.cli.canonical_root", lambda *a, **kw: tmp_path)
    assert providers_cli.main(["list"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False
    assert answer["error"].startswith("config_error: providers.auto"), answer


def test_main_refuses_an_unknown_command_with_one_line(capsys):
    assert providers_cli.main(["rank"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and answer["error"].startswith("usage_error:")


def test_the_router_knows_the_verb():
    assert cli.VERBS["providers"] == "lean_herdr.providers.cli"
    assert "providers" in cli.USAGE


@pytest.mark.parametrize("on_path", [False, True], ids=["no-binary", "no-answer"])
def test_without_a_herdr_that_answers_every_open_row_counts(
    data_dir, tmp_path, no_auth, no_opencode_db, monkeypatch, on_path
):
    """Nobody can say which agents run: `reload_pending` names every open row (spec 6.6)."""
    run("apply", tmp_path, no_auth, no_opencode_db)
    con = store.connect()
    with store.transaction(con):
        store.open_load(con, "builder-feat", "builder", DEEPSEEK, "novita/fp8", at=5.0)
        store.open_load(con, "builder-gone", "builder", DEEPSEEK, "novita/fp8", at=5.0)
    con.close()
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(on_path))
    silent = FakeProc(default=Completed(returncode=1, stderr="no herdr server"))
    answer = run("check", tmp_path, no_auth, no_opencode_db, herdr=Herdr(runner=silent))
    pending = answer["consumers"][0]["reload_pending"]
    assert [p["agent"] for p in pending] == ["builder-feat", "builder-gone"]


def test_a_herdr_that_lists_no_agent_leaves_no_row_pending(
    data_dir, tmp_path, no_auth, no_opencode_db, monkeypatch
):
    """An empty listing is an answer: no agent runs, so no open row waits for a reload."""
    run("apply", tmp_path, no_auth, no_opencode_db)
    con = store.connect()
    with store.transaction(con):
        store.open_load(con, "builder-gone", "builder", DEEPSEEK, "novita/fp8", at=5.0)
    con.close()
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    idle = FakeProc(replies={("agent", "list"): {"result": {"agents": []}}})
    answer = run("check", tmp_path, no_auth, no_opencode_db, herdr=Herdr(runner=idle))
    assert answer["consumers"][0]["reload_pending"] == []


# -- what the reviews of plan C found untested ---------------------------------

#: Spec 7.4's endpoint fields, spelled out: plan D fills the values, the names stay.
SPEC_FIELDS = (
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


def test_every_endpoint_carries_the_spec_fields_by_name(
    data_dir, tmp_path, no_auth, no_opencode_db
):
    assert set(providers_cli.ENDPOINT_FIELDS) == set(SPEC_FIELDS)
    answer = run("list", tmp_path, no_auth, no_opencode_db)
    endpoints = [e for c in answer["consumers"] for e in c["endpoints"]]
    assert endpoints and all(set(e) == set(SPEC_FIELDS) for e in endpoints)


def test_openrouters_figures_come_from_the_stock_and_the_own_from_the_measures(
    data_dir, tmp_path, no_auth, no_opencode_db, monkeypatch
):
    con = store.connect()
    with store.transaction(con):
        row = endpoint_row(
            "a/fp8",
            throughput_p50=40.0,
            perf_requests=321,
            discount=0.25,
            uptime_30m=99.5,
            uptime_1d=98.5,
        )
        store.replace_endpoints(con, DEEPSEEK, [row], fetched_at=1_000.0)
    con.close()
    monkeypatch.setattr(
        "lean_herdr.providers.observe.measures",
        lambda *_a, **_kw: Measures(tps_own=70.0, n_tps=20),
    )
    endpoint = run("list", tmp_path, no_auth, no_opencode_db)["consumers"][0]["endpoints"][0]
    figures = ("tps_openrouter", "tps_own", "n_tps", "perf_requests", "discount")
    assert [endpoint[name] for name in figures] == [40.0, 70.0, 20, 321, 0.25]
    assert (endpoint["uptime_30m"], endpoint["uptime_1d"]) == (99.5, 98.5)


def test_no_candidate_names_no_top_and_no_candidate(
    data_dir, tmp_path, no_auth, no_opencode_db, herdr_down
):
    """Every endpoint fails the filters: the first of the list is an excluded one, never a top."""
    cfg = ProvidersSettings(min_uptime=100.0)
    listed = run("list", tmp_path, no_auth, no_opencode_db, cfg=cfg)["consumers"][0]
    assert (listed["reason"], listed["top"]) == ("no_candidate", None)
    assert listed["endpoints"][0]["excluded"] is not None
    checked = run("check", tmp_path, no_auth, no_opencode_db, cfg=cfg, herdr=herdr_down)
    builder = checked["consumers"][0]
    assert (builder["reason"], builder["candidate"]) == ("no_candidate", None)


def test_a_second_apply_is_unchanged_and_still_ok(data_dir, tmp_path, no_auth, no_opencode_db):
    run("apply", tmp_path, no_auth, no_opencode_db)
    answer = run("apply", tmp_path, no_auth, no_opencode_db)
    assert answer["ok"] is True
    assert {c["reason"] for c in answer["consumers"]} == {"unchanged"}
    assert all("from" not in c and c["predicted_price"] for c in answer["consumers"])


def test_apply_keeps_each_reason_when_the_stored_read_fails(
    data_dir, tmp_path, no_auth, no_opencode_db, monkeypatch
):
    """`_stored`'s own read failing loses `from`/`to`/`predicted_price`, not the whole apply (finding 8)."""
    run("apply", tmp_path, no_auth, no_opencode_db)
    real_connect = store.connect
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        if not kwargs:
            calls["n"] += 1
            if calls["n"] > 1:
                raise store.StoreError("stored read failed")
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(providers_cli.store, "connect", flaky)
    answer = run("apply", tmp_path, no_auth, no_opencode_db, cfg=ProvidersSettings(min_uptime=99.5))
    assert answer["ok"] is True
    builder = answer["consumers"][0]
    assert (builder["reason"], builder["from"], builder["to"]) == ("switched", None, None)
    assert all(c["predicted_price"] is None for c in answer["consumers"])


def test_check_prices_the_target_top_as_it_ranks_now(
    data_dir, tmp_path, no_auth, no_opencode_db, herdr_down
):
    """`predicted_price` is what the target row says, `price_now` what its top costs today."""
    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("builder", DEEPSEEK, "novita/fp8"))
    con.close()
    listed = run("list", tmp_path, no_auth, no_opencode_db)["consumers"][0]
    novita = next(e for e in listed["endpoints"] if e["tag"] == "novita/fp8")
    checked = run("check", tmp_path, no_auth, no_opencode_db, herdr=herdr_down)
    builder = checked["consumers"][0]
    assert (builder["target"], builder["predicted_price"]) == ("novita/fp8", 0.1)
    assert builder["price_now"] == pytest.approx(novita["effective_price"])
    assert builder["score_target"] == pytest.approx(novita["score"])
    assert builder["score_candidate"] == pytest.approx(listed["endpoints"][0]["score"])


def test_main_turns_a_newer_store_into_one_store_version_line(monkeypatch, tmp_path, capsys):
    def newer(*_a, **_kw):
        raise store.StoreVersion("schema version 2, this lean-herdr knows 1")

    monkeypatch.setattr("lean_herdr.providers.cli.canonical_root", lambda *a, **kw: tmp_path)
    monkeypatch.setattr(store, "connect", newer)
    assert providers_cli.main(["list"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer == {
        "ok": False,
        "error": "store_version: schema version 2, this lean-herdr knows 1",
    }


# -- part D: /activity and warnings (plan D) ------------------------------------------

MANAGED = {**KEY_ENV, observe.MANAGEMENT_KEY_ENV: "mk-test"}


def with_activity(body: str | None):
    """The fixtures' endpoints, and `body` for `/activity` -- each `/activity` url recorded."""
    endpoints = answers()
    asked: list[str] = []

    def request(url, **kwargs):
        if url.endswith("/activity"):
            asked.append(url)
            return body
        return endpoints(url, **kwargs)

    return request, asked


def test_list_and_check_fetch_the_activity_once_a_day(
    data_dir, tmp_path, no_auth, no_opencode_db, herdr_down
):
    request, asked = with_activity(fixture("activity-2026-09-15.json"))
    listed = run("list", tmp_path, no_auth, no_opencode_db, request=request, env=MANAGED)
    assert {c["activity"] for c in listed["consumers"]} == {"ok"}
    checked = run(
        "check", tmp_path, no_auth, no_opencode_db, request=request, env=MANAGED, herdr=herdr_down
    )
    assert {c["activity"] for c in checked["consumers"]} == {"ok"}
    assert asked == [f"{openrouter.BASE_URL}/activity"], "once a UTC day"
    con = store.connect()
    assert store.activity(con, DEEPSEEK) != []
    con.close()


def test_apply_collects_with_activity_and_answers_as_before(
    data_dir, tmp_path, no_auth, no_opencode_db
):
    request, asked = with_activity(None)
    answer = run("apply", tmp_path, no_auth, no_opencode_db, request=request, env=MANAGED)
    assert asked == [f"{openrouter.BASE_URL}/activity"]
    assert answer["ok"] is True and set(answer) == {"ok", "command", "consumers"}


def test_list_and_check_carry_each_consumers_warnings(
    data_dir, tmp_path, no_auth, no_opencode_db, herdr_down, monkeypatch
):
    seen: list[tuple] = []
    drift = {"warning": "cost_drift", "tag": "gmicloud/fp8", "value": 1.5, "n": 20}

    def warned(con, consumer, model, role, cfg, **kwargs):
        seen.append((consumer, model, role))
        return [drift] if role is not None else []

    monkeypatch.setattr(observe, "warnings", warned)
    listed = run("list", tmp_path, no_auth, no_opencode_db)
    assert [c["warnings"] for c in listed["consumers"]] == [[drift], []]
    assert seen == [("builder", DEEPSEEK, "builder"), ("llm:" + GEMINI, GEMINI, None)]
    checked = run("check", tmp_path, no_auth, no_opencode_db, herdr=herdr_down)
    assert checked["consumers"][0]["warnings"] == [drift]


# -- the whole loop, nothing stubbed but the network (final review of plan D) ---------

#: One `llm generate` answer as OpenRouter sends it (shape measured 2026-09-18, plan D task 1).
LLM_ANSWER_2026_09_18 = json.dumps(
    {
        "id": "gen-1789700000-abc",
        "provider": "Google AI Studio",
        "model": GEMINI,
        "choices": [{"message": {"content": "feat(x): y"}}],
        "usage": {
            "prompt_tokens": 1200,
            "completion_tokens": 40,
            "prompt_tokens_details": {"cached_tokens": 1000},
            "cost": 0.000123,
        },
    }
)


def test_a_recorded_llm_answer_reaches_the_list_as_its_tops_cost_factor(
    data_dir, tmp_path, no_auth, no_opencode_db
):
    """apply opens the consumer's load row; list tags, predicts, measures and ranks the answer.

    The answer runs under the top apply wrote. Its mix -- mostly cached tokens -- may rank
    another endpoint first now: the measure belongs to the top it ran under.
    """
    run("apply", tmp_path, no_auth, no_opencode_db)
    store.record_llm_request(GEMINI, LLM_ANSWER_2026_09_18, at=1_000.0)
    llm_view = run("list", tmp_path, no_auth, no_opencode_db)["consumers"][1]
    con = store.connect()
    [row] = store.observations(con, GEMINI, since=0.0)
    con.close()
    assert row["tag"] == llm_view["target"] and row["predicted_cost"] > 0
    top = next(e for e in llm_view["endpoints"] if e["tag"] == llm_view["target"])
    assert top["n_cost"] == 1
    assert top["cost_factor"] == pytest.approx(0.000123 / row["predicted_cost"])
    others = [e["n_cost"] for e in llm_view["endpoints"] if e is not top]
    assert others and set(others) == {0}


def test_a_bound_workers_step_reaches_the_list_as_its_tops_own_tok_per_second(
    data_dir, tmp_path, no_auth
):
    """The pane had loaded the top and its order's session is bound: list counts the step."""
    step = Step(500_000, 6061, 202, cache_read=13939, reasoning_ms=(500_000, 501_000))
    db = make_opencode_db(
        tmp_path / "opencode.db",
        [Session("ses_1", "builder", DEEPSEEK, updated_ms=501_000, steps=[step])],
    )
    con = store.connect()
    with store.transaction(con):
        store.open_load(con, "builder-feat", "builder", DEEPSEEK, "gmicloud/fp8", at=5.0)
        store.bind_session(con, "ses_1", "builder-feat", at=900.0)
    con.close()
    builder = run("list", tmp_path, no_auth, db)["consumers"][0]
    top = builder["endpoints"][0]
    assert (builder["top"], top["tag"]) == ("gmicloud/fp8", "gmicloud/fp8")
    assert (top["n_tps"], top["tps_own"]) == (1, pytest.approx(202.0))
