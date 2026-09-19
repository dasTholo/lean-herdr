"""lean-herdr.db: one file under lean-ctx's data directory, the whole schema, short connections."""

import json
import sqlite3
import stat

import pytest

from lean_herdr.providers import store
from lean_herdr.providers.store import StoreBusy, StoreError, StoreVersion
from tests.providers.helpers import consumer_row, endpoint_row

TABLES = {
    "endpoint",
    "consumer_provider",
    "price_log",
    "load_log",
    "session_bind",
    "request_obs",
    "activity_day",
}


def set_version(version: int) -> None:
    raw = sqlite3.connect(store.path())
    raw.execute(f"PRAGMA user_version = {version}")
    raw.commit()
    raw.close()


def test_the_database_lives_under_lean_ctx_data(data_dir):
    assert store.path() == data_dir / "lean-herdr" / "lean-herdr.db"


def test_connect_creates_the_whole_schema_at_version_one(data_dir):
    con = store.connect()
    try:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        version = con.execute("PRAGMA user_version").fetchone()[0]
        journal = con.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        con.close()
    assert names == TABLES
    assert version == store.SCHEMA_VERSION == 1
    assert journal == "wal"


def test_the_database_file_is_0600(data_dir):
    store.connect().close()
    assert stat.S_IMODE(store.path().stat().st_mode) == 0o600


def test_a_new_database_directory_is_0700(data_dir):
    store.connect().close()
    assert stat.S_IMODE(store.path().parent.stat().st_mode) == 0o700


def test_endpoints_are_replaced_per_model_and_only_that_model(data_dir):
    con = store.connect()
    with store.transaction(con):
        store.replace_endpoints(
            con, "a/m", [endpoint_row("x/fp8"), endpoint_row("y/fp8")], fetched_at=10.0
        )
        store.replace_endpoints(con, "b/m", [endpoint_row("z/fp8")], fetched_at=11.0)
    with store.transaction(con):
        store.replace_endpoints(con, "a/m", [endpoint_row("y/fp8", prompt=3e-7)], fetched_at=20.0)
    assert [r["tag"] for r in store.endpoints(con, "a/m")] == ["y/fp8"]
    assert store.endpoints(con, "a/m")[0]["prompt"] == pytest.approx(3e-7)
    assert [r["tag"] for r in store.endpoints(con, "b/m")] == ["z/fp8"]
    assert store.last_fetch(con, "a/m") == 20.0
    assert store.last_fetch(con, "c/m") is None
    con.close()


def test_a_raise_inside_the_transaction_leaves_the_old_rows(data_dir):
    con = store.connect()
    with store.transaction(con):
        store.replace_endpoints(con, "a/m", [endpoint_row("x/fp8")], fetched_at=10.0)
    with pytest.raises(RuntimeError), store.transaction(con):
        store.replace_endpoints(con, "a/m", [], fetched_at=20.0)
        raise RuntimeError("the config file could not be written")
    assert [r["tag"] for r in store.endpoints(con, "a/m")] == ["x/fp8"]
    con.close()


def test_a_target_order_is_kept_per_consumer_and_model(data_dir):
    """Two projects run `builder` on two models: two rows, neither overwrites the other."""
    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("builder", "a/m", "x/fp8"))
        store.upsert_consumer(con, consumer_row("builder", "b/m", "z/fp8"))
        store.upsert_consumer(con, consumer_row("builder", "a/m", "y/fp8", written_at=5.0))
    row = store.consumer_row(con, "builder", "a/m")
    assert row is not None
    assert (row["top_tag"], row["written_at"]) == ("y/fp8", 5.0)
    assert [r["model"] for r in store.consumer_rows(con, "builder")] == ["a/m", "b/m"]
    assert store.consumer_row(con, "reviewer", "a/m") is None
    con.close()


