"""The door into the provider choice: launch, reuse, consumers, refresh_llm, check (spec 6.5)."""

import json
import sqlite3
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from lean_herdr.adapters import opencode, openrouter
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.llm import llm
from lean_herdr.providers import hooks, observe, rank, store
from lean_herdr.providers.hooks import Consumer, Reuse
from lean_herdr.settings import SETTINGS_PATH, ProvidersSettings
from tests.doubles import FakeProc, StubServer, process_info, serve, tui_argv, which_stub
from tests.providers.helpers import consumer_row

SLUG = "deepseek/deepseek-v3.2"
MODEL = "openrouter/" + SLUG
AGENT = "builder-feat"
ENTRY = {"name": AGENT, "pane_id": "w1:p6", "agent_status": "idle"}
#: The lean-ctx agent_id of the pane before a reload -- registered on the pane's shell (42).
OLD_ID = "mcp-42-old"
PASSWORD = "pane-password"
RELOAD = ("POST", "/api/location/reload")
LAUNCH = opencode.Launch(
    env={opencode.CONFIG_ENV: "/data/opencode/builder.json"}, setup="", port=0, secret=""
)
AUTO = ProvidersSettings(auto=True)


@pytest.fixture
def prepared(monkeypatch):
    seen: list[tuple] = []

    def prepare(agent, config):
        seen.append((agent, config))
        return LAUNCH

    monkeypatch.setattr(opencode, "prepare", prepare)
    return seen


@pytest.fixture
def refreshes(monkeypatch):
    seen: list[tuple] = []

    def refresh(consumer, model, cfg, **_kwargs):
        seen.append((consumer, model))
        return "switched"

    monkeypatch.setattr(rank, "refresh", refresh)
    return seen


@dataclass
class Pane:
    """A reused worker's pane: its TUI on a StubServer, its password file, lean-ctx's registry."""

    herdr: Herdr
    proc: FakeProc
    registry: Path
    server: StubServer

    def reloads(self) -> int:
        return sum(1 for method, path, *_rest in self.server.seen if (method, path) == RELOAD)


@pytest.fixture
def pane(monkeypatch, tmp_path) -> Iterator[Pane]:
    """`server_for` finds this server the real way: `--server` in the argv, the secret file."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    with serve() as server:
        proc = FakeProc(replies={("pane", "process-info"): process_info(tui_argv(server.port))})
        registry = tmp_path / "registry.json"
        registry.write_text(
            json.dumps({"agents": [{"agent_id": OLD_ID, "pid": 42}]}), encoding="utf-8"
        )
        opencode.ensure_files_dir()
        opencode.secret_path(AGENT).write_text(PASSWORD, encoding="utf-8")
        yield Pane(Herdr(runner=proc), proc, registry, server)


def given(target_top=None, loaded_row=None):
    """A target order for (builder, SLUG) and/or the agent's open load row (model, top)."""
    con = store.connect()
    with store.transaction(con):
        if target_top is not None:
            store.upsert_consumer(con, consumer_row("builder", SLUG, target_top))
        if loaded_row is not None:
            store.open_load(con, AGENT, "builder", loaded_row[0], loaded_row[1], at=10.0)
    con.close()


def loaded() -> dict[str, Any]:
    """The agent's open load row -- the test knows there is one."""
    con = store.connect()
    row = store.current_load(con, AGENT)
    con.close()
    assert row is not None
    return row


def reused(pane: Pane, cfg=None, model=MODEL) -> Reuse:
    cfg = cfg or ProvidersSettings()
    return hooks.reuse(pane.herdr, ENTRY, "builder", model, cfg, registry_path=pane.registry)


def feedback_of(answer: Reuse) -> dict[str, Any]:
    """The feedback of a reuse on an `openrouter/` model -- the test knows there is one."""
    assert answer.providers is not None
    return answer.providers


# -- launch ---------------------------------------------------------------


