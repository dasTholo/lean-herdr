"""opencode 2.0's own server, one per pane: a password per pane, a port per server.

opencode 2.0's TUI is a client and nothing else: it takes neither `--model` nor
`--agent` nor `--port`, and without `--server` it attaches to one background
service shared by the whole user, whose environment no pane reaches. So every
opencode pane lean-herdr starts -- a worker through `dispatch`, the orchestrator
through `workspace up` or the keystroke -- runs `opencode serve` as a background
job of the pane's shell (`serve_line`), with a random password in
`<agent>.secret` and a free port. lean-herdr asks that server (`verify`), creates
the first session over the API with the role's agent and model, and starts the
TUI on it. After that the worker lives on as it always did: `/clear`, the bell
and the digest are typed. What the server adds is the session id of an order and
the error in it.

The password never reaches `argv`, the scrollback or a workspace-wide
environment: it lies in a 0600 file, and one line typed into the pane's shell
exports it (`Launch.setup`). An adapter like `herdr.py`: no database of its own,
and it never imports `lean_herdr.providers` -- that package imports this one.
"""

from __future__ import annotations

import base64
import contextlib
import functools
import http.client
import itertools
import json
import os
import secrets
import shlex
import socket
import sqlite3
import tempfile
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.adapters.export import (
    OPENCODE_DB,
    find_entry_error,
    session_error,
    session_id_from_agent_list,
)
from lean_herdr.adapters.herdr import Herdr, start_agent
from lean_herdr.orders.orderlog import lean_ctx_data_dir

CONFIG_ENV = "OPENCODE_CONFIG"
PASSWORD_ENV = "OPENCODE_SERVER_PASSWORD"

#: The Basic-auth user opencode's server expects beside the password.
USER = "opencode"

HOST = "127.0.0.1"

#: Per call. A local server answers in milliseconds; this bounds a hung one.
CALL_TIMEOUT_S = 5.0

#: The first session's own deadline. `POST /api/session` is where the server
#: loads the project and its plugin -- the bootstrap that hung on a project's
#: first start under 1.x. Mirrors FIRST_START_TIMEOUT_MS: room to spare for a
#: warm start, too short to sit out a hang. Measured against 2.0.6 before this
#: shipped (provider-choice spec, §10 item 13).
SESSION_TIMEOUT_S = 12.0

#: `verify` asks this often, each question bounded by VERIFY_CALL_TIMEOUT_S.
VERIFY_INTERVAL_S = 0.25
VERIFY_CALL_TIMEOUT_S = 1.0

#: `secrets.token_urlsafe(24)`: 32 characters, 192 bits.
SECRET_BYTES = 24

NO_SERVER_ERROR = "opencode_no_server"
NO_SESSION_ERROR = "opencode_no_session"

#: Ends the server of a failed attempt: `%%` is the pane shell's current job,
#: and without one the line does nothing.
KILL_JOB_LINE = "kill %% 2>/dev/null"


@functools.cache
def _opener() -> urllib.request.OpenerDirector:
    """urllib without a proxy, built on the first call.

    No proxy for 127.0.0.1: an `http_proxy` in the operator's shell would
    otherwise route a question about a local port through it. Built late:
    `build_opener` loads the TLS trust store (7 ms, measured 2026-09-18), and
    `report` -- run by every worker at every step -- imports this module
    through `dispatch`.
    """
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def files_dir() -> Path:
    """`<lean-ctx data dir>/lean-herdr/opencode` -- resolved, never created here."""
    return lean_ctx_data_dir() / "lean-herdr" / "opencode"


def ensure_files_dir() -> Path:
    """`files_dir()`, created if absent, and 0700 either way."""
    path = files_dir()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def config_path(role: str) -> Path:
    """The generated `OPENCODE_CONFIG` of a role. Absent until provider choice writes it."""
    return files_dir() / f"{role}.json"


def secret_path(agent: str) -> Path:
    """The password file of one pane, named after the agent in it."""
    return files_dir() / f"{agent}.secret"


def session_path(agent: str) -> Path:
    """The session id of the agent's running or last order, 0600."""
    return files_dir() / f"{agent}.session"


