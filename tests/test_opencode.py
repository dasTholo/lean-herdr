"""opencode 2.0's server per pane: files, password, port, client and verify -- against a StubServer."""

import inspect
import json
import shlex
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from lean_herdr.adapters import opencode
from lean_herdr.adapters.herdr import Herdr, start_agent
from lean_herdr.adapters.opencode import (
    CONFIG_ENV,
    KILL_JOB_LINE,
    NO_SERVER,
    PASSWORD_ENV,
    SESSION_TIMEOUT_S,
    VERIFY_CALL_TIMEOUT_S,
    VERIFY_INTERVAL_S,
    Launch,
    Server,
    capture_session,
    clear,
    config_path,
    ensure_files_dir,
    files_dir,
    find_session,
    free_port,
    last_error,
    model_ref,
    prepare,
    secret_path,
    serve_line,
    server_for,
    session_path,
    start,
    verify,
)
from tests.doubles import (
    STUB_SESSION,
    Clock,
    Completed,
    FakeProc,
    StubServer,
    process_info,
    serve,
    tui_argv,
    which_stub,
)

SECRET = "s3cret-for-tests"
GLM = {"providerID": "openrouter", "id": "z-ai/glm-5.3"}


@pytest.fixture
def stub() -> Iterator[StubServer]:
    """A server that takes exactly one password, SECRET."""
    with serve(StubServer(secret=SECRET)) as server:
        yield server


