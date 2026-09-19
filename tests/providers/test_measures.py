"""Part D's measures: own tok/s, the cost factor over clean days, fallback share, discounts (spec 7.3, 7.4).

Days are 2026-09-13 and 2026-09-14; "now" is 2026-09-15 12:00 UTC. Costs are dollars, made up for the
arithmetic.
"""

from pathlib import Path

import pytest

from lean_herdr.providers import observe, store
from lean_herdr.providers.pricing import Request
from lean_herdr.settings import ProvidersSettings
from tests.providers.helpers import consumer_row, endpoint_row
from tests.providers.opencode_db import Session, Step, make_opencode_db

SLUG = "deepseek/deepseek-v3.2"
AGENT = "builder-feat"
LLM = "llm:" + SLUG
TOP = "gmicloud/fp8"
DAY1, DAY1_NOON = "2026-09-13", 1_789_300_800.0
DAY2, DAY2_NOON = "2026-09-14", 1_789_387_200.0
NOW = 1_789_473_600.0
CFG = ProvidersSettings()


@pytest.fixture
def con(data_dir):
    connection = store.connect()
    yield connection
    connection.close()


def opencode_db(tmp_path: Path, *sessions: tuple[str, float] | tuple[str, float, str]) -> Path:
    """opencode.db with one step per (session, moment[, provider]) -- over OpenRouter by default."""
    return make_opencode_db(
        tmp_path / "opencode.db",
        [
            Session(
                sid,
                "builder",
                SLUG,
                provider=provider[0] if provider else "openrouter",
                updated_ms=int(at * 1000),
                steps=[Step(int(at * 1000), 1, 1)],
            )
            for sid, at, *provider in sessions
        ],
    )


def bind(con, session: str = "ses_1") -> None:
    with store.transaction(con):
        store.bind_session(con, session, AGENT, at=DAY1_NOON)


@pytest.fixture
def db(con, tmp_path) -> Path:
    """DAY1's only session, bound: DAY1 can be clean."""
    bind(con)
    return opencode_db(tmp_path, ("ses_1", DAY1_NOON))


def obs(
    con,
    ref,
    *,
    at,
    tag=TOP,
    source="opencode",
    predicted=0.001,
    actual=None,
    tps=None,
    provider=None,
):
    row = {
        "source": source,
        "ref": ref,
        "loader": LLM if source == "llm" else AGENT,
        "model": SLUG,
        "tag": tag,
        "provider_name": provider,
        "at": at,
        "input": 1000,
        "cache_read": 0,
        "cache_write": 0,
        "output": 10,
        "tps": tps,
        "predicted_cost": predicted,
        "actual_cost": actual,
    }
    with store.transaction(con):
        store.add_observation(con, row)


def billed(con, *rows: tuple[str, str, int, float]) -> None:
    with store.transaction(con):
        store.replace_activity(
            con,
            [
                {"date": d, "model": SLUG, "provider_name": p, "requests": n, "usage": u}
                for d, p, n, u in rows
            ],
            fetched_at=NOW,
        )


def home(con, **rest) -> None:
    """The endpoint table: TOP is served by GMICloud."""
    with store.transaction(con):
        store.replace_endpoints(
            con,
            SLUG,
            [endpoint_row(TOP, provider_name="GMICloud", **rest)],
            fetched_at=DAY1_NOON - 999,
        )


def measured(con, db, tag=TOP, *, now=NOW, cfg=CFG) -> observe.Measures:
    return observe.measures(con, SLUG, tag, cfg, now=lambda: now, db_path=db)


def test_nothing_observed_is_neutral(con, no_opencode_db):
    assert measured(con, no_opencode_db) == observe.Measures()


def test_a_clean_day_sets_the_bill_against_the_prediction(con, db):
    for n in range(4):
        obs(con, f"msg_{n}", at=DAY1_NOON + n)
    billed(con, (DAY1, "GMICloud", 4, 0.0052))
    m = measured(con, db)
    assert (m.cost_factor, m.n_cost) == (pytest.approx(1.3), 4)
    assert measured(con, db, "novita/fp8").n_cost == 0, "the day ran under the other tag"


