"""Part D's collection: bound sessions out of opencode.db, tags, predictions (spec 7.2).

Moments are 2026-09-14 12:00 UTC and around it; prices are per token, as the endpoint table keeps them.
"""

import json
import os
import sqlite3
import time

import pytest

from lean_herdr.adapters import opencode, openrouter
from lean_herdr.providers import observe, store
from lean_herdr.settings import ProvidersSettings
from tests.providers.helpers import endpoint_row, fixture
from tests.providers.opencode_db import Session, Step, make_opencode_db

SLUG = "deepseek/deepseek-v3.2"
AGENT = "builder-feat"
LLM = "llm:" + SLUG
#: 2026-09-14 12:00 UTC, in seconds and in opencode's milliseconds.
NOON = 1_789_387_200.0
NOON_MS = 1_789_387_200_000
CFG = ProvidersSettings()


@pytest.fixture
def con(data_dir):
    connection = store.connect()
    yield connection
    connection.close()


def loaded(con, loader, top, *, at, role="builder", model=SLUG):
    with store.transaction(con):
        store.open_load(con, loader, role, model, top, at=at)


def bound(con, session, agent=AGENT):
    with store.transaction(con):
        store.bind_session(con, session, agent, at=NOON)


def priced(con, *, at, **prices):
    with store.transaction(con):
        store.replace_endpoints(
            con,
            SLUG,
            [endpoint_row("gmicloud/fp8", provider_name="GMICloud", **prices)],
            fetched_at=at,
        )


def recorded(con, ref, *, at, **rest):
    row = {
        "source": "llm",
        "ref": ref,
        "loader": LLM,
        "model": SLUG,
        "at": at,
        "input": 1000,
        "cache_read": 500,
        "cache_write": 0,
        "output": 100,
        **rest,
    }
    with store.transaction(con):
        store.add_observation(con, row)


def collect(con, db, *, now=NOON + 3_600, with_activity=False, **kwargs):
    return observe.collect(
        con, CFG, with_activity=with_activity, now=lambda: now, db_path=db, **kwargs
    )


def one_session(tmp_path, *steps, provider="openrouter"):
    session = Session(
        "ses_1", "builder", SLUG, provider=provider, updated_ms=NOON_MS, steps=list(steps)
    )
    return make_opencode_db(tmp_path / "opencode.db", [session])


def rows(con):
    return store.observations(con, SLUG, since=0.0)


def test_only_bound_sessions_over_openrouter_are_taken_over(con, tmp_path):
    db = make_opencode_db(
        tmp_path / "opencode.db",
        [
            Session(
                "ses_bound",
                "builder",
                SLUG,
                updated_ms=NOON_MS,
                steps=[
                    Step(
                        at_ms=NOON_MS,
                        input=100,
                        output=50,
                        reasoning=10,
                        cache_read=900,
                        tool_at_ms=NOON_MS + 5_000,
                        completed_ms=NOON_MS + 65_000,
                    )
                ],
            ),
            Session("ses_loose", "builder", SLUG, updated_ms=NOON_MS, steps=[Step(NOON_MS, 1, 1)]),
            Session(
                "ses_direct",
                "builder",
                SLUG,
                provider="deepseek",
                updated_ms=NOON_MS,
                steps=[Step(NOON_MS, 1, 1)],
            ),
        ],
    )
    loaded(con, AGENT, "gmicloud/fp8", at=NOON - 60)
    loaded(con, AGENT, "novita/fp8", at=NOON + 30)
    bound(con, "ses_bound")
    bound(con, "ses_direct")
    collect(con, db)
    [row] = rows(con)
    assert (row["source"], row["ref"], row["loader"], row["model"]) == (
        "opencode",
        "ses_bound-msg-1",
        AGENT,
        SLUG,
    )
    assert row["at"] == NOON, "the step's begin: milliseconds in session_message, seconds here"
    assert row["tag"] == "gmicloud/fp8", "the top loaded when the step began, not when it ended"
    assert (row["input"], row["cache_read"], row["cache_write"], row["output"]) == (100, 900, 0, 60)


