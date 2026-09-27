"""Recording test doubles for subprocess-driven CLIs.

Shape taken from lean-ctx/integrations/hermes-lean-ctx (FakeGateway,
Apache-2.0): the double records what was called and answers from a table.
No network, no real binary.
"""

from __future__ import annotations

import base64
import http.server
import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn, cast

from lean_herdr.settings import claude_settings_path, role_prompt_path
from lean_herdr.workspace.templating import DEFAULT_VALUES, render


def write_opencode_config(root: Path) -> Path:
    """Put an `opencode.jsonc` at `root` -- the shipped template, verbatim.

    `start_orchestrator` refuses before it touches the server when opencode
    could not resolve `--agent orchestrator` here, and every core test
    drives it with a throwaway root that carries no project files at all.

    The TEMPLATE is rendered, as `init` renders it, rather than a minimal literal written on
    purpose: it is exactly what `workspace init` puts there, so a template
    that ever stopped naming the orchestrator turns these tests red instead
    of leaving them green over a config the tool itself cannot use.
    """
    path = root / "opencode.jsonc"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(render("opencode.jsonc", DEFAULT_VALUES))
    return path


def write_role_fixture(root: Path, *roles: str) -> None:
    """Everything `dispatch` checks before it splits a pane, for these roles and both kinds.

    The prompt under `.lean-ctx/lean-herdr/roles/`, an empty claude settings file, and
    `opencode.jsonc` from the shipped template -- which names the orchestrator, the
    builder and the reviewer, and no other role.
    """
    for role in roles:
        prompt = role_prompt_path(root, role)
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text(f"# Role: {role}\n", encoding="utf-8")
        claude = claude_settings_path(root, role)
        claude.parent.mkdir(parents=True, exist_ok=True)
        claude.write_text("{}\n", encoding="utf-8")
    write_opencode_config(root)


@dataclass
class Completed:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


@dataclass
class FakeProc:
    """Replaces subprocess.run. `replies` maps an argument prefix to a reply.

    Two reply shapes, because there are two CLIs: Herdr prints JSON, `lean-ctx
    call` plain text. A **str** therefore reaches stdout verbatim, anything
    else through json.dumps -- otherwise an error line such as
    `error: -32602: ...` could not be faked, because json.dumps would wrap it
    in quotes. A reply that already is a `Completed` passes through untouched,
    so an exit code and stderr can be faked too.
    """

    replies: dict[tuple[str, ...], Any] = field(default_factory=dict)
    calls: list[list[str]] = field(default_factory=list)
    raises: Exception | None = None
    default: Any = field(default_factory=dict)

    @staticmethod
    def _stdout(reply: Any) -> str:
        return reply if isinstance(reply, str) else json.dumps(reply)

    @classmethod
    def _completed(cls, reply: Any) -> Completed:
        return reply if isinstance(reply, Completed) else Completed(stdout=cls._stdout(reply))

    def __call__(self, cmd: list[str], **kwargs: Any) -> Completed:
        self.calls.append(list(cmd))
        if self.raises is not None:
            raise self.raises
        for prefix, reply in self.replies.items():
            if tuple(cmd[1 : 1 + len(prefix)]) == prefix:
                return self._completed(reply)
        return self._completed(self.default)

    def called_with(self, *tokens: str) -> bool:
        """Was there a call containing all tokens in this order?"""
        for call in self.calls:
            rest = list(call)
            for token in tokens:
                if token in rest:
                    rest = rest[rest.index(token) + 1 :]
                else:
                    break
            else:
                return True
        return False

    def flat(self) -> str:
        return " | ".join(" ".join(c) for c in self.calls)


@dataclass
class Clock:
    """A monotonic clock the test moves itself.

    `agent_start` and `start_agent` tell a refusal from a hang by
    DURATION, and a test that really slept those seconds is a test
    nobody runs. Hand `now=clock.now` and `sleep=clock.sleep` in and the
    seconds pass without any passing.
    """

    t: float = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


@dataclass
class ScriptedProc(FakeProc):
    """FakeProc that also spends TIME and answers a SEQUENCE per prefix.

    Each `script` entry maps an argument prefix to `(cost_s, [reply, ...])`:
    the replies are handed out one per matching call, the last one
    repeating -- the same rule test_herdr.StartProc uses for its exit
    codes. A reply that is already a `Completed` is passed through
    untouched, so a script can express an EXIT CODE too; anything else
    goes through FakeProc's two stdout shapes. A prefix the script does
    not name falls through to FakeProc.
    """

    clock: Clock | None = None
    script: dict[tuple[str, ...], tuple[float, list[Any]]] = field(default_factory=dict)

    def __call__(self, cmd: list[str], **kwargs: Any) -> Completed:
        for prefix, (cost, replies) in self.script.items():
            if tuple(cmd[1 : 1 + len(prefix)]) != prefix:
                continue
            seen = sum(1 for c in self.calls if tuple(c[1 : 1 + len(prefix)]) == prefix)
            self.calls.append(list(cmd))
            if self.clock is not None:
                self.clock.t += cost
            return self._completed(replies[min(seen, len(replies) - 1)])
        return super().__call__(cmd, **kwargs)


