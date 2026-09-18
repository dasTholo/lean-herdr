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
import json
import os
import secrets
import shlex
import socket
import tempfile
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.orderlog import lean_ctx_data_dir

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

    Split at the FIRST slash: `openrouter/z-ai/glm-5.3` is provider `openrouter`,
    model `z-ai/glm-5.3`. Empty or without a slash -- an orchestrator whose config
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
        """`GET /api/session/<session>/message`: its `data`, the list `export.find_error` reads."""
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