def test_open_load_closes_the_open_row_and_opens_a_new_one(data_dir):
    con = store.connect()
    with store.transaction(con):
        store.open_load(con, "builder-feat", "builder", "a/m", "x/fp8", at=10.0)
    with store.transaction(con):
        store.open_load(con, "builder-feat", "builder", "a/m", "y/fp8", at=20.0)
        store.open_load(con, "builder-other", "builder", "a/m", None, at=21.0)
    now = store.current_load(con, "builder-feat")
    assert now is not None and now["top_tag"] == "y/fp8" and now["loaded_at"] == 20.0
    closed = con.execute(
        "SELECT ended_at FROM load_log WHERE loader = 'builder-feat' AND loaded_at = 10.0"
    ).fetchone()[0]
    assert closed == 20.0
    assert [r["loader"] for r in store.open_loads(con, "builder", "a/m")] == [
        "builder-feat",
        "builder-other",
    ]
    assert store.current_load(con, "nobody") is None
    con.close()


def test_a_second_writer_waits_and_then_is_busy(data_dir):
    first = store.connect()
    first.execute("BEGIN IMMEDIATE")
    second = store.connect(busy_ms=50)
    with pytest.raises(StoreBusy), store.transaction(second):
        pass
    first.execute("ROLLBACK")
    first.close()
    second.close()


def test_a_newer_schema_makes_the_file_unusable(data_dir):
    store.connect().close()
    set_version(2)
    with pytest.raises(StoreVersion, match="2"):
        store.connect()
    assert store.read_provider("llm:a/m", "a/m") is None
    assert store.stored_version() == 2


def test_a_file_that_is_no_database_is_a_store_error(data_dir):
    store.path().parent.mkdir(parents=True, exist_ok=True)
    store.path().write_bytes(b"not a database at all, and long enough to be read " * 4)
    with pytest.raises(StoreError):
        store.connect()
    assert store.read_provider("llm:a/m", "a/m") is None
    assert store.stored_version() is None


def test_read_provider_never_creates_the_file(data_dir):
    assert store.read_provider("llm:a/m", "a/m") is None
    assert not store.path().exists()
    assert not store.path().parent.exists() or not any(store.path().parent.iterdir())
    assert store.stored_version() is None


def test_read_provider_answers_the_row_of_its_consumer_and_model(data_dir):
    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("llm:a/m", "a/m", "x/fp8"))
    con.close()
    assert store.read_provider("llm:a/m", "a/m") == {"order": ["x/fp8"], "allow_fallbacks": True}
    assert store.read_provider("llm:a/m", "b/m") is None


def test_read_provider_takes_a_broken_row_for_no_row(data_dir):
    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("llm:a/m", "a/m", "x/fp8", provider_json="{nope"))
        store.upsert_consumer(
            con, consumer_row("llm:b/m", "b/m", "x/fp8", provider_json=json.dumps([1]))
        )
    con.close()
    assert store.read_provider("llm:a/m", "a/m") is None
    assert store.read_provider("llm:b/m", "b/m") is None


# -- part D: price history, bindings, observations, activity (plan D) ---------------

#: 2026-09-10 00:26:40 UTC -- the cutoff of the cleanup test.
CUTOFF = 1_789_000_000.0

#: One chat answer as OpenRouter sends it (shape measured 2026-09-18, plan D task 1).
ANSWER_2026_09_18 = json.dumps(
    {
        "id": "gen-1789700000-abc",
        "provider": "Google AI Studio",
        "model": "google/gemini-3.8-flash",
        "choices": [{"message": {"content": "feat(x): y"}}],
        "usage": {
            "prompt_tokens": 1200,
            "completion_tokens": 40,
            "total_tokens": 1240,
            "prompt_tokens_details": {"cached_tokens": 1000},
            "cost": 0.000123,
        },
    }
)


def observed(con, **row):
    base = {
        "source": "opencode",
        "loader": "b",
        "model": "a/m",
        "at": 10.0,
        "input": 1,
        "cache_read": 0,
        "cache_write": 0,
        "output": 1,
    }
    store.add_observation(con, {**base, **row})