def test_each_tag_counts_only_the_clean_days_it_ran_under(con, tmp_path):
    """DAY1 ran under TOP, DAY2 under novita -- both billed, both bound: two clean days."""
    bind(con, "ses_1")
    bind(con, "ses_2")
    db = opencode_db(tmp_path, ("ses_1", DAY1_NOON), ("ses_2", DAY2_NOON))
    for n in range(4):
        obs(con, f"msg_{n}", at=DAY1_NOON + n)
    for n in range(2):
        obs(con, f"msg_n{n}", at=DAY2_NOON + n, tag="novita/fp8")
    billed(con, (DAY1, "GMICloud", 4, 0.0052), (DAY2, "novita/fp8", 2, 0.003))
    top, novita = measured(con, db), measured(con, db, "novita/fp8")
    assert (top.n_cost, top.cost_factor) == (4, pytest.approx(1.3))
    assert (novita.n_cost, novita.cost_factor) == (2, pytest.approx(1.5))
    assert (top.fallback_share, novita.fallback_share) == (None, None), "no endpoint row, no home"


def test_the_first_day_of_the_window_is_partial_and_never_clean(con, db):
    """`since` is 2026-08-16 12:00: that day's bill is whole, its requests before noon are gone."""
    obs(con, "msg_edge", at=NOW - 30 * 86_400 + 6 * 3_600)
    billed(con, ("2026-08-16", "GMICloud", 4, 0.004))
    m = measured(con, db)
    assert (m.n_cost, m.cost_factor) == (0, None), "a partial day would read 4.0"


def test_a_tag_nothing_ran_under_never_opens_opencode_db(con, db, monkeypatch):
    """`rank` asks for every endpoint on every dispatch; most were never a top."""
    obs(con, "msg_1", at=DAY1_NOON, tag="novita/fp8")
    billed(con, (DAY1, "GMICloud", 1, 0.001))

    def refuse(_db_path):
        raise AssertionError("opencode.db opened for a tag without requests")

    monkeypatch.setattr(observe, "_open_opencode", refuse)
    assert measured(con, db) == observe.Measures()


def test_a_tag_nothing_ran_under_never_reads_the_models_requests(con, no_opencode_db, monkeypatch):
    """One lookup per endpoint, not every request of the model: the discount alone is said."""
    home(con, discount=0.28)
    obs(con, "msg_1", at=DAY1_NOON, tag="novita/fp8")

    def refuse(*_a, **_kw):
        raise AssertionError("every request of the model read for a tag that never led")

    monkeypatch.setattr(store, "observations", refuse)
    assert measured(con, no_opencode_db) == observe.Measures(discount_since=DAY1_NOON - 999)


