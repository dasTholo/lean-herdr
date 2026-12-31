import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lean_herdr.adapters import opencode as opencode_module
from lean_herdr.adapters.bus import parse_time
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.adapters.leanctx import CtxResponse, LeanCtx
from lean_herdr.adapters.opencode import ensure_files_dir, secret_path, session_path
from lean_herdr.orders.orderlog import append, read_events, state_dir, task_ids
from lean_herdr.orders.orders import fold, message_from
from lean_herdr.providers import store
from lean_herdr.settings import AwaitSettings
from lean_herdr.workers.awaiting import AwaitRequest, await_task, verdict
from lean_herdr.workers.dispatch import (
    ORCHESTRATOR_AGENT,
    OrderRequest,
    answer_order,
    cancel_order,
    create_order,
    main,
    remember_branch,
)
from tests.doubles import (
    Clock,
    Completed,
    FakeProc,
    ScriptedProc,
    process_info,
    tui_argv,
    which_stub,
)

ROOT = Path("/repo")
WORKER = "builder-feat-x"
#: Taken at import, before any fixture swaps it: a test that needs the real store search.
REAL_FIND_SESSION = opencode_module.find_session
TASK_ID = "o-1a05e34cd15-1cf3b885"


def log(tmp_path, *events, task=TASK_ID):
    """Build an order log from (kind, actor, payload) triples."""
    for kind, actor, payload in events:
        append(task, kind, actor, payload, orders=tmp_path)
    return tmp_path


def created(to_agent=WORKER, description="build foo", **rest):
    return ("created", "orchestrator", {"to_agent": to_agent, "description": description, **rest})


@pytest.fixture
def herdr(monkeypatch):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    proc = FakeProc()
    # The worker is listed: two answered rounds without it end in agent_gone (spec A 4).
    proc.replies = {
        ("agent", "list"): {"result": {"agents": [{"name": WORKER, "pane_id": "w1:p6"}]}}
    }
    return Herdr(runner=proc), proc


def wait(
    herdr,
    tmp_path,
    *events,
    timeout_ms=300_000,
    role="builder",
    worktree=None,
    kind="claude",
    **rest,
):
    log(tmp_path, *events)
    h, _ = herdr
    return await_task(
        AwaitRequest(
            role=role,
            kind=kind,
            task_id=TASK_ID,
            worktree=worktree,
            timeout_ms=timeout_ms,
        ),
        herdr=h,
        root=ROOT,
        orders_dir=tmp_path,
        sleep=lambda _s: None,
        **rest,
    )


def test_completed_is_success_with_the_closing_message(herdr, tmp_path):
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("working", WORKER, {}),
        ("completed", WORKER, {"message": "done, three tests green"}),
    )
    assert result["ok"] is True
    assert result["state"] == "completed"
    assert result["message"] == "done, three tests green"
    assert "verdict" not in result


def test_an_already_terminal_state_does_not_ring_at_all(herdr, tmp_path):
    """The orchestrator may repeat --await safely."""
    _, proc = herdr
    wait(herdr, tmp_path, created(), ("completed", WORKER, {"message": "done"}))
    assert not proc.called_with("agent", "prompt")


def test_failed_carries_the_workers_reason(herdr, tmp_path):
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("failed", WORKER, {"message": "test 4 cannot be fixed"}),
    )
    assert result["ok"] is False
    assert result["error"] == "agent_failed: test 4 cannot be fixed"


def test_failed_without_a_reason_does_not_lie(herdr, tmp_path):
    """The order description is not a reason given by the worker."""
    result = wait(herdr, tmp_path, created(), ("failed", WORKER, {}))
    assert result["error"] == "agent_failed: no reason given"


def test_canceled_has_its_own_code(herdr, tmp_path):
    result = wait(herdr, tmp_path, created(), ("canceled", WORKER, {}))
    assert result["error"] == "task_canceled"


def test_input_required_returns_with_the_question(herdr, tmp_path):
    """Only the orchestrator can answer -- it has to be woken."""
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("input-required", WORKER, {"message": "which branch strategy?"}),
    )
    assert result["ok"] is False
    assert result["error"] == "input_required"
    assert result["message"] == "which branch strategy?"


def test_the_verdict_is_read_from_the_first_line_only():
    assert verdict("VERDIKT: result\nall green") == "result"
    assert verdict("VERDIKT: reject\nbus.py:14 lacks a test") == "reject"
    assert verdict("all green\nVERDIKT: result") is None, "first line only"
    assert verdict("I write VERDIKT: result somewhere") is None
    assert verdict(None) is None and verdict("") is None
    assert verdict("VERDICT: result") is None, (
        "VERDIKT: is a protocol token shared with .lean-ctx/lean-herdr/roles/reviewer.md -- "
        "translating it would silently invalidate every review already written"
    )


def test_the_reviewers_verdict_comes_back_machine_readable(herdr, tmp_path):
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("completed", WORKER, {"message": "VERDIKT: reject\ntests/test_foo.py is missing"}),
        role="reviewer",
    )
    assert result["ok"] is True, "the reviewer delivered -- reject is not a failure"
    assert result["verdict"] == "reject"


def test_an_open_state_rings_once_and_runs_into_the_timeout(herdr, tmp_path):
    _, proc = herdr
    clock = iter([0.0, 0.0, 5.0, 5.0, 20.0])
    result = wait(
        herdr,
        tmp_path,
        created(),
        timeout_ms=10_000,
        now=lambda: next(clock),
    )
    assert result["error"] == "no_reply"
    assert result["state"] == "created"
    rings = [c for c in proc.calls if c[1:3] == ["agent", "prompt"]]
    assert len(rings) == 1, "exactly one ring per wait call"
    assert "--wait" not in rings[0], "the ring does not wait -- the script does"
    assert TASK_ID in " ".join(rings[0])
    assert result["bound"] is None


def test_the_ring_goes_to_the_agent_the_order_is_addressed_to(herdr, tmp_path):
    """The bell rings the name the ORDER carries, never a fresh derivation.

    This call names no `--worktree`, so `agent_name("builder", None)` says
    `builder` while the order -- and the pane the build mode started -- says
    `builder-feat-x`. `Herdr.run()` swallows every error and returns {}
    (herdr.py:52-70), so ringing the derived name is SILENT: the wait runs
    its full timeout and comes back `no_reply` without a word about the
    worker that was never woken. Same drift for a `--await` whose settings
    carry a different `name_template` than the build call did.
    """
    _, proc = herdr
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(to_agent=WORKER),
        timeout_ms=1_000,
        role="builder",
        worktree=None,
        now=lambda: next(clock),
    )
    assert result["error"] == "no_reply"
    ring = next(c for c in proc.calls if c[1:3] == ["agent", "prompt"])
    assert ring[3] == WORKER, f"rang {ring[3]!r}, but the order names {WORKER!r}"