def first_seen_at(con, at: float) -> float:
    row = store.price_at(con, "a/m", "x/fp8", at)
    assert row is not None
    return row["first_seen"]


def top_at(con, loader: str, model: str, at: float) -> str:
    row = store.load_at(con, loader, model, at)
    assert row is not None
    return row["top_tag"]


def test_a_repeated_price_moves_last_seen_and_a_changed_one_opens_a_row(data_dir):
    con = store.connect()
    overrides = '[{"min_prompt_tokens": 32000, "prompt": "0.000001"}]'
    for at, rest in [
        (10.0, {"discount": 0.28}),
        (20.0, {"discount": 0.28}),
        (30.0, {"discount": 0.0}),
        (40.0, {"discount": 0.0, "overrides_json": overrides}),
    ]:
        with store.transaction(con):
            store.replace_endpoints(con, "a/m", [endpoint_row("x/fp8", **rest)], fetched_at=at)
    history = store.price_log(con, "a/m", "x/fp8")
    assert [(r["first_seen"], r["last_seen"], r["discount"]) for r in history] == [
        (10.0, 20.0, 0.28),
        (30.0, 30.0, 0.0),
        (40.0, 40.0, 0.0),
    ]
    assert first_seen_at(con, 25.0) == 10.0
    assert first_seen_at(con, 30.0) == 30.0
    assert store.price_at(con, "a/m", "x/fp8", 5.0) is None
    con.close()


def test_a_price_that_comes_back_opens_a_row_of_its_own(data_dir):
    """A, B, A: the third fetch compares with the newest row, B, not with any earlier one."""
    con = store.connect()
    for at, prompt in [(10.0, 1e-7), (20.0, 2e-7), (30.0, 1e-7)]:
        with store.transaction(con):
            store.replace_endpoints(
                con, "a/m", [endpoint_row("x/fp8", prompt=prompt)], fetched_at=at
            )
    history = store.price_log(con, "a/m", "x/fp8")
    assert [(r["first_seen"], r["prompt"]) for r in history] == [
        (10.0, 1e-7),
        (20.0, 2e-7),
        (30.0, 1e-7),
    ]
    con.close()


def test_a_session_binding_is_an_upsert_that_keeps_its_watermark(data_dir):
    con = store.connect()
    with store.transaction(con):
        store.bind_session(con, "ses_1", "builder-feat", at=10.0)
        store.set_ingested(con, "ses_1", 5_000)
        store.bind_session(con, "ses_1", "builder-feat", at=20.0)
    assert store.bound_sessions(con) == [
        {"session_id": "ses_1", "agent": "builder-feat", "bound_at": 20.0, "ingested_until": 5_000}
    ]
    con.close()


def test_an_observation_is_kept_once_per_source_and_ref(data_dir):
    con = store.connect()
    with store.transaction(con):
        observed(con, ref="msg_1", output=7)
        observed(con, ref="msg_1", output=99)
    assert [r["output"] for r in store.observations(con, "a/m", since=0.0)] == [7]
    assert store.observations(con, "a/m", since=11.0) == []
    con.close()


def test_observed_says_whether_a_tag_ran_a_request_of_the_model_since_a_moment(data_dir):
    con = store.connect()
    with store.transaction(con):
        observed(con, ref="msg_1", tag="x/fp8", at=10.0)
        observed(con, ref="msg_2", tag="y/fp8", at=10.0, model="b/m")
    assert store.observed(con, "a/m", "x/fp8", since=10.0) is True
    assert store.observed(con, "a/m", "x/fp8", since=10.5) is False, "before the window"
    assert store.observed(con, "a/m", "y/fp8", since=0.0) is False, "another model's tag"
    assert store.observed(con, "b/m", "x/fp8", since=0.0) is False
    con.close()


