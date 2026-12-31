"""`workspace up` and the core the keystroke shares with it."""

import fcntl
import json
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

from lean_herdr.adapters import opencode
from lean_herdr.adapters.bus import BusError
from lean_herdr.adapters.herdr import FIRST_START_TIMEOUT_MS, Herdr
from lean_herdr.adapters.opencode import (
    CONFIG_ENV,
    KILL_JOB_LINE,
    PASSWORD_ENV,
    config_path,
    secret_path,
    serve_line,
)
from lean_herdr.llm.llm import GENERATE_EFFORT, PREREVIEW_EFFORT
from lean_herdr.orders.orderlog import state_dir
from lean_herdr.providers import store
from lean_herdr.settings import (
    OVERLAY_PATH,
    SETTINGS_PATH,
    ProvidersSettings,
    SettingsError,
    WorkspaceSettings,
    claude_settings_path,
    role_prompt_path,
)
from lean_herdr.workers import layout
from lean_herdr.workers.layout import LABELS, LOCK_FILE, ORCH_LABEL, RIGHT
from lean_herdr.workspace import workspace
from tests.doubles import (
    STUB_SESSION,
    Completed,
    FakeLayout,
    FakeProc,
    agent_started,
    which_stub,
    write_role_fixture,
    write_vault,
)

#: A REAL directory, not the `/repo` literal this used to be. The core now
#: stats `<root>/opencode.jsonc` before it does anything else, so a root
#: that cannot hold one would turn every test in this file into the guard's
#: message. Created at import because the herdr replies below quote it;
#: filled and removed again by `_project`.
ROOT = Path(tempfile.mkdtemp(prefix="lean-herdr-workspace-"))


@pytest.fixture(scope="module", autouse=True)
def _project():
    """Every core test runs in a project opencode could actually resolve."""
    write_role_fixture(ROOT, "orchestrator")
    yield
    shutil.rmtree(ROOT, ignore_errors=True)


def role_args(root: Path) -> list[str]:
    """What a claude orchestrator of `root` gets besides its model."""
    return [
        "--append-system-prompt-file",
        str(role_prompt_path(root, "orchestrator")),
        "--settings",
        str(claude_settings_path(root, "orchestrator")),
    ]


@pytest.fixture(autouse=True)
def _server(opencode_server):
    """Every opencode orchestrator here starts against a StubServer, never a real one."""
    return opencode_server


#: A workspace found by rule 1 -- worktree.checkout_path == root.
BY_WORKTREE = {
    "result": {
        "workspaces": [
            {
                "workspace_id": "w3",
                "worktree": {"checkout_path": str(ROOT)},
            }
        ]
    }
}

#: A workspace `workspace create --cwd` made itself: worktree is null, so
#: rule 1 cannot see it and only the pane fallback can.
WITHOUT_WORKTREE = {"result": {"workspaces": [{"workspace_id": "w3", "worktree": None}]}}

PANES = {"result": {"panes": [{"pane_id": "w3:p1", "cwd": str(ROOT), "workspace_id": "w3"}]}}
NO_AGENTS = {"result": {"agents": []}}
SPLIT = {"result": {"pane": {"pane_id": "w3:p9"}}}

#: A start that worked. Underneath every `replies`, never on top of it: an
#: unanswered ("agent", "start") falls back to FakeProc's empty default, which
#: is what a REFUSAL looks like here -- so without this every test in the file
#: would take the refusal path and none would reach the wait.
STARTED = {("agent", "start"): agent_started("orch", "w3:p9")}


def herdr_with(monkeypatch, replies, *, available=True, layout=None):
    monkeypatch.setattr("shutil.which", which_stub(available))
    proc = FakeProc(replies={**STARTED, **replies}, layout=layout)
    return Herdr(runner=proc), proc


def core(herdr, **rest):
    defaults: dict[str, Any] = {
        "root": ROOT,
        "settings": WorkspaceSettings(),
        "profile": "minimal",
        "model": "",
        "kind": "opencode",
        "workspace_id": None,
        "ready_timeout_s": 1.0,
        "waiter": lambda *a, **k: "mcp-42",
    }
    return workspace.start_orchestrator(herdr=herdr, **{**defaults, **rest})


def test_without_the_binary_there_is_no_server(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, {}, available=False)
    assert core(herdr)["error"] == "no_herdr_server"


def test_an_empty_workspace_list_reply_is_a_dead_socket(monkeypatch):
    """workspace_list() would flatten this onto []; the raw reply does not."""
    herdr, _ = herdr_with(monkeypatch, {("workspace", "list"): {}})
    assert core(herdr)["error"] == "no_herdr_server"


def test_a_running_orchestrator_starts_no_second_one(monkeypatch):
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): {"result": {"agents": [{"name": "orch", "pane_id": "w3:p2"}]}},
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    answer = core(herdr)
    assert answer["ok"] is True and answer["already_running"] is True
    assert answer["pane"] == "w3:p2"
    assert not proc.called_with("pane", "split"), proc.flat()


def test_rule_one_finds_the_workspace_by_checkout_path(monkeypatch):
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    assert core(herdr)["workspace"] == "w3"
    assert not proc.called_with("workspace", "create"), proc.flat()


def test_rule_two_finds_it_by_pane_cwd_when_the_worktree_is_null(monkeypatch):
    """The case a `worktree: null` workspace would otherwise duplicate."""
    replies = {
        ("workspace", "list"): WITHOUT_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    assert core(herdr)["workspace"] == "w3"
    assert not proc.called_with("workspace", "create"), proc.flat()


def test_neither_rule_hits_so_a_workspace_is_created(monkeypatch):
    replies = {
        ("workspace", "list"): {"result": {"workspaces": []}},
        ("workspace", "create"): {"result": {"workspace": {"workspace_id": "w9"}}},
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): {"result": {"panes": [{"pane_id": "w9:p1", "workspace_id": "w9"}]}},
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    assert core(herdr)["workspace"] == "w9"
    assert proc.called_with("workspace", "create", "--cwd", "--label", ROOT.name)
    assert proc.called_with("--env", "LEAN_CTX_TOOL_PROFILE=minimal")


def test_a_given_workspace_id_never_creates_one(monkeypatch):
    """The keystroke path: it must land where the key was pressed."""
    replies = {
        ("workspace", "list"): {"result": {"workspaces": []}},
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): {"result": {"panes": [{"pane_id": "w7:p1", "workspace_id": "w7"}]}},
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    assert core(herdr, workspace_id="w7")["workspace"] == "w7"
    assert not proc.called_with("workspace", "create"), proc.flat()


def test_a_workspace_without_a_pane_is_no_anchor_pane(monkeypatch):
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): {"result": {"panes": []}},
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    assert core(herdr)["error"] == "no_anchor_pane"


