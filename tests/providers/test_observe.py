"""Part C of observe: a role's requests out of opencode.db, and neutral measures (spec 6.3, 7.3)."""

import json
import sqlite3

import pytest

from lean_herdr.providers import observe
from lean_herdr.providers.observe import Measures
from lean_herdr.providers.pricing import Request
from lean_herdr.settings import ProvidersSettings
from tests.providers.helpers import endpoint_row
from tests.providers.opencode_db import Session, Step, make_opencode_db

SLUG = "deepseek/deepseek-v3.2"


@pytest.fixture
def db(tmp_path):
    return make_opencode_db(
        tmp_path / "opencode.db",
        [
            Session(
                "ses_old",
                "builder",
                SLUG,
                updated_ms=1_000,
                steps=[Step(at_ms=900, input=5, output=5)],
            ),
            Session(
                "ses_mid",
                "builder",
                SLUG,
                updated_ms=2_000,
                steps=[Step(at_ms=1_900, input=44, output=317, cache_read=18304)],
            ),
            Session(
                "ses_new",
                "builder",
                SLUG,
                updated_ms=3_000,
                steps=[
                    Step(at_ms=2_500, input=9852, output=16, reasoning=131),
                    Step(at_ms=2_900, input=23, output=121, cache_read=18176, cache_write=7),
                ],
            ),
            Session("ses_rev", "reviewer", SLUG, updated_ms=4_000, steps=[Step(4_000, 1, 1)]),
            Session(
                "ses_oth", "builder", "z-ai/glm-4.6", updated_ms=5_000, steps=[Step(5_000, 1, 1)]
            ),
            Session(
                "ses_dir",
                "builder",
                SLUG,
                provider="deepseek",
                updated_ms=6_000,
                steps=[Step(6_000, 1, 1)],
            ),
        ],
    )


def test_a_roles_requests_come_from_its_newest_sessions_with_that_model(db):
    found = observe.opencode_requests("builder", SLUG, sessions=2, db_path=db)
    assert found == [
        Request(at=1.9, input=44, cache_read=18304, cache_write=0, output=317),
        Request(at=2.5, input=9852, cache_read=0, cache_write=0, output=147),
        Request(at=2.9, input=23, cache_read=18176, cache_write=7, output=121),
    ]


def requests_of(role: str, model: str, db, *, sessions: int = 20) -> list[Request]:
    """The requests found -- the test asserts that opencode.db was readable at all."""
    found = observe.opencode_requests(role, model, sessions=sessions, db_path=db)
    assert found is not None
    return found


def test_mix_sessions_bounds_how_far_back_it_reads(db):
    assert len(requests_of("builder", SLUG, db, sessions=1)) == 2
    assert len(requests_of("builder", SLUG, db)) == 4


def test_another_role_model_or_provider_is_not_counted(db):
    assert requests_of("planner", SLUG, db) == []
    assert len(requests_of("reviewer", SLUG, db)) == 1
    assert len(requests_of("builder", "z-ai/glm-4.6", db)) == 1


def test_a_models_variant_changes_nothing(db):
    """opencode 2.0 may add `variant` to a session's model; slug and provider decide."""
    con = sqlite3.connect(db)
    con.execute("UPDATE session_v2 SET model = json_set(model, '$.variant', 'high')")
    con.commit()
    con.close()
    assert len(requests_of("builder", SLUG, db)) == 4


def test_only_assistant_entries_are_requests(db):
    """Not even a user entry that carries a finished step's fields is one."""
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO session_message SELECT id || '-copy', session_id, 'user', seq + 100, "
        "time_created, time_updated, data FROM session_message WHERE type = 'assistant'"
    )
    con.commit()
    con.close()
    assert len(requests_of("builder", SLUG, db)) == 4


def test_a_step_still_running_is_no_request(tmp_path):
    db = make_opencode_db(
        tmp_path / "opencode.db",
        [
            Session(
                "ses_run",
                "builder",
                SLUG,
                updated_ms=1_000,
                steps=[
                    Step(at_ms=500, input=10, output=20),
                    Step(at_ms=900, input=30, output=40, tool_at_ms=950, finished=False),
                ],
            )
        ],
    )
    assert requests_of("builder", SLUG, db) == [
        Request(at=0.5, input=10, cache_read=0, cache_write=0, output=20)
    ]