def test_launch_without_an_openrouter_model_only_prepares(data_dir, prepared, refreshes, tmp_path):
    answer = hooks.launch(tmp_path, "builder", "builder", "sonnet", AUTO)
    assert answer == (LAUNCH, None)
    assert prepared == [("builder", opencode.config_path("builder"))]
    assert refreshes == []
    assert not store.path().exists()


def test_launch_opens_the_agents_load_row_with_the_target_top(
    data_dir, prepared, refreshes, tmp_path
):
    given(target_top="novita/fp8")
    answer = hooks.launch(tmp_path, AGENT, "builder", MODEL, ProvidersSettings())
    assert answer == (LAUNCH, {"refresh": "auto_off", "reload": None, "top": "novita/fp8"})
    assert refreshes == []
    row = loaded()
    assert (row["role"], row["model"], row["top_tag"]) == ("builder", SLUG, "novita/fp8")
    assert prepared == [(AGENT, opencode.config_path("builder"))]


def test_launch_with_auto_refreshes_the_role_and_model_first(
    data_dir, prepared, refreshes, tmp_path
):
    _, feedback = hooks.launch(tmp_path, AGENT, "builder", MODEL, AUTO)
    assert feedback is not None
    assert feedback["refresh"] == "switched"
    assert refreshes == [("builder", SLUG)]


def test_the_keystroke_ranks_nothing(data_dir, prepared, refreshes, tmp_path):
    _, feedback = hooks.launch(tmp_path, "orch", "orchestrator", MODEL, AUTO, refresh=False)
    assert feedback == {"refresh": "skipped", "reload": None, "top": None}
    assert refreshes == []


def test_a_second_launch_closes_the_first_load_row(data_dir, prepared, refreshes, tmp_path):
    hooks.launch(tmp_path, AGENT, "builder", MODEL, ProvidersSettings())
    given(target_top="novita/fp8")
    hooks.launch(tmp_path, AGENT, "builder", MODEL, ProvidersSettings())
    con = store.connect()
    rows = con.execute(
        "SELECT top_tag, ended_at FROM load_log WHERE loader = ?", (AGENT,)
    ).fetchall()
    con.close()
    assert {(r[0], r[1] is None) for r in rows} == {(None, False), ("novita/fp8", True)}


@pytest.mark.parametrize(
    ("model", "slug"),
    [
        (MODEL, SLUG),
        ("openrouter/z-ai/glm-4.6#high", "z-ai/glm-4.6"),
        ("openrouter/#high", None),
        ("anthropic/claude-sonnet#high", None),
    ],
    ids=["plain", "variant", "variant-alone", "no-openrouter"],
)
def test_the_slug_is_the_model_without_prefix_and_variant(model, slug):
    """opencode takes `#variant` in `[roles].model`; the provider choice never sees it."""
    assert hooks.model_slug(model) == slug


def test_a_variant_model_ranks_and_loads_under_the_plain_slug(
    data_dir, prepared, refreshes, tmp_path
):
    given(target_top="novita/fp8")
    data = {"roles": {"builder": {"kind": "opencode", "model": MODEL + "#high"}}}
    assert hooks.consumers(tmp_path, data)[0] == Consumer("builder", SLUG, "builder")
    _, feedback = hooks.launch(tmp_path, AGENT, "builder", MODEL + "#high", AUTO)
    assert feedback == {"refresh": "switched", "reload": None, "top": "novita/fp8"}
    assert refreshes == [("builder", SLUG)]
    assert loaded()["model"] == SLUG


def test_launch_never_raises(data_dir, prepared, monkeypatch, tmp_path):
    def boom(*_a, **_kw):
        raise RuntimeError("anything at all")

    monkeypatch.setattr(rank, "refresh", boom)
    monkeypatch.setattr(store, "connect", boom)
    answer = hooks.launch(tmp_path, AGENT, "builder", MODEL, AUTO)
    assert answer == (LAUNCH, {"refresh": "error", "reload": None, "top": None})


# -- reuse ----------------------------------------------------------------