def test_a_failed_split_says_so(monkeypatch):
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): {},
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    assert core(herdr)["error"] == "pane_split_failed"


def test_up_builds_the_skeleton_and_starts_orch_left(monkeypatch):
    fake = FakeLayout()
    workspace, _root = fake.add_workspace(str(ROOT))
    herdr, proc = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and "layout" not in answer, answer
    assert answer["workspace"] == workspace
    pane = answer["pane"]
    assert fake.panes[pane]["label"] == ORCH_LABEL
    assert fake.rects_of(pane)[pane] == (0, 0, 97, 81)
    assert fake.panes[pane]["env"]["LEAN_HERDR_ROLE"] == "orchestrator"
    assert "LEAN_CTX_ROLE" not in fake.panes[pane]["env"]
    start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
    assert start[start.index("--pane") + 1] == pane


def test_a_failed_swap_still_starts_orch_and_says_degraded(monkeypatch):
    fake = FakeLayout()
    fake.add_workspace(str(ROOT))
    replies = {("agent", "list"): NO_AGENTS, ("pane", "swap"): Completed(returncode=1)}
    herdr, _ = herdr_with(monkeypatch, replies, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and answer["layout"] == "degraded", answer


def test_several_panes_without_a_slot_start_orch_beside_the_first_degraded(monkeypatch):
    fake = FakeLayout()
    _workspace, root = fake.add_workspace(str(ROOT))
    fake.split(root, "right", 0.5, str(ROOT), {})
    herdr, _ = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and answer["layout"] == "degraded", answer


def test_a_held_layout_lock_is_layout_busy_before_any_workspace_is_touched(monkeypatch):
    """The lock spans the duplicate check through the skeleton (spec A 2.5): a second `up`
    or a dispatch holding it leaves this one reading, creating and splitting nothing."""
    monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 0.0)
    herdr, proc = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=FakeLayout())
    with (state_dir(ROOT).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        assert core(herdr) == {"ok": False, "error": "layout_busy"}
    for sub in (("workspace", "list"), ("workspace", "create"), ("agent", "list")):
        assert not proc.called_with(*sub), proc.flat()
    assert not proc.called_with("pane", "split"), proc.flat()


def test_up_into_a_skeleton_without_orch_takes_its_slot(monkeypatch):
    fake = FakeLayout()
    _workspace, slot, _middle, _right = fake.three_columns(str(ROOT))
    herdr, _ = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and "layout" not in answer, answer
    assert slot not in fake.panes and fake.panes[answer["pane"]]["label"] == ORCH_LABEL


@pytest.mark.parametrize("keystroke", [False, True])
def test_a_restarted_orch_stands_left_again(monkeypatch, keystroke):
    """The pane of `orch` was closed by hand: `up` and the keystroke open its column again."""
    fake = FakeLayout()
    workspace, slot, middle, _right = fake.three_columns(str(ROOT))
    fake.close(slot)
    herdr, _ = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    rest = {"workspace_id": workspace, "retry_on_hang": False} if keystroke else {}
    answer = core(herdr, **rest)
    assert answer["ok"] is True and "layout" not in answer, answer
    rects = fake.rects_of(middle)
    assert rects[answer["pane"]] == (0, 0, 97, 81) and rects[middle] == (97, 0, 65, 81)


def test_the_keystroke_builds_the_same_skeleton_in_its_own_workspace(monkeypatch):
    fake = FakeLayout()
    workspace, pressed = fake.add_workspace("/somewhere")
    herdr, proc = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr, workspace_id=workspace, retry_on_hang=False)
    assert answer["ok"] is True and answer["workspace"] == workspace, answer
    assert fake.panes[pressed]["label"] == "", "the pane the key was pressed in stays unlabelled"
    labels = sorted(info["label"] for info in fake.panes.values())
    assert labels == sorted(["", ORCH_LABEL, LABELS[RIGHT]])
    assert not proc.called_with("workspace", "create")


def test_a_refused_agent_start_is_reported_instead_of_waited_out(monkeypatch):
    """A refused `agent start` is named at once -- and the waiter never runs.

    Herdr answers `agent_pane_busy` after 0.0 s when the freshly split pane
    has not reached its interactive shell prompt. The reply used to be
    discarded here, so the wait ran its full `ready_timeout_s` -- 45 s by
    default -- for an agent id that could never come, and then reported
    `no_agent_id`: neither the cause nor the moment.
    """
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        # What a refusal looks like by the time it reaches this caller: the
        # exit code and stderr are gone, an empty dict is all that is left.
        ("agent", "start"): {},
    }
    herdr, _ = herdr_with(monkeypatch, {**replies, ("pane", "split"): SPLIT})

    def waiter(*_a, **_kw):
        raise AssertionError("the waiter must not run after a refused agent start")

    assert core(herdr, waiter=waiter) == {
        "ok": False,
        "error": "agent_start_failed",
        "workspace": "w3",
        "pane": "w3:p9",
    }


def test_a_hung_start_is_reported_as_opencode_stuck_with_pane_and_workspace(
    monkeypatch,
):
    """The new error, and the two ids the operator needs to find the tile.

    `agent_start_failed` stays reserved for a real refusal; a start that
    hung through both attempts gets its own name, because it is its own
    repair -- the tile is alive and holds a process that never painted.
    """
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    monkeypatch.setattr(
        opencode,
        "start_agent",
        lambda *a, **kw: {"ok": False, "error": "opencode_stuck"},
    )

    def waiter(*_a, **_kw):
        raise AssertionError("the waiter must not run after a stuck start")

    assert core(herdr, waiter=waiter) == {
        "ok": False,
        "error": "opencode_stuck",
        "workspace": "w3",
        "pane": "w3:p9",
    }


def test_a_dialog_at_the_orchestrators_start_is_named_with_pane_and_workspace(monkeypatch):
    """claude's folder trust at `up`: the dialog travels -- no `ctrl+c` into it, no retry."""
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): {
            "result": {"agents": [{"pane_id": "w3:p9", "agent_status": "blocked"}]}
        },
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
        ("agent", "start"): {},
        ("agent", "read"): "Do you trust the files in this folder?\n",
    }
    herdr, proc = herdr_with(monkeypatch, replies)

    def waiter(*_a, **_kw):
        raise AssertionError("the waiter must not run after a dialog")

    assert core(herdr, waiter=waiter) == {
        "ok": False,
        "error": "agent_blocked",
        "dialog": "Do you trust the files in this folder?",
        "workspace": "w3",
        "pane": "w3:p9",
    }
    assert not proc.called_with("send-keys"), proc.flat()
    assert len([c for c in proc.calls if c[1:3] == ["agent", "start"]]) == 1, proc.flat()