def undecodable(_cmd: list[str], **_kwargs: Any) -> NoReturn:
    """A runner that decodes strictly and meets a byte no codec takes."""
    raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")


def which_stub(available: bool) -> Callable[[str], str | None]:
    return lambda _binary: "/usr/bin/fake" if available else None


def agent_started(name: str, pane: str, kind: str = "opencode") -> dict[str, Any]:
    """What `herdr agent start` answers when it WORKS -- the 0.8.2 shape.

    Every fixture owes this one. FakeProc's empty default is exactly what a
    refusal (`agent_pane_busy`, exit 1, nothing on stdout) leaves behind, and
    that is now how the callers tell a started agent from one that never was.
    A fixture without this entry therefore no longer exercises the success
    path -- which is precisely how the bug survived: not one test ever stubbed
    ("agent", "start").

    `kind` fills the `agent` field: in AgentInfo that name carries the runtime
    (`opencode`, `claude`), not the agent's own name, which is `name`.
    """
    return {
        "id": "cli:agent:start",
        "result": {
            "type": "agent_started",
            "agent": {
                "agent": kind,
                "name": name,
                "pane_id": pane,
                "agent_status": "idle",
                "interactive_ready": True,
            },
        },
    }


#: The id a StubServer hands out for `POST /api/session` unless a test says otherwise.
STUB_SESSION = "ses_stub_first"

#: What one route of a StubServer answers: (HTTP status, JSON body or None).
Answer = tuple[int, Any]


class StubServer(http.server.ThreadingHTTPServer):
    """opencode 2.0's server as `opencode.Server` sees it -- on 127.0.0.1, in a thread of the test.

    Basic auth as `opencode`: with `secret` only that password passes; without one
    any password does, because a start draws its own. `routes` maps (method, path)
    to (status, JSON body) and starts out with what a healthy server answers; a
    LIST answers one entry per request, the last one repeating. `seen` records
    (method, path, password, JSON body) of every request; `delay_s` holds every
    answer back. Run it with `serve`.
    """

    daemon_threads = True

    def __init__(self, secret: str | None = None) -> None:
        super().__init__(("127.0.0.1", 0), _StubHandler)
        self.secret = secret
        self.routes: dict[tuple[str, str], Answer | list[Answer]] = {
            ("GET", "/api/info"): (200, {"version": "2.0.6", "pid": 4242}),
            ("POST", "/api/session"): (200, {"data": {"id": STUB_SESSION}}),
            ("GET", "/api/session/active"): (200, {"data": {}}),
            ("POST", "/api/location/reload"): (200, {"data": True}),
        }
        self.seen: list[tuple[str, str, str | None, Any]] = []
        self.delay_s = 0.0

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    def answer(self, method: str, path: str) -> Answer:
        route = self.routes.get((method, path), (404, None))
        if isinstance(route, list):
            return route.pop(0) if len(route) > 1 else route[0]
        return route

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A client that gave up first -- a test's short timeout -- is no error here."""


class _StubHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._serve()

    def do_POST(self) -> None:
        self._serve()

    def _serve(self) -> None:
        server = cast(StubServer, self.server)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        password = _password(self.headers.get("Authorization"))
        server.seen.append((self.command, self.path, password, json.loads(raw) if raw else None))
        time.sleep(server.delay_s)
        if password is None or server.secret not in (None, password):
            status, body = 401, {"error": "unauthorized"}
        else:
            status, body = server.answer(self.command, self.path)
        payload = b"" if body is None else json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        """No access log in the test output."""


def _password(header: str | None) -> str | None:
    """The password out of `Basic <base64 of opencode:password>`, None for anything else."""
    try:
        token = base64.b64decode((header or "").removeprefix("Basic ")).decode("utf-8")
    except ValueError:
        return None
    user, _, password = token.partition(":")
    return password if user == "opencode" and password else None


@contextmanager
def serve(stub: StubServer | None = None) -> Iterator[StubServer]:
    """Run `stub` -- by default a fresh one without a password of its own -- for one with-block.

    A short poll interval: `shutdown()` waits one, and the default half second
    per test would add up across the suite.
    """
    server = stub if stub is not None else StubServer()
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def tui_argv(port: int, session: str = STUB_SESSION) -> list[str]:
    """The argv of an opencode 2.0 TUI that `opencode.start` attached to its pane's server."""
    return ["opencode", "--server", f"http://127.0.0.1:{port}", "--session", session]


def process_info(*argvs: list[str], pane: str = "w1:p6") -> dict[str, Any]:
    """`herdr pane process-info` in the shape `opencode.server_for` reads: an argv per process."""
    return {
        "result": {
            "type": "pane_process_info",
            "process_info": {
                "pane_id": pane,
                "shell_pid": 42,
                "foreground_processes": [
                    {"pid": 43 + n, "name": argv[0], "argv": argv} for n, argv in enumerate(argvs)
                ],
            },
        }
    }
