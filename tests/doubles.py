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
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any, NoReturn, cast

from lean_herdr.settings import SETTINGS_PATH, claude_settings_path, role_prompt_path
from lean_herdr.workers.layout import LABELS, MIDDLE, ORCH_LABEL, RIGHT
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


def write_vault(monkeypatch: Any, base: Path, text: str | None) -> Path:
    """A machine file under `base` that names a vault, and the vault's config.toml.

    `text=None` leaves the vault's file out. Returns where that file belongs.
    """
    vault = base / "vault"
    target = vault / SETTINGS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    if text is not None:
        target.write_text(text, encoding="utf-8")
    machine = base / "machine" / "config.toml"
    machine.parent.mkdir(parents=True, exist_ok=True)
    machine.write_text(f'vault = "{vault}"\n', encoding="utf-8")
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: machine)
    return target


@dataclass
class Completed:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True)
class _Leaf:
    pane: str


@dataclass(frozen=True)
class _Split:
    direction: str
    ratio: float
    first: _Leaf | _Split
    second: _Leaf | _Split


_Node = _Leaf | _Split

#: pane -> (x, y, width, height)
Rect = tuple[int, int, int, int]

#: What herdr answers for a pane it does not know: exit 1, nothing on stdout.
UNKNOWN_PANE = Completed(returncode=1, stderr="pane_not_found")


def _keep(size: int, ratio: float) -> int:
    """The cells the split pane keeps, rounded half up: 0.5 of 323 keeps 162, 0.6 of 162
    keeps 97, 0.5 of 81 keeps 41 (spec A, M2 and M4)."""
    return int(size * ratio + 0.5)


def _swapped(node: _Node, pane: str, new: _Node | None) -> _Node | None:
    """`node` with the leaf of `pane` replaced by `new`; None removes it, and its sibling
    takes the parent's place -- a closed pane's space goes to its neighbour."""
    if isinstance(node, _Leaf):
        return new if node.pane == pane else node
    first = _swapped(node.first, pane, new)
    second = _swapped(node.second, pane, new)
    if first is None:
        return second
    if second is None:
        return first
    return _Split(node.direction, node.ratio, first, second)


def _renamed(node: _Node, names: dict[str, str]) -> _Node:
    if isinstance(node, _Leaf):
        return _Leaf(names.get(node.pane, node.pane))
    return _Split(
        node.direction, node.ratio, _renamed(node.first, names), _renamed(node.second, names)
    )


def _rects(node: _Node, x: int, y: int, width: int, height: int, out: dict[str, Rect]) -> None:
    if isinstance(node, _Leaf):
        out[node.pane] = (x, y, width, height)
        return
    if node.direction == "right":
        keep = _keep(width, node.ratio)
        _rects(node.first, x, y, keep, height, out)
        _rects(node.second, x + keep, y, width - keep, height, out)
    else:
        keep = _keep(height, node.ratio)
        _rects(node.first, x, y, width, keep, out)
        _rects(node.second, x, y + keep, width, height - keep, out)


def _flag(args: list[str], name: str) -> str | None:
    """The value after `name` in `args`, None when it is not there."""
    return args[args.index(name) + 1] if name in args[:-1] else None