def test_the_orchestrator_start_goes_through_the_shared_helper(monkeypatch):
    """One mechanism, not two -- and the retry gets the configured budget."""
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    seen: dict[str, object] = {}
    real = opencode.start_agent

    def spy(*a, **kw):
        seen.update(kw)
        return real(*a, **kw)

    monkeypatch.setattr(opencode, "start_agent", spy)
    core(herdr, ready_timeout_s=45.0)
    assert seen["first_timeout_ms"] == FIRST_START_TIMEOUT_MS
    assert seen["retry_timeout_ms"] == 45_000


def test_a_small_budget_shrinks_the_first_attempt_with_it(monkeypatch):
    """The keystroke grants 6 s -- the first attempt must not take 12.

    `handle_bootstrap` runs inside Herdr's handler process and caps the
    budget at KEYSTROKE_READY_TIMEOUT_S for a measured reason. A flat
    FIRST_START_TIMEOUT_MS would have made the keystroke block for twice
    that cap before anything else even started.
    """
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    seen: dict[str, object] = {}
    real = opencode.start_agent

    def spy(*a, **kw):
        seen.update(kw)
        return real(*a, **kw)

    monkeypatch.setattr(opencode, "start_agent", spy)
    core(herdr, ready_timeout_s=6.0, retry_on_hang=False)
    assert seen["first_timeout_ms"] == 6_000
    assert seen["retry_timeout_ms"] == 0, "no second attempt for the keystroke"


def test_a_timeout_without_an_agent_id_is_not_ok(monkeypatch):
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    answer = core(herdr, waiter=lambda *a, **k: None)
    assert answer["ok"] is False and answer["error"] == "no_agent_id"
    assert answer["pane"] == "w3:p9", "the pane exists and the operator needs it"


def test_the_success_path_carries_all_four_names(monkeypatch, opencode_server):
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    store.connect().close()  # the cost store exists, so the bind lands (spec B 8)
    assert core(herdr) == {
        "ok": True,
        "workspace": "w3",
        "pane": "w3:p9",
        "agent": "orch",
        "agent_id": "mcp-42",
        "bound": True,
    }
    con = store.connect()
    bound = [(row["session_id"], row["agent"]) for row in store.bound_sessions(con)]
    con.close()
    assert bound == [(STUB_SESSION, "orch")]
    assert proc.called_with("agent", "start", "orch", "--kind", "opencode")
    url = f"http://127.0.0.1:{opencode_server.port}"
    assert proc.called_with("--", "--server", url, "--session", STUB_SESSION)


def test_the_first_session_carries_the_orchestrator_and_its_model(monkeypatch, opencode_server):
    """opencode 2.0's TUI refuses `--agent` and `--model`: the first session names both."""
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): PANES,
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    core(herdr)
    core(herdr, model="openrouter/z-ai/glm-5.3")
    bodies = [b for m, p, _pw, b in opencode_server.seen if (m, p) == ("POST", "/api/session")]
    location = {"directory": str(ROOT)}
    assert bodies == [
        {"agent": "orchestrator", "location": location},
        {
            "agent": "orchestrator",
            "model": {"providerID": "openrouter", "id": "z-ai/glm-5.3"},
            "location": location,
        },
    ], "an empty model leaves the server's default"
    assert not proc.called_with("--agent") and not proc.called_with("--model"), proc.flat()


# -- opencode's server ----------------------------------------------------------------

CREATED = {
    ("workspace", "list"): {"result": {"workspaces": []}},
    ("workspace", "create"): {"result": {"workspace": {"workspace_id": "w3"}}},
    ("agent", "list"): NO_AGENTS,
    # No `cwd`: a pane in ROOT would let `find_workspace` find w3 and create nothing.
    ("pane", "list"): {"result": {"panes": [{"pane_id": "w3:p1", "workspace_id": "w3"}]}},
    ("pane", "split"): SPLIT,
}
FOUND = {
    ("workspace", "list"): BY_WORKTREE,
    ("agent", "list"): NO_AGENTS,
    ("pane", "list"): PANES,
    ("pane", "split"): SPLIT,
}


def _no_waiter(*_a, **_kw):
    raise AssertionError("the waiter must not run without a server")


def pane_lines(proc: FakeProc) -> list[str]:
    """Every line typed into a pane's shell, in order."""
    return [c[4] for c in proc.calls if c[1:3] == ["pane", "run"]]


def test_an_opencode_orchestrator_gets_its_config_on_the_split_only(monkeypatch):
    herdr, proc = herdr_with(monkeypatch, CREATED)
    assert core(herdr)["ok"] is True
    create = next(c for c in proc.calls if c[1:3] == ["workspace", "create"])
    split = next(
        c for c in proc.calls if c[1:3] == ["pane", "split"] and "LEAN_HERDR_ROLE=orchestrator" in c
    )
    assert not any(CONFIG_ENV in arg or PASSWORD_ENV in arg for arg in create), (
        "the workspace-wide env carries neither"
    )
    assert f"{CONFIG_ENV}={config_path('orchestrator')}" in split
    secret = secret_path("orch").read_text(encoding="utf-8")
    assert secret not in " ".join(" ".join(c) for c in proc.calls), "never in argv"


def test_the_password_line_and_the_server_come_between_split_and_start(
    monkeypatch, opencode_server
):
    herdr, proc = herdr_with(monkeypatch, FOUND)
    core(herdr)
    quoted = shlex.quote(str(secret_path("orch")))
    assert pane_lines(proc) == [
        f'export {PASSWORD_ENV}="$(cat {quoted})"',
        serve_line(opencode_server.port),
    ]
    verbs = [c[1:3] for c in proc.calls]
    runs = [i for i, verb in enumerate(verbs) if verb == ["pane", "run"]]
    assert verbs.index(["pane", "split"]) < runs[0] and runs[-1] < verbs.index(["agent", "start"])


def test_a_failed_password_line_is_pane_run_failed_with_pane_and_workspace(monkeypatch):
    replies = {**FOUND, ("pane", "run"): Completed(returncode=1, stderr="pane not found")}
    herdr, proc = herdr_with(monkeypatch, replies)
    assert core(herdr, waiter=_no_waiter) == {
        "ok": False,
        "error": "pane_run_failed",
        "workspace": "w3",
        "pane": "w3:p9",
    }
    quoted = shlex.quote(str(secret_path("orch")))
    assert pane_lines(proc) == [f'export {PASSWORD_ENV}="$(cat {quoted})"'], "no serve line after"
    assert not any(c[1:3] == ["agent", "start"] for c in proc.calls)