def free_port() -> int:
    """A port nobody listens on this moment: the kernel's pick, released again.

    Someone may take it before the server does; `start` then finds a silent
    server and tries once more on a new port.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((HOST, 0))
        return int(probe.getsockname()[1])


def serve_line(port: int) -> str:
    """The pane's server, typed into its shell: a background job that prints nothing.

    It inherits the pane's environment -- `OPENCODE_CONFIG`, the profile, the
    role, the agent's name, `PATH` and the password -- and hands it on to
    lean-ctx and the tools, which run inside the server, not in the TUI.
    """
    return f"opencode serve --hostname {HOST} --port {port} > /dev/null 2>&1 &"


def model_ref(model: str) -> dict[str, str] | None:
    """`provider/model[#variant]` as the API's model object; None for the server's default.

    Split at the FIRST slash: `openrouter/xiaomi/mimo-v2.6-pro` is provider `openrouter`,
    model `xiaomi/mimo-v2.6-pro`. Empty or without a slash -- an orchestrator whose config
    leaves `model` empty -- the session takes the server's default model.
    """
    base, _, variant = model.strip().partition("#")
    provider, _, slug = base.partition("/")
    if not provider or not slug:
        return None
    ref = {"providerID": provider, "id": slug}
    if variant:
        ref["variant"] = variant
    return ref


@dataclass(frozen=True)
class Launch:
    """What one start needs beyond the agent's own arguments.

    `env` goes to `pane_split` only, never to `create_workspace`; `setup` is
    typed into the pane's shell after the split and before the server.
    `port == 0` means no server of ours: a claude pane, or a password file
    that could not be written.
    """

    env: dict[str, str]
    setup: str
    port: int
    secret: str


#: The launch of a pane that gets no server of ours -- a claude pane.
NO_SERVER = Launch(env={}, setup="", port=0, secret="")


def _write_private(path: Path, text: str) -> None:
    """Replace `path` whole. `mkstemp` creates 0600, so no reader ever sees another mode."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def prepare(agent: str, config: Path) -> Launch:
    """A new password in `<agent>.secret`, a free port, and the lines that carry them.

    Never raises: when the file cannot be written the launch has `port == 0`,
    and `start` answers `opencode_no_server` for it without starting anything --
    without a server the TUI can pick neither agent nor model. The config path
    travels either way.
    """
    env = {CONFIG_ENV: str(config)}
    try:
        ensure_files_dir()
        secret = secrets.token_urlsafe(SECRET_BYTES)
        path = secret_path(agent)
        _write_private(path, secret)
        port = free_port()
    except OSError, RuntimeError:
        # RuntimeError: `Path.home()` inside `lean_ctx_data_dir()` without a HOME.
        return Launch(env=env, setup="", port=0, secret="")
    return Launch(
        env=env,
        setup=f'export {PASSWORD_ENV}="$(cat {shlex.quote(str(path))})"',
        port=port,
        secret=secret,
    )


def _ok(status: int) -> bool:
    return 200 <= status < 300