def dead_port() -> int:
    """A port nothing listens on: bound, read, released."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


# -- files, port, lines --------------------------------------------------------


def test_the_files_live_under_the_lean_ctx_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    base = tmp_path / "data" / "lean-herdr" / "opencode"
    assert files_dir() == base
    assert config_path("builder") == base / "builder.json"
    assert secret_path("builder-feat-x") == base / "builder-feat-x.secret"
    assert session_path("builder-feat-x") == base / "builder-feat-x.session"
    assert not base.exists(), "resolving a path creates nothing"


def test_the_files_dir_is_0700_even_when_it_existed():
    files_dir().mkdir(parents=True)
    files_dir().chmod(0o755)
    assert ensure_files_dir() == files_dir()
    assert files_dir().stat().st_mode & 0o777 == 0o700


def test_free_port_is_a_port_nobody_listens_on():
    port = free_port()
    assert 0 < port < 65536
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))


def test_the_server_runs_as_a_silent_background_job_on_localhost():
    assert serve_line(4100) == "opencode serve --hostname 127.0.0.1 --port 4100 > /dev/null 2>&1 &"


@pytest.mark.parametrize(
    ("model", "ref"),
    [
        ("openrouter/z-ai/glm-5.3", GLM),
        ("openrouter/z-ai/glm-5.3#high", {**GLM, "variant": "high"}),
        ("anthropic/claude-sonnet-4-5", {"providerID": "anthropic", "id": "claude-sonnet-4-5"}),
        ("", None),
        ("sonnet", None),
        ("openrouter/", None),
    ],
    ids=["first slash", "variant", "other provider", "empty", "no slash", "no model"],
)
def test_model_ref_splits_at_the_first_slash(model, ref):
    assert model_ref(model) == ref


# -- prepare -------------------------------------------------------------------


def test_prepare_draws_a_0600_password_and_a_free_port():
    config = config_path("builder")
    launch = prepare("builder", config)
    path = secret_path("builder")
    assert path.read_text(encoding="utf-8") == launch.secret
    assert len(launch.secret) >= 32
    assert path.stat().st_mode & 0o777 == 0o600
    assert files_dir().stat().st_mode & 0o777 == 0o700
    assert launch.env == {CONFIG_ENV: str(config)}
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", launch.port))  # still free: the server takes it, not prepare


def test_the_setup_line_names_the_file_never_the_password():
    launch = prepare("builder", config_path("builder"))
    quoted = shlex.quote(str(secret_path("builder")))
    assert launch.setup == f'export {PASSWORD_ENV}="$(cat {quoted})"'
    assert launch.secret not in launch.setup
    assert all(launch.secret not in value for value in launch.env.values())
    assert PASSWORD_ENV not in launch.env


def test_the_setup_line_exports_the_password_in_a_posix_shell(tmp_path, monkeypatch):
    """A data dir with a space in it: the quoting holds in the shell the pane runs."""
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "lean ctx data"))
    launch = prepare("builder", config_path("builder"))
    shell = subprocess.run(
        ["sh", "-c", f'{launch.setup}; printf %s "${PASSWORD_ENV}"'],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    assert shell.stdout == launch.secret


def test_every_prepare_draws_a_new_password_and_leaves_no_temp_file():
    first = prepare("builder", config_path("builder"))
    second = prepare("builder", config_path("builder"))
    assert first.secret != second.secret
    assert secret_path("builder").read_text(encoding="utf-8") == second.secret
    assert sorted(p.name for p in files_dir().iterdir()) == ["builder.secret"]


def test_a_data_dir_that_refuses_starts_the_pane_without_a_server(tmp_path, monkeypatch):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("", encoding="utf-8")
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(blocker))
    config = tmp_path / "builder.json"
    assert prepare("builder", config) == Launch(
        env={CONFIG_ENV: str(config)}, setup="", port=0, secret=""
    )


def test_a_pane_without_a_server_of_ours_launches_with_nothing():
    assert NO_SERVER == Launch(env={}, setup="", port=0, secret="")


# -- the client ----------------------------------------------------------------


def test_the_url_is_the_one_the_tui_is_given():
    assert Server(4100, SECRET).url == "http://127.0.0.1:4100"


def test_info_needs_our_password(stub):
    assert Server(stub.port, SECRET).info() == {"version": "2.0.6", "pid": 4242}
    assert Server(stub.port, SECRET).health() is True
    assert Server(stub.port, "wrong").info() is None
    assert Server(stub.port, "").health() is False
    assert stub.seen[0][:3] == ("GET", "/api/info", SECRET), "Basic auth as `opencode`"


def test_an_answer_that_is_no_json_object_is_no_server_of_ours(stub):
    """2.0 answers `/global/health` with its web UI: a 200 alone proves nothing."""
    stub.routes[("GET", "/api/info")] = (200, None)
    assert Server(stub.port, SECRET).health() is False


def test_the_first_session_carries_agent_model_and_directory(stub):
    server = Server(stub.port, SECRET)
    assert (
        server.create_session(agent="builder", model=GLM, directory=Path("/repo")) == STUB_SESSION
    )
    method, path, _password, body = stub.seen[-1]
    assert (method, path) == ("POST", "/api/session")
    assert body == {"agent": "builder", "model": GLM, "location": {"directory": "/repo"}}


def test_a_session_without_a_model_leaves_the_key_out(stub):
    Server(stub.port, SECRET).create_session(agent="orchestrator", model=None, directory="/repo")
    assert stub.seen[-1][3] == {"agent": "orchestrator", "location": {"directory": "/repo"}}


@pytest.mark.parametrize(
    "answer",
    [(500, None), (200, {"data": {}}), (200, {"id": "ses_flat"}), (200, {"data": {"id": ""}})],
    ids=["server error", "no id", "not under data", "empty id"],
)
def test_a_session_the_server_did_not_create_is_none(stub, answer):
    stub.routes[("POST", "/api/session")] = answer
    assert Server(stub.port, SECRET).create_session(agent="b", model=None, directory="/r") is None


def test_the_first_session_has_a_deadline_of_its_own(stub):
    """The server loads the project and its plugin here -- slower than any other call."""
    default = inspect.signature(Server.create_session).parameters["timeout_s"].default
    assert default == SESSION_TIMEOUT_S
    stub.delay_s = 0.3
    quick = Server(stub.port, SECRET, timeout_s=0.05)
    assert (
        quick.create_session(agent="b", model=None, directory="/r", timeout_s=5.0) == STUB_SESSION
    )
    started = time.monotonic()
    assert quick.create_session(agent="b", model=None, directory="/r", timeout_s=0.1) is None
    assert time.monotonic() - started < 0.3


@pytest.mark.parametrize(
    ("body", "running"),
    [
        ({"data": {"ses_a": {"status": "busy"}}}, ["ses_a"]),
        ({"data": {"0": {"id": "ses_a"}}}, ["ses_a"]),
        ({"data": {}}, []),
        ({"data": ["ses_a", "ses_b"]}, ["ses_a", "ses_b"]),
        ({"data": [{"id": "ses_a"}, {"no": "id"}]}, ["ses_a"]),
    ],
    ids=["object by id", "sessions keyed otherwise", "none", "list of ids", "list of sessions"],
)
def test_active_names_the_running_sessions(stub, body, running):
    stub.routes[("GET", "/api/session/active")] = (200, body)
    assert Server(stub.port, SECRET).active() == running


@pytest.mark.parametrize(
    "answer",
    [(500, None), (200, {"data": "ses_a"}), (200, ["ses_a"])],
    ids=["server error", "data no collection", "no data key"],
)
def test_an_active_list_of_another_shape_is_none(stub, answer):
    stub.routes[("GET", "/api/session/active")] = answer
    assert Server(stub.port, SECRET).active() is None


def test_messages_are_the_data_of_the_servers_session(stub):
    failed = {"type": "assistant", "error": {"name": "APIError", "data": {"message": "gone"}}}
    stub.routes[("GET", "/api/session/ses_1/message")] = (200, {"data": [failed], "cursor": None})
    assert Server(stub.port, SECRET, session="ses_1").messages() == [failed]


def test_messages_without_a_session_ask_nothing(stub):
    assert Server(stub.port, SECRET).messages() is None
    assert stub.seen == []


@pytest.mark.parametrize(
    "answer", [(404, None), (200, {"data": {"not": "a list"}})], ids=["missing", "wrong shape"]
)
def test_messages_of_another_shape_are_none(stub, answer):
    stub.routes[("GET", "/api/session/ses_1/message")] = answer
    assert Server(stub.port, SECRET, session="ses_1").messages() is None


def test_reload_posts_location_reload(stub):
    assert Server(stub.port, SECRET).reload() is True
    assert stub.seen[-1][:2] == ("POST", "/api/location/reload")
    stub.routes[("POST", "/api/location/reload")] = (500, None)
    assert Server(stub.port, SECRET).reload() is False


def test_a_dead_port_is_false_and_none_never_an_exception():
    server = Server(dead_port(), SECRET, session="ses_1")
    assert server.info() is None
    assert server.health() is False
    assert server.create_session(agent="b", model=None, directory="/r") is None
    assert server.active() is None
    assert server.messages() is None
    assert server.reload() is False


def test_a_server_that_does_not_answer_in_time_is_false(stub):
    stub.delay_s = 1.0
    started = time.monotonic()
    assert Server(stub.port, SECRET, timeout_s=0.2).health() is False
    assert time.monotonic() - started < 1.0


def test_a_proxy_in_the_environment_is_not_asked_for_a_local_port(stub, monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{dead_port()}")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert Server(stub.port, SECRET).health() is True


# -- verify ----------------------------------------------------------------------


def test_verify_asks_until_the_server_answers(stub):
    stub.routes[("GET", "/api/info")] = [(503, None), (503, None), (200, {"version": "2.0.6"})]
    clock = Clock()
    assert verify(stub.port, SECRET, 10.0, sleep=clock.sleep, now=clock.now) is True
    assert clock.t == pytest.approx(2 * VERIFY_INTERVAL_S)


def test_verify_gives_up_at_its_deadline(stub):
    stub.routes[("GET", "/api/info")] = (503, None)
    clock = Clock()
    assert verify(stub.port, SECRET, 1.0, sleep=clock.sleep, now=clock.now) is False
    assert 1.0 <= clock.t <= 1.0 + VERIFY_INTERVAL_S


@pytest.mark.parametrize(
    ("answer", "expected"), [((200, {"version": "2.0.6"}), True), ((503, None), False)]
)
def test_verify_asks_once_even_without_budget(stub, answer, expected):
    stub.routes[("GET", "/api/info")] = answer
    clock = Clock()
    assert verify(stub.port, SECRET, -3.0, sleep=clock.sleep, now=clock.now) is expected
    assert len(stub.seen) == 1


def test_verify_against_a_server_with_another_password_is_false(stub):
    clock = Clock()
    assert verify(stub.port, "not ours", 0.5, sleep=clock.sleep, now=clock.now) is False


# -- finding the server ------------------------------------------------------------

ROOT = Path("/repo")
ENTRY = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}
FAILED = [
    {"type": "user", "text": "go"},
    {
        "type": "assistant",
        "error": {
            "name": "APIError",
            "data": {"message": "No allowed providers", "statusCode": 404},
        },
    },
]


@pytest.fixture
def herdr_proc(monkeypatch) -> tuple[Herdr, FakeProc]:
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    proc = FakeProc()
    return Herdr(runner=proc), proc


def write_file(path: Path, text: str) -> None:
    ensure_files_dir()
    path.write_text(text, encoding="utf-8")


def attach(proc: FakeProc, port: int, *, name: str = "builder") -> None:
    """`name`'s pane runs a TUI attached to the server on `port`; its password file holds SECRET."""
    proc.replies = {
        ("agent", "list"): {"result": {"agents": [{**ENTRY, "name": name}]}},
        ("pane", "process-info"): process_info(["zsh"], tui_argv(port, "ses_first")),
    }
    write_file(secret_path(name), SECRET)


