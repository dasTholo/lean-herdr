"""`lean-herdr providers list | check | apply`: one JSON line, this project's consumers (spec 6.6)."""

import json

import pytest

from lean_herdr import cli, opencode
from lean_herdr.herdr import Herdr
from lean_herdr.providers import cli as providers_cli
from lean_herdr.providers import store
from lean_herdr.settings import SETTINGS_PATH, ProvidersSettings
from tests.doubles import Completed, FakeProc, which_stub
from tests.providers.helpers import KEY_ENV, Endpoints, fixture

DEEPSEEK = "deepseek/deepseek-v3.2"
GEMINI = "google/gemini-3.8-flash"
DATA = {
    "roles": {"builder": {"kind": "opencode", "model": "openrouter/" + DEEPSEEK}},
    "llm": {"model": GEMINI},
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
    monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(False))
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
    assert builder["warnings"] == [] and builder["activity"] is None
    first = builder["endpoints"][0]
    assert set(first) == set(providers_cli.ENDPOINT_FIELDS)
    assert (first["tag"], first["tps_openrouter"], first["cost_factor"], first["n_tps"]) == (
        "gmicloud/fp8",
        38.0,
        None,
        0,
    )
    assert builder["endpoints"][-1]["excluded"] == "quantization"
    con = store.connect()
    assert store.consumer_rows(con, "builder") == []
    con.close()
    assert not opencode.config_path("builder").exists()


def test_apply_writes_every_target_whatever_auto_says(data_dir, tmp_path, no_auth, no_opencode_db):
    answer = run("apply", tmp_path, no_auth, no_opencode_db)
    assert answer == {
        "ok": True,
        "command": "apply",
        "consumers": [
            {"consumer": "builder", "model": DEEPSEEK, "reason": "written"},
            {"consumer": "llm:" + GEMINI, "model": GEMINI, "reason": "written"},
        ],
    }
    assert opencode.config_path("builder").exists()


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
    monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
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
    assert builder["reload_pending"] == [
        {"agent": "builder-feat", "loaded": "novita/fp8", "target": "gmicloud/fp8"}
    ]
    assert builder["warnings"] == [] and builder["activity"] is None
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
    monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(on_path))
    silent = FakeProc(default=Completed(returncode=1, stderr="no herdr server"))
    answer = run("check", tmp_path, no_auth, no_opencode_db, herdr=Herdr(runner=silent))
    pending = answer["consumers"][0]["reload_pending"]
    assert [p["agent"] for p in pending] == ["builder-feat", "builder-gone"]