def test_pending_rows_are_untagged_llm_rows_and_tagged_rows_without_a_prediction(data_dir):
    con = store.connect()
    with store.transaction(con):
        observed(con, source="llm", ref="gen-1", loader="llm:a/m")
        observed(con, ref="msg_1")
        observed(con, ref="msg_2", tag="x/fp8")
        observed(con, ref="msg_3", tag="x/fp8", predicted_cost=0.1)
    assert [r["ref"] for r in store.pending_observations(con)] == ["gen-1", "msg_2"]
    with store.transaction(con):
        store.complete_observation(con, "llm", "gen-1", tag="x/fp8", predicted_cost=0.2)
    assert [r["ref"] for r in store.pending_observations(con)] == ["msg_2"]
    [done] = [r for r in store.observations(con, "a/m", since=0.0) if r["ref"] == "gen-1"]
    assert (done["tag"], done["predicted_cost"]) == ("x/fp8", 0.2)
    con.close()


def test_the_load_row_that_contains_a_moment(data_dir):
    con = store.connect()
    with store.transaction(con):
        store.open_load(con, "b", "builder", "a/m", "x/fp8", at=10.0)
        store.open_load(con, "b", "builder", "a/m", "y/fp8", at=20.0)
        store.open_load(con, "b", "builder", "z/m", "z/fp8", at=30.0)
        store.open_load(con, "llm:a/m", None, "a/m", "w/fp8", at=5.0)
    assert top_at(con, "b", "a/m", 15.0) == "x/fp8"
    assert top_at(con, "b", "a/m", 20.0) == "y/fp8"
    assert store.load_at(con, "b", "a/m", 35.0) is None, "that row ended when z/m was loaded"
    assert store.load_at(con, "b", "a/m", 5.0) is None
    assert top_at(con, "b", "z/m", 99.0) == "z/fp8"
    assert [r["top_tag"] for r in store.loads_since(con, "a/m", 25.0, role="builder")] == ["y/fp8"]
    assert [r["top_tag"] for r in store.loads_since(con, "a/m", 0.0, loader="llm:a/m")] == ["w/fp8"]
    con.close()


def test_activity_is_replaced_per_date(data_dir):
    def day(date: str, usage: float) -> dict:
        return {"date": date, "model": "a/m", "provider_name": "X", "requests": 1, "usage": usage}

    con = store.connect()
    with store.transaction(con):
        store.replace_activity(
            con, [day("2026-09-13", 1.0), day("2026-09-14", 2.0)], fetched_at=10.0
        )
    with store.transaction(con):
        store.replace_activity(con, [day("2026-09-14", 3.0)], fetched_at=20.0)
    assert [(r["date"], r["usage"]) for r in store.activity(con, "a/m")] == [
        ("2026-09-13", 1.0),
        ("2026-09-14", 3.0),
    ]
    assert store.last_activity_fetch(con) == 20.0
    assert store.activity(con, "b/m") == []
    con.close()


def test_an_llm_request_is_recorded_as_openrouter_answered_it(data_dir):
    store.connect().close()
    store.record_llm_request("google/gemini-3.8-flash", ANSWER_2026_09_18, at=50.0)
    con = store.connect()
    rows = store.observations(con, "google/gemini-3.8-flash", since=0.0)
    con.close()
    assert rows == [
        {
            "source": "llm",
            "ref": "gen-1789700000-abc",
            "loader": "llm:google/gemini-3.8-flash",
            "model": "google/gemini-3.8-flash",
            "tag": None,
            "provider_name": "Google AI Studio",
            "at": 50.0,
            "input": 200,
            "cache_read": 1000,
            "cache_write": 0,
            "output": 40,
            "tps": None,
            "predicted_cost": None,
            "actual_cost": 0.000123,
        }
    ]


def test_an_answer_without_cache_details_or_provider_still_counts(data_dir):
    store.connect().close()
    plain = json.dumps({"id": "gen-2", "usage": {"prompt_tokens": 70, "completion_tokens": 5}})
    store.record_llm_request("a/m", plain, at=60.0)
    con = store.connect()
    [row] = store.observations(con, "a/m", since=0.0)
    con.close()
    assert (row["input"], row["cache_read"], row["output"]) == (70, 0, 5)
    assert (row["provider_name"], row["actual_cost"]) == (None, None)