class Server:
    """One pane's server: Basic auth as `opencode`, `timeout_s` per call, never raises.

    Every failure -- a refused connection, a 401 from a server that is not
    ours, a timeout, a body that is no JSON -- is `False` or `None`, and the
    caller takes the path without a server. `session` is the session
    `messages()` reads.
    """

    def __init__(
        self,
        port: int,
        secret: str,
        *,
        session: str | None = None,
        timeout_s: float = CALL_TIMEOUT_S,
    ) -> None:
        self.port = port
        self.secret = secret
        self.session = session
        self.timeout_s = timeout_s
        token = base64.b64encode(f"{USER}:{secret}".encode()).decode("ascii")
        self._auth = f"Basic {token}"

    @property
    def url(self) -> str:
        """What the TUI gets behind `--server`."""
        return f"http://{HOST}:{self.port}"

    def _call(
        self, method: str, path: str, body: Any = None, *, timeout_s: float | None = None
    ) -> tuple[int, Any]:
        """(status, parsed body); (0, None) when no answer came."""
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(f"{self.url}{path}", data=data, method=method)
        request.add_header("Authorization", self._auth)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        timeout = self.timeout_s if timeout_s is None else timeout_s
        try:
            with _opener().open(request, timeout=timeout) as response:
                status, raw = response.status, response.read()
        except OSError, ValueError, http.client.HTTPException:
            # OSError covers a refused connection, a timeout and HTTPError (a
            # non-2xx status, a 401 included).
            return 0, None
        try:
            return status, (json.loads(raw) if raw.strip() else None)
        except ValueError:
            return status, None

    def _data(self, method: str, path: str) -> Any:
        """The `data` of a 2xx JSON answer, or None."""
        status, body = self._call(method, path)
        return body.get("data") if _ok(status) and isinstance(body, dict) else None

    def info(self) -> dict[str, Any] | None:
        """`GET /api/info`: `version`, `pid`, `urls`, `paths` -- or None."""
        status, body = self._call("GET", "/api/info")
        return body if _ok(status) and isinstance(body, dict) else None

    def health(self) -> bool:
        """The server answers `/api/info` -- with our password."""
        return self.info() is not None

    def create_session(
        self,
        *,
        agent: str,
        model: Mapping[str, str] | None,
        directory: str | Path,
        timeout_s: float = SESSION_TIMEOUT_S,
    ) -> str | None:
        """`POST /api/session` with agent, model and directory: the new session's id, or None.

        `model` None leaves the key out, and the server takes its default model.
        """
        body: dict[str, Any] = {"agent": agent, "location": {"directory": str(directory)}}
        if model is not None:
            body["model"] = dict(model)
        status, answer = self._call("POST", "/api/session", body, timeout_s=timeout_s)
        data = answer.get("data") if isinstance(answer, dict) else None
        session = data.get("id") if isinstance(data, dict) else None
        return session if _ok(status) and isinstance(session, str) and session else None

    def active(self) -> list[str] | None:
        """`GET /api/session/active`: the ids of the sessions running in this server, or None.

        Only this process's sessions, never those of other servers sharing
        `opencode.db`. The v2 OpenAPI types `data` as an object: its keys are
        taken for the ids, unless a value carries an `id` of its own. Read
        defensively, a list of ids or of sessions with an `id` counts too
        (measured: provider-choice spec, §10 item 9).
        """
        data = self._data("GET", "/api/session/active")
        if isinstance(data, dict):
            found: list[Any] = [
                value["id"] if isinstance(value, dict) and "id" in value else key
                for key, value in data.items()
            ]
        elif isinstance(data, list):
            found = [item.get("id") if isinstance(item, dict) else item for item in data]
        else:
            return None
        return [session for session in found if isinstance(session, str) and session]

    def messages(self) -> list[dict[str, Any]] | None:
        """`GET /api/session/<session>/message`: its `data`, the list `export.find_entry_error` reads."""
        if not self.session:
            return None
        quoted = urllib.parse.quote(self.session, safe="")
        data = self._data("GET", f"/api/session/{quoted}/message")
        return [m for m in data if isinstance(m, dict)] if isinstance(data, list) else None

    def reload(self) -> bool:
        """`POST /api/location/reload`: the server rebuilds its locations, the TUI stays."""
        status, _body = self._call("POST", "/api/location/reload")
        return _ok(status)


def verify(
    port: int,
    secret: str,
    timeout_s: float,
    *,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.monotonic,
) -> bool:
    """Ask `GET /api/info` until it answers, at most `timeout_s` from now.

    At least once, even with no budget left: one question costs milliseconds.
    """
    server = Server(port, secret, timeout_s=VERIFY_CALL_TIMEOUT_S)
    deadline = now() + timeout_s
    while not server.health():
        if now() >= deadline:
            return False
        sleep(VERIFY_INTERVAL_S)
    return True


def _read(path: Callable[[], Path]) -> str | None:
    """The stripped text behind `path()`, or None.

    `path` is resolved inside the guard: without a HOME, `lean_ctx_data_dir()`
    raises RuntimeError -- a file that cannot be found, not a reason to raise
    out of a fallback path.
    """
    try:
        return path().read_text(encoding="utf-8").strip() or None
    except OSError, ValueError, RuntimeError:
        return None


def _remember(agent: str, session: str) -> bool:
    """`session` into `<agent>.session`, whole and 0600. False when the file refuses."""
    try:
        ensure_files_dir()
        _write_private(session_path(agent), session)
    except OSError, RuntimeError:
        return False
    return True


def _foreground(info: Mapping[str, Any]) -> list[dict[str, Any]]:
    """`.result.process_info.foreground_processes` of `herdr pane process-info`, or []."""
    node: Any = info
    for key in ("result", "process_info", "foreground_processes"):
        node = node.get(key) if isinstance(node, dict) else None
    return [p for p in node if isinstance(p, dict)] if isinstance(node, list) else []