def test_the_watermark_reads_each_step_once(con, tmp_path):
    db = one_session(tmp_path, Step(at_ms=NOON_MS, input=5, output=5))
    bound(con, "ses_1")
    collect(con, db)
    with store.transaction(con):
        con.execute("DELETE FROM request_obs")
    collect(con, db)
    assert rows(con) == [], "the watermark, not the primary key, keeps the step out"
    late = {
        "time": {"created": NOON_MS + 1_000, "completed": NOON_MS + 2_000},
        "tokens": {"input": 7, "output": 3, "reasoning": 0, "cache": {"read": 0, "write": 0}},
    }
    raw = sqlite3.connect(db)
    raw.execute(
        "INSERT INTO session_message VALUES ('ses_1-late', 'ses_1', 'assistant', 9, ?, ?, ?)",
        (NOON_MS + 1_000, NOON_MS + 2_000, json.dumps(late)),
    )
    raw.commit()
    raw.close()
    collect(con, db)
    assert [row["ref"] for row in rows(con)] == ["ses_1-late"]
    assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS + 1_000


def test_a_step_still_running_is_taken_over_by_a_later_collection(con, tmp_path):
    """A running step is its session's newest (spec 7.2): the watermark stays before it."""
    done = Step(at_ms=NOON_MS, input=5, output=5)
    db = one_session(
        tmp_path, done, Step(NOON_MS + 1_000, 7, 30, tool_at_ms=NOON_MS + 2_000, finished=False)
    )
    bound(con, "ses_1")
    collect(con, db)
    assert [row["ref"] for row in rows(con)] == ["ses_1-msg-1"]
    assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS
    # opencode finishes the step: the same entry, now with its end and its tokens.
    db.unlink()
    one_session(tmp_path, done, Step(NOON_MS + 1_000, 7, 30, tool_at_ms=NOON_MS + 2_000))
    collect(con, db)
    assert [row["ref"] for row in rows(con)] == ["ses_1-msg-1", "ses_1-msg-2"]
    assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS + 1_000


#: When the odd entries below begin: after the session's one finished step.
ODD_MS = NOON_MS + 1_000