def test_reuse_without_an_openrouter_model_is_nothing(data_dir, pane, refreshes):
    assert reused(pane, AUTO, model="sonnet") == Reuse(None, None)
    assert pane.proc.calls == [] and pane.server.seen == [] and refreshes == []


def test_a_target_equal_to_the_loaded_one_reloads_nothing(data_dir, pane, refreshes):
    given(target_top="novita/fp8", loaded_row=(SLUG, "novita/fp8"))
    assert reused(pane) == Reuse({"refresh": "auto_off", "reload": None, "top": "novita/fp8"}, None)
    assert pane.proc.calls == [] and pane.server.seen == []


def test_no_target_order_reloads_nothing(data_dir, pane, refreshes):
    given(loaded_row=(SLUG, "gmicloud/fp8"))
    assert reused(pane) == Reuse({"refresh": "auto_off", "reload": None, "top": None}, None)
    assert pane.server.seen == []


def test_a_new_target_reloads_the_panes_own_server(data_dir, pane, refreshes):
    """`POST /api/location/reload` with the pane's password: no restart, and no /clear here."""
    given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
    answer = reused(pane)
    assert answer == Reuse(
        {"refresh": "auto_off", "reload": "reloaded", "top": "novita/fp8"}, OLD_ID
    )
    assert [(method, path, pw) for method, path, pw, _body in pane.server.seen] == [
        (*RELOAD, PASSWORD)
    ]
    assert loaded()["top_tag"] == "novita/fp8"
    assert not pane.proc.called_with("agent", "prompt"), "dispatch types /clear after the reload"


def test_a_missing_loaded_row_counts_as_null_and_reloads(data_dir, pane, refreshes):
    given(target_top="novita/fp8")
    assert feedback_of(reused(pane))["reload"] == "reloaded"
    assert pane.reloads() == 1
    assert loaded()["top_tag"] == "novita/fp8"


def test_without_a_server_the_reason_is_no_server(data_dir, pane, refreshes):
    """The password file was cleaned up: no server of ours in this pane (spec 8)."""
    given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
    opencode.secret_path(AGENT).unlink()
    answer = reused(pane)
    assert (feedback_of(answer)["reload"], answer.exclude) == ("no_server", None)
    assert pane.server.seen == []
    assert loaded()["top_tag"] == "gmicloud/fp8"


def test_a_pane_on_another_model_is_model_changed(data_dir, pane, refreshes):
    given(target_top="novita/fp8", loaded_row=("z-ai/glm-4.6", "z-ai/fp8"))
    assert feedback_of(reused(pane))["reload"] == "model_changed"
    assert pane.server.seen == []
    assert loaded()["top_tag"] == "z-ai/fp8"


def test_a_failed_reload_is_reload_failed_and_moves_no_row(data_dir, pane, refreshes):
    given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
    pane.server.routes[RELOAD] = (500, None)
    answer = reused(pane)
    assert (feedback_of(answer)["reload"], answer.exclude) == ("reload_failed", None)
    assert pane.reloads() == 1
    assert loaded()["top_tag"] == "gmicloud/fp8"


@pytest.mark.parametrize(
    ("raised", "reason"),
    [
        (store.StoreBusy("database is locked"), "store_busy"),
        (store.StoreError("disk I/O error"), "store_error"),
        (RuntimeError("anything at all"), "store_error"),
    ],
    ids=["busy", "store-error", "anything"],
)
def test_a_reload_whose_record_fails_still_passes_over_the_old_agent_id(
    data_dir, pane, refreshes, monkeypatch, raised, reason
):
    """The server reloaded already: the waiter must not take its old id, recorded or not.

    The load row stays on the old top, so the next dispatch reloads once more -- accepted.
    """
    given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))

    def fail(*_a, **_kw):
        raise raised

    monkeypatch.setattr(hooks, "_switch", fail)
    assert reused(pane) == Reuse(
        {"refresh": "auto_off", "reload": reason, "top": "novita/fp8"}, OLD_ID
    )
    assert pane.reloads() == 1
    assert loaded()["top_tag"] == "gmicloud/fp8"