def test_a_crashed_worker_becomes_agent_error(herdr, tmp_path, monkeypatch):
    """The cause from the session store instead of a meaningless no_reply (H1).

    The agent in the list is the one the ORDER names -- the same worker the
    bell rang. A fixture that rings `builder-feat-x` and then looks up
    `builder`'s session describes a world that cannot occur: the build mode
    started the pane under the very name the orchestrator then addressed.
    """
    h, proc = herdr
    proc.replies = {
        ("agent", "list"): {
            "result": {
                "agents": [{"name": WORKER, "pane_id": "w1:p6", "agent_session": {"value": "sid1"}}]
            }
        }
    }
    monkeypatch.setenv("HOME", str(tmp_path))
    store = tmp_path / ".claude" / "projects" / str(ROOT.resolve()).replace("/", "-")
    store.mkdir(parents=True)
    (store / "sid1.jsonl").write_text(
        json.dumps({"role": "user", "content": "go"})
        + "\n"
        + json.dumps(
            {
                "role": "assistant",
                "error": {
                    "name": "APIError",
                    "data": {"message": "User not found.", "statusCode": 401},
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    clock = iter([0.0, 0.0, 99.0])
    result = wait((h, proc), tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock))
    assert result["error"] == "agent_error: APIError: User not found. (401)"
    assert result["bound"] is None


def test_a_crashed_worktree_worker_becomes_agent_error_too(herdr, tmp_path, monkeypatch):
    """The session store is slugged from the WORKER's cwd, not from the repo root.

    A `--worktree` worker runs in the worktree -- the build mode hands
    `ensure_worktree(...).path` to `pane split` -- so `~/.claude/projects`
    carries the worktree slug. Searching under the repo-root slug finds
    nothing and reports `no_reply`, and the orchestrator then retries a crash
    it is supposed to escalate without a retry.
    """
    h, proc = herdr
    worktree = tmp_path / "repo.feat-auth"
    worktree.mkdir()
    proc.replies = {
        ("agent", "list"): {
            "result": {
                "agents": [
                    {
                        "name": "builder-feat-auth",
                        "pane_id": "w2:p2",
                        "agent_session": {"value": "sid2"},
                    }
                ]
            }
        },
        ("worktree", "list"): {
            "result": {
                "source": {"repo_root": str(ROOT)},
                "worktrees": [{"branch": "feat/auth", "path": str(worktree)}],
            }
        },
    }
    monkeypatch.setenv("HOME", str(tmp_path))
    store = tmp_path / ".claude" / "projects" / str(worktree).replace("/", "-")
    store.mkdir(parents=True)
    (store / "sid2.jsonl").write_text(
        json.dumps(
            {
                "role": "assistant",
                "error": {
                    "name": "APIError",
                    "data": {"message": "User not found.", "statusCode": 401},
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        (h, proc),
        tmp_path,
        created(to_agent="builder-feat-auth"),
        timeout_ms=1_000,
        worktree="feat/auth",
        now=lambda: next(clock),
    )
    assert result["error"] == "agent_error: APIError: User not found. (401)"


def test_a_blocked_worker_is_named_at_once_and_never_rung(herdr, tmp_path):
    """A dialog is not silence: `agent_blocked` with its text, before the bell, not after the deadline."""
    h, proc = herdr
    proc.replies = {
        ("agent", "list"): {
            "result": {"agents": [{"name": WORKER, "pane_id": "w1:p6", "agent_status": "blocked"}]}
        },
        ("agent", "read"): "Allow this command?\n",
    }
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        (h, proc),
        tmp_path,
        created(),
        ("working", WORKER, {}),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert result["ok"] is False
    assert result["error"] == "agent_blocked"
    assert result["dialog"] == "Allow this command?"
    assert result["state"] == "working"
    assert not proc.called_with("agent", "prompt"), proc.flat()
    assert result["bound"] is None


def test_a_dialog_that_appears_while_working_ends_the_wait_in_that_round(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    working = {
        "result": {"agents": [{"name": WORKER, "pane_id": "w1:p6", "agent_status": "working"}]}
    }
    blocked = {
        "result": {"agents": [{"name": WORKER, "pane_id": "w1:p6", "agent_status": "blocked"}]}
    }
    proc = ScriptedProc(
        script={("agent", "list"): (0.0, [working, blocked])},
        replies={("agent", "read"): "Allow this command?\n"},
    )
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        (Herdr(runner=proc), proc),
        tmp_path,
        created(),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert result["error"] == "agent_blocked"
    assert result["dialog"] == "Allow this command?"
    assert len([c for c in proc.calls if c[1:3] == ["agent", "prompt"]]) == 1


# -- an opencode worker and its server ------------------------------------------------

WORKING = {"name": WORKER, "pane_id": "w1:p6", "agent_status": "working"}


@pytest.fixture
def served(herdr, opencode_server, monkeypatch):
    """WORKER's pane runs a TUI attached to `opencode_server`, working on its order.

    Neither opencode.db nor its search is read unless a test says so.
    """
    h, proc = herdr
    proc.replies = {
        ("agent", "list"): {"result": {"agents": [WORKING]}},
        ("pane", "process-info"): process_info(tui_argv(opencode_server.port)),
    }
    ensure_files_dir()
    secret_path(WORKER).write_text("pw", encoding="utf-8")
    monkeypatch.setattr(opencode_module, "find_session", lambda *a: None)
    monkeypatch.setattr(opencode_module, "session_error", lambda *a: None)
    return h, proc, opencode_server


def open_order(h, proc, tmp_path, *, rounds=2, **rest):
    """The order stays `created` -- its worker never started it -- for `rounds` rounds; then the deadline passes."""
    clock = iter([0.0] * rounds + [99.0])
    return wait(
        (h, proc),
        tmp_path,
        created(),
        timeout_ms=1_000,
        kind="opencode",
        now=lambda: next(clock),
        **rest,
    )


def test_an_opencode_worker_is_rung_by_keyboard_and_its_session_captured(served, tmp_path):
    h, proc, server = served
    server.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_order": {}}})
    assert open_order(h, proc, tmp_path)["error"] == "no_reply"
    rings = [c for c in proc.calls if c[1:3] == ["agent", "prompt"]]
    assert len(rings) == 1 and "--wait" not in rings[0], "the bell is typed, as before"
    assert session_path(WORKER).read_text(encoding="utf-8") == "ses_order"


def test_the_capture_stops_asking_once_it_has_the_session(served, tmp_path):
    h, proc, server = served
    server.routes[("GET", "/api/session/active")] = [
        (200, {"data": {}}),
        (200, {"data": {"ses_order": {}}}),
    ]
    # `now` is asked once for the deadline, then once at the end of every round:
    # the questions so far, round by round.
    tally: list[int] = []

    def now() -> float:
        tally.append(sum(p == "/api/session/active" for _m, p, _pw, _b in server.seen))
        return 0.0 if len(tally) <= 5 else 99.0

    wait(
        (h, proc),
        tmp_path,
        created(),
        ("working", WORKER, {}),
        timeout_ms=1_000,
        kind="opencode",
        now=now,
    )
    assert tally == [0, 0, 1, 2, 2, 2], "round 1 only waits, 2 and 3 ask, 4 and 5 do not"


def test_a_claude_worker_is_never_captured(herdr, tmp_path, opencode_server):
    _, proc = herdr
    proc.replies = {
        ("agent", "list"): {"result": {"agents": [WORKING]}},
        ("pane", "process-info"): process_info(tui_argv(opencode_server.port)),
    }
    clock = iter([0.0, 0.0, 0.0, 99.0])
    wait(
        herdr,
        tmp_path,
        created(),
        ("working", WORKER, {}),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert not proc.called_with("pane", "process-info"), proc.flat()


def test_the_timeout_reads_the_error_of_the_captured_session_over_the_server(
    served, tmp_path, monkeypatch
):
    h, proc, server = served
    monkeypatch.setattr(opencode_module, "session_error", lambda *a: pytest.fail("server answered"))
    server.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_1": {}}})
    failed = {"name": "APIError", "data": {"message": "No allowed providers", "statusCode": 404}}
    history = {"data": [{"type": "assistant", "error": failed}]}
    server.routes[("GET", "/api/session/ses_1/message")] = (200, history)
    result = open_order(h, proc, tmp_path)
    assert result["error"] == "agent_error: APIError: No allowed providers (404)"


def test_an_order_no_round_saw_running_is_looked_up_since_the_bell(served, tmp_path, monkeypatch):
    h, proc, _server = served
    proc.replies[("pane", "process-info")] = process_info(["opencode"])
    found: list[tuple] = []
    monkeypatch.setattr(opencode_module, "find_session", lambda *a: (found.append(a), "ses_2")[1])
    seen: list[tuple] = []
    monkeypatch.setattr(
        opencode_module, "session_error", lambda *a: (seen.append(a), "ProviderError: gone")[1]
    )
    before = time.time()
    assert open_order(h, proc, tmp_path)["error"] == "agent_error: ProviderError: gone"
    [(role, directory, rang_at)] = found
    assert (role, directory) == ("builder", ROOT)
    assert before <= rang_at <= time.time(), "the wall-clock time of the bell"
    assert seen == [("opencode", "ses_2", ROOT)]


def test_a_blocked_opencode_worker_is_neither_rung_nor_asked(served, tmp_path):
    h, proc, server = served
    proc.replies[("agent", "list")] = {
        "result": {"agents": [{**WORKING, "agent_status": "blocked"}]}
    }
    proc.replies[("agent", "read")] = "Allow this command?\n"
    assert open_order(h, proc, tmp_path)["error"] == "agent_blocked"
    assert server.seen == []
    assert not proc.called_with("agent", "prompt"), proc.flat()


def test_timeout_for_a_gone_worktree_creates_nothing(herdr, tmp_path, monkeypatch):
    """A wait call must not create a worktree merely to diagnose a timeout.

    `--worktree feat/gone` names a branch with no entry in `worktree list`
    (build mode failed earlier, or the operator cleaned it up). The timeout
    path only wants to know where the worker's session log might live; it
    must fall back to `root` and report `no_reply` without ever running
    `wt switch --create` -- that would leave a stray worktree and workspace
    as a side effect of merely diagnosing a timeout.
    """
    h, proc = herdr
    proc.replies = {
        ("agent", "list"): {"result": {"agents": [{"name": WORKER, "pane_id": "w1:p6"}]}},
        ("worktree", "list"): {"result": {"source": {"repo_root": str(ROOT)}, "worktrees": []}},
    }
    # `wt_switch`'s `runner` parameter defaults to the real `subprocess.run`,
    # bound once at import time -- monkeypatching the `subprocess` module
    # afterwards cannot intercept it. Spying on `wt_switch` itself is the
    # reliable way to prove `ensure_worktree`'s create step was never
    # reached, without risking a real `wt switch --create` subprocess.
    switch_calls: list[str] = []

    def spy_wt_switch(branch: str, *, cwd: object, runner: object = None) -> None:
        switch_calls.append(branch)

    monkeypatch.setattr("lean_herdr.adapters.worktree.wt_switch", spy_wt_switch)
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        (h, proc),
        tmp_path,
        created(),
        timeout_ms=1_000,
        worktree="feat/gone",
        now=lambda: next(clock),
    )
    assert result["error"] == "no_reply"
    assert switch_calls == [], "timeout diagnosis must not attempt `wt switch --create`"
    assert not proc.called_with("worktree", "open"), (
        "timeout diagnosis must not register a workspace with herdr either"
    )


def test_a_broken_chain_is_never_success_by_silence(herdr, tmp_path):
    """A destroyed log must not look like 'nothing to do'."""
    log(tmp_path, created(), ("working", WORKER, {}))
    first, _second = sorted(
        p for p in (tmp_path / TASK_ID / "events").iterdir() if p.suffix == ".json"
    )
    first.unlink()
    h, _ = herdr
    result = await_task(
        AwaitRequest(role="builder", kind="claude", task_id=TASK_ID, timeout_ms=1000),
        herdr=h,
        root=ROOT,
        orders_dir=tmp_path,
        sleep=lambda _s: None,
    )
    assert result["ok"] is False
    assert result["error"].startswith("chain_broken")
    assert result["bound"] is None


def test_an_unknown_task_id_neither_waits_nor_rings(herdr, tmp_path):
    """append() renamed the finished file into place before it returned."""
    _, proc = herdr
    result = wait(herdr, tmp_path)
    assert result["error"] == "task_not_found"
    assert not proc.called_with("agent", "prompt")


def test_await_surfaces_a_broken_state_dir_before_the_loop(monkeypatch, tmp_path, herdr):
    """`state_dir(root)` is resolved ONCE, before the loop (dispatch.py:396) --
    its own OrderLogError (a second clone under the same basename, the way
    test_orderlog.py's test_a_second_clone_under_the_same_name_is_an_error_
    not_a_dodge triggers it) must surface as the await result, never as a
    crash and never as a silent no_reply."""
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    state_dir(tmp_path / "one" / "repo")
    h, _ = herdr
    result = await_task(
        AwaitRequest(role="builder", kind="claude", task_id=TASK_ID, timeout_ms=1000),
        herdr=h,
        root=tmp_path / "two" / "repo",
        sleep=lambda _s: None,
    )
    assert result["ok"] is False
    assert result["error"].startswith("state_root_mismatch")
    assert result["bound"] is None


def test_an_unknown_state_never_counts_as_success(herdr, tmp_path):
    """A format change in the log runs into the timeout, not into an ok."""
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("vanished", WORKER, {}),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert result["ok"] is False and result["error"] == "no_reply"


def test_await_without_task_id_is_a_usage_error(capsys):
    """Exit 0 and one JSON line, even on a typo -- otherwise the
    orchestrator sees nothing at all."""
    code = main(["builder", "--kind", "claude", "--await"])
    assert code == 0
    result = json.loads(capsys.readouterr().out.strip())
    assert result["ok"] is False
    assert result["error"] == "usage_error: --await needs --task-id"


def test_build_mode_without_model_is_a_usage_error(capsys, monkeypatch, tmp_path):
    """The root is stubbed because `main()` reads the config first now.

    Without the stub this asks the CHECKED-IN
    `.lean-ctx/lean-herdr/config.toml` whether it fills `--model`, and the
    day an operator uncomments `[roles.builder].model` the test turns red
    for a reason that has nothing to do with what it asserts. `tmp_path`
    has no config, so the flag is genuinely missing.
    """
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: tmp_path)
    code = main(["builder", "--kind", "claude"])
    assert code == 0
    result = json.loads(capsys.readouterr().out.strip())
    assert result["error"].startswith("usage_error: build mode needs --model")


AWAIT = ["builder", "--kind", "claude", "--await", "--task-id", TASK_ID]
BUILD = ["builder", "--kind", "claude", "--model", "sonnet", "--role-file", "roles/builder.md"]


@pytest.mark.parametrize(
    "argv, offender",
    [
        pytest.param([*AWAIT, "--model", "sonnet"], "--model", id="model in await"),
        pytest.param(
            [*AWAIT, "--role-file", "roles/builder.md"],
            "--role-file",
            id="role-file in await",
        ),
        pytest.param([*AWAIT, "--profile", "minimal"], "--profile", id="profile in await"),
        pytest.param([*BUILD, "--timeout-ms", "1000"], "--timeout-ms", id="timeout-ms in build"),
        pytest.param([*BUILD, "--task-id", TASK_ID], "--task-id", id="task-id in build"),
        pytest.param([*AWAIT, "--timeout-ms", "0"], "--timeout-ms", id="timeout-ms zero"),
        pytest.param([*AWAIT, "--timeout-ms", "-5"], "--timeout-ms", id="timeout-ms negative"),
    ],
)
def test_a_flag_of_the_other_mode_is_a_usage_error(argv, offender, capsys, monkeypatch, tmp_path):
    """argparse takes every flag in every mode -- and the wrong-mode ones then
    vanish without a word.

    `--timeout-ms` says "only with --await" in its own help and was accepted
    in build mode; `--model`, `--role-file` and `--profile` were accepted
    under `--await`. `--timeout-ms 0` bought exactly one ring and an immediate
    `no_reply`. The subprocess guard is part of the contract: a usage error is
    decided before anything reaches Herdr or a pane.

    Git is the one exception now, and `canonical_root` is stubbed rather than
    forbidden because of it: main() reads the config BEFORE missing_flags(),
    since the file can satisfy --model and --kind, and resolving the repo
    root for it starts `git rev-parse`. The stub keeps that off the guard
    without softening what the guard is actually for -- no agent, no pane,
    no launch past a usage error.
    """

    def _forbidden(*args, **kwargs):
        pytest.fail(f"a usage error must never reach a real subprocess: {args!r}")

    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: tmp_path)
    monkeypatch.setattr("subprocess.run", _forbidden)
    monkeypatch.setattr("subprocess.Popen", _forbidden)

    code = main(argv)

    assert code == 0
    result = json.loads(capsys.readouterr().out.strip())
    assert result["ok"] is False
    assert result["error"].startswith("usage_error: "), result["error"]
    assert offender in result["error"], result["error"]


@pytest.mark.parametrize(("flags", "expected"), [((), None), (("--timeout-ms", "90000"), 90_000)])
def test_main_hands_timeout_ms_on_only_when_it_is_given(flags, expected, monkeypatch, capsys):
    """None is a value of its own: it leaves the end of the wait to the limits of `[await]`."""
    seen: list[AwaitRequest] = []

    def spy(request, **_kwargs):
        seen.append(request)
        return {"ok": True}

    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: ROOT)
    monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", spy)

    main(["builder", "--kind", "claude", "--await", "--task-id", TASK_ID, *flags])
    capsys.readouterr()

    assert seen[0].timeout_ms == expected


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["builder"], id="kind missing"),
        pytest.param(["--kind", "claude", "--await", "--task-id", TASK_ID], id="role missing"),
        pytest.param(["builder", "--kind", "cursor"], id="kind unknown"),
        pytest.param(["builder", "--kind", "claude", "--nope"], id="flag unknown"),
    ],
)
def test_argparse_failures_land_on_stdout_like_every_other_error(
    argv, capsys, monkeypatch, tmp_path
):
    """argparse would end the process with exit 2 and one line on STDERR.

    The orchestrator reads `ok` on stdout and would see no output at all --
    so the parser error takes the same shape as missing_flags().

    The root is an empty directory: main() reads `[roles.<role>].kind` from the
    config under canonical_root(), which from a worktree is the live checkout.
    A kind set there answers `--kind` and the call goes on to dispatch.
    """
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: tmp_path)
    code = main(argv)
    assert code == 0
    captured = capsys.readouterr()
    assert captured.err == "", "argparse must not write the usage line to stderr"
    result = json.loads(captured.out.strip())
    assert result["ok"] is False
    assert result["error"].startswith("usage_error: ")