@pytest.mark.parametrize(("retry", "servers"), [(True, 2), (False, 1)], ids=["up", "keystroke"])
def test_a_silent_server_is_opencode_no_server(monkeypatch, retry, servers):
    herdr, proc = herdr_with(monkeypatch, FOUND)
    monkeypatch.setattr(opencode, "verify", lambda *a, **k: False)
    assert core(herdr, retry_on_hang=retry, waiter=_no_waiter) == {
        "ok": False,
        "error": "opencode_no_server",
        "workspace": "w3",
        "pane": "w3:p9",
    }
    serves = [line for line in pane_lines(proc) if line.startswith("opencode serve")]
    assert len(serves) == servers
    assert (KILL_JOB_LINE in pane_lines(proc)) is retry
    assert not any(c[1:3] == ["agent", "start"] for c in proc.calls)


def test_a_first_session_the_server_would_not_create_is_opencode_no_session(
    monkeypatch, opencode_server
):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    opencode_server.routes[("POST", "/api/session")] = (500, None)
    assert core(herdr, waiter=_no_waiter)["error"] == "opencode_no_session"


def test_the_server_check_gets_the_callers_budget(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    asked: list[float] = []
    real = opencode.verify

    def spy(port: int, secret: str, timeout_s: float, **kw: Any) -> bool:
        asked.append(timeout_s)
        return real(port, secret, timeout_s, **kw)

    monkeypatch.setattr(opencode, "verify", spy)
    core(herdr, ready_timeout_s=6.0)
    assert asked == [6.0]


def test_a_claude_orchestrator_gets_no_server(monkeypatch, opencode_server):
    replies = {
        ("workspace", "list"): {"result": {"workspaces": []}},
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): {"result": {"panes": [{"pane_id": "w7:p1", "workspace_id": "w7"}]}},
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    assert core(herdr, workspace_id="w7", kind="claude", model="opus")["ok"] is True
    assert not any(CONFIG_ENV in " ".join(c) for c in proc.calls)
    assert pane_lines(proc) == [] and opencode_server.seen == []
    start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
    assert start[start.index("--") + 1 :] == ["--model", "opus", *role_args(ROOT)]
    assert not secret_path("orch").exists()


def test_a_running_orchestrator_draws_no_password(monkeypatch):
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): {"result": {"agents": [{"name": "orch", "pane_id": "w3:p9"}]}},
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    assert core(herdr)["already_running"] is True
    assert not secret_path("orch").exists()


# -- the agent name opencode has to be able to resolve ------------------

#: The one suffix all three guard messages carry.
INIT_HINT = "run `lean-herdr workspace init` first"

#: A COMPLETE set of replies -- every guard test below hands them over, so
#: a green answer would be available. What is asserted is that not one of
#: them is ever fetched: the whole point of the guard is that a doomed run
#: costs nothing, not that it fails a little later.
WOULD_WORK = {
    ("workspace", "list"): BY_WORKTREE,
    ("agent", "list"): NO_AGENTS,
    ("pane", "list"): PANES,
    ("pane", "split"): SPLIT,
}


def test_without_an_opencode_config_nothing_is_started_at_all(monkeypatch, tmp_path):
    """opencode cannot resolve `--agent orchestrator` here -- measured.

    It starts, prints "Agent not found: Orchestrator", never becomes an
    agent and never registers an MCP server. Before this guard the core
    then sat out the full `ready_timeout_s` -- 45 s measured -- for an
    agent id that could not arrive, and answered the misleading
    `no_agent_id`.
    """
    herdr, proc = herdr_with(monkeypatch, WOULD_WORK)
    answer = core(herdr, root=tmp_path)
    assert answer["ok"] is False
    assert answer["error"].startswith("no_agent_config: no opencode.jsonc in ")
    assert INIT_HINT in answer["error"]
    assert "not_initialised" not in answer["error"], (
        "that word belongs to the lean-herdr config, not to opencode's"
    )
    assert proc.calls == [], proc.flat()


def test_an_unparseable_opencode_config_gets_its_own_words(monkeypatch, tmp_path):
    """Broken is not absent, and an editor is not `init`."""
    (tmp_path / "opencode.jsonc").write_text('{"agent": {\n', encoding="utf-8")
    herdr, proc = herdr_with(monkeypatch, WOULD_WORK)
    error = core(herdr, root=tmp_path)["error"]
    assert error.startswith("no_agent_config: opencode.jsonc in ")
    assert "not valid JSONC" in error and INIT_HINT in error
    assert proc.calls == [], proc.flat()


def test_an_opencode_config_without_the_orchestrator_is_named_as_such(monkeypatch, tmp_path):
    """A file that parses is still no agent -- the third repair."""
    (tmp_path / "opencode.jsonc").write_text(
        '{"agents": {"builder": {"mode": "primary"}}}\n', encoding="utf-8"
    )
    herdr, proc = herdr_with(monkeypatch, WOULD_WORK)
    error = core(herdr, root=tmp_path)["error"]
    assert error.startswith("no_agent_config: ")
    assert "defines no agents.orchestrator" in error and INIT_HINT in error
    assert proc.calls == [], proc.flat()


def test_a_claude_orchestrator_needs_no_opencode_config(monkeypatch, tmp_path):
    """claude resolves no NAME: its role travels as a file (dispatch.agent_args)."""
    replies = {
        ("workspace", "list"): {"result": {"workspaces": []}},
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): {"result": {"panes": [{"pane_id": "w7:p1", "workspace_id": "w7"}]}},
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    write_role_fixture(tmp_path, "orchestrator")
    (tmp_path / "opencode.jsonc").unlink()
    answer = core(
        herdr,
        root=tmp_path,
        workspace_id="w7",
        kind="claude",
    )
    assert not (tmp_path / "opencode.jsonc").exists()
    assert answer["ok"] is True and answer["agent_id"] == "mcp-42"
    start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
    assert start[start.index("--") + 1 :] == role_args(tmp_path), "no model: no --model"


def test_up_without_a_config_file_refuses(monkeypatch, tmp_path):
    """Not silently defaults: the config is the whole point of the call."""
    herdr, _ = herdr_with(monkeypatch, {})
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert answer["ok"] is False
    assert answer["error"].startswith("not_initialised:")


def _write_config(root: Path, text: str) -> None:
    (root / SETTINGS_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / SETTINGS_PATH).write_text(text, encoding="utf-8")


#: Every value deliberately different from the built-in default, so a
#: literal left anywhere on the path is a failure and not a coincidence.
CONFIG = """\
[workspace]
label = "orch-{repo}"

[roles.orchestrator]
profile = "power"
ready_timeout_s = 1.5
kind = "claude"
model = "opus"
"""