@pytest.mark.parametrize(
    ("kind", "data"),
    [
        ("assistant", {"time": {"created": ODD_MS, "completed": ODD_MS + 500}, "finish": "error"}),
        ("assistant", {"time": {"created": ODD_MS, "completed": ODD_MS + 500}, "tokens": {}}),
        ("assistant", {"time": {"created": ODD_MS}, "tokens": {"input": 5, "output": 5}}),
        (
            "user",
            {
                "time": {"created": ODD_MS, "completed": ODD_MS + 500},
                "tokens": {"input": 5, "output": 5},
            },
        ),
    ],
    ids=["failed-without-tokens", "empty-tokens", "no-end-yet", "a-user-entry"],
)
def test_only_a_finished_assistant_step_with_tokens_is_a_request(con, tmp_path, kind, data):
    """Anything else is no request, and the watermark does not move past it (spec 7.2)."""
    db = one_session(tmp_path, Step(at_ms=NOON_MS, input=5, output=5))
    raw = sqlite3.connect(db)
    raw.execute(
        "INSERT INTO session_message VALUES ('ses_1-odd', 'ses_1', ?, 9, ?, ?, ?)",
        (kind, ODD_MS, ODD_MS + 500, json.dumps(data)),
    )
    raw.commit()
    raw.close()
    bound(con, "ses_1")
    collect(con, db)
    assert [row["ref"] for row in rows(con)] == ["ses_1-msg-1"]
    assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (
            Step(
                NOON_MS,
                5,
                150,
                reasoning=50,
                reasoning_ms=(NOON_MS + 1_000, NOON_MS + 1_500),
                completed_ms=NOON_MS + 3_000,
            ),
            100.0,
        ),
        (Step(NOON_MS, 5, 200, streamed_ms=NOON_MS + 1_000, completed_ms=NOON_MS + 2_000), 200.0),
        (
            Step(
                NOON_MS,
                5,
                200,
                reasoning_ms=(NOON_MS + 1_000, NOON_MS + 1_500),
                streamed_ms=NOON_MS + 2_000,
                completed_ms=NOON_MS + 3_000,
            ),
            100.0,
        ),
        (
            Step(
                NOON_MS,
                5,
                100,
                reasoning_ms=(NOON_MS + 1_000, NOON_MS + 1_500),
                tool_at_ms=NOON_MS + 2_000,
                completed_ms=NOON_MS + 602_000,
            ),
            100.0,
        ),
        (Step(NOON_MS, 5, 100, tool_at_ms=NOON_MS + 2_000), None),
        (Step(NOON_MS, 5, 100, completed_ms=NOON_MS + 2_000), None),
        (Step(NOON_MS, 5, 20, reasoning_ms=(NOON_MS, NOON_MS + 200)), 100.0),
        (Step(NOON_MS, 5, 19, reasoning_ms=(NOON_MS, NOON_MS + 200)), None),
        (Step(NOON_MS, 5, 20, reasoning_ms=(NOON_MS, NOON_MS + 199)), None),
    ],
    ids=[
        "reasoning-to-the-steps-end",
        "streamed-without-reasoning",
        "reasoning-before-streamed",
        "a-tools-run-is-left-out",
        "tool-without-a-begin",
        "text-without-a-begin",
        "20-tokens-over-0.2-s",
        "19-tokens",
        "199-ms",
    ],
)
def test_a_steps_tok_per_second(con, tmp_path, step, expected):
    db = one_session(tmp_path, step)
    bound(con, "ses_1")
    collect(con, db)
    [row] = rows(con)
    assert row["tps"] == (None if expected is None else pytest.approx(expected))


def test_the_span_runs_from_the_earliest_begin_to_the_latest_end():
    """Several reasoning and tool items: the earliest reasoning start to the latest end (spec 7.2).

    The end is the last reasoning end or tool start, whichever is later -- never the tools' run.
    """
    data = {
        "time": {"created": 0, "completed": 900_000},
        "content": [
            {"type": "reasoning", "time": {"created": 2_000, "completed": 3_000}},
            {"type": "tool", "time": {"created": 3_000, "completed": 400_000}},
            {"type": "reasoning", "time": {"created": 1_000, "completed": 5_000}},
            {"type": "text", "text": "..."},
            {"type": "tool", "time": {"created": 4_000, "completed": 800_000}},
        ],
    }
    assert observe._tps(data, 400) == pytest.approx(100.0)


def test_a_load_row_of_another_model_tags_nothing(con, tmp_path):
    db = one_session(tmp_path, Step(at_ms=NOON_MS, input=5, output=5))
    loaded(con, AGENT, "z-ai/fp8", at=NOON - 60, model="z-ai/glm-4.6")
    bound(con, "ses_1")
    collect(con, db)
    assert rows(con)[0]["tag"] is None


def test_an_llm_row_gets_its_tag_and_every_tagged_row_its_predicted_cost(con, no_opencode_db):
    priced(con, at=NOON - 600, prompt=2e-7, completion=3e-7, cache_read=2e-8)
    loaded(con, LLM, "gmicloud/fp8", at=NOON - 300, role=None)
    recorded(con, "gen-early", at=NOON - 400)
    recorded(con, "gen-1", at=NOON)
    collect(con, no_opencode_db)
    by_ref = {row["ref"]: row for row in rows(con)}
    assert (by_ref["gen-early"]["tag"], by_ref["gen-early"]["predicted_cost"]) == (None, None)
    assert by_ref["gen-1"]["tag"] == "gmicloud/fp8"
    assert by_ref["gen-1"]["predicted_cost"] == pytest.approx(1000 * 2e-7 + 500 * 2e-8 + 100 * 3e-7)