def test_reuse_with_auto_refreshes_first(data_dir, pane, refreshes):
    assert feedback_of(reused(pane, AUTO))["refresh"] == "switched"
    assert refreshes == [("builder", SLUG)]


def test_reuse_never_raises(data_dir, pane, refreshes, monkeypatch):
    def boom(*_a, **_kw):
        raise RuntimeError("anything at all")

    monkeypatch.setattr(store, "connect", boom)
    assert reused(pane) == Reuse({"refresh": "auto_off", "reload": None, "top": None}, None)


def test_the_agent_id_to_pass_over_is_read_before_the_reload(
    data_dir, pane, refreshes, monkeypatch
):
    """lean-ctx registers the pane anew while the server reloads: `exclude` is the OLD id."""
    given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
    reload = opencode.Server.reload

    def reregistering(server):
        pane.registry.write_text(
            json.dumps({"agents": [{"agent_id": "mcp-42-new", "pid": 42}]}), encoding="utf-8"
        )
        return reload(server)

    monkeypatch.setattr(opencode.Server, "reload", reregistering)
    answer = reused(pane)
    assert (feedback_of(answer)["reload"], answer.exclude) == ("reloaded", OLD_ID)


# -- consumers, refresh_llm, check -----------------------------------------


def test_consumers_are_the_openrouter_opencode_roles_and_both_llm_models(tmp_path):
    data = {
        "roles": {
            "builder": {"kind": "opencode", "model": MODEL},
            "reviewer": {"kind": "claude", "model": "sonnet"},
            "plan-writer": {"kind": "opencode", "model": "anthropic/claude-sonnet"},
            "orchestrator": {"model": "openrouter/z-ai/glm-4.6"},
        },
        "llm": {"provider": "openrouter", "model": "a/generator", "prereview_model": "b/judge"},
    }
    assert hooks.consumers(tmp_path, data) == [
        Consumer("builder", SLUG, "builder"),
        Consumer("orchestrator", "z-ai/glm-4.6", "orchestrator"),
        Consumer("llm:a/generator", "a/generator", None),
        Consumer("llm:b/judge", "b/judge", None),
    ]


def test_without_llm_keys_the_built_in_model_is_the_one_llm_consumer(tmp_path):
    assert hooks.consumers(tmp_path, {"llm": {"provider": "openrouter"}}) == [
        Consumer(f"llm:{llm.DEFAULT_MODEL}", llm.DEFAULT_MODEL, None)
    ]


def test_with_claude_the_llm_jobs_are_no_consumer(tmp_path):
    assert hooks.consumers(tmp_path, {}) == []
    assert hooks.consumers(tmp_path, {"llm": {"model": "a/generator"}}) == []


def test_the_default_table_reaches_every_role(tmp_path):
    data = {"default": {"kind": "opencode", "model": MODEL}}
    roles = [c.role for c in hooks.consumers(tmp_path, data) if c.role is not None]
    assert roles == ["builder", "orchestrator", "plan-reviewer", "plan-writer", "reviewer"]


def test_a_claude_role_on_an_openrouter_model_is_no_consumer(tmp_path):
    """claude reads no opencode config: no target order to keep for it (spec 1.2 D2)."""
    data = {
        "roles": {"reviewer": {"kind": "claude", "model": MODEL}},
        "llm": {"provider": "openrouter", "model": "a/generator"},
    }
    assert hooks.consumers(tmp_path, data) == [Consumer("llm:a/generator", "a/generator", None)]


def test_refresh_llm_ranks_the_llm_consumers_only(data_dir, refreshes, tmp_path):
    config = tmp_path / SETTINGS_PATH
    config.parent.mkdir(parents=True)
    config.write_text(
        f'[roles.builder]\nkind = "opencode"\nmodel = "{MODEL}"\n\n'
        '[llm]\nprovider = "openrouter"\nmodel = "a/generator"\n',
        encoding="utf-8",
    )
    assert hooks.refresh_llm(tmp_path, AUTO) == {"llm:a/generator": "switched"}
    assert refreshes == [("llm:a/generator", "a/generator")]