def test_up_takes_model_and_kind_from_the_orchestrator_role(monkeypatch, tmp_path):
    """Both arrive ONE BY ONE, out of the table the other two already come from.

    `settings` is down to the one thing that is about the WORKSPACE and
    not about the agent: its label. Splitting one pane's settings across
    two tables was the accident this holds shut.
    """
    _write_config(tmp_path, CONFIG)
    herdr, _ = herdr_with(monkeypatch, {})
    seen: dict[str, object] = {}
    monkeypatch.setattr(
        workspace,
        "start_orchestrator",
        lambda **kwargs: (seen.update(kwargs), {"ok": True})[1],
    )
    assert workspace.workspace_up(root=tmp_path, herdr=herdr)["ok"] is True
    assert seen["model"] == "opus"
    assert seen["kind"] == "claude"
    assert seen["settings"] == WorkspaceSettings(label="orch-{repo}")


def test_up_carries_every_value_out_of_a_real_config_file(monkeypatch, tmp_path):
    """A file on disk -> `agent start`, with nothing hardcoded in between.

    `up` is the caller whose whole purpose is that file, and its two
    sections leave by different doors: `[workspace]` through the herdr
    calls, `[roles.orchestrator]` into the core's own arguments. Every
    other test in this file hands `start_orchestrator` its arguments
    directly and would stay green with the file never read at all.
    """
    _write_config(tmp_path, CONFIG)
    write_role_fixture(tmp_path, "orchestrator")
    replies = {
        ("workspace", "list"): {"result": {"workspaces": []}},
        ("workspace", "create"): {"result": {"workspace": {"workspace_id": "w9"}}},
        ("agent", "list"): NO_AGENTS,
        ("pane", "list"): {"result": {"panes": [{"pane_id": "w9:p1", "workspace_id": "w9"}]}},
        ("pane", "split"): SPLIT,
    }
    herdr, proc = herdr_with(monkeypatch, replies)
    seen: dict[str, object] = {}
    core_fn = workspace.start_orchestrator

    def spy(**kwargs):
        seen.update(kwargs)
        # The real core, only with the waiter injected: `up` does not take
        # one, and the real one would sit out `ready_timeout_s`.
        return core_fn(**kwargs, waiter=lambda *a, **k: "mcp-42")

    monkeypatch.setattr(workspace, "start_orchestrator", spy)
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)

    assert answer["ok"] is True
    # [roles.orchestrator] -- read by the core, never by herdr.
    assert seen["profile"] == "power"
    assert seen["ready_timeout_s"] == 1.5
    # [workspace] -- one key left, and it is read on the way to herdr.
    assert proc.called_with("workspace", "create", "--label", f"orch-{tmp_path.name}")
    assert proc.called_with("--env", "LEAN_CTX_TOOL_PROFILE=power")
    assert proc.called_with("agent", "start", "orch", "--kind", "claude")
    start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
    assert start[start.index("--") + 1 :] == ["--model", "opus", *role_args(tmp_path)]


#: The same config with the daily check switched on. `[models]` is the
#: fifth top-level table and the only one `up` reads for anything but the
#: pane it opens.
OPENROUTER_LLM = '\n[llm]\nprovider = "openrouter"\n'
MODELS_ON = CONFIG + "\n[models]\nauto = true\n"
AUTO_ON = MODELS_ON + OPENROUTER_LLM


def test_up_with_auto_off_never_asks_the_catalogue(monkeypatch, tmp_path):
    """`auto = false` is the default, and then `up` fetches nothing at all.

    The import in `workspace_up` sits in the function body for exactly
    this reason: the common path returns before `catalog` -- and urllib,
    llm and dispatch behind it -- is ever loaded.
    """
    _write_config(tmp_path, CONFIG)
    herdr, _ = herdr_with(monkeypatch, {})
    monkeypatch.setattr(workspace, "start_orchestrator", lambda **kw: {"ok": True})

    def boom(**kwargs):
        raise AssertionError("auto is off; the catalogue must not be asked")

    monkeypatch.setattr("lean_herdr.llm.catalog.check", boom)
    assert workspace.workspace_up(root=tmp_path, herdr=herdr) == {"ok": True}


def test_up_with_auto_on_carries_the_catalogue_answer(monkeypatch, tmp_path):
    """AFTER the start, never before, and merged in additively.

    `up` opens the working day: a price comparison must not stand between
    the operator and a running orchestrator.
    """
    _write_config(tmp_path, AUTO_ON)
    herdr, _ = herdr_with(monkeypatch, {})
    order: list[str] = []

    def started(**kwargs):
        order.append("start")
        return {"ok": True, "agent": "orch"}

    def checked(**kwargs):
        order.append("catalogue")
        return {"written": True, "model": "cheap/one", "reason": "written"}

    monkeypatch.setattr(workspace, "start_orchestrator", started)
    monkeypatch.setattr("lean_herdr.llm.catalog.check", checked)
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert order == ["start", "catalogue"], "the start never waits on a price"
    assert answer["agent"] == "orch", "the start's own answer survives whole"
    assert answer["models"] == {
        "written": True,
        "model": "cheap/one",
        "reason": "written",
    }


@pytest.mark.parametrize(
    ("llm_keys", "expected"),
    [
        ('effort = "high"\nprereview_effort = "medium"\n', ("high", "medium")),
        ("", (GENERATE_EFFORT, PREREVIEW_EFFORT)),
    ],
    ids=["both levels from [llm]", "both levels from llm.py"],
)
def test_up_hands_the_catalogue_both_effort_levels_in_order(
    monkeypatch, tmp_path, llm_keys, expected
):
    """One `[llm].model` serves two jobs, so the check has to know both efforts.

    The generator's first, the judge's second. The two values in `[llm]` differ on
    purpose: two equal ones would let a swap in `workspace_up` pass. The fallback
    row takes the constants from llm.py, the way `up` does.
    """
    _write_config(tmp_path, AUTO_ON + llm_keys)
    herdr, _ = herdr_with(monkeypatch, {})
    seen: dict[str, object] = {}

    def checked(**kwargs):
        seen.update(kwargs)
        return {"written": False, "model": None, "reason": "fresh"}

    monkeypatch.setattr(workspace, "start_orchestrator", lambda **kw: {"ok": True})
    monkeypatch.setattr("lean_herdr.llm.catalog.check", checked)
    workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert seen["efforts"] == expected


def test_a_catalogue_that_did_not_answer_is_not_a_failed_up(monkeypatch, tmp_path):
    """`ok` belongs to the start alone."""
    _write_config(tmp_path, AUTO_ON)
    herdr, _ = herdr_with(monkeypatch, {})
    monkeypatch.setattr(workspace, "start_orchestrator", lambda **kw: {"ok": True})
    monkeypatch.setattr(
        "lean_herdr.llm.catalog.check",
        lambda **kw: {"written": False, "model": None, "reason": "no_catalog"},
    )
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert answer["ok"] is True
    assert answer["models"]["reason"] == "no_catalog"