def _local_port(url: Any) -> int | None:
    """The port of `http://127.0.0.1:<port>`; None for any other URL."""
    if not isinstance(url, str):
        return None
    parts = urllib.parse.urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return None
    return port if parts.scheme == "http" and parts.hostname == HOST and port else None


def _port_in(argv: Any) -> int | None:
    """The port of `--server http://127.0.0.1:<port>` (or `--server=...`) in one argv.

    Our host and plain http only: a TUI attached anywhere else -- the shared
    background service included -- is no server of this pane.
    """
    if not isinstance(argv, list):
        return None
    urls = [after for flag, after in itertools.pairwise(argv) if flag == "--server"]
    urls += [a.partition("=")[2] for a in argv if isinstance(a, str) and a.startswith("--server=")]
    return next((port for port in map(_local_port, urls) if port), None)


def server_for(herdr: Herdr, agent: str, entry: Mapping[str, Any] | None = None) -> Server | None:
    """The server of `agent`'s pane, or None.

    The pane out of `entry` -- the `agent list` entry the caller already holds
    -- or out of one `agent list` of our own; the port out of the TUI's
    `--server` in that pane's foreground argv; the password out of
    `<agent>.secret`; the session out of `<agent>.session`, if there is one.
    Never out of `--session` in the argv: that names the first session only,
    and after a typed `/clear` it is stale. A server that is not ours answers
    401, and every method then says False or None.
    """
    if entry is None:
        entry = next((a for a in herdr.agent_list() if a.get("name") == agent), None)
    pane = str((entry or {}).get("pane_id") or "")
    if not pane:
        return None
    ports = [_port_in(p.get("argv")) for p in _foreground(herdr.pane_process_info(pane))]
    port = next((p for p in ports if p), None)
    secret = _read(lambda: secret_path(agent)) if port else None
    if port is None or secret is None:
        return None
    return Server(port, secret, session=_read(lambda: session_path(agent)))


def capture_session(herdr: Herdr, name: str, entry: Mapping[str, Any] | None = None) -> str | None:
    """The one session running in `name`'s server, written to `<name>.session` -- or None.

    The server belongs to this pane alone and `active` names only its own
    sessions, so a single running one is the order's. None, two, or no server
    at all capture nothing, and the file stays as it was.
    """
    server = server_for(herdr, name, entry)
    running = server.active() if server is not None else None
    if not running or len(running) != 1:
        return None
    return running[0] if _remember(name, running[0]) else None