def test_server_for_reads_port_password_and_session(herdr_proc):
    h, proc = herdr_proc
    attach(proc, 4100)
    write_file(session_path("builder"), "ses_now\n")
    server = server_for(h, "builder")
    assert server is not None
    assert (server.port, server.secret, server.session) == (4100, SECRET, "ses_now")
    assert proc.called_with("pane", "process-info", "--pane", "w1:p6")


def test_the_session_in_argv_is_never_read(herdr_proc):
    """`--session` names the FIRST session only: after a typed `/clear` it is stale."""
    h, proc = herdr_proc
    attach(proc, 4100)
    server = server_for(h, "builder")
    assert server is not None and server.session is None


def test_an_entry_in_hand_costs_no_agent_list(herdr_proc):
    h, proc = herdr_proc
    attach(proc, 4100)
    assert server_for(h, "builder", ENTRY) is not None
    assert not proc.called_with("agent", "list"), proc.flat()


def test_the_server_may_be_written_with_an_equals_sign(herdr_proc):
    h, proc = herdr_proc
    attach(proc, 4100)
    proc.replies[("pane", "process-info")] = process_info(
        ["opencode", "--server=http://127.0.0.1:4100"]
    )
    server = server_for(h, "builder", ENTRY)
    assert server is not None and server.port == 4100