@pytest.fixture
def no_key(monkeypatch, tmp_path):
    monkeypatch.delenv(openrouter.KEY_ENV, raising=False)
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent" / "auth.json")


#: `[providers].auto` with somebody who asks OpenRouter.
AUTO_DATA = {"providers": {"auto": True}, "llm": {"provider": "openrouter"}}


def test_check_misses_no_key_while_nobody_asks_openrouter(data_dir, no_key, tmp_path):
    data = {"providers": {"auto": True}}
    assert hooks.check(tmp_path, data) == []
    role = {"roles": {"builder": {"kind": "opencode", "model": MODEL}}}
    assert "no OpenRouter key" in hooks.check(tmp_path, data | role)[0]


def test_check_says_nothing_while_auto_is_off(data_dir, no_key, tmp_path):
    assert hooks.check(tmp_path, {}) == []
    assert hooks.check(tmp_path, {"providers": {"auto": 1}}) == []


def test_check_names_a_missing_key_when_auto_is_on(data_dir, no_key, tmp_path):
    lines = hooks.check(tmp_path, AUTO_DATA)
    assert len(lines) == 1 and "no OpenRouter key" in lines[0]


def test_check_names_a_newer_store(data_dir, monkeypatch, tmp_path):
    monkeypatch.setenv(openrouter.KEY_ENV, "sk-test")
    store.connect().close()
    raw = sqlite3.connect(store.path())
    raw.execute("PRAGMA user_version = 2")
    raw.commit()
    raw.close()
    lines = hooks.check(tmp_path, {"providers": {"auto": True}})
    assert len(lines) == 1 and lines[0].startswith("store_version: ")


def test_check_takes_an_auth_json_that_is_not_utf8_for_no_key(data_dir, monkeypatch, tmp_path):
    """opencode's credential store unreadable as text: no key, never a raise (spec 1.2 D16)."""
    monkeypatch.delenv(openrouter.KEY_ENV, raising=False)
    auth = tmp_path / "auth.json"
    auth.write_bytes(b'{"openrouter": {"key": "caf\xe9"}}')
    monkeypatch.setattr(openrouter, "AUTH_PATH", auth)
    lines = hooks.check(tmp_path, AUTO_DATA)
    assert len(lines) == 1 and "no OpenRouter key" in lines[0]


def test_check_says_nothing_for_a_key_and_a_store_of_this_version(data_dir, monkeypatch, tmp_path):
    monkeypatch.setenv(openrouter.KEY_ENV, "sk-test")
    store.connect().close()
    assert hooks.check(tmp_path, AUTO_DATA) == []


# -- part D: binding the session, collecting with /activity (plan D) --------------


def bindings() -> list[tuple[str, str]]:
    if not store.path().exists():
        return []
    con = store.connect()
    found = [(row["session_id"], row["agent"]) for row in store.bound_sessions(con)]
    con.close()
    return found


def session_file(agent: str, session: str) -> None:
    """`<agent>.session` as the start or `capture_session` writes it."""
    opencode.ensure_files_dir()
    opencode.session_path(agent).write_text(session, encoding="utf-8")


def a_store() -> None:
    """The store a pane on an `openrouter/` model leaves: `bind` writes into it, never creates it."""
    store.connect().close()


def test_bind_takes_the_session_out_of_the_agents_session_file(data_dir):
    a_store()
    session_file(AGENT, "ses_9\n")
    assert hooks.bind(AGENT) is True
    assert bindings() == [("ses_9", AGENT)]


def test_each_orders_session_is_bound_once(data_dir):
    """After a typed /clear the file names the next order's session: a second row."""
    a_store()
    session_file(AGENT, "ses_1")
    hooks.bind(AGENT)
    hooks.bind(AGENT)
    session_file(AGENT, "ses_2")
    hooks.bind(AGENT)
    assert bindings() == [("ses_1", AGENT), ("ses_2", AGENT)]