def test_help_keeps_working(capsys):
    """Only the error path is redirected -- --help still prints and exits 0."""
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    assert "lean-herdr dispatch" in capsys.readouterr().out


def test_an_order_can_be_created_from_a_plain_process(tmp_path):
    """The gap section 6 of the ctx_task spec conceded: closed."""
    result = create_order(
        OrderRequest(to_agent=WORKER, message="build the order log"),
        root=ROOT,
        orders_dir=tmp_path,
    )
    assert result["ok"] is True
    assert result["task_id"].startswith("o-")
    order = fold(read_events(result["task_id"], orders=tmp_path))
    assert order.to_agent == WORKER
    assert order.from_agent == ORCHESTRATOR_AGENT
    assert order.description == "build the order log"
    assert order.state == "created"


def test_an_order_can_name_its_predecessor(tmp_path):
    first = create_order(
        OrderRequest(to_agent=WORKER, message="a"), root=ROOT, orders_dir=tmp_path
    )["task_id"]
    second = create_order(
        OrderRequest(to_agent=WORKER, message="b", after=first),
        root=ROOT,
        orders_dir=tmp_path,
    )
    assert fold(read_events(second["task_id"], orders=tmp_path)).after == first


def test_a_predecessor_nobody_wrote_is_refused(tmp_path):
    """Silently folding in nothing would lose the wording without a word."""
    result = create_order(
        OrderRequest(to_agent=WORKER, message="b", after="o-nope"),
        root=ROOT,
        orders_dir=tmp_path,
    )
    assert result == {"ok": False, "error": "task_not_found: o-nope"}