@pytest.mark.parametrize(
    "spoiler",
    [
        "clean",
        "a-direct-session",
        "no-bill",
        "today",
        "unbound-session",
        "untagged-row",
        "unpredicted-row",
        "two-tags",
        "no-opencode-db",
    ],
)
def test_an_unclean_day_counts_through_its_llm_rows_alone(con, tmp_path, spoiler):
    """Each spoiler makes DAY1 unclean -- not a direct session of the model: OpenRouter bills none."""
    now = DAY1_NOON + 3_600 if spoiler == "today" else NOW
    sessions: list[tuple[str, float] | tuple[str, float, str]] = [("ses_1", DAY1_NOON)]
    if spoiler == "unbound-session":
        sessions.append(("ses_x", DAY1_NOON + 5))
    elif spoiler == "a-direct-session":
        sessions.append(("ses_x", DAY1_NOON + 5, "deepseek"))
    db = tmp_path / "absent.db" if spoiler == "no-opencode-db" else opencode_db(tmp_path, *sessions)
    bind(con)
    obs(con, "msg_1", at=DAY1_NOON)
    if spoiler == "untagged-row":
        obs(con, "msg_2", at=DAY1_NOON + 1, tag=None, predicted=None)
    elif spoiler == "unpredicted-row":
        obs(con, "msg_2", at=DAY1_NOON + 1, predicted=None)
    elif spoiler == "two-tags":
        obs(con, "msg_2", at=DAY1_NOON + 1, tag="novita/fp8")
    else:
        obs(con, "msg_2", at=DAY1_NOON + 1)
    obs(con, "gen-1", at=DAY1_NOON + 2, source="llm", actual=0.0012)
    if spoiler != "no-bill":
        billed(con, (DAY1, "GMICloud", 3, 0.0045))
    m = measured(con, db, now=now)
    if spoiler in ("clean", "a-direct-session"):
        assert (m.n_cost, m.cost_factor) == (3, pytest.approx(1.5)), (
            "the llm row counts via the day"
        )
    else:
        assert (m.n_cost, m.cost_factor) == (1, pytest.approx(1.2))


def test_no_prediction_is_no_factor(con, no_opencode_db):
    obs(con, "gen-1", at=DAY2_NOON, source="llm", actual=0.001, predicted=0.0)
    m = measured(con, no_opencode_db)
    assert (m.cost_factor, m.n_cost) == (None, 1)
    assert observe.cost_factor(m, ProvidersSettings(min_samples=1)) == 1.0


@pytest.mark.parametrize(("count", "expected"), [(19, 1.0), (20, 2.0)], ids=["too-few", "capped"])
def test_the_factor_counts_from_min_samples_on_and_is_capped(con, no_opencode_db, count, expected):
    for n in range(count):
        obs(con, f"gen-{n:02d}", at=DAY2_NOON + n, source="llm", actual=0.003, predicted=0.001)
    m = measured(con, no_opencode_db)
    assert (m.cost_factor, m.n_cost) == (pytest.approx(3.0), count)
    cfg = ProvidersSettings(min_samples=20, cost_factor_cap=2.0)
    assert observe.cost_factor(m, cfg) == pytest.approx(expected)


def test_own_tok_per_second_is_the_median_of_this_tops_steps(con, no_opencode_db):
    for n, tps in enumerate([10.0, 30.0, 25.0, None]):
        obs(con, f"msg_{n}", at=DAY2_NOON + n, tps=tps)
    obs(con, "msg_other", at=DAY2_NOON + 9, tag="novita/fp8", tps=99.0)
    obs(con, "msg_old", at=NOW - 31 * 86_400, tps=500.0)
    m = measured(con, no_opencode_db)
    assert (m.tps_own, m.n_tps) == (25.0, 3), "the median, not the mean"


def test_fallback_share_weighs_billed_requests_and_llm_rows(con, db):
    """DAY1 clean: 2 of 10 billed elsewhere; DAY2 ran under two tags: 1 of 4 named llm rows.

    DAY2's own bill does not count -- the day is not clean.
    """
    home(con)
    obs(con, "msg_1", at=DAY1_NOON)
    billed(
        con,
        (DAY1, "GMICloud", 8, 0.008),
        (DAY1, "DeepInfra", 2, 0.002),
        (DAY2, "DeepInfra", 100, 0.1),
    )
    for n, served in enumerate(["GMICloud", "gmicloud", "GMI Cloud", "DeepInfra", None]):
        obs(con, f"gen-{n}", at=DAY2_NOON + n, source="llm", actual=0.001, provider=served)
    obs(
        con,
        "gen-novita",
        at=DAY2_NOON + 9,
        source="llm",
        tag="novita/fp8",
        actual=0.001,
        provider="Novita",
    )
    assert measured(con, db).fallback_share == pytest.approx(3 / 14)
    assert measured(con, db, "novita/fp8").fallback_share is None, "no endpoint row, no home"


