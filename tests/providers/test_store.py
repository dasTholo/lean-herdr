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