def test_the_answer_is_an_event_of_its_own(tmp_path):
    """ctx_task hid it in an update message; here it stands under its kind."""
    task = create_order(OrderRequest(to_agent=WORKER, message="a"), root=ROOT, orders_dir=tmp_path)[
        "task_id"
    ]
    append(task, "input-required", WORKER, {"message": "which branch?"}, orders=tmp_path)
    result = answer_order(task, "feat/x, off main", root=ROOT, orders_dir=tmp_path)
    assert result["ok"] is True
    order = fold(read_events(task, orders=tmp_path))
    assert order.state == "working", "the order returns to working on its own"
    assert message_from(order, ORCHESTRATOR_AGENT) == "feat/x, off main"


def test_an_answer_to_a_question_nobody_asked_is_refused(tmp_path):
    task = create_order(OrderRequest(to_agent=WORKER, message="a"), root=ROOT, orders_dir=tmp_path)[
        "task_id"
    ]
    result = answer_order(task, "unasked", root=ROOT, orders_dir=tmp_path)
    assert result["ok"] is False
    assert "not input-required" in result["error"]
    assert len(read_events(task, orders=tmp_path)) == 1, "nothing was appended"


def test_the_full_question_cycle_ends_in_a_completion(herdr, tmp_path):
    """The wait mode returns on the question, and again on the answer's outcome."""
    task = create_order(OrderRequest(to_agent=WORKER, message="a"), root=ROOT, orders_dir=tmp_path)[
        "task_id"
    ]
    append(task, "working", WORKER, {}, orders=tmp_path)
    append(task, "input-required", WORKER, {"message": "which branch?"}, orders=tmp_path)
    h, _ = herdr
    asked = await_task(
        AwaitRequest(role="builder", kind="claude", task_id=task, timeout_ms=1000),
        herdr=h,
        root=ROOT,
        orders_dir=tmp_path,
        sleep=lambda _s: None,
    )
    assert asked["error"] == "input_required"
    assert asked["message"] == "which branch?"
    answer_order(task, "feat/x", root=ROOT, orders_dir=tmp_path)
    append(task, "completed", WORKER, {"message": "done"}, orders=tmp_path)
    done = await_task(
        AwaitRequest(role="builder", kind="claude", task_id=task, timeout_ms=1000),
        herdr=h,
        root=ROOT,
        orders_dir=tmp_path,
        sleep=lambda _s: None,
    )
    assert done["ok"] is True
    assert done["message"] == "done"


def test_cancel_closes_a_stuck_order(tmp_path):
    task = create_order(OrderRequest(to_agent=WORKER, message="a"), root=ROOT, orders_dir=tmp_path)[
        "task_id"
    ]
    result = cancel_order(task, "run broke off", root=ROOT, orders_dir=tmp_path)
    assert result["ok"] is True
    assert fold(read_events(task, orders=tmp_path)).state == "canceled"


def test_cancel_refuses_an_order_that_is_already_terminal(tmp_path):
    task = create_order(OrderRequest(to_agent=WORKER, message="a"), root=ROOT, orders_dir=tmp_path)[
        "task_id"
    ]
    append(task, "completed", WORKER, {"message": "done"}, orders=tmp_path)
    result = cancel_order(task, "too late", root=ROOT, orders_dir=tmp_path)
    assert result["ok"] is False
    assert "already completed" in result["error"]


def test_cancel_of_an_unknown_order_is_not_found(tmp_path):
    assert cancel_order("o-nope", "x", root=ROOT, orders_dir=tmp_path)["error"] == (
        "task_not_found"
    )


def report_done_after_the_first_look(monkeypatch, orders, task):
    """`report done` lands between a command's look at the log and its own event."""
    landed = []

    def look(task_id, **kwargs):
        events = read_events(task_id, **kwargs)
        if not landed:
            landed.append(True)
            append(task, "completed", WORKER, {"message": "done"}, orders=orders)
        return events

    monkeypatch.setattr("lean_herdr.orders.ordercmd.read_events", look)