def test_recording_never_creates_the_file(data_dir):
    """The directory there, as a pane's own files leave it: only `mode=rw` without `c` helps."""
    store.path().parent.mkdir(parents=True)
    store.record_llm_request("a/m", ANSWER_2026_09_18)
    assert not store.path().exists()


def test_a_newer_store_records_nothing_and_raises_nothing(data_dir):
    """Spec 8: a foreign version makes the file unusable -- the commit path leaves it alone."""
    store.connect().close()
    set_version(2)
    store.record_llm_request("a/m", ANSWER_2026_09_18)
    raw = sqlite3.connect(store.path())
    count = raw.execute("SELECT COUNT(*) FROM request_obs").fetchone()[0]
    raw.close()
    assert count == 0


@pytest.mark.parametrize(
    "answer",
    ["not json", "[]", json.dumps({"choices": []}), json.dumps({"id": ""})],
    ids=["no-json", "a-list", "no-id", "empty-id"],
)
def test_an_answer_without_an_id_records_nothing(data_dir, answer):
    store.connect().close()
    store.record_llm_request("a/m", answer)
    con = store.connect()
    assert store.observations(con, "a/m", since=0.0) == []
    con.close()


def test_a_busy_store_swallows_the_record(data_dir, monkeypatch):
    monkeypatch.setattr(store, "LLM_BUSY_MS", 20)
    holder = store.connect()
    holder.execute("BEGIN IMMEDIATE")
    try:
        store.record_llm_request("a/m", ANSWER_2026_09_18)
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    con = store.connect()
    assert store.observations(con, "a/m", since=0.0) == []
    con.close()


def test_cleanup_drops_the_old_and_keeps_what_must_stay(data_dir):
    old, new = CUTOFF - 1_000, CUTOFF + 1_000
    con = store.connect()
    with store.transaction(con):
        store.replace_endpoints(
            con, "a/m", [endpoint_row("x/fp8", discount=0.28)], fetched_at=old - 10
        )
        store.replace_endpoints(con, "a/m", [endpoint_row("x/fp8", discount=0.0)], fetched_at=old)
        observed(con, ref="msg_old", at=old, loader="b-idle")
        observed(con, ref="msg_new", at=new, loader="b-busy")
        store.replace_activity(
            con,
            [
                {
                    "date": "2026-09-09",
                    "model": "a/m",
                    "provider_name": "X",
                    "requests": 1,
                    "usage": 0.1,
                },
                {
                    "date": "2026-09-10",
                    "model": "a/m",
                    "provider_name": "X",
                    "requests": 1,
                    "usage": 0.1,
                },
            ],
            fetched_at=new,
        )
        store.bind_session(con, "ses_old", "b-idle", at=old)
        store.bind_session(con, "ses_new", "b-busy", at=new)
        con.execute(
            "INSERT INTO load_log VALUES ('b-gone', 'builder', 'a/m', 'x/fp8', ?, ?)",
            (old - 5, old),
        )
        store.open_load(con, "b-idle", "builder", "a/m", "x/fp8", at=old)
        store.open_load(con, "b-busy", "builder", "a/m", "x/fp8", at=old)
        store.open_load(con, "llm:a/m", None, "a/m", "x/fp8", at=old)
    with store.transaction(con):
        store.cleanup(con, cutoff=CUTOFF)
    assert [r["first_seen"] for r in store.price_log(con, "a/m", "x/fp8")] == [old], (
        "the newest stays"
    )
    assert [r["ref"] for r in store.observations(con, "a/m", since=0.0)] == ["msg_new"]
    assert [r["date"] for r in store.activity(con, "a/m")] == ["2026-09-10"]
    assert [r["session_id"] for r in store.bound_sessions(con)] == ["ses_new"]
    loaders = {row[0] for row in con.execute("SELECT loader FROM load_log")}
    assert loaders == {"b-busy", "llm:a/m"}, "an llm: row stays open: only a switch reopens it"
    con.close()