def test_fallback_share_takes_an_activity_tag_as_the_top(con, db):
    """`/activity` names the endpoint's tag, not its provider (measurement 11, spec v1.6)."""
    home(con)
    obs(con, "msg_1", at=DAY1_NOON)
    billed(
        con,
        (DAY1, TOP, 6, 0.006),
        (DAY1, "gmicloud/fp4", 1, 0.001),
        (DAY1, "deepinfra/fp8", 3, 0.003),
    )
    assert measured(con, db).fallback_share == pytest.approx(4 / 10)


def test_discount_since_is_the_start_of_the_unbroken_run(con, no_opencode_db):
    for at, discount, prompt in [
        (100.0, 0.28, 1e-7),
        (200.0, 0.25, 1e-7),
        (300.0, 0.25, 3e-7),
        (400.0, 0.25, 3e-7),
    ]:
        with store.transaction(con):
            store.replace_endpoints(
                con, SLUG, [endpoint_row(TOP, discount=discount, prompt=prompt)], fetched_at=at
            )
    history = store.price_log(con, SLUG, TOP)
    assert observe.discount_since(history) == 200.0
    assert measured(con, no_opencode_db).discount_since == 200.0
    assert observe.discount_ended(history, 150.0) is True
    assert observe.discount_ended(history, 200.0) is False
    assert observe.discount_since([{"first_seen": 1.0, "discount": 0.0}]) is None
    assert observe.discount_since([]) is None


def test_an_llm_consumers_requests_are_its_recorded_rows(con):
    obs(con, "gen-1", at=DAY2_NOON, source="llm")
    obs(con, "msg_1", at=DAY2_NOON)
    obs(con, "gen-old", at=NOW - 31 * 86_400, source="llm")
    assert observe.llm_requests(con, LLM, SLUG, CFG, now=lambda: NOW) == [
        Request(at=DAY2_NOON, input=1000, cache_read=0, cache_write=0, output=10)
    ]
    assert observe.llm_requests(con, "llm:another/model", SLUG, CFG, now=lambda: NOW) == []


# -- warnings (task 6) ----------------------------------------------------------------


def test_a_roles_warnings_cover_its_target_top_and_its_agents_earlier_tops(con, no_opencode_db):
    cfg = ProvidersSettings(min_samples=2)
    home(con, discount=0.28, throughput_p50=100.0)
    with store.transaction(con):
        store.replace_endpoints(
            con,
            SLUG,
            [endpoint_row(TOP, provider_name="GMICloud", discount=0.1, throughput_p50=100.0)],
            fetched_at=DAY2_NOON,
        )
        store.upsert_consumer(con, consumer_row("builder", SLUG, TOP, written_at=DAY1_NOON))
        store.open_load(con, AGENT, "builder", SLUG, "novita/fp8", at=DAY1_NOON - 600)
        store.open_load(con, AGENT, "builder", SLUG, TOP, at=DAY1_NOON)
        store.open_load(con, "reviewer-x", "reviewer", SLUG, "venice/fp8", at=DAY1_NOON)
    for n, tps in enumerate([50.0, 60.0]):
        obs(con, f"msg_{n}", at=DAY2_NOON + n, tps=tps)
    for n in range(2):
        obs(
            con,
            f"gen-top-{n}",
            at=DAY2_NOON + 10 + n,
            source="llm",
            actual=0.002,
            provider="DeepInfra",
        )
        obs(
            con,
            f"gen-old-{n}",
            at=DAY2_NOON + 20 + n,
            source="llm",
            tag="novita/fp8",
            actual=0.0015,
        )
        obs(
            con,
            f"gen-other-{n}",
            at=DAY2_NOON + 30 + n,
            source="llm",
            tag="venice/fp8",
            actual=0.005,
        )
    found = observe.warnings(
        con, "builder", SLUG, "builder", cfg, now=lambda: NOW, db_path=no_opencode_db
    )
    assert found == [
        {"warning": "cost_drift", "tag": TOP, "value": 2.0, "n": 2},
        {"warning": "tps_drift", "tag": TOP, "value": 0.55, "n": 2},
        {"warning": "fallback_share", "tag": TOP, "value": 1.0},
        {"warning": "cost_drift", "tag": "novita/fp8", "value": 1.5, "n": 2},
        {"warning": "discount_ended", "tag": TOP},
    ], "venice is another role's top"