def test_a_tagged_opencode_step_gets_its_predicted_cost(con, tmp_path):
    """Not only `llm` rows: an opencode step, tagged when taken over, is priced as well."""
    db = one_session(tmp_path, Step(at_ms=NOON_MS, input=1000, output=100))
    priced(con, at=NOON - 600, prompt=2e-7, completion=3e-7)
    loaded(con, AGENT, "gmicloud/fp8", at=NOON - 60)
    bound(con, "ses_1")
    collect(con, db)
    [row] = rows(con)
    assert (row["source"], row["tag"]) == ("opencode", "gmicloud/fp8")
    assert row["predicted_cost"] == pytest.approx(1000 * 2e-7 + 100 * 3e-7)


def test_the_prediction_takes_the_price_that_held_at_the_time(con, no_opencode_db):
    priced(con, at=NOON - 600, prompt=2e-7, completion=3e-7)
    priced(con, at=NOON - 60, prompt=4e-7, completion=3e-7)
    loaded(con, LLM, "gmicloud/fp8", at=NOON - 900, role=None)
    recorded(con, "gen-before", at=NOON - 300, cache_read=0, output=0)
    recorded(con, "gen-after", at=NOON, cache_read=0, output=0)
    collect(con, no_opencode_db)
    by_ref = {row["ref"]: row["predicted_cost"] for row in rows(con)}
    assert by_ref == {"gen-before": pytest.approx(2e-4), "gen-after": pytest.approx(4e-4)}


def test_an_opencode_db_without_the_expected_tables_takes_nothing_over(con, tmp_path):
    """1.x's `session` table, no `session_v2`: nothing is taken over (spec 8)."""
    db = tmp_path / "opencode.db"
    raw = sqlite3.connect(db)
    raw.execute("CREATE TABLE session (id TEXT)")
    raw.close()
    bound(con, "ses_1")
    assert collect(con, db) is None
    assert rows(con) == []


# -- /activity and the cleanup (task 4) --------------------------------------------

MANAGEMENT = {observe.MANAGEMENT_KEY_ENV: "mk-test"}


class Activity:
    """Stands in for `openrouter.request`: one body for every url, `/activity` calls recorded."""

    def __init__(self, body: str | None) -> None:
        self.body = body
        self.calls: list[tuple[str, dict[str, str], float]] = []

    def __call__(self, url, *, method="GET", headers=None, body=None, timeout_s):
        if url.endswith("/activity"):
            self.calls.append((url, dict(headers or {}), timeout_s))
        return self.body


def billed(con, model=SLUG):
    return {
        (row["date"], row["provider_name"]): (row["requests"], round(row["usage"], 6))
        for row in store.activity(con, model)
    }


def test_activity_is_fetched_with_the_management_key_and_summed_per_provider(con, no_opencode_db):
    answer = Activity(fixture("activity-2026-09-15.json"))
    assert collect(con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT) == "ok"
    [(url, headers, timeout)] = answer.calls
    assert url == "https://openrouter.ai/api/v1/activity"
    assert headers == {"Authorization": "Bearer mk-test"} and timeout == 3.0
    assert billed(con) == {
        ("2026-09-14", "gmicloud/fp8"): (40, 0.0104),
        ("2026-09-14", "deepinfra/fp4"): (5, 0.003),
    }, "two endpoints under one tag, one row"
    assert billed(con, "google/gemini-3.8-flash") == {
        ("2026-09-13", "google-ai-studio"): (12, 0.0031)
    }, "the slug out of `model`, never the dated `model_permaslug`"


def test_activity_is_fetched_at_most_once_a_utc_day(con, no_opencode_db):
    answer = Activity(fixture("activity-2026-09-15.json"))
    collect(con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT)
    again = collect(
        con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT, now=NOON + 7_200
    )
    assert again == "ok" and len(answer.calls) == 1
    collect(
        con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT, now=NOON + 86_400
    )
    assert len(answer.calls) == 2