def test_a_missing_or_foreign_opencode_db_is_no_sessions(tmp_path):
    assert (
        observe.opencode_requests("builder", SLUG, sessions=20, db_path=tmp_path / "no.db") is None
    )
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database " * 20)
    assert observe.opencode_requests("builder", SLUG, sessions=20, db_path=broken) is None
    tableless = tmp_path / "tableless.db"
    con = sqlite3.connect(tableless)
    con.execute("CREATE TABLE session (id TEXT)")
    con.close()
    assert observe.opencode_requests("builder", SLUG, sessions=20, db_path=tableless) is None


def test_only_a_finished_step_with_tokens_is_a_request(db):
    """No end yet, no tokens, `tokens: {}` or garbage: no request.

    A failed step may end without usable tokens (measured 2026-09-19).
    """
    started = {"time": {"created": 2950}}
    finished = {"time": {"created": 2950, "completed": 2960}}
    con = sqlite3.connect(db)
    for seq, data in enumerate(
        (
            {**started, "tokens": {"input": 5, "output": 5}},
            finished,
            {**finished, "tokens": {}},
            {**finished, "tokens": "many"},
        ),
        start=7,
    ):
        con.execute(
            "INSERT INTO session_message VALUES (?, 'ses_new', 'assistant', ?, 2950, 2960, ?)",
            (f"ses_new-odd-{seq}", seq, json.dumps(data)),
        )
    con.commit()
    con.close()
    assert len(requests_of("builder", SLUG, db, sessions=1)) == 2


def test_part_c_has_no_observed_llm_requests_and_neutral_measures(data_dir):
    from lean_herdr.providers import store

    con = store.connect()
    assert observe.llm_requests(con, "llm:a/m", "a/m", ProvidersSettings()) == []
    assert observe.measures(con, "a/m", "x/fp8", ProvidersSettings()) == Measures()
    con.close()


def test_the_effective_throughput_is_openrouters_until_enough_own_samples():
    cfg = ProvidersSettings(min_samples=20)
    endpoint = endpoint_row("x/fp8", throughput_p50=40.0)
    assert observe.effective_throughput(Measures(), endpoint, cfg) == 40.0
    assert observe.effective_throughput(Measures(tps_own=70.0, n_tps=19), endpoint, cfg) == 40.0
    assert observe.effective_throughput(Measures(tps_own=70.0, n_tps=20), endpoint, cfg) == 70.0
    assert (
        observe.effective_throughput(Measures(), endpoint_row("y/fp8", throughput_p50=None), cfg)
        is None
    )


@pytest.mark.parametrize(
    ("measures", "expected"),
    [
        (Measures(), 1.0),
        (Measures(cost_factor=1.3, n_cost=19), 1.0),
        (Measures(cost_factor=1.3, n_cost=20), 1.3),
        (Measures(cost_factor=3.0, n_cost=20), 2.0),
        (Measures(cost_factor=0.2, n_cost=20), 0.5),
    ],
    ids=["neutral", "too-few", "enough", "capped-above", "capped-below"],
)
def test_the_cost_factor_is_one_until_enough_samples_and_capped(measures, expected):
    cfg = ProvidersSettings(min_samples=20, cost_factor_cap=2.0)
    assert observe.cost_factor(measures, cfg) == pytest.approx(expected)


def test_opencode_db_is_only_read_and_the_steps_in_its_wal_count(tmp_path):
    """`mode=ro` without `immutable` (spec 1.2 D13): the WAL is read and left as opencode left it.

    A connection that may write checkpoints the WAL into the file on close and deletes it.
    """
    db = make_opencode_db(
        tmp_path / "opencode.db",
        [Session("ses_a", "builder", SLUG, updated_ms=1_000, steps=[Step(900, 5, 5)])],
    )
    con = sqlite3.connect(db)
    con.execute("PRAGMA journal_mode = WAL")
    # opencode still runs: its newest step sits in the WAL, not yet in the file.
    con.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    con.execute(
        "INSERT INTO session_message SELECT id || '-wal', session_id, type, seq + 10, "
        "time_created + 1, time_updated, data FROM session_message WHERE type = 'assistant'"
    )
    con.commit()
    con.close()
    wal = tmp_path / "opencode.db-wal"
    before = wal.read_bytes()
    assert len(requests_of("builder", SLUG, db)) == 2
    assert wal.is_file() and wal.read_bytes() == before


def test_a_negative_token_count_counts_as_none(tmp_path):
    db = make_opencode_db(
        tmp_path / "opencode.db",
        [
            Session(
                "ses_neg",
                "builder",
                SLUG,
                updated_ms=1_000,
                steps=[Step(at_ms=500, input=10, output=-3, reasoning=4, cache_read=-1)],
            )
        ],
    )
    assert requests_of("builder", SLUG, db) == [
        Request(at=0.5, input=10, cache_read=0, cache_write=0, output=4)
    ]