def test_a_broken_models_block_is_read_even_with_auto_off(monkeypatch, tmp_path):
    """A typo in `[models]` must not stay silent -- that is the promise.

    `main()` turns this into `config_error:`; validating it only behind
    `auto` would leave the operator's typo undiscovered until the day
    they switch the feature on.
    """
    _write_config(tmp_path, CONFIG + '\n[models]\nmax_age_h = "soon"\n')
    herdr, _ = herdr_with(monkeypatch, {})
    monkeypatch.setattr(workspace, "start_orchestrator", lambda **kw: {"ok": True})
    with pytest.raises(SettingsError, match="max_age_h"):
        workspace.workspace_up(root=tmp_path, herdr=herdr)


def test_a_broken_overlay_does_not_cost_the_started_orchestrator(monkeypatch, tmp_path):
    """Read after the start, the overlay threw away a running orchestrator's names.

    `up` reads no overlay at all now: it carries `model` alone, and `up` needs the
    two efforts, which live in config.toml.
    """
    _write_config(tmp_path, AUTO_ON)
    (tmp_path / OVERLAY_PATH).write_text("[llm]\nmodel = 5\n", encoding="utf-8")
    herdr, _ = herdr_with(monkeypatch, {})
    monkeypatch.setattr(
        workspace,
        "start_orchestrator",
        lambda **kw: {"ok": True, "pane": "w3:p9", "agent_id": "mcp-42"},
    )
    monkeypatch.setattr(
        "lean_herdr.llm.catalog.check",
        lambda **kw: {"written": True, "model": "cheap/one", "reason": "written"},
    )
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert answer["ok"] is True
    assert answer["pane"] == "w3:p9"
    assert answer["agent_id"] == "mcp-42"
    assert answer["models"]["reason"] == "written"


def test_a_typo_in_llm_stops_up_before_anything_starts(monkeypatch, tmp_path):
    """`[llm]` is validated like `[models]`: always, and ahead of the start."""
    _write_config(tmp_path, CONFIG + '\n[llm]\neffort = "enormous"\n')
    herdr, _ = herdr_with(monkeypatch, {})

    def boom(**kwargs):
        raise AssertionError("a broken [llm] must stop `up` before the start")

    monkeypatch.setattr(workspace, "start_orchestrator", boom)
    with pytest.raises(SettingsError, match="effort"):
        workspace.workspace_up(root=tmp_path, herdr=herdr)