def test_an_llm_consumers_warnings_follow_its_own_load_rows(con, no_opencode_db):
    cfg = ProvidersSettings(min_samples=2)
    with store.transaction(con):
        store.open_load(con, LLM, None, SLUG, "novita/fp8", at=DAY1_NOON)
        store.open_load(con, AGENT, "builder", SLUG, "venice/fp8", at=DAY1_NOON)
    for n in range(2):
        obs(con, f"gen-{n}", at=DAY2_NOON + n, source="llm", tag="novita/fp8", actual=0.003)
        obs(con, f"gen-v-{n}", at=DAY2_NOON + 10 + n, source="llm", tag="venice/fp8", actual=0.003)
    found = observe.warnings(con, LLM, SLUG, None, cfg, now=lambda: NOW, db_path=no_opencode_db)
    assert found == [{"warning": "cost_drift", "tag": "novita/fp8", "value": 3.0, "n": 2}]


def warned(con, db, cfg=CFG) -> list[dict]:
    return observe.warnings(con, "builder", SLUG, "builder", cfg, now=lambda: NOW, db_path=db)


@pytest.mark.parametrize(
    ("written_at", "expected"),
    [(DAY1_NOON + 60, []), (DAY1_NOON - 60, [{"warning": "discount_ended", "tag": TOP}])],
    ids=["dropped-before-the-target", "dropped-after-it"],
)
def test_only_a_discount_dropped_since_the_target_was_written_ended(
    con, no_opencode_db, written_at, expected
):
    home(con, discount=0.28)
    with store.transaction(con):
        store.replace_endpoints(
            con,
            SLUG,
            [endpoint_row(TOP, provider_name="GMICloud", discount=0.1)],
            fetched_at=DAY1_NOON,
        )
        store.upsert_consumer(con, consumer_row("builder", SLUG, TOP, written_at=written_at))
    assert warned(con, no_opencode_db) == expected


def test_drift_one_sample_short_of_min_samples_warns_of_nothing(con, no_opencode_db):
    cfg = ProvidersSettings(min_samples=2)
    home(con, throughput_p50=100.0)
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("builder", SLUG, TOP))
    obs(con, "msg_1", at=DAY2_NOON, tps=10.0)
    obs(con, "gen-1", at=DAY2_NOON + 1, source="llm", actual=0.003)
    m = measured(con, no_opencode_db, cfg=cfg)
    assert (m.cost_factor, m.n_cost, m.tps_own, m.n_tps) == (pytest.approx(3.0), 1, 10.0, 1)
    assert warned(con, no_opencode_db, cfg) == []


def test_a_load_row_that_ended_before_the_window_brings_no_tag(con, no_opencode_db):
    """novita led until 39 days ago: its drift since is no warning of this role's."""
    cfg = ProvidersSettings(min_samples=2)
    with store.transaction(con):
        store.open_load(con, AGENT, "builder", SLUG, "novita/fp8", at=NOW - 40 * 86_400)
        store.open_load(con, AGENT, "builder", SLUG, TOP, at=NOW - 39 * 86_400)
    for n in range(2):
        obs(con, f"gen-{n}", at=DAY2_NOON + n, source="llm", tag="novita/fp8", actual=0.003)
    assert warned(con, no_opencode_db, cfg) == []


def test_quiet_measures_warn_of_nothing(con, no_opencode_db):
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("builder", SLUG, TOP))
    assert (
        observe.warnings(
            con, "builder", SLUG, "builder", CFG, now=lambda: NOW, db_path=no_opencode_db
        )
        == []
    )