@pytest.mark.parametrize(
    "argv",
    [
        ["claude", "--model", "sonnet"],
        ["opencode"],
        ["opencode", "--server"],
        ["opencode", "--server", "http://10.0.0.7:4100"],
        ["opencode", "--server", "https://127.0.0.1:4100"],
        ["opencode", "--server", "http://127.0.0.1"],
        ["opencode", "--server", "http://127.0.0.1:0"],
        ["opencode", "--server", "http://127.0.0.1:99999"],
    ],
    ids=[
        "claude",
        "shared service",
        "no value",
        "foreign host",
        "https",
        "no port",
        "port zero",
        "port out of range",
    ],
)
def test_a_pane_without_a_server_of_ours_has_none(herdr_proc, argv):
    h, proc = herdr_proc
    attach(proc, 4100)
    proc.replies[("pane", "process-info")] = process_info(argv)
    assert server_for(h, "builder", ENTRY) is None


def test_a_missing_password_file_is_no_server(herdr_proc):
    h, proc = herdr_proc
    attach(proc, 4100)
    secret_path("builder").unlink()
    assert server_for(h, "builder", ENTRY) is None


def test_an_agent_herdr_does_not_list_has_no_server(herdr_proc):
    h, proc = herdr_proc
    attach(proc, 4100)
    proc.replies[("agent", "list")] = {"result": {"agents": []}}
    assert server_for(h, "builder") is None
    assert not proc.called_with("pane", "process-info")


def test_a_server_without_our_password_answers_401(herdr_proc, stub):
    h, proc = herdr_proc
    attach(proc, stub.port)
    write_file(secret_path("builder"), "a password that is not the server's")
    server = server_for(h, "builder", ENTRY)
    assert server is not None
    assert server.health() is False
    assert server.active() is None


# -- capturing an order's session ----------------------------------------------------


def test_one_running_session_is_captured_into_the_session_file(herdr_proc, stub):
    h, proc = herdr_proc
    attach(proc, stub.port)
    stub.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_order": {}}})
    assert capture_session(h, "builder") == "ses_order"
    assert session_path("builder").read_text(encoding="utf-8") == "ses_order"
    assert session_path("builder").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "body", [{"data": {}}, {"data": {"ses_a": {}, "ses_b": {}}}], ids=["none", "two"]
)
def test_no_single_running_session_captures_nothing(herdr_proc, stub, body):
    h, proc = herdr_proc
    attach(proc, stub.port)
    write_file(session_path("builder"), "ses_before")
    stub.routes[("GET", "/api/session/active")] = (200, body)
    assert capture_session(h, "builder", ENTRY) is None
    assert session_path("builder").read_text(encoding="utf-8") == "ses_before"