def test_main_answers_a_bad_command_with_one_json_line(capsys):
    assert workspace.main(["nope"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and answer["error"].startswith("usage_error:")


def test_main_routes_init_and_hands_every_flag_on(monkeypatch, capsys):
    """`workspace_init` is imported ON THE CALL, so the seam is `initcmd`."""
    seen: list[dict[str, object]] = []
    monkeypatch.setattr(
        "lean_herdr.workspace.initcmd.workspace_init",
        lambda **kwargs: (seen.append(kwargs), {"ok": True, "written": []})[1],
    )
    base = {
        "force": False,
        "update": False,
        "test": None,
        "lint": None,
        "lang": None,
        "trust_claude": False,
        "link_plugin": False,
        "approve_hooks": False,
    }
    assert workspace.main(["init"]) == 0
    assert workspace.main(["init", "--force"]) == 0
    assert (
        workspace.main(["init", "--update", "--test", "cargo test", "--lint", "cargo clippy"]) == 0
    )
    assert workspace.main(["init", "--lang", "python"]) == 0
    assert workspace.main(["init", "--trust-claude"]) == 0
    assert workspace.main(["init", "--update", "--link-plugin"]) == 0
    assert seen == [
        base,
        {**base, "force": True},
        {**base, "update": True, "test": "cargo test", "lint": "cargo clippy"},
        {**base, "lang": "python"},
        {**base, "trust_claude": True},
        {**base, "update": True, "link_plugin": True},
    ]
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 6 and all(json.loads(line)["ok"] for line in lines)


def test_up_refuses_force_rather_than_ignoring_it(capsys):
    """--force belongs to `init`. Swallowed, it would look like it did something."""
    assert workspace.main(["up", "--force"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False
    assert answer["error"] == "usage_error: up does not take --force"


#: Every flag only `init` takes -- `up` and `check` each refuse all of them.
INIT_FLAGS = pytest.mark.parametrize(
    "flags",
    [
        ["--update"],
        ["--test", "cargo test"],
        ["--lint", "cargo clippy"],
        ["--lang", "python"],
        ["--trust-claude"],
    ],
    ids=["update", "test", "lint", "lang", "trust-claude"],
)


@INIT_FLAGS
def test_up_refuses_every_init_flag(capsys, flags):
    """Swallowed, an init flag on `up` would look like it did something."""
    assert workspace.main(["up", *flags]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False
    assert answer["error"] == f"usage_error: up does not take {flags[0]}"


@INIT_FLAGS
def test_check_refuses_every_init_flag(monkeypatch, capsys, flags):
    """Swallowed, an init flag on `check` would look like it did something."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("check ran with an init flag")

    monkeypatch.setattr("lean_herdr.workspace.checkcmd.workspace_check", refuse)
    assert workspace.main(["check", *flags]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer == {"ok": False, "error": f"usage_error: check does not take {flags[0]}"}


@pytest.mark.parametrize("command", ["check", "up"])
def test_an_empty_init_flag_is_still_a_given_one(monkeypatch, capsys, command):
    """`--test ""` was given. Read as falsy, it slipped past the refusal and ran the command."""

    def refuse(*_args, **_kwargs):
        raise AssertionError(f"{command} ran with an init flag")

    monkeypatch.setattr("lean_herdr.workspace.checkcmd.workspace_check", refuse)
    monkeypatch.setattr("lean_herdr.workspace.workspace.workspace_up", refuse)
    assert workspace.main([command, "--test", ""]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["error"] == f"usage_error: {command} does not take --test", answer


def test_main_routes_check_and_refuses_init_flags_there(monkeypatch, capsys):
    """`workspace_check` is imported ON THE CALL, so the seam is `checkcmd`."""
    monkeypatch.setattr(
        "lean_herdr.workspace.checkcmd.workspace_check", lambda: {"ok": True, "errors": []}
    )
    assert workspace.main(["check"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "errors": []}
    assert workspace.main(["check", "--force"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["error"] == "usage_error: check does not take --force"


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        pytest.param(
            SettingsError('orchestrator: direction="links"'),
            'config_error: orchestrator: direction="links"',
            id="a wrong config is named as one",
        ),
        pytest.param(
            BusError("not_a_git_repo: run `git init` first"),
            "not_a_git_repo: run `git init` first",
            id="a bus error travels verbatim",
        ),
        pytest.param(
            RuntimeError("something nobody foresaw"),
            "workspace_crashed: something nobody foresaw",
            id="and everything else still ends in one json line",
        ),
    ],
)
def test_main_gives_each_failure_its_own_rung(monkeypatch, capsys, raised, expected):
    """One JSON line, exit 0, and a prefix the orchestrator can tell apart."""
    monkeypatch.setattr(
        "lean_herdr.workspace.workspace.workspace_up",
        lambda: (_ for _ in ()).throw(raised),
    )
    assert workspace.main(["up"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and answer["error"] == expected


def test_main_names_a_git_that_cannot_answer(monkeypatch, capsys):
    """Through the real `canonical_root`, not a raised stand-in.

    The rung above has always worked for a BusError. A hung git never was one,
    and it ended as `workspace_crashed:`.
    """

    def hang(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["git"], timeout=5.0)

    monkeypatch.setattr("lean_herdr.adapters.bus.subprocess.run", hang)
    assert workspace.main(["up"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False
    assert answer["error"].startswith("git_unusable: "), answer["error"]


# -- the provider choice (plan C) ------------------------------------------

HOOK_CONFIG = Path("/data/opencode/orchestrator.json")
FEEDBACK = {"refresh": "auto_off", "reload": None, "top": "z-ai/fp8"}


def hooked(monkeypatch) -> list[tuple]:
    """`hooks.launch` handing out a real launch -- its port leads to the autouse StubServer."""
    seen: list[tuple] = []

    def launch(root, agent, role, model, providers_cfg, **kwargs):
        seen.append((root, agent, role, model, providers_cfg, kwargs))
        return opencode.prepare(agent, HOOK_CONFIG), dict(FEEDBACK)

    monkeypatch.setattr("lean_herdr.providers.hooks.launch", launch)
    return seen


def test_an_opencode_orchestrator_starts_through_the_provider_hook(monkeypatch):
    herdr, proc = herdr_with(monkeypatch, FOUND)
    seen = hooked(monkeypatch)
    cfg = ProvidersSettings(auto=True)
    answer = core(herdr, model="openrouter/z-ai/glm-4.6", providers_cfg=cfg)
    assert answer["ok"] is True, answer
    assert answer["providers"] == FEEDBACK
    assert seen == [
        (ROOT, "orch", "orchestrator", "openrouter/z-ai/glm-4.6", cfg, {"refresh": True})
    ]
    assert proc.called_with("--env", f"{CONFIG_ENV}={HOOK_CONFIG}"), proc.flat()


def test_the_keystroke_asks_the_hook_to_rank_nothing(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    seen = hooked(monkeypatch)
    core(herdr, retry_on_hang=False, refresh_providers=False)
    assert seen[0][5] == {"refresh": False}


def test_a_claude_orchestrator_never_asks_the_provider_hook(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.launch",
        lambda *a, **k: pytest.fail("claude has no provider order"),
    )
    answer = core(herdr, kind="claude", model="opus")
    assert answer["ok"] is True and "providers" not in answer


PROVIDERS_ON = CONFIG + "\n[providers]\nauto = true\n"


def test_up_with_providers_auto_ranks_the_llm_models_even_without_models_auto(
    monkeypatch, tmp_path
):
    _write_config(tmp_path, PROVIDERS_ON)
    herdr, _ = herdr_with(monkeypatch, {})
    seen: dict = {}
    asked: list = []
    monkeypatch.setattr(
        workspace, "start_orchestrator", lambda **kw: (seen.update(kw), {"ok": True})[1]
    )

    def boom(**_kwargs):
        raise AssertionError("[models].auto is off; the catalogue must not be asked")

    monkeypatch.setattr("lean_herdr.llm.catalog.check", boom)
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.refresh_llm",
        lambda root, cfg: (asked.append((root, cfg)), {"llm:a/m": "switched"})[1],
    )
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert answer == {"ok": True, "providers_llm": {"llm:a/m": "switched"}}
    assert seen["providers_cfg"] == ProvidersSettings(auto=True)
    assert asked == [(tmp_path, ProvidersSettings(auto=True))]


def test_up_without_providers_auto_ranks_nothing(monkeypatch, tmp_path):
    _write_config(tmp_path, CONFIG)
    herdr, _ = herdr_with(monkeypatch, {})
    monkeypatch.setattr(workspace, "start_orchestrator", lambda **kw: {"ok": True})
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.refresh_llm",
        lambda *a, **k: pytest.fail("[providers].auto is off"),
    )
    assert workspace.workspace_up(root=tmp_path, herdr=herdr) == {"ok": True}


def test_up_with_both_autos_asks_the_catalogue_before_the_providers(monkeypatch, tmp_path):
    _write_config(tmp_path, AUTO_ON + "\n[providers]\nauto = true\n")
    herdr, _ = herdr_with(monkeypatch, {})
    order: list[str] = []
    monkeypatch.setattr(
        workspace, "start_orchestrator", lambda **kw: (order.append("start"), {"ok": True})[1]
    )
    monkeypatch.setattr(
        "lean_herdr.llm.catalog.check",
        lambda **kw: (
            order.append("catalogue"),
            {"written": False, "model": None, "reason": "fresh"},
        )[1],
    )
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.refresh_llm",
        lambda *a, **k: (order.append("providers"), {})[1],
    )
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert order == ["start", "catalogue", "providers"]
    assert answer["models"]["reason"] == "fresh" and answer["providers_llm"] == {}


def _asked(monkeypatch) -> list[str]:
    """Everything `up` asks OpenRouter behind the start, by name."""
    seen: list[str] = []
    for name, answer in {
        "llm.catalog.check": {"reason": "fresh"},
        "providers.rank.refresh": "unchanged",
        "providers.observe.collect": None,
    }.items():
        monkeypatch.setattr(
            f"lean_herdr.{name}",
            lambda *a, name=name, answer=answer, **kw: (seen.append(name), answer)[1],
        )
    monkeypatch.setattr(workspace, "start_orchestrator", lambda **kw: {"ok": True})
    return seen


def test_with_claude_up_asks_openrouter_nothing(monkeypatch, tmp_path):
    """Both `auto` switches on, and neither a price list nor a bill is fetched."""
    text = MODELS_ON + "\n[providers]\nauto = true\n"
    _write_config(tmp_path, text)
    herdr, _ = herdr_with(monkeypatch, {})
    asked = _asked(monkeypatch)
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert (answer, asked) == ({"ok": True, "providers_llm": {}}, [])


def test_with_claude_a_role_on_openrouter_still_gets_its_bill(monkeypatch, tmp_path):
    role = '\n[roles.builder]\nkind = "opencode"\nmodel = "openrouter/a/b"\n'
    text = MODELS_ON + "\n[providers]\nauto = true\n" + role
    _write_config(tmp_path, text)
    herdr, _ = herdr_with(monkeypatch, {})
    asked = _asked(monkeypatch)
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert (answer["providers_llm"], asked) == ({}, ["providers.observe.collect"])


def test_a_broken_providers_block_stops_up_before_anything_starts(monkeypatch, tmp_path):
    _write_config(tmp_path, CONFIG + "\n[providers]\nmin_uptime = 101\n")
    herdr, _ = herdr_with(monkeypatch, {})

    def boom(**kwargs):
        raise AssertionError("a broken [providers] must stop `up` before the start")

    monkeypatch.setattr(workspace, "start_orchestrator", boom)
    with pytest.raises(SettingsError, match="providers.min_uptime"):
        workspace.workspace_up(root=tmp_path, herdr=herdr)


def test_a_failed_start_still_carries_the_provider_feedback(monkeypatch):
    """`hooks.launch` opened the load row already: its feedback travels past a failed start."""
    herdr, _ = herdr_with(monkeypatch, FOUND)
    hooked(monkeypatch)
    monkeypatch.setattr(
        opencode, "start_agent", lambda *a, **kw: {"ok": False, "error": "opencode_stuck"}
    )
    answer = core(herdr, model="openrouter/z-ai/glm-4.6", waiter=_no_waiter)
    assert (answer["error"], answer["providers"]) == ("opencode_stuck", FEEDBACK)


def test_no_agent_id_still_carries_the_provider_feedback(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    hooked(monkeypatch)
    answer = core(herdr, model="openrouter/z-ai/glm-4.6", waiter=lambda *a, **k: None)
    assert (answer["error"], answer["providers"]) == ("no_agent_id", FEEDBACK)


# -- the orchestrator's costs (spec B 8) -------------------------------------


def bound_as(monkeypatch, answer: bool | None) -> list[str]:
    """`hooks.bind` answering `answer` -- the agents it was asked to bind."""
    asked: list[str] = []
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.bind", lambda agent: (asked.append(agent), answer)[1]
    )
    return asked


def test_up_binds_an_opencode_orchestrator_and_says_so(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    asked = bound_as(monkeypatch, True)
    answer = core(herdr)
    assert (answer["ok"], answer["bound"]) == (True, True)
    assert asked == ["orch"]


def test_an_orchestrator_that_runs_already_is_bound_as_well(monkeypatch):
    """One started before this bind existed: `bind_session` is an upsert."""
    replies = {
        ("workspace", "list"): BY_WORKTREE,
        ("agent", "list"): {"result": {"agents": [{"name": "orch", "pane_id": "w3:p2"}]}},
    }
    herdr, _ = herdr_with(monkeypatch, replies)
    asked = bound_as(monkeypatch, True)
    answer = core(herdr)
    assert (answer["already_running"], answer["bound"]) == (True, True)
    assert asked == ["orch"]


def test_a_claude_orchestrator_binds_nothing(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    asked = bound_as(monkeypatch, True)
    answer = core(herdr, kind="claude", model="opus")
    assert (answer["ok"], answer["bound"]) == (True, None)
    assert asked == []


def test_a_start_that_is_not_ok_carries_no_bound(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    asked = bound_as(monkeypatch, True)
    answer = core(herdr, waiter=lambda *a, **k: None)
    assert answer["error"] == "no_agent_id" and "bound" not in answer
    assert asked == []


def test_a_failed_binding_leaves_the_start_ok(monkeypatch):
    herdr, _ = herdr_with(monkeypatch, FOUND)
    bound_as(monkeypatch, False)
    answer = core(herdr)
    assert (answer["ok"], answer["bound"]) == (True, False)


def test_up_takes_the_orchestrator_from_the_vault(monkeypatch, tmp_path):
    root = tmp_path / "repo"
    _write_config(root, '[roles.orchestrator]\nkind = "opencode"\nready_timeout_s = 1.5\n')
    write_vault(monkeypatch, tmp_path, '[roles.orchestrator]\nkind = "claude"\nmodel = "opus"\n')
    herdr, _ = herdr_with(monkeypatch, {})
    seen: dict[str, object] = {}
    monkeypatch.setattr(
        workspace,
        "start_orchestrator",
        lambda **kwargs: (seen.update(kwargs), {"ok": True})[1],
    )
    assert workspace.workspace_up(root=root, herdr=herdr)["ok"] is True
    assert (seen["kind"], seen["model"], seen["ready_timeout_s"]) == ("claude", "opus", 1.5)


def test_up_with_a_vault_that_lacks_its_file_is_config_error_and_starts_nothing(
    monkeypatch, tmp_path, capsys
):
    root = tmp_path / "repo"
    _write_config(root, CONFIG)
    write_role_fixture(root, "orchestrator")
    target = write_vault(monkeypatch, tmp_path, None)
    herdr, proc = herdr_with(monkeypatch, WOULD_WORK)
    monkeypatch.setattr(workspace, "canonical_root", lambda: root)
    monkeypatch.setattr(workspace, "Herdr", lambda: herdr)
    assert workspace.main(["up"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False
    assert answer["error"].startswith("config_error: ") and str(target) in answer["error"]
    assert proc.calls == [], proc.flat()


def test_a_claude_orchestrator_without_its_files_starts_nothing(monkeypatch, tmp_path):
    """Named before a pane exists: the prompt first, then the settings file."""
    for missing in (role_prompt_path, claude_settings_path):
        write_role_fixture(tmp_path, "orchestrator")
        path = missing(tmp_path, "orchestrator")
        path.unlink()
        herdr, proc = herdr_with(monkeypatch, WOULD_WORK)
        answer = core(herdr, root=tmp_path, kind="claude", model="opus")
        assert answer["ok"] is False
        assert answer["error"].startswith("no_agent_config: ")
        assert str(path) in answer["error"] and INIT_HINT in answer["error"]
        assert proc.calls == [], proc.flat()


def test_up_brings_the_board_up_to_date_at_the_end(monkeypatch, tmp_path):
    """After the start, additively, and not at all without a board."""
    _write_config(tmp_path, CONFIG)
    herdr, _ = herdr_with(monkeypatch, {})
    done = []
    monkeypatch.setattr(
        workspace, "start_orchestrator", lambda **kwargs: (done.append("start"), {"ok": True})[1]
    )
    assert workspace.workspace_up(root=tmp_path, herdr=herdr) == {"ok": True}

    def sync(**kwargs):
        done.append("sync")
        return {"ok": False, "error": "board_failed: x"}

    monkeypatch.setattr("lean_herdr.board.hooks.sync", sync)
    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    assert answer == {"ok": True, "board": {"ok": False, "error": "board_failed: x"}}
    assert done == ["start", "start", "sync"]