def test_cancel_does_not_close_an_order_that_was_done_in_between(tmp_path, monkeypatch):
    log(tmp_path, created(), ("working", WORKER, {}))
    report_done_after_the_first_look(monkeypatch, tmp_path, TASK_ID)
    result = cancel_order(TASK_ID, "abort", root=ROOT, orders_dir=tmp_path)
    assert (result["ok"], result.get("state")) == (False, "completed")
    assert result["error"] == f"usage_error: {TASK_ID} is already completed"
    assert [event.kind for event in read_events(TASK_ID, orders=tmp_path)][-1] == "completed"


def test_answer_order_writes_nothing_behind_an_order_done_in_between(tmp_path, monkeypatch):
    log(tmp_path, created(), ("input-required", WORKER, {"message": "which branch?"}))
    report_done_after_the_first_look(monkeypatch, tmp_path, TASK_ID)
    result = answer_order(TASK_ID, "reply", root=ROOT, orders_dir=tmp_path)
    assert (result["ok"], result.get("state")) == (False, "completed")
    assert "not input-required" in result["error"]
    assert [event.kind for event in read_events(TASK_ID, orders=tmp_path)][-1] == "completed"


@pytest.mark.parametrize(
    ("command", "before", "kind"),
    [(cancel_order, "working", "canceled"), (answer_order, "input-required", "answered")],
    ids=["cancel", "answer"],
)
def test_a_note_in_between_costs_a_second_attempt_and_not_the_command(
    tmp_path, monkeypatch, command, before, kind
):
    log(tmp_path, created(), (before, WORKER, {"message": "which branch?"}))
    looks = []

    def look(task_id, **kwargs):
        events = read_events(task_id, **kwargs)
        looks.append(len(events))
        if len(looks) == 1:
            append(TASK_ID, "note", WORKER, {"message": "still here"}, orders=tmp_path)
        return events

    monkeypatch.setattr("lean_herdr.orders.ordercmd.read_events", look)
    assert command(TASK_ID, "a word", root=ROOT, orders_dir=tmp_path)["ok"] is True
    assert looks == [2, 3]
    kinds = [event.kind for event in read_events(TASK_ID, orders=tmp_path)]
    assert kinds == ["created", before, "note", kind], "written once, behind the note"


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["order", "--message", "x"], "order needs --to"),
        (["order", "--to", "builder-feat-x"], "order needs --message"),
        (
            ["order", "--to", "b", "--message", "x", "--kind", "claude"],
            "`order` does not take --kind",
        ),
        (
            ["order", "--to", "b", "--message", "x", "--task-id", "o-1"],
            "`order` does not take --task-id",
        ),
        (["cancel", "--message", "x"], "cancel needs --task-id"),
        (["answer", "--task-id", "o-1"], "answer needs --message"),
        (
            ["answer", "--task-id", "o-1", "--message", "x", "--to", "b"],
            "`answer` does not take --to",
        ),
        (["builder", "--to", "b"], "--to belongs to a log command"),
        (["builder", "--model", "m", "--role-file", "r"], "--kind is required"),
        (
            ["remember", "--key", "k", "--message", "x", "--to", "builder"],
            "`remember` does not take --to",
        ),
        (["order", "--to", "b", "--message", "x", "--key", "k"], "--key belongs to `remember`"),
    ],
)
def test_the_modes_do_not_take_each_others_flags(argv, expected, capsys, monkeypatch, tmp_path):
    """Same stub, same reason as `test_build_mode_without_model_...`: the
    `--kind is required` row would be answered by a checked-in
    `[default].kind` instead of failing, and this test is about the flags,
    not about the operator's file."""
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: tmp_path)
    assert main(argv) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False
    assert expected in answer["error"]


def test_answer_of_an_unknown_order_is_not_found(tmp_path):
    """cancel_order's twin (test_cancel_of_an_unknown_order_is_not_found)
    was already covered; answer_order's own task_not_found branch
    (ordercmd.py:115) was not."""
    result = answer_order("o-nope", "x", root=ROOT, orders_dir=tmp_path)
    assert result["ok"] is False
    assert result["error"] == "task_not_found"


def test_create_order_refuses_a_predecessor_with_a_broken_chain(tmp_path):
    """A tampered `--after` log must come back as the documented error line
    -- never as task_not_found and never as a crash. `read_events(req.after,
    ...)` raises before create_order() ever reaches its own append()."""
    log(tmp_path, created(), ("working", WORKER, {}))
    first, _second = sorted(
        p for p in (tmp_path / TASK_ID / "events").iterdir() if p.suffix == ".json"
    )
    first.unlink()
    result = create_order(
        OrderRequest(to_agent=WORKER, message="b", after=TASK_ID),
        root=ROOT,
        orders_dir=tmp_path,
    )
    assert result["ok"] is False
    assert result["error"].startswith("chain_broken")


def test_answer_order_surfaces_a_broken_chain(tmp_path):
    """A destroyed log must not look like 'nothing to do' -- the write
    path's own twin of test_a_broken_chain_is_never_success_by_silence."""
    log(
        tmp_path,
        created(),
        ("working", WORKER, {}),
        ("input-required", WORKER, {"message": "which branch?"}),
    )
    first, *_rest = sorted(
        p for p in (tmp_path / TASK_ID / "events").iterdir() if p.suffix == ".json"
    )
    first.unlink()
    result = answer_order(TASK_ID, "reply", root=ROOT, orders_dir=tmp_path)
    assert result["ok"] is False
    assert result["error"].startswith("chain_broken")


def test_cancel_order_surfaces_a_broken_chain(tmp_path):
    log(tmp_path, created(), ("working", WORKER, {}))
    first, _second = sorted(
        p for p in (tmp_path / TASK_ID / "events").iterdir() if p.suffix == ".json"
    )
    first.unlink()
    result = cancel_order(TASK_ID, "abort", root=ROOT, orders_dir=tmp_path)
    assert result["ok"] is False
    assert result["error"].startswith("chain_broken")


@pytest.fixture
def main_root(tmp_path, monkeypatch):
    """Isolate main()'s own state_dir() resolution under tmp_path.

    main() never takes an `orders_dir` -- create_order/answer_order/
    cancel_order fall back to `state_dir(root)`, which layers
    `lean_ctx_data_dir()` under `canonical_root()`. Pinning both, the same
    way test_the_build_mode_reads_the_registry_the_data_dir_points_at pins
    the data dir, is the only way to drive main() end to end without ever
    touching the real lean-ctx install.
    """
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    return root


def _one_json_line(capsys) -> dict:
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    return json.loads(lines[0])


def test_main_routes_order_into_create_order(main_root, capsys):
    """The headline capability, driven through main() end to end: no test
    exercised dispatch.py's routing into create_order()/answer_order()/
    cancel_order() before (dispatch.py:635/645/649) -- every prior main()
    test stopped inside missing_flags(). This one writes a real event and
    reads it back the way the orchestrator would."""
    code = main(["order", "--to", WORKER, "--message", "build the thing"])
    assert code == 0
    result = _one_json_line(capsys)
    assert result["ok"] is True
    order = fold(read_events(result["task_id"], orders=state_dir(main_root)))
    assert order.to_agent == WORKER
    assert order.from_agent == ORCHESTRATOR_AGENT
    assert order.description == "build the thing"


def test_main_routes_from_and_after_through_to_the_event(main_root, capsys):
    """`--from` and `--after` are the two order-only flags the headline
    test above does not touch -- both must reach the written event."""
    main(["order", "--to", WORKER, "--message", "a"])
    first = _one_json_line(capsys)["task_id"]

    code = main(
        [
            "order",
            "--to",
            WORKER,
            "--message",
            "b",
            "--after",
            first,
            "--from",
            "reviewer-feat-x",
        ]
    )
    assert code == 0
    result = _one_json_line(capsys)
    order = fold(read_events(result["task_id"], orders=state_dir(main_root)))
    assert order.from_agent == "reviewer-feat-x"
    assert order.after == first