def test_without_a_server_nothing_is_captured(herdr_proc):
    h, proc = herdr_proc
    attach(proc, 4100)
    proc.replies[("pane", "process-info")] = process_info(["claude"])
    assert capture_session(h, "builder", ENTRY) is None
    assert not session_path("builder").exists()


# -- finding a session in opencode.db --------------------------------------------------


def opencode_db(
    path: Path, *sessions: tuple[str, str, str, int], table: str = "session_v2"
) -> Path:
    """An `opencode.db` with the columns `find_session` reads; `time_created` in ms.

    opencode 2.0 writes `session_v2`; `session` is where 1.x left its sessions.
    """
    con = sqlite3.connect(path)
    with con:
        con.execute(
            f"CREATE TABLE {table} (id TEXT PRIMARY KEY, agent TEXT, directory TEXT,"
            " time_created INTEGER)"
        )
        con.executemany(f"INSERT INTO {table} VALUES (?, ?, ?, ?)", sessions)
    con.close()
    return path


def test_find_session_takes_the_newest_of_role_and_directory_since_the_bell(tmp_path):
    db = opencode_db(
        tmp_path / "opencode.db",
        ("ses_before", "builder", "/repo", 1_000_000),
        ("ses_a", "builder", "/repo", 2_000_000),
        ("ses_b", "builder", "/repo", 2_500_000),
        ("ses_reviewer", "reviewer", "/repo", 3_000_000),
        ("ses_worktree", "builder", "/repo.feat", 3_000_000),
    )
    assert find_session("builder", ROOT, 1_500.0, db_path=db) == "ses_b"
    assert find_session("builder", ROOT, 2_500.0, db_path=db) == "ses_b", "seconds against ms"
    assert find_session("builder", ROOT, 2_500.5, db_path=db) is None
    assert find_session("builder", Path("/repo.feat"), 0.0, db_path=db) == "ses_worktree"


@pytest.mark.parametrize("shape", ["missing", "other columns", "only 1.x", "no database"])
def test_find_session_without_a_readable_store_is_none(tmp_path, shape):
    db = tmp_path / "opencode.db"
    if shape == "other columns":
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE session_v2 (id TEXT)")
        con.close()
    elif shape == "only 1.x":
        opencode_db(db, ("ses_old", "builder", "/repo", 2_000_000), table="session")
    elif shape == "no database":
        db.write_text("not sqlite", encoding="utf-8")
    assert find_session("builder", ROOT, 0.0, db_path=db) is None


# -- the one-liners -----------------------------------------------------------------------


def test_clear_drops_the_session_file_then_types_clear(herdr_proc):
    _h, proc = herdr_proc
    write_file(session_path("builder"), "ses_last_order")
    file_at_prompt: list[bool] = []

    def runner(cmd: list[str], **kwargs: Any) -> Completed:
        if cmd[1:3] == ["agent", "prompt"]:
            file_at_prompt.append(session_path("builder").exists())
        return proc(cmd, **kwargs)

    clear(Herdr(runner=runner), "opencode", "builder")
    assert file_at_prompt == [False], "the file is gone before /clear is typed"
    assert not session_path("builder").exists()
    typed = next(c for c in proc.calls if c[1:3] == ["agent", "prompt"])
    assert typed[3:5] == ["builder", "/clear"]
    assert "--wait" not in typed, "/clear without --wait (H4)"


def test_clear_without_a_session_file_still_types(herdr_proc):
    h, proc = herdr_proc
    clear(h, "opencode", "builder")
    assert proc.called_with("agent", "prompt", "builder", "/clear")


def test_a_claude_pane_is_only_typed_clear(herdr_proc):
    h, proc = herdr_proc
    write_file(session_path("builder"), "not claude's")
    clear(h, "claude", "builder")
    assert session_path("builder").exists()
    assert proc.called_with("agent", "prompt", "builder", "/clear")


@pytest.fixture
def no_store(monkeypatch) -> list[tuple[Any, ...]]:
    """Neither `opencode.db` nor claude's store is read unless a test lets it."""
    asked: list[tuple[Any, ...]] = []
    monkeypatch.setattr(opencode, "find_session", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(opencode, "session_error", lambda *a: pytest.fail(f"read the store: {a}"))
    return asked


def test_last_error_reads_the_session_file_over_the_server(herdr_proc, stub, no_store):
    h, proc = herdr_proc
    attach(proc, stub.port)
    write_file(session_path("builder"), "ses_1")
    stub.routes[("GET", "/api/session/ses_1/message")] = (200, {"data": FAILED})
    error = last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=1.0)
    assert error == "APIError: No allowed providers (404)"
    assert not proc.called_with("agent", "list"), "the listing in hand, no agent list of its own"
    assert no_store == []