@pytest.mark.parametrize("content", [None, "", "  \n"], ids=["no-file", "empty", "blank"])
def test_without_a_session_nothing_is_bound_and_no_store_appears(data_dir, content):
    if content is not None:
        session_file(AGENT, content)
    assert hooks.bind(AGENT) is None
    assert not store.path().exists()


def test_without_a_store_the_session_stays_unbound_and_no_store_appears(data_dir):
    """No `[providers]`, no `openrouter/` model: no store -- and a binding never makes one."""
    session_file(AGENT, "ses_9")
    assert hooks.bind(AGENT) is False
    assert not store.path().exists()


@pytest.mark.parametrize("broken", ["session_path", "bind_session"])
def test_bind_never_raises(data_dir, monkeypatch, broken):
    def boom(*_a, **_kw):
        raise RuntimeError("anything at all")

    a_store()
    session_file(AGENT, "ses_9")
    monkeypatch.setattr(opencode if broken == "session_path" else store, broken, boom)
    expected = None if broken == "session_path" else False
    assert hooks.bind(AGENT) is expected


def test_a_newer_store_gets_no_binding_and_bind_raises_nothing(data_dir):
    """Spec 8: a foreign version makes the file unusable -- `bind` leaves it alone."""
    a_store()
    raw = sqlite3.connect(store.path())
    raw.execute("PRAGMA user_version = 2")
    raw.commit()
    session_file(AGENT, "ses_9")
    assert hooks.bind(AGENT) is False
    count = raw.execute("SELECT COUNT(*) FROM session_bind").fetchone()[0]
    raw.close()
    assert count == 0


def test_bind_waits_for_a_writer_as_long_as_every_writer_does(data_dir, monkeypatch):
    """`collect` holds the write lock while it reads opencode.db (spec v1.7).

    `await_task` is no commit path: `bind` waits `WRITER_BUSY_MS`, never the llm wait.
    """
    monkeypatch.setattr(store, "LLM_BUSY_MS", 20)
    a_store()
    session_file(AGENT, "ses_9")
    holder = store.connect()
    holder.execute("BEGIN IMMEDIATE")
    binding = threading.Thread(target=hooks.bind, args=(AGENT,))
    binding.start()
    time.sleep(0.3)
    holder.execute("ROLLBACK")
    holder.close()
    binding.join()
    assert bindings() == [("ses_9", AGENT)]


def test_reuse_binds_nothing(data_dir, pane, refreshes):
    """The last order's session was bound when its wait ended (spec 7.2)."""
    given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
    session_file(AGENT, "ses_last")
    assert feedback_of(reused(pane))["reload"] == "reloaded"
    assert bindings() == []


def llm_config(tmp_path) -> None:
    config = tmp_path / SETTINGS_PATH
    config.parent.mkdir(parents=True)
    config.write_text('[llm]\nprovider = "openrouter"\nmodel = "a/generator"\n', encoding="utf-8")


def test_refresh_llm_collects_with_activity_after_ranking(
    data_dir, refreshes, tmp_path, monkeypatch
):
    llm_config(tmp_path)
    seen: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        observe,
        "collect",
        lambda con, cfg, **kwargs: seen.append((len(refreshes), kwargs["with_activity"])),
    )
    assert hooks.refresh_llm(tmp_path, AUTO) == {"llm:a/generator": "switched"}
    assert seen == [(1, True)]


def test_a_failed_collection_changes_no_answer(data_dir, refreshes, tmp_path, monkeypatch):
    llm_config(tmp_path)

    def boom(*_a, **_kw):
        raise RuntimeError("opencode.db vanished")

    monkeypatch.setattr(observe, "collect", boom)
    assert hooks.refresh_llm(tmp_path, AUTO) == {"llm:a/generator": "switched"}