@dataclass
class FakeLayout:
    """herdr's panes as one split tree per tab: a layout test checks geometry, not argv.

    Hung into a FakeProc (`FakeProc(layout=...)`) it answers `pane layout | list | split |
    close | swap | rename | focus`, `workspace list | create` and -- with `agents` set --
    `agent list | focus`; `FakeProc.replies` still win over it. The geometry is herdr 0.9.1's as measured
    (spec A 7): `--ratio` is the share the split pane keeps, rounded half up; a closed
    pane's space goes to its sibling; a swap trades places, and each pane keeps its id,
    cwd and env. Ids count up across workspaces and panes: `w1`, `w1:p2`, `w1:p3`, ...
    """

    width: int = 323
    height: int = 81
    #: What `agent list` answers; None leaves it to FakeProc.
    agents: list[dict[str, Any]] | None = None
    #: tab id -> (workspace id, the tab's split tree)
    tabs: dict[str, tuple[str, _Node]] = field(default_factory=dict)
    #: pane id -> workspace_id, tab_id, label, cwd, env
    panes: dict[str, dict[str, Any]] = field(default_factory=dict)
    counter: int = 0
    #: The one pane of the session `pane list` marks. A swap in its tab moves it to the source.
    focused: str | None = None

    def _new_pane(self, workspace: str, tab: str, cwd: str, env: dict[str, str]) -> str:
        self.counter += 1
        pane = f"{workspace}:p{self.counter}"
        self.panes[pane] = {
            "workspace_id": workspace,
            "tab_id": tab,
            "label": "",
            "cwd": cwd,
            "env": env,
        }
        return pane

    def add_workspace(self, cwd: str) -> tuple[str, str]:
        """A workspace as `workspace create` makes it: one tab, one pane -- (workspace, pane)."""
        self.counter += 1
        workspace = f"w{self.counter}"
        return workspace, self.add_tab(workspace, cwd)

    def add_tab(self, workspace: str, cwd: str) -> str:
        """One more tab in `workspace`, holding one pane -- that pane."""
        count = sum(1 for owner, _tree in self.tabs.values() if owner == workspace)
        tab = f"{workspace}:t{count + 1}"
        pane = self._new_pane(workspace, tab, cwd, {})
        self.tabs[tab] = (workspace, _Leaf(pane))
        return pane

    def three_columns(self, cwd: str) -> tuple[str, str, str, str]:
        """Spec A 2.2's skeleton, built the way `build_skeleton` builds it, no agent in it:
        (workspace, orch slot, middle placeholder, right placeholder) -- in a fresh
        FakeLayout `w1`, `w1:p4`, `w1:p2`, `w1:p3`, 97 / 65 / 161 columns wide."""
        workspace, root = self.add_workspace(cwd)
        right = self.split(root, "right", 0.5, cwd, {})
        orch = self.split(root, "right", 0.6, cwd, {})
        assert right is not None and orch is not None
        self.swap(orch, root)
        self.rename(orch, ORCH_LABEL)
        self.rename(root, LABELS[MIDDLE])
        self.rename(right, LABELS[RIGHT])
        return workspace, orch, root, right

    def split(
        self, pane: str, direction: str, ratio: float, cwd: str, env: dict[str, str]
    ) -> str | None:
        info = self.panes.get(pane)
        if info is None:
            return None
        new = self._new_pane(info["workspace_id"], info["tab_id"], cwd, env)
        workspace, tree = self.tabs[info["tab_id"]]
        grown = _swapped(tree, pane, _Split(direction, ratio, _Leaf(pane), _Leaf(new)))
        assert grown is not None
        self.tabs[info["tab_id"]] = (workspace, grown)
        return new

    def close(self, pane: str) -> bool:
        info = self.panes.pop(pane, None)
        if info is None:
            return False
        workspace, tree = self.tabs[info["tab_id"]]
        rest = _swapped(tree, pane, None)
        if rest is None:
            del self.tabs[info["tab_id"]]
        else:
            self.tabs[info["tab_id"]] = (workspace, rest)
            if self.focused == pane:
                self.focused = next(
                    p for p, i in self.panes.items() if i["tab_id"] == info["tab_id"]
                )
        return True

    def swap(self, source: str, target: str) -> bool:
        first, second = self.panes.get(source), self.panes.get(target)
        if first is None or second is None or first["tab_id"] != second["tab_id"]:
            return False
        workspace, tree = self.tabs[first["tab_id"]]
        self.tabs[first["tab_id"]] = (workspace, _renamed(tree, {source: target, target: source}))
        if self.focused is not None and self.panes[self.focused]["tab_id"] == first["tab_id"]:
            self.focused = source
        return True

    def focus(self, pane: str | None) -> bool:
        if pane not in self.panes:
            return False
        self.focused = pane
        return True

    def neighbour(self, pane: str, direction: str) -> str | None:
        """The pane across the edge of `pane` in this direction, at its upper left corner."""
        rects = self.rects_of(pane)
        x, y, w, h = rects[pane]
        across = {"left": (x - 1, y), "right": (x + w, y), "up": (x, y - 1), "down": (x, y + h)}
        cx, cy = across[direction]
        hit = (p for p, (a, b, c, d) in rects.items() if a <= cx < a + c and b <= cy < b + d)
        return next(hit, None)

    def rename(self, pane: str, label: str) -> bool:
        if pane not in self.panes:
            return False
        self.panes[pane]["label"] = label
        return True

    def rects_of(self, pane: str) -> dict[str, Rect]:
        """pane -> (x, y, width, height) for every pane in the tab of `pane`."""
        out: dict[str, Rect] = {}
        _rects(self.tabs[self.panes[pane]["tab_id"]][1], 0, 0, self.width, self.height, out)
        return out

    def handle(self, args: list[str]) -> Any:
        """The reply to `herdr <args>`, or None when this is none of the commands above."""
        verb = tuple(args[:2])
        if verb == ("agent", "list"):
            return None if self.agents is None else {"result": {"agents": list(self.agents)}}
        if verb == ("workspace", "list"):
            owners = sorted({owner for owner, _tree in self.tabs.values()})
            return {
                "result": {"workspaces": [{"workspace_id": w, "worktree": None} for w in owners]}
            }
        if verb == ("workspace", "create"):
            workspace, _pane = self.add_workspace(_flag(args, "--cwd") or "")
            return {"result": {"workspace": {"workspace_id": workspace}}}
        if verb == ("pane", "list"):
            owner = _flag(args, "--workspace")
            panes = [
                {
                    "pane_id": pane,
                    "workspace_id": info["workspace_id"],
                    "tab_id": info["tab_id"],
                    "label": info["label"] or None,
                    "cwd": info["cwd"],
                    "focused": pane == self.focused,
                }
                for pane, info in self.panes.items()
                if owner in (None, info["workspace_id"])
            ]
            return {"result": {"panes": panes}}
        if verb == ("pane", "layout"):
            return self._layout(_flag(args, "--pane") or "")
        if verb == ("pane", "split"):
            env = dict(pair.split("=", 1) for flag, pair in pairwise(args) if flag == "--env")
            new = self.split(
                _flag(args, "--pane") or "",
                _flag(args, "--direction") or "right",
                float(_flag(args, "--ratio") or 0.5),
                _flag(args, "--cwd") or "",
                env,
            )
            return UNKNOWN_PANE if new is None else {"result": {"pane": {"pane_id": new}}}
        if verb == ("pane", "close"):
            done = self.close(args[2])
        elif verb == ("pane", "swap"):
            done = self.swap(_flag(args, "--source-pane") or "", _flag(args, "--target-pane") or "")
        elif verb == ("pane", "rename"):
            done = self.rename(args[2], " ".join(args[3:]))
        elif verb == ("pane", "focus"):
            source, direction = _flag(args, "--pane") or "", _flag(args, "--direction") or ""
            done = source in self.panes and self.focus(self.neighbour(source, direction))
        elif verb == ("agent", "focus") and self.agents is not None:
            hosts = {a.get("pane_id") for a in self.agents}
            done = args[2] in hosts and self.focus(args[2])
        else:
            return None
        return {"result": {"type": "ok"}} if done else UNKNOWN_PANE

    def _layout(self, pane: str) -> Any:
        info = self.panes.get(pane)
        if info is None:
            return UNKNOWN_PANE
        rects = [
            {"pane_id": p, "focused": p == pane, "rect": {"x": x, "y": y, "width": w, "height": h}}
            for p, (x, y, w, h) in self.rects_of(pane).items()
        ]
        snapshot = {
            "workspace_id": info["workspace_id"],
            "tab_id": info["tab_id"],
            "zoomed": False,
            "area": {"x": 0, "y": 0, "width": self.width, "height": self.height},
            "focused_pane_id": pane,
            "panes": rects,
            "splits": [],
        }
        return {"result": {"type": "pane_layout", "layout": snapshot}}