def test_main_routes_the_plan_fields_through_to_the_event(main_root, monkeypatch, capsys):
    # No repository here: the spec names no card, and the target is the work branch.
    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: "# A spec\n")
    code = main(
        [
            "order",
            "--to",
            WORKER,
            "--message",
            "plan it",
            "--plan",
            "shop",
            "--step",
            "plan",
            "--spec",
            "docs/specs/shop-design.md",
        ]
    )
    assert code == 0
    result = _one_json_line(capsys)
    order = fold(read_events(result["task_id"], orders=state_dir(main_root)))
    assert (order.plan, order.step, order.plan_task, order.spec) == (
        "shop",
        "plan",
        None,
        "docs/specs/shop-design.md",
    )


def test_main_refuses_bad_plan_flags_before_the_log(main_root, capsys):
    main(["order", "--to", WORKER, "--message", "x", "--plan", "shop", "--step", "implement"])
    assert _one_json_line(capsys) == {
        "ok": False,
        "error": "usage_error: --step implement needs --plan-task",
    }
    assert task_ids(orders=state_dir(main_root)) == []


def test_main_writes_an_order_outside_a_plan_with_its_step(main_root, capsys):
    main(["order", "--to", WORKER, "--message", "x", "--step", "review"])
    answer = _one_json_line(capsys)
    assert answer["ok"] is True
    order = fold(read_events(answer["task_id"], orders=state_dir(main_root)))
    assert (order.plan, order.step, order.plan_task) == (None, "review", None)


@pytest.mark.parametrize(
    "argv",
    [
        ["answer", "--task-id", TASK_ID, "--message", "m", "--plan", "shop"],
        ["cancel", "--task-id", TASK_ID, "--message", "m", "--step", "plan"],
        ["remember", "--key", "k", "--message", "m", "--plan-task", "3"],
    ],
)
def test_plan_flags_belong_to_order_alone(main_root, capsys, argv):
    main(argv)
    result = _one_json_line(capsys)
    assert result["ok"] is False
    assert "does not take" in result["error"]


def test_main_routes_answer_into_answer_order(main_root, capsys):
    main(["order", "--to", WORKER, "--message", "a"])
    task = _one_json_line(capsys)["task_id"]
    append(
        task,
        "input-required",
        WORKER,
        {"message": "which branch?"},
        orders=state_dir(main_root),
    )

    code = main(["answer", "--task-id", task, "--message", "feat/x, off main"])
    assert code == 0
    result = _one_json_line(capsys)
    assert result["ok"] is True
    order = fold(read_events(task, orders=state_dir(main_root)))
    assert order.state == "working"
    assert message_from(order, ORCHESTRATOR_AGENT) == "feat/x, off main"


def test_main_routes_cancel_into_cancel_order(main_root, capsys):
    main(["order", "--to", WORKER, "--message", "a"])
    task = _one_json_line(capsys)["task_id"]

    code = main(["cancel", "--task-id", task, "--message", "run broke off"])
    assert code == 0
    result = _one_json_line(capsys)
    assert result["ok"] is True
    order = fold(read_events(task, orders=state_dir(main_root)))
    assert order.state == "canceled"
    assert message_from(order, ORCHESTRATOR_AGENT) == "run broke off"


def test_main_routes_remember_into_remember_branch(main_root, capsys, monkeypatch):
    """The fourth end-to-end routing test (5ff483b covered order/answer/
    cancel) -- dispatch.py:694 was a MISS under sys.settrace, the same gap
    that review raised for the other three. A transposed --key/--message
    would ship green without this. `LeanCtx` is swapped for a recording
    stub -- the CLI never lets a client override through, unlike
    remember_branch() itself, so this is the only seam available."""
    calls = []

    class Recording:
        def __init__(self, root):
            self.root = root

        def knowledge_remember(self, *, key, value, category="decisions"):
            calls.append({"key": key, "value": value, "category": category})
            return CtxResponse(True)

    monkeypatch.setattr("lean_herdr.workers.dispatch.LeanCtx", Recording)

    code = main(["remember", "--key", "lean-herdr/feat-x", "--message", "one sentence"])

    assert code == 0
    result = _one_json_line(capsys)
    assert result["ok"] is True
    assert result["key"] == "lean-herdr/feat-x"
    assert result["remembered"] is True
    assert calls == [{"key": "lean-herdr/feat-x", "value": "one sentence", "category": "decisions"}]


def test_remember_reports_success_even_when_lean_ctx_is_missing():
    """A memory entry is not the deliverable -- a green branch stays green."""

    class Absent(LeanCtx):
        def knowledge_remember(self, **_kwargs):
            return CtxResponse(False, error="unavailable")

    result = remember_branch("lean-herdr/feat-x", "one sentence", root=ROOT, client=Absent(ROOT))
    assert result["ok"] is True
    assert result["remembered"] is False
    assert result["reason"] == "unavailable"


def test_remember_needs_a_key_and_a_message(capsys):
    assert main(["remember", "--message", "x"]) == 0
    assert "remember needs --key" in json.loads(capsys.readouterr().out)["error"]


# -- the session binding (plan D) -----------------------------------------------------


def bound_to(monkeypatch) -> list[str]:
    """`hooks.bind` recorded instead of run: the agents it was called for."""
    seen: list[str] = []
    monkeypatch.setattr("lean_herdr.providers.hooks.bind", seen.append)
    return seen


def bound() -> list[tuple[str, str]]:
    """What `session_bind` holds after the wait."""
    con = store.connect()
    found = [(row["session_id"], row["agent"]) for row in store.bound_sessions(con)]
    con.close()
    return found


def test_a_finished_opencode_order_binds_its_worker(herdr, tmp_path, monkeypatch):
    seen = bound_to(monkeypatch)
    done = ("completed", WORKER, {"message": "done"})
    assert wait(herdr, tmp_path, created(), done, kind="opencode")["ok"] is True
    assert seen == [WORKER]


def test_an_order_that_is_not_found_still_passes_the_binding(herdr, tmp_path, monkeypatch):
    seen = bound_to(monkeypatch)
    assert wait(herdr, tmp_path, kind="opencode")["error"] == "task_not_found"
    assert len(seen) == 1


def test_the_deadline_binds_the_session_captured_while_waiting(served, tmp_path):
    h, proc, server = served
    store.connect().close()  # the store the provider choice made; a binding never makes it
    server.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_order": {}}})
    result = open_order(h, proc, tmp_path)
    assert result["error"] == "no_reply"
    assert bound() == [("ses_order", WORKER)]
    assert result["bound"] is True, "the real hooks.bind's answer rides on the result"


def test_a_blocked_opencode_worker_is_bound_and_otherwise_left_alone(served, tmp_path):
    """The start's session file is all the hook reads: no ring, no server, no second listing."""
    h, proc, server = served
    store.connect().close()
    proc.replies[("agent", "list")] = {
        "result": {"agents": [{**WORKING, "agent_status": "blocked"}]}
    }
    proc.replies[("agent", "read")] = "Allow this command?\n"
    session_path(WORKER).write_text("ses_start", encoding="utf-8")
    assert open_order(h, proc, tmp_path)["error"] == "agent_blocked"
    assert bound() == [("ses_start", WORKER)]
    assert server.seen == [] and not proc.called_with("agent", "prompt")
    assert len([c for c in proc.calls if c[1:3] == ["agent", "list"]]) == 1


def test_a_claude_worker_is_never_bound(herdr, tmp_path, monkeypatch):
    seen = bound_to(monkeypatch)
    wait(herdr, tmp_path, created(), ("completed", WORKER, {"message": "done"}))
    assert seen == []


# -- `bound` on every answer (plan C) ------------------------------------------------