def test_last_error_ignores_a_tool_part_error_inside_content(herdr_proc, stub, no_store):
    """A failed TOOL CALL nested in `content` is an everyday failure, not the agent's own (M14)."""
    h, proc = herdr_proc
    attach(proc, stub.port)
    write_file(session_path("builder"), "ses_1")
    tool_failed = {
        "type": "assistant",
        "content": [
            {
                "type": "tool",
                "state": {
                    "status": "error",
                    "error": {"type": "tool.execution", "message": "exit code 1"},
                },
            }
        ],
    }
    stub.routes[("GET", "/api/session/ses_1/message")] = (200, {"data": [tool_failed]})
    assert last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=1.0) is None


def test_without_a_session_file_the_store_names_the_session_since_the_bell(
    herdr_proc, stub, monkeypatch
):
    h, proc = herdr_proc
    attach(proc, stub.port)
    asked: list[tuple[Any, ...]] = []
    monkeypatch.setattr(opencode, "find_session", lambda *a: (asked.append(a), "ses_2")[1])
    monkeypatch.setattr(opencode, "session_error", lambda *a: pytest.fail(f"read the store: {a}"))
    stub.routes[("GET", "/api/session/ses_2/message")] = (200, {"data": FAILED})
    error = last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=1234.5)
    assert error == "APIError: No allowed providers (404)"
    assert asked == [("builder", ROOT, 1234.5)]


def test_a_clean_session_on_the_server_is_no_error(herdr_proc, stub, no_store):
    h, proc = herdr_proc
    attach(proc, stub.port)
    write_file(session_path("builder"), "ses_1")
    clean = {"data": [{"type": "assistant", "finish": "stop"}]}
    stub.routes[("GET", "/api/session/ses_1/message")] = (200, clean)
    assert last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=1.0) is None


@pytest.mark.parametrize("server", ["none", "silent"])
def test_without_an_answering_server_the_error_comes_from_opencode_db(
    herdr_proc, stub, monkeypatch, server
):
    h, proc = herdr_proc
    attach(proc, stub.port)
    if server == "none":
        proc.replies[("pane", "process-info")] = process_info(["opencode"])
    write_file(session_path("builder"), "ses_1")
    seen: list[tuple[Any, ...]] = []
    monkeypatch.setattr(opencode, "session_error", lambda *a: (seen.append(a), "gone")[1])
    stub.routes[("GET", "/api/session/ses_1/message")] = (500, None)
    assert last_error(h, "opencode", "builder", [ENTRY], ROOT, role="b", rang_at=1.0) == "gone"
    assert seen == [("opencode", "ses_1", ROOT)]


def test_without_any_session_there_is_nothing_to_look_up(herdr_proc, no_store):
    h, proc = herdr_proc
    assert last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=9.0) is None
    assert no_store == [("builder", ROOT, 9.0)]
    assert not proc.called_with("pane", "process-info")


def test_a_claude_session_is_read_from_the_listing_without_asking(herdr_proc, monkeypatch):
    h, proc = herdr_proc
    monkeypatch.setattr(opencode, "find_session", lambda *a: pytest.fail("claude has no server"))
    monkeypatch.setattr(opencode, "session_error", lambda kind, sid, root: f"{kind}:{sid}:{root}")
    listing = [{**ENTRY, "agent_session": {"value": "ses_c"}}]
    error = last_error(h, "claude", "builder", listing, ROOT, role="builder", rang_at=1.0)
    assert error == "claude:ses_c:/repo"
    assert not proc.called_with("pane", "process-info")


# -- start ---------------------------------------------------------------------------------

STARTED = {"ok": True, "reply": {"agent": "builder"}}


@dataclass
class Starts:
    """Stands in for `herdr.start_agent`: answers in turn, records every call.

    `had_session` says whether `<name>.session` existed when the TUI was started.
    """

    answers: list[dict[str, Any]]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, _herdr: Any, name: str, **kwargs: Any) -> dict[str, Any]:
        inspect.signature(start_agent).bind(_herdr, name, **kwargs)  # what the real one takes
        self.calls.append({"name": name, "had_session": session_path(name).exists(), **kwargs})
        return self.answers[min(len(self.calls), len(self.answers)) - 1]