#: `orch` as `run_layout` has it running: the left pane of w1.
RUN_ORCH = {"name": "orch", "workspace_id": "w1", "pane_id": "w1:p4"}


def run_layout(root: str) -> FakeLayout:
    """The run's workspace a build lands in: `three_columns(root)` with `orch` running in
    its left pane (RUN_ORCH). w1:p2 is the middle placeholder, w1:p3 the right one, and
    the next pane a split makes is w1:p6 -- the pane the dispatch tests have always seen."""
    fake = FakeLayout(agents=[dict(RUN_ORCH)])
    fake.three_columns(root)
    fake.counter += 1
    return fake


@dataclass
class FakeProc:
    """Replaces subprocess.run. `replies` maps an argument prefix to a reply.

    Two reply shapes, because there are two CLIs: Herdr prints JSON, `lean-ctx
    call` plain text. A **str** therefore reaches stdout verbatim, anything
    else through json.dumps -- otherwise an error line such as
    `error: -32602: ...` could not be faked, because json.dumps would wrap it
    in quotes. A reply that already is a `Completed` passes through untouched,
    so an exit code and stderr can be faked too. A `layout` answers what
    `replies` does not name of herdr's layout commands (FakeLayout).
    """

    replies: dict[tuple[str, ...], Any] = field(default_factory=dict)
    calls: list[list[str]] = field(default_factory=list)
    raises: Exception | None = None
    default: Any = field(default_factory=dict)
    layout: FakeLayout | None = None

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
        if self.layout is not None:
            answer = self.layout.handle(cmd[1:])
            if answer is not None:
                return self._completed(answer)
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
def serve(stub: StubServer | None = None) -> Generator[StubServer]:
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