@pytest.mark.parametrize("answer", [True, False, None])
def test_the_wait_says_whether_the_opencode_session_was_bound(herdr, tmp_path, monkeypatch, answer):
    monkeypatch.setattr("lean_herdr.providers.hooks.bind", lambda _agent: answer)
    done = ("completed", WORKER, {"message": "done"})
    assert wait(herdr, tmp_path, created(), done, kind="opencode")["bound"] is answer


@pytest.mark.parametrize(
    ("events", "error"),
    [
        ((), "task_not_found"),
        ((("completed", WORKER, {"message": "done"}),), None),
        ((("failed", WORKER, {"message": "x"}),), "agent_failed: x"),
        ((("canceled", WORKER, {}),), "task_canceled"),
        ((("input-required", WORKER, {"message": "which?"}),), "input_required"),
    ],
)
def test_every_answer_of_a_claude_wait_carries_bound_none(herdr, tmp_path, events, error):
    """Nothing is bound for claude -- and the key is there all the same (spec C 7)."""
    logged = (created(), *events) if events else ()
    result = wait(herdr, tmp_path, *logged)
    assert result.get("error") == error
    assert "bound" in result and result["bound"] is None


# -- a follow-up wait (plan C) ---------------------------------------------------------


def test_a_follow_up_wait_on_a_started_order_rings_nobody(herdr, tmp_path):
    """The worker runs the order already: a typed bell would queue a second turn (spec C 4)."""
    _, proc = herdr
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("working", WORKER, {}),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert result["error"] == "no_reply"
    assert not proc.called_with("agent", "prompt"), proc.flat()


def test_a_follow_up_wait_on_a_started_opencode_order_floors_its_search_at_the_order(
    served, tmp_path, monkeypatch
):
    """No bell of its own: the store search starts at the order's `created` event.

    The order's session came from the FIRST wait's bell, before this call began -- a floor at
    this call's start would miss it and answer `no_reply`. No floor at all would let an older
    order's session of the role in the worktree answer for this one.
    """
    h, proc, _server = served
    proc.replies[("pane", "process-info")] = process_info(["opencode"])  # no server to ask
    log(tmp_path, created(), ("working", WORKER, {}))
    stamp = parse_time(read_events(TASK_ID, orders=tmp_path)[0].at)
    assert stamp is not None
    created_at = stamp.timestamp()
    db = tmp_path / "opencode.db"
    con = sqlite3.connect(db)
    with con:
        con.execute(
            "CREATE TABLE session_v2 (id TEXT PRIMARY KEY, agent TEXT, directory TEXT,"
            " time_created INTEGER)"
        )
        # The first wait's bell made it: after `created`, before this call.
        con.execute(
            "INSERT INTO session_v2 VALUES (?, ?, ?, ?)",
            ("ses_own", "builder", str(ROOT), int(time.time() * 1000)),
        )
    con.close()
    since: list[float] = []

    def search(role, root, at):
        since.append(at)
        return REAL_FIND_SESSION(role, root, at, db_path=db)

    monkeypatch.setattr(opencode_module, "find_session", search)
    monkeypatch.setattr(opencode_module, "session_error", lambda _k, ses, _r: f"Gone: {ses}")
    time.sleep(0.01)  # this call starts strictly after the order's session
    clock = iter([0.0, 0.0, 99.0])
    result = wait((h, proc), tmp_path, timeout_ms=1_000, kind="opencode", now=lambda: next(clock))
    assert result["error"] == "agent_error: Gone: ses_own"
    assert not proc.called_with("agent", "prompt"), proc.flat()
    assert since == [created_at]


def test_a_wait_after_an_answer_rings_the_worker(herdr, tmp_path):
    """After `answered` the worker sits idle until the bell -- that wait rings as before."""
    _, proc = herdr
    clock = iter([0.0, 0.0, 99.0])
    wait(
        herdr,
        tmp_path,
        created(),
        ("working", WORKER, {}),
        ("input-required", WORKER, {"message": "which?"}),
        ("answered", "orchestrator", {"message": "this one"}),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert len([c for c in proc.calls if c[1:3] == ["agent", "prompt"]]) == 1


# -- agent_gone (spec A 4) ------------------------------------------------------------

GONE = {"result": {"agents": [{"name": "orch", "pane_id": "w1:p4"}]}}


def test_a_worker_missing_from_two_answered_rounds_is_agent_gone(herdr, tmp_path):
    _, proc = herdr
    proc.replies = {("agent", "list"): GONE}
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("working", WORKER, {}),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert result["ok"] is False and result["error"] == "agent_gone"
    assert result["state"] == "working" and "detail" not in result
    assert "bound" in result and result["bound"] is None


def test_one_round_without_the_worker_is_not_yet_agent_gone(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    back = {"result": {"agents": [{"name": WORKER, "pane_id": "w1:p6"}]}}
    proc = ScriptedProc(script={("agent", "list"): (0.0, [GONE, back, GONE])})
    clock = iter([0.0, 0.0, 0.0, 99.0])
    result = wait(
        (Herdr(runner=proc), proc), tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock)
    )
    assert result["error"] == "no_reply"


def test_a_round_herdr_did_not_answer_counts_for_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    silent = Completed(returncode=1, stderr="server_not_running")
    proc = ScriptedProc(script={("agent", "list"): (0.0, [GONE, silent])})
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        (Herdr(runner=proc), proc), tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock)
    )
    assert result["error"] == "no_reply"


def test_the_dialog_check_reads_the_rounds_listing(herdr, tmp_path):
    _, proc = herdr
    clock = iter([0.0, 0.0, 0.0, 99.0])
    wait(herdr, tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock))
    lists = [c for c in proc.calls if c[1:3] == ["agent", "list"]]
    assert len(lists) == 4, "one per round, three rounds, and one after the deadline"


def test_agent_gone_carries_the_sessions_error_as_detail(herdr, tmp_path, monkeypatch):
    _, proc = herdr
    proc.replies = {("agent", "list"): GONE}
    monkeypatch.setattr(
        opencode_module, "last_error", lambda *a, **kw: "APIError: User not found. (401)"
    )
    clock = iter([0.0, 0.0, 99.0])
    result = wait(herdr, tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock))
    assert result["error"] == "agent_gone"
    assert result["detail"] == "APIError: User not found. (401)"