def find_session(
    role: str, directory: str | Path, since: float, *, db_path: Path | None = None
) -> str | None:
    """The newest session in `opencode.db` of agent `role` in `directory` since `since`.

    opencode 2.0 writes its sessions to `session_v2`; `session` holds only what
    1.x left. `since` is in epoch seconds, `time_created` in milliseconds. Read-only,
    without `immutable`: the session looked for was written a moment ago, and
    may still sit in the WAL. None for a store that is missing, locked or of
    another shape. A fallback for `last_error` only -- an order that failed
    before any round saw it run -- never a binding.
    """
    path = Path(db_path) if db_path is not None else OPENCODE_DB
    try:
        con = sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return None
    try:
        row = con.execute(
            "SELECT id FROM session_v2 WHERE agent = ? AND directory = ? AND time_created >= ?"
            " ORDER BY time_created DESC LIMIT 1",
            (role, str(directory), since * 1000),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    return str(row[0]) if row and row[0] else None


def clear(herdr: Herdr, kind: str, name: str) -> None:
    """Reset between two orders: `/clear` typed, without `--wait` (H4).

    opencode 2.0 cannot be steered from outside the TUI, and after `/clear` no
    session exists until the next prompt -- so the key stays the way. For
    opencode the session file goes first: the last order's session has had its
    turn, and a file left lying would lead `last_error` into the wrong order.
    `capture_session` finds the next one.
    """
    if kind == "opencode":
        with contextlib.suppress(OSError, RuntimeError):
            session_path(name).unlink(missing_ok=True)
    herdr.agent_prompt(name, "/clear", wait=False)


def last_error(
    herdr: Herdr,
    kind: str,
    name: str,
    listing: list[dict[str, Any]],
    root: Path,
    *,
    role: str,
    rang_at: float,
) -> str | None:
    """The error of the agent's order: from its server, else from the session store.

    claude as before: the session out of `listing`, the caller's `agent list`.
    opencode: the session out of `<name>.session`, else the newest of `role`
    in the worker's directory `root` since the bell rang at `rang_at` -- an
    order that failed before any round saw it run. Its messages come from the
    pane's server; without one that answers -- a crashed worker has none left,
    and that is exactly when this is asked -- from `opencode.db`.
    """
    if kind != "opencode":
        return session_error(kind, session_id_from_agent_list(listing, name), root)
    session = _read(lambda: session_path(name)) or find_session(role, root, rang_at)
    if session is None:
        return None
    entry = next((a for a in listing if a.get("name") == name), None)
    server = server_for(herdr, name, entry)
    history = None
    if server is not None:
        history = Server(server.port, server.secret, session=session).messages()
    if history is not None:
        return find_entry_error(history)
    return session_error("opencode", session, root)


def _first_session(
    herdr: Herdr,
    pane: str,
    port: int,
    secret: str,
    *,
    role: str,
    model: str,
    cwd: str | Path,
    budget_s: float,
    keystroke: bool,
    sleep: Callable[[float], None],
    now: Callable[[], float],
) -> tuple[str | None, str]:
    """One server and its first session: (session id, "") or (None, the error's name)."""
    if not herdr.pane_run(pane, serve_line(port)):
        return None, "pane_run_failed"
    typed = now()
    if not verify(port, secret, budget_s, sleep=sleep, now=now):
        return None, NO_SERVER_ERROR
    deadline = SESSION_TIMEOUT_S
    if keystroke:
        # Herdr's handler process: what is left of the one budget, and no less than a call.
        left = budget_s - (now() - typed)
        deadline = min(SESSION_TIMEOUT_S, max(left, VERIFY_CALL_TIMEOUT_S))
    session = Server(port, secret).create_session(
        agent=role, model=model_ref(model), directory=cwd, timeout_s=deadline
    )
    return (session, "") if session else (None, NO_SESSION_ERROR)


def start(
    herdr: Herdr,
    name: str,
    launch: Launch,
    *,
    pane: str,
    agent_args: Sequence[str],
    role: str,
    model: str,
    cwd: str | Path,
    retry: bool,
    verify_timeout_s: float,
    **start_kwargs: Any,
) -> dict[str, Any]:
    """The one start of every pane: for opencode its server, the first session, then the TUI.

    `start_kwargs` are `herdr.start_agent`'s own (`kind`, the budgets,
    `blocked`, `sleep`, `now`); claude goes straight there, as before.

    opencode: `serve_line` typed into the pane, `verify` up to
    `verify_timeout_s` after the typing, then the first session with the
    role's agent, its model and the directory `cwd`. Here the server loads the
    project and its plugin -- the bootstrap that hung on a project's first
    start under 1.x. A silent server, or a session it would not create, gets
    one more attempt with `retry`: KILL_JOB_LINE ends this server -- an aborted
    bootstrap warms the project, as it did in 1.x -- and a new one starts on a
    new port. The TUI is not running yet, so no `free_pane`. A second failure,
    or the first without `retry` (the keystroke, whose first session gets only
    what is left of `verify_timeout_s`), is `opencode_no_server` or
    `opencode_no_session`. Then `<name>.session`, and `start_agent` with
    `--server <url> --session <id>` behind `agent_args`: its answers come back
    untouched, a start that worked with `session` beside them.
    """
    if start_kwargs.get("kind") != "opencode":
        return start_agent(herdr, name, pane=pane, agent_args=agent_args, **start_kwargs)
    if not launch.port:
        return {"ok": False, "error": NO_SERVER_ERROR}
    attempt = functools.partial(
        _first_session,
        herdr,
        pane,
        secret=launch.secret,
        role=role,
        model=model,
        cwd=cwd,
        budget_s=verify_timeout_s,
        keystroke=not retry,
        sleep=start_kwargs.get("sleep", time.sleep),
        now=start_kwargs.get("now", time.monotonic),
    )
    port = launch.port
    session, error = attempt(port)
    if session is None and retry and error != "pane_run_failed":
        herdr.pane_run(pane, KILL_JOB_LINE)
        try:
            port = free_port()
        except OSError:
            return {"ok": False, "error": error}
        session, error = attempt(port)
    if session is None:
        return {"ok": False, "error": error}
    _remember(name, session)
    server_args = ["--server", Server(port, launch.secret).url, "--session", session]
    started = start_agent(
        herdr, name, pane=pane, agent_args=[*agent_args, *server_args], **start_kwargs
    )
    return {**started, "session": session} if started["ok"] else started