@pytest.fixture
def starting(monkeypatch, herdr_proc, stub) -> SimpleNamespace:
    """`start` against `stub`: the launch's port is the stub's, and so is every new one."""
    h, proc = herdr_proc
    starts = Starts(answers=[STARTED])
    monkeypatch.setattr(opencode, "start_agent", starts)
    monkeypatch.setattr(opencode, "free_port", lambda: stub.port)
    launch = Launch(
        env={CONFIG_ENV: "/d/builder.json"}, setup="export ...", port=stub.port, secret=SECRET
    )
    return SimpleNamespace(
        herdr=h, proc=proc, starts=starts, stub=stub, launch=launch, clock=Clock()
    )


def run(s: SimpleNamespace, *, retry=True, budget=45.0, kind="opencode", launch=None, **rest):
    return start(
        s.herdr,
        "builder",
        launch or s.launch,
        pane="w1:p6",
        agent_args=["--base"],
        role="builder",
        model="openrouter/z-ai/glm-5.3",
        cwd=ROOT,
        retry=retry,
        verify_timeout_s=budget,
        kind=kind,
        retry_timeout_ms=45_000,
        sleep=s.clock.sleep,
        now=s.clock.now,
        **rest,
    )


def typed(proc: FakeProc) -> list[str]:
    return [c[4] for c in proc.calls if c[1:3] == ["pane", "run"]]


def test_a_claude_pane_starts_as_before_without_a_server(starting):
    assert run(starting, kind="claude", launch=NO_SERVER) == STARTED
    assert starting.starts.calls[0]["agent_args"] == ["--base"]
    assert typed(starting.proc) == []
    assert starting.stub.seen == []


def test_an_opencode_pane_gets_its_server_its_first_session_and_then_the_tui(starting):
    port = starting.stub.port
    assert run(starting) == {**STARTED, "session": STUB_SESSION}
    assert typed(starting.proc) == [serve_line(port)]
    assert [(m, p) for m, p, _pw, _b in starting.stub.seen] == [
        ("GET", "/api/info"),
        ("POST", "/api/session"),
    ]
    assert starting.stub.seen[-1][3] == {
        "agent": "builder",
        "model": GLM,
        "location": {"directory": "/repo"},
    }
    call = starting.starts.calls[0]
    assert call["agent_args"] == [
        "--base",
        "--server",
        f"http://127.0.0.1:{port}",
        "--session",
        STUB_SESSION,
    ]
    assert call["had_session"] is True, "the session file before the TUI"
    assert session_path("builder").read_text(encoding="utf-8") == STUB_SESSION


def test_the_tui_start_gets_every_other_argument_of_start_agent(starting):
    def blocked(_pane: str) -> None:
        return None

    run(starting, blocked=blocked, first_timeout_ms=6_000)
    call = starting.starts.calls[0]
    assert (call["kind"], call["pane"], call["blocked"]) == ("opencode", "w1:p6", blocked)
    assert (call["first_timeout_ms"], call["retry_timeout_ms"]) == (6_000, 45_000)


def test_a_launch_without_a_password_is_opencode_no_server_and_types_nothing(starting):
    launch = Launch(env={CONFIG_ENV: "/d/builder.json"}, setup="", port=0, secret="")
    assert run(starting, launch=launch) == {"ok": False, "error": "opencode_no_server"}
    assert typed(starting.proc) == [] and starting.starts.calls == []


def test_a_server_line_the_pane_refused_is_pane_run_failed(starting):
    starting.proc.replies[("pane", "run")] = Completed(returncode=1, stderr="pane not found")
    assert run(starting) == {"ok": False, "error": "pane_run_failed"}
    assert starting.starts.calls == [] and starting.stub.seen == []
    assert typed(starting.proc) == [serve_line(starting.stub.port)], "no second attempt"


def test_a_silent_server_gets_a_second_one_on_a_new_port(starting):
    with serve(StubServer(secret=SECRET)) as silent:
        silent.routes[("GET", "/api/info")] = (503, None)
        launch = Launch(env={}, setup="export ...", port=silent.port, secret=SECRET)
        assert run(starting, launch=launch, budget=1.0)["session"] == STUB_SESSION
    port = starting.stub.port
    assert typed(starting.proc) == [serve_line(silent.port), KILL_JOB_LINE, serve_line(port)]
    assert starting.starts.calls[0]["agent_args"][-3] == f"http://127.0.0.1:{port}"