def test_a_gone_claude_worker_carries_its_sessions_error_from_the_round_it_was_seen(
    monkeypatch, tmp_path
):
    """The listing that ends the wait no longer names the worker, so its session id comes
    from the last round that did -- `last_error` itself reads the real transcript."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    seen = {
        "result": {
            "agents": [{"name": WORKER, "pane_id": "w1:p6", "agent_session": {"value": "sid9"}}]
        }
    }
    proc = ScriptedProc(script={("agent", "list"): (0.0, [seen, GONE, GONE])})
    monkeypatch.setenv("HOME", str(tmp_path))
    store = tmp_path / ".claude" / "projects" / str(ROOT.resolve()).replace("/", "-")
    store.mkdir(parents=True)
    failure = {"name": "APIError", "data": {"message": "User not found.", "statusCode": 401}}
    (store / "sid9.jsonl").write_text(
        json.dumps({"role": "assistant", "error": failure}) + "\n", encoding="utf-8"
    )
    clock = iter([0.0, 0.0, 0.0, 99.0])
    result = wait(
        (Herdr(runner=proc), proc), tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock)
    )
    assert result["error"] == "agent_gone"
    assert result["detail"] == "APIError: User not found. (401)"


def test_a_worker_that_was_never_built_ends_in_agent_gone_not_at_the_deadline(herdr, tmp_path):
    _, proc = herdr
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(to_agent="builder-never-built"),
        timeout_ms=300_000,
        now=lambda: next(clock),
    )
    assert result["error"] == "agent_gone"
    assert len([c for c in proc.calls if c[1:3] == ["agent", "prompt"]]) == 1


# -- progress notes (spec A) ------------------------------------------------------------

#: Wall-clock seconds at the start of a note test; the monotonic clock starts at 0.
BASE = 1_790_000_000.0


def stamp(seconds: float) -> str:
    """`at` of an event written `seconds` after BASE, in the log's own format."""
    return datetime.fromtimestamp(BASE + seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def noted_wait(
    herdr, tmp_path, *, notes=(), complete_at=None, timeout_ms=600_000, old_note=None, **rest
):
    """A started order, waited for on clocks the test moves itself.

    One round per minute. `notes` are seconds after the start: each note is written
    once the clock reaches it, the worker's `completed` once `complete_at` is reached.
    `old_note` is a note already in the log when the call starts, that many seconds old.
    """
    begun = 0 if old_note is None else -old_note
    kind, actor, payload = created()
    append(TASK_ID, kind, actor, payload, orders=tmp_path, at=stamp(begun))
    append(TASK_ID, "working", WORKER, {}, orders=tmp_path, at=stamp(begun))
    if old_note is not None:
        append(TASK_ID, "note", WORKER, {"message": "old"}, orders=tmp_path, at=stamp(begun))
    clock = Clock()
    pending = sorted(notes)
    finished = False

    def sleep(seconds):
        nonlocal finished
        clock.sleep(seconds)
        while pending and pending[0] <= clock.t:
            at = stamp(pending.pop(0))
            append(TASK_ID, "note", WORKER, {"message": "still at it"}, orders=tmp_path, at=at)
        if complete_at is not None and not finished and clock.t >= complete_at:
            append(
                TASK_ID,
                "completed",
                WORKER,
                {"message": "done"},
                orders=tmp_path,
                at=stamp(clock.t),
            )
            finished = True

    h, _ = herdr
    result = await_task(
        AwaitRequest(role="builder", kind="claude", task_id=TASK_ID, timeout_ms=timeout_ms),
        herdr=h,
        root=ROOT,
        orders_dir=tmp_path,
        interval_s=60.0,
        sleep=sleep,
        now=clock.now,
        wall=lambda: BASE + clock.t,
        **rest,
    )
    return result, clock


def test_without_a_note_the_wait_ends_at_the_deadline_as_before(herdr, tmp_path):
    result, clock = noted_wait(herdr, tmp_path)
    assert result["error"] == "no_reply"
    assert clock.t == 600
    assert result["last_note_age_min"] is None


def test_a_fresh_note_does_not_extend_the_wait(herdr, tmp_path):
    """The call waits `timeout_ms` once; a note younger than the age limit buys nothing."""
    result, clock = noted_wait(herdr, tmp_path, notes=(30,), timeout_ms=90_000)
    assert result["error"] == "no_reply"
    assert clock.t == 120
    assert result["last_note_age_min"] is not None


def test_a_note_is_no_reason_to_ring_again(herdr, tmp_path):
    """The newest event is a note: the worker runs the order, a typed bell would queue a turn."""
    _, proc = herdr
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("working", WORKER, {}),
        ("note", WORKER, {"message": "halfway"}),
        timeout_ms=1_000,
        now=lambda: next(clock),
        wall=lambda: time.time() + 3600,
    )
    assert result["error"] == "no_reply"
    assert not proc.called_with("agent", "prompt"), proc.flat()


# -- the two limits of `[await]`, without `--timeout-ms` ----------------------------------


def test_silence_ends_the_wait_after_note_max_age_min(herdr, tmp_path):
    result, clock = noted_wait(herdr, tmp_path, timeout_ms=None)
    assert clock.t == 12 * 60
    assert (result["ok"], result["error"]) == (False, "no_reply")
    assert result["reason"] == "silent"
    assert result["last_note_age_min"] is None
    assert result["last_note"] is None and result["agent_status"] is None


def test_no_reply_says_what_the_worker_was_on_and_what_herdr_says_of_it(herdr, tmp_path):
    _, proc = herdr
    agents = [{"name": "orch", "agent_status": "idle"}, {"name": WORKER, "agent_status": "working"}]
    proc.replies[("agent", "list")] = {"result": {"agents": agents}}
    result, _ = noted_wait(herdr, tmp_path, notes=(60,), old_note=3600, timeout_ms=None)
    assert (result["error"], result["last_note"]) == ("no_reply", "still at it"), "the newest"
    assert result["agent_status"] == "working"


def test_the_note_is_one_line_of_300_characters_at_most(herdr, tmp_path):
    long = "waiting for\n  the gate " + "x" * 400
    clock = iter([0.0, 0.0, 99.0])
    events = (created(), ("working", WORKER, {}), ("note", WORKER, {"message": long}))
    result = wait(herdr, tmp_path, *events, timeout_ms=1_000, now=lambda: next(clock))
    assert result["last_note"].startswith("waiting for the gate xx")
    assert len(result["last_note"]) == 300 and result["last_note"].endswith("…")


def test_a_note_just_before_the_limit_starts_the_silence_anew(herdr, tmp_path):
    result, clock = noted_wait(herdr, tmp_path, notes=(11 * 60,), timeout_ms=None)
    assert clock.t == (11 + 12) * 60
    assert result["reason"] == "silent"
    assert result["last_note_age_min"] == 12


def test_any_new_event_starts_the_silence_anew(herdr, tmp_path):
    """Not only a note: an order its worker takes up late is no silent order."""
    log(tmp_path, created())
    clock = Clock()

    def sleep(seconds):
        clock.sleep(seconds)
        if clock.t == 11 * 60:
            log(tmp_path, ("working", WORKER, {}))

    result = await_task(
        AwaitRequest(role="builder", kind="claude", task_id=TASK_ID),
        herdr=herdr[0],
        root=ROOT,
        orders_dir=tmp_path,
        interval_s=60.0,
        sleep=sleep,
        now=clock.now,
    )
    assert clock.t == (11 + 12) * 60
    assert (result["state"], result["reason"]) == ("working", "silent")


def test_regular_notes_end_at_max_wait_min(herdr, tmp_path):
    notes = range(600, 3600, 600)
    result, clock = noted_wait(herdr, tmp_path, notes=notes, timeout_ms=None)
    assert clock.t == 55 * 60
    assert result["error"] == "no_reply"
    assert result["reason"] == "max_wait"
    assert result["last_note_age_min"] == 5


def test_a_note_from_before_the_call_does_not_end_it_at_once(herdr, tmp_path):
    """The silence counts from the start of the call, so a repeated call waits in full."""
    result, clock = noted_wait(herdr, tmp_path, old_note=3600, timeout_ms=None)
    assert clock.t == 12 * 60
    assert result["reason"] == "silent"
    assert result["last_note_age_min"] == 72


def test_the_limits_come_from_the_await_table(herdr, tmp_path):
    cfg = AwaitSettings(note_max_age_min=30, max_wait_min=20)
    result, clock = noted_wait(herdr, tmp_path, timeout_ms=None, await_cfg=cfg)
    assert clock.t == 20 * 60
    assert result["reason"] == "max_wait"


@pytest.mark.parametrize("old_note", [None, 3600])
def test_with_timeout_ms_silence_does_not_end_the_wait(old_note, herdr, tmp_path):
    result, clock = noted_wait(herdr, tmp_path, old_note=old_note, timeout_ms=1_200_000)
    assert clock.t == 20 * 60
    assert result["error"] == "no_reply"
    assert "reason" not in result


@pytest.mark.parametrize(("notes", "ends_at"), [((), 12 * 60), (range(600, 3600, 600), 55 * 60)])
def test_a_session_error_beats_no_reply_at_both_limits(
    notes, ends_at, herdr, tmp_path, monkeypatch
):
    monkeypatch.setattr(opencode_module, "last_error", lambda *_a, **_kw: "APIError: 401")
    result, clock = noted_wait(herdr, tmp_path, notes=notes, timeout_ms=None)
    assert clock.t == ends_at
    assert result["error"] == "agent_error: APIError: 401"
    assert "last_note_age_min" in result
    assert "reason" not in result
    assert "last_note" not in result and "agent_status" not in result