def test_no_activity_without_the_key_or_without_asking(con, no_opencode_db):
    answer = Activity(fixture("activity-2026-09-15.json"))
    assert (
        collect(con, no_opencode_db, with_activity=True, request=answer, env={})
        == "no_management_key"
    )
    assert collect(con, no_opencode_db, with_activity=False, request=answer, env=MANAGEMENT) is None
    assert answer.calls == []


@pytest.fixture
def berlin():
    """A local zone ahead of UTC: 23:30 UTC is the next day there already."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TZ", "Europe/Berlin")
        time.tzset()
        yield
    time.tzset()


def test_the_once_a_day_check_counts_utc_days_not_local_ones(con, no_opencode_db, berlin):
    """2026-09-14 23:30 and 2026-09-15 00:30 UTC: one day in Berlin, two in UTC."""
    answer = Activity(fixture("activity-2026-09-15.json"))
    for moment in (NOON + 41_400, NOON + 45_000):
        collect(con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT, now=moment)
    assert len(answer.calls) == 2


def test_the_management_key_comes_out_of_the_environment(con, no_opencode_db, monkeypatch):
    answer = Activity(fixture("activity-2026-09-15.json"))
    monkeypatch.setenv(observe.MANAGEMENT_KEY_ENV, "mk-env")
    assert collect(con, no_opencode_db, with_activity=True, request=answer, env=None) == "ok"
    assert [headers for _, headers, _ in answer.calls] == [{"Authorization": "Bearer mk-env"}]


def test_the_management_key_is_stripped(con, no_opencode_db):
    answer = Activity(fixture("activity-2026-09-15.json"))
    env = {observe.MANAGEMENT_KEY_ENV: " mk-test \n"}
    assert collect(con, no_opencode_db, with_activity=True, request=answer, env=env) == "ok"
    assert [headers for _, headers, _ in answer.calls] == [{"Authorization": "Bearer mk-test"}]


@pytest.mark.parametrize(
    "env",
    [
        {openrouter.KEY_ENV: "sk-test"},
        {observe.MANAGEMENT_KEY_ENV: 'mk"x'},
        {observe.MANAGEMENT_KEY_ENV: "mk\\x"},
    ],
    ids=["the-api-key-alone", "a-quote", "a-backslash"],
)
def test_no_usable_management_key_asks_nothing(con, no_opencode_db, env):
    answer = Activity(fixture("activity-2026-09-15.json"))
    status = collect(con, no_opencode_db, with_activity=True, request=answer, env=env)
    assert (status, answer.calls) == ("no_management_key", [])


@pytest.mark.parametrize(
    "body", [None, "not json", '{"data": 3}'], ids=["no-answer", "no-json", "no-list"]
)
def test_a_failed_activity_keeps_the_stock(con, no_opencode_db, body):
    first = Activity(fixture("activity-2026-09-15.json"))
    collect(con, no_opencode_db, with_activity=True, request=first, env=MANAGEMENT)
    before = billed(con)
    status = collect(
        con,
        no_opencode_db,
        with_activity=True,
        request=Activity(body),
        env=MANAGEMENT,
        now=NOON + 86_400,
    )
    assert status == "activity_failed"
    assert billed(con) == before


def pane_file(name: str, at: float):
    """A file of the files directory, last touched at `at`."""
    path = opencode.ensure_files_dir() / name
    path.write_text("x", encoding="utf-8")
    os.utime(path, (at, at))
    return path


def test_collect_forgets_what_is_older_than_history_days(con, no_opencode_db):
    old = NOON - 31 * 86_400
    recorded(con, "gen-old", at=old)
    recorded(con, "gen-new", at=NOON)
    gone = [pane_file("builder-gone.secret", old), pane_file("builder-gone.session", old)]
    kept = [
        pane_file("builder-busy.secret", NOON),
        pane_file("builder-busy.session", NOON),
        pane_file("builder.json", old),
    ]
    collect(con, no_opencode_db)
    assert [row["ref"] for row in rows(con)] == ["gen-new"]
    assert [path.exists() for path in gone + kept] == [False, False, True, True, True], (
        "passwords and session ids go by mtime; a role's config is not the pane's"
    )