def test_a_session_the_server_would_not_create_gets_a_second_server(starting):
    starting.stub.routes[("POST", "/api/session")] = [
        (500, None),
        (200, {"data": {"id": "ses_second"}}),
    ]
    assert run(starting)["session"] == "ses_second"
    port = starting.stub.port
    assert typed(starting.proc) == [serve_line(port), KILL_JOB_LINE, serve_line(port)]


def test_two_silent_servers_are_opencode_no_server(starting):
    starting.stub.routes[("GET", "/api/info")] = (503, None)
    assert run(starting, budget=1.0) == {"ok": False, "error": "opencode_no_server"}
    assert len(typed(starting.proc)) == 3 and starting.starts.calls == []
    assert not session_path("builder").exists()


@pytest.mark.parametrize(
    ("route", "error"),
    [
        (("GET", "/api/info"), "opencode_no_server"),
        (("POST", "/api/session"), "opencode_no_session"),
    ],
    ids=["silent server", "refused session"],
)
def test_without_a_second_port_the_first_attempts_error_comes_back(
    starting, monkeypatch, route, error
):
    def no_port() -> int:
        raise OSError("no free port")

    starting.stub.routes[route] = (503, None)
    monkeypatch.setattr(opencode, "free_port", no_port)
    assert run(starting, budget=1.0) == {"ok": False, "error": error}
    assert typed(starting.proc) == [serve_line(starting.stub.port), KILL_JOB_LINE]
    assert starting.starts.calls == []


def test_two_refused_sessions_are_opencode_no_session(starting):
    starting.stub.routes[("POST", "/api/session")] = (500, None)
    assert run(starting) == {"ok": False, "error": "opencode_no_session"}
    assert starting.starts.calls == []


def test_the_keystroke_takes_no_second_server(starting):
    starting.stub.routes[("GET", "/api/info")] = (503, None)
    assert run(starting, retry=False, budget=1.0) == {"ok": False, "error": "opencode_no_server"}
    assert typed(starting.proc) == [serve_line(starting.stub.port)]


def test_the_first_session_waits_its_own_deadline_or_what_the_keystroke_has_left(
    starting, monkeypatch
):
    asked: list[float] = []
    real = Server.create_session

    def spy(self: Server, **kwargs: Any) -> str | None:
        asked.append(kwargs["timeout_s"])
        return real(self, **kwargs)

    monkeypatch.setattr(opencode.Server, "create_session", spy)
    run(starting)
    answers = [(503, None), (503, None), (200, {"version": "2.0.6"})]
    starting.stub.routes[("GET", "/api/info")] = list(answers)
    run(starting, retry=False, budget=6.0)
    starting.stub.routes[("GET", "/api/info")] = list(answers)
    run(starting, retry=False, budget=0.4)
    assert asked == [SESSION_TIMEOUT_S, 6.0 - 2 * VERIFY_INTERVAL_S, VERIFY_CALL_TIMEOUT_S]


@pytest.mark.parametrize(
    "failure",
    [
        {"ok": False, "error": "agent_blocked", "dialog": "Allow?"},
        {"ok": False, "error": "agent_start_failed"},
        {"ok": False, "error": "opencode_stuck"},
    ],
    ids=["blocked", "refused", "stuck"],
)
def test_a_failed_tui_start_comes_back_untouched(starting, failure):
    starting.starts.answers[:] = [failure]
    assert run(starting) == failure


# -- imports ---------------------------------------------------------------------


def test_opencode_pulls_in_no_provider_choice():
    """`lean_herdr.providers` imports this module, never the other way round.

    A subset, not an exact list: `orderlog` already brings `bus` along, and the
    adapter's own imports grow from task to task. What must never appear is
    anything outside the adapters -- `providers` above all.
    """
    code = (
        "import json, sys, lean_herdr.adapters.opencode; "
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('lean_herdr'))))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True
    )
    loaded = set(json.loads(proc.stdout))
    assert not any(m.startswith("lean_herdr.providers") for m in loaded)
    assert loaded <= {
        "lean_herdr",
        "lean_herdr.adapters",
        "lean_herdr.adapters.bus",
        "lean_herdr.adapters.export",
        "lean_herdr.adapters.herdr",
        "lean_herdr.adapters.opencode",
        "lean_herdr.orders",
        "lean_herdr.orders.orderlog",
    }
