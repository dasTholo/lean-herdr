import fcntl
import json
import shlex
from itertools import pairwise
from pathlib import Path

import pytest

from lean_herdr.adapters import opencode as opencode_module
from lean_herdr.adapters.herdr import FIRST_START_TIMEOUT_MS, Herdr, timeout_ms_for
from lean_herdr.adapters.opencode import (
    CONFIG_ENV,
    KILL_JOB_LINE,
    PASSWORD_ENV,
    config_path,
    secret_path,
    serve_line,
    session_path,
)
from lean_herdr.adapters.worktree import WORKTREE_FILES
from lean_herdr.orders.orderlog import OrderLogError, append, state_dir
from lean_herdr.orders.report import resolve_agent
from lean_herdr.providers import store
from lean_herdr.providers.hooks import Reuse
from lean_herdr.settings import (
    OVERLAY_PATH,
    SETTINGS_PATH,
    AwaitSettings,
    ProvidersSettings,
    RoleSettings,
    claude_settings_path,
    read_settings,
    role_prompt_path,
    settings_for,
    work_roles,
)
from lean_herdr.workers import dispatch as dispatch_module
from lean_herdr.workers import layout as layout_module
from lean_herdr.workers.dispatch import (
    AGENT_ENV,
    AGENT_READY_TIMEOUT_S,
    CANCEL_HINT,
    DispatchRequest,
    agent_args,
    agent_name,
    close_worktree,
    columns_of_agent,
    dispatch,
    main,
    name_templates,
    profile_for,
)
from lean_herdr.workers.layout import (
    LABELS,
    LOCK_FILE,
    MIDDLE,
    ORCH_LABEL,
    RIGHT,
    RunWorkspace,
    place,
)
from tests.doubles import (
    RUN_ORCH,
    STUB_SESSION,
    Completed,
    FakeLayout,
    FakeProc,
    agent_started,
    process_info,
    run_layout,
    tui_argv,
    which_stub,
    write_role_fixture,
    write_vault,
)
from tests.providers.helpers import consumer_row

ROOT = Path("/repo")
AGENT_ID = "mcp-2018183-70c877bf"

#: A start that WORKED. Every fixture reaching `agent start` owes one: an
#: unanswered ("agent", "start") falls back to FakeProc's empty default, and
#: that is exactly what a refusal leaves behind -- dispatch() would report
#: `agent_start_failed` and never reach the wait these tests are about. Only
#: its truthiness is read (the pane comes from the split, not from here), so
#: one canned reply serves every test in the file.
STARTED = {("agent", "start"): agent_started("builder", "w1:p6", kind="claude")}


def req(**kwargs) -> DispatchRequest:
    base = {
        "role": "builder",
        "kind": "claude",
        "model": "sonnet",
        "role_file": Path("roles/builder.md"),
    }
    return DispatchRequest(**{**base, **kwargs})  # ty: ignore[invalid-argument-type]


def registry() -> dict:
    return {"agents": [{"agent_id": AGENT_ID, "pid": 42}]}


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    # The run's workspace answers the layout commands itself; a new worker's pane is w1:p6.
    h_proc = FakeProc(replies={**STARTED}, layout=run_layout(str(ROOT)))
    return h_proc, tmp_path / "registry.json"


def run_dispatch(
    world,
    *,
    reg: dict,
    request=None,
    agent_id: str | None = AGENT_ID,
    waiter=None,
    **kwargs,
):
    h_proc, path = world
    path.write_text(json.dumps(reg), encoding="utf-8")
    return dispatch(
        request or req(),
        herdr=Herdr(runner=h_proc),
        root=ROOT,
        registry_path=path,
        waiter=waiter or (lambda *a, **kw: agent_id),
        **kwargs,
    )


def test_the_ready_timeout_default_exists_only_once():
    """Production reads `cfg.ready_timeout_s`; the module constant is only the
    signature default of wait_for_agent_id(). Two literals would drift."""
    assert AGENT_READY_TIMEOUT_S == RoleSettings().ready_timeout_s


def test_the_cli_flag_beats_the_file():
    cfg = RoleSettings(profile="power")
    assert profile_for("builder", None, settings=cfg) == "power"
    assert profile_for("builder", "minimal", settings=cfg) == "minimal"


def test_profile_for_falls_back_to_the_role_default_without_settings():
    """No `settings` at all must still give each role its built-in default --
    the orchestrator's `minimal` was silently lost once `role` stopped being
    read (review finding)."""
    assert profile_for("orchestrator") == "minimal"
    assert profile_for("builder") == "standard"


def test_profile_for_override_beats_the_role_default_too():
    assert profile_for("orchestrator", "power") == "power"


def test_profile_for_explicit_settings_beats_the_role_default_too():
    cfg = RoleSettings(profile="power")
    assert profile_for("orchestrator", settings=cfg) == "power"


def test_agent_name_follows_the_template():
    cfg = RoleSettings(name_template="{branch}--{role}")
    assert agent_name("builder", "feat/auth", settings=cfg) == "feat-auth--builder"
    assert agent_name("builder", None, settings=cfg) == "builder"


def test_agent_name_is_branch_AND_role():
    """A reviewer dispatch must never hit the running builder of that branch."""
    assert agent_name("builder", "feat/auth") == "builder-feat-auth"
    assert agent_name("builder", "feat/auth") != agent_name("reviewer", "feat/auth")


def test_the_role_prompt_travels_as_a_file_never_as_text():
    prompt = ROOT / ".lean-ctx" / "lean-herdr" / "roles" / "builder.md"
    args = agent_args("claude", "sonnet", prompt, "builder", root=ROOT)
    assert args == [
        "--model",
        "sonnet",
        "--append-system-prompt-file",
        "/repo/.lean-ctx/lean-herdr/roles/builder.md",
        "--settings",
        "/repo/.lean-ctx/lean-herdr/claude/builder.json",
    ]
    assert not any("\n" in a for a in args), "Herdr rejects multi-line arguments (H2)"


def test_opencode_takes_neither_model_nor_agent_on_the_command_line():
    """opencode 2.0's TUI refuses both flags: the first session carries them (`opencode.start`)."""
    assert agent_args("opencode", "m", Path("/elsewhere/strict.md"), "reviewer", root=ROOT) == []


def test_build_mode_returns_pane_and_agent_id_and_creates_nothing(world):
    """The build mode is finished the moment the agent_id is resolved."""
    h_proc, _ = world
    result = run_dispatch(world, reg=registry())
    assert result == {"ok": True, "pane": "w1:p6", "agent_id": AGENT_ID, "agent": "builder"}
    assert h_proc.called_with("agent", "start"), "the worker is running"
    assert not h_proc.called_with("agent", "prompt", "--wait"), (
        "the build mode neither rings nor waits"
    )


def test_the_build_mode_hands_out_the_agent_name(world):
    """The orchestrator must not have to rebuild the name template by hand."""
    result = run_dispatch(world, reg=registry())
    assert result["agent"] == "builder"


def test_the_pane_carries_the_agent_name_in_its_environment(world):
    """The worker resolves its own name from here -- no derivation, no drift.

    Built like the existing worktree tests: `world` is (FakeProc, path), the
    branch rides on `request=req(worktree=...)` -- `dispatch()` has no
    `worktree` parameter -- and the worktree replies must be in place or
    ensure_worktree() falls through to the real `wt` binary.
    """
    h_proc, _ = world
    h_proc.replies = {
        **STARTED,
        ("worktree", "list"): {
            "result": {
                "source": {"repo_root": "/repo"},
                "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
            }
        },
    }
    result = run_dispatch(world, reg=registry(), request=req(worktree="feat/auth"))
    assert result["agent"] == "builder-feat-auth"
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert "LEAN_HERDR_AGENT=builder-feat-auth" in " ".join(split)


def test_the_worker_resolves_its_name_out_of_the_env_the_pane_was_given(world):
    """The two halves of the LEAN_HERDR_AGENT contract, tied together.

    `report.AGENT_ENV` used to be a second, independent spelling of the
    variable dispatch.py writes here. Renaming that copy left the whole
    suite green while every dispatched order ran into the void: the pane
    carried one variable, the worker read another, `next` answered "no open
    order" and the wait mode reported `no_reply` -- no error anywhere. The
    pane's OWN `--env` pairs go into the worker's resolver here, so a drift
    between the two sides cannot stay green.
    """
    h_proc, _ = world
    h_proc.replies = {
        **STARTED,
        ("worktree", "list"): {
            "result": {
                "source": {"repo_root": "/repo"},
                "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
            }
        },
    }
    result = run_dispatch(world, reg=registry(), request=req(worktree="feat/auth"))
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    env = dict(pair.split("=", 1) for flag, pair in pairwise(split) if flag == "--env")
    assert env[AGENT_ENV] == "builder-feat-auth"
    assert resolve_agent(root=ROOT, env=env) == result["agent"] == "builder-feat-auth"


def test_the_profile_is_set_on_the_pane_not_on_the_agent(world):
    h_proc, _ = world
    run_dispatch(world, reg=registry())
    assert h_proc.called_with("--env", "LEAN_CTX_TOOL_PROFILE=standard")
    assert h_proc.called_with("--env", "LEAN_HERDR_ROLE=builder")
    env = [arg for call in h_proc.calls for arg in call]
    assert not [arg for arg in env if arg.startswith("LEAN_CTX_ROLE=")], (
        "lean-ctx has a role `reviewer` of its own, and that one lacks ctx_shell"
    )
    start = next(c for c in h_proc.calls if c[1:3] == ["agent", "start"])
    assert "--env" not in start, "agent start knows no --env (H9)"


def test_dispatch_with_no_settings_still_gives_the_orchestrator_its_minimal_profile(
    world,
):
    """Same argv as before Task 7: `settings=None` must not fall back to
    `standard` for a role that has its own built-in default."""
    h_proc, _ = world
    run_dispatch(world, reg=registry(), request=req(role="orchestrator"))
    assert h_proc.called_with("--env", "LEAN_CTX_TOOL_PROFILE=minimal")


def test_direction_and_ratio_no_longer_reach_herdr(world):
    """A10: the run's layout places every pane; the two keys stay valid and do nothing."""
    h_proc, _ = world
    run_dispatch(world, reg=registry(), settings=RoleSettings(direction="right", ratio=0.3))
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--direction") + 1] == "down"
    assert "--ratio" not in split


def test_the_configured_ready_timeout_reaches_the_waiter(world):
    """`ready_timeout_s` is the one knob no argv can show.

    Every other test stubs the waiter with `lambda *a, **kw: agent_id` and
    never looks at what it was handed -- so dropping `timeout_s=cfg.
    ready_timeout_s` would leave the whole suite green while the config knob
    quietly did nothing.
    """
    seen: list[dict] = []

    def spy(_herdr, _name, **kwargs):
        seen.append(kwargs)
        return AGENT_ID

    run_dispatch(world, reg=registry(), settings=RoleSettings(ready_timeout_s=7.5), waiter=spy)
    assert seen and seen[0].get("timeout_s") == 7.5


def test_focus_true_drops_the_no_focus_flag(world):
    """The second knob no test drove: `focus` only shows in the argv.

    `--no-focus` is added by Herdr.pane_split() when `focus` is false, so
    re-hardcoding it -- or dropping `focus=cfg.focus` -- would be invisible
    without both halves of this test.
    """
    h_proc, _ = world
    run_dispatch(world, reg=registry(), settings=RoleSettings(focus=True))
    focused = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    h_proc.calls.clear()
    run_dispatch(world, reg=registry(), settings=RoleSettings())
    unfocused = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])

    assert "--no-focus" not in focused, "focus = true must hand the pane the focus"
    assert "--no-focus" in unfocused, "the default must not steal the focus"


def test_without_a_config_file_the_split_takes_the_middle_placeholder(world, tmp_path):
    """Global constraint: no config.toml -- the argv is the placeholder's split, and
    nothing sneaks in."""
    h_proc, _ = world
    missing = tmp_path / SETTINGS_PATH
    assert not missing.exists()
    cfg = settings_for("builder", read_settings(missing))
    run_dispatch(world, reg=registry(), settings=cfg)
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert split == [
        "herdr",
        "pane",
        "split",
        "--pane",
        "w1:p2",
        "--direction",
        "down",
        "--cwd",
        "/repo",
        "--no-focus",
        "--env",
        "LEAN_CTX_TOOL_PROFILE=standard",
        "--env",
        "LEAN_HERDR_ROLE=builder",
        "--env",
        "LEAN_HERDR_AGENT=builder",
        "--env",
        "LEAN_HERDR_MODEL=sonnet",
    ]


def test_an_existing_agent_is_reused_and_cleared(world):
    h_proc, _ = world
    h_proc.replies = {
        ("agent", "list"): {"result": {"agents": [{"name": "builder", "pane_id": "w1:p6"}]}},
    }
    result = run_dispatch(world, reg=registry())
    assert result["pane"] == "w1:p6"
    assert not any(c[1:3] == ["pane", "split"] for c in h_proc.calls)
    clear = next(c for c in h_proc.calls if "/clear" in c)
    assert "--wait" not in clear, "/clear without --wait (H4)"


def test_the_build_mode_reads_the_registry_the_data_dir_points_at(monkeypatch, tmp_path):
    """Both halves of one dispatch must read the SAME lean-ctx install.

    `bus.REGISTRY_PATH` is the hardcoded XDG default, while
    `orderlog.lean_ctx_data_dir()` honours `LEAN_CTX_DATA_DIR`, a legacy
    `~/.lean-ctx` and `XDG_*` -- for the same `agents/` directory. Reading
    the hardcoded one let the build mode stall into `no_agent_id` on every
    non-default install, while the wait mode read the right log.
    """
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    # The hardcoded default is deliberately absent here: only the resolution
    # via the lean-ctx data dir can still find the agent.
    monkeypatch.setattr("lean_herdr.adapters.bus.REGISTRY_PATH", tmp_path / "nowhere.json")
    data = tmp_path / "data"
    (data / "agents").mkdir(parents=True)
    (data / "agents" / "registry.json").write_text(
        json.dumps({"agents": [{"agent_id": AGENT_ID, "pid": 4242}]}), encoding="utf-8"
    )
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(data))

    h_proc = FakeProc()
    h_proc.replies = {
        ("agent", "list"): {"result": {"agents": [{"name": "builder", "pane_id": "w1:p6"}]}},
        ("pane", "process-info"): {"result": {"process_info": {"shell_pid": 4242}}},
    }

    result = dispatch(req(), herdr=Herdr(runner=h_proc), root=ROOT)

    assert result == {"ok": True, "pane": "w1:p6", "agent_id": AGENT_ID, "agent": "builder"}


def test_a_refused_agent_start_is_reported_instead_of_waited_out(world):
    """A refused `agent start` is named at once -- and the waiter never runs.

    Herdr answers `agent_pane_busy` after 0.0 s when the pane split a moment
    ago has not reached its interactive shell prompt. Discarding that reply
    cost the full `ready_timeout_s` and then reported `no_agent_id`, which
    names neither the cause nor the moment.
    """
    h_proc, _ = world
    h_proc.replies = {
        ("pane", "split"): {"result": {"pane": {"pane_id": "w1:p6"}}},
        # What is left of the refusal by the time it reaches dispatch().
        ("agent", "start"): {},
    }
    result = run_dispatch(
        world,
        reg=registry(),
        waiter=lambda *a, **kw: pytest.fail("the waiter must not run after a refused agent start"),
    )
    assert result == {
        "ok": False,
        "pane": "w1:p6",
        "agent_id": None,
        "error": "agent_start_failed",
    }


def test_a_worker_start_goes_through_the_same_helper(world, monkeypatch):
    """`dispatch` must not grow a second start path.

    A worktree is a NEW project to opencode, so a worker meets the very
    same first-bootstrap hang the orchestrator does. One helper, one
    retry, one pair of error names. `opencode.start` wraps it for every kind.
    """
    _h_proc, _ = world
    seen: dict[str, object] = {}
    real = opencode_module.start_agent

    def spy(*a, **kw):
        seen.update(kw)
        return real(*a, **kw)

    monkeypatch.setattr(opencode_module, "start_agent", spy)
    run_dispatch(world, reg=registry())
    assert seen["first_timeout_ms"] == FIRST_START_TIMEOUT_MS
    assert seen["retry_timeout_ms"] == timeout_ms_for(AGENT_READY_TIMEOUT_S)
    assert not hasattr(dispatch_module, "start_agent"), "one start path: opencode.start"


def test_a_hung_worker_start_is_opencode_stuck(world, monkeypatch):
    _h_proc, _ = world
    monkeypatch.setattr(
        opencode_module,
        "start_agent",
        lambda *a, **kw: {"ok": False, "error": "opencode_stuck"},
    )
    result = run_dispatch(
        world,
        reg=registry(),
        waiter=lambda *a, **kw: pytest.fail("no waiter after a stuck start"),
    )
    assert result == {
        "ok": False,
        "pane": "w1:p6",
        "agent_id": None,
        "error": "opencode_stuck",
    }


def test_a_dialog_at_the_start_is_agent_blocked_with_its_text(world):
    """`herdr agent list` says `blocked`: no second attempt, no key, and the dialog travels."""
    h_proc, _ = world
    h_proc.replies = {
        ("pane", "split"): {"result": {"pane": {"pane_id": "w1:p6"}}},
        ("agent", "start"): {},
        ("agent", "list"): {
            "result": {"agents": [{"pane_id": "w1:p6", "agent_status": "blocked"}]}
        },
        ("agent", "read"): "Do you trust the files in this folder?\n",
    }
    result = run_dispatch(
        world,
        reg=registry(),
        waiter=lambda *a, **kw: pytest.fail("no waiter after a dialog"),
    )
    assert result == {
        "ok": False,
        "pane": "w1:p6",
        "agent_id": None,
        "error": "agent_blocked",
        "dialog": "Do you trust the files in this folder?",
    }
    assert not h_proc.called_with("send-keys"), h_proc.flat()
    assert len([c for c in h_proc.calls if c[1:3] == ["agent", "start"]]) == 1


def test_a_worker_waiting_in_a_dialog_is_named_instead_of_reused(world):
    """`/clear` typed into a dialog would answer it: the dialog travels, and nothing goes in."""
    h_proc, _ = world
    h_proc.replies = {
        ("agent", "list"): {
            "result": {
                "agents": [{"name": "builder", "pane_id": "w1:p6", "agent_status": "blocked"}]
            }
        },
        ("agent", "read"): "Allow this command?\n",
    }
    result = run_dispatch(
        world,
        reg=registry(),
        waiter=lambda *a, **kw: pytest.fail("no waiter for a worker in a dialog"),
    )
    assert result == {
        "ok": False,
        "pane": "w1:p6",
        "agent_id": None,
        "error": "agent_blocked",
        "dialog": "Allow this command?",
    }
    assert h_proc.called_with("agent", "read", "w1:p6"), h_proc.flat()
    assert not h_proc.called_with("agent", "prompt"), h_proc.flat()
    assert not any(c[1:3] in (["agent", "start"], ["pane", "split"]) for c in h_proc.calls)
    assert len([c for c in h_proc.calls if c[1:3] == ["agent", "list"]]) == 1, h_proc.flat()


def test_without_an_agent_id_the_script_reports_an_error(world):
    assert run_dispatch(world, reg=registry(), agent_id=None)["error"] == "no_agent_id"


def test_main_writes_one_json_line_and_exits_0(capsys, monkeypatch):
    monkeypatch.setattr(
        "lean_herdr.workers.dispatch.canonical_root",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("no repo")),
    )
    code = main(
        ["builder", "--kind", "claude", "--model", "sonnet", "--role-file", "roles/builder.md"]
    )
    assert code == 0, "the orchestrator reads ok, not the exit code"
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    result = json.loads(lines[0])
    assert result["ok"] is False and result["error"].startswith("dispatch_crashed")


def _write_config(root: Path, text: str) -> None:
    (root / SETTINGS_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / SETTINGS_PATH).write_text(text, encoding="utf-8")


def test_main_loads_the_config_once_for_both_modes(monkeypatch, tmp_path):
    """One read, one RoleSettings, both modes -- and read from the repo root.

    Two things would break in silence otherwise. `SETTINGS_PATH` is relative:
    anchored on `$PWD` the file vanishes as soon as `lean-herdr dispatch` runs
    from a subdirectory or a worktree -- which is why this test runs from a
    foreign cwd. And a wait mode with different settings would ring an agent
    under a different name than the build mode started.
    """
    root = tmp_path / "repo"
    _write_config(root, '[default]\nname_template = "{branch}.{role}"\n')
    write_role_fixture(root, "builder")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    seen: list[RoleSettings] = []

    def spy(_request, **kwargs):
        seen.append(kwargs["settings"])
        return {"ok": True}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", spy)

    base = ["builder", "--kind", "claude", "--worktree", "feat/auth"]
    main([*base, "--model", "sonnet"])
    main([*base, "--await", "--task-id", "T1"])

    assert [s.name_template for s in seen] == ["{branch}.{role}"] * 2, (
        "the config lives in the repo root, not in $PWD"
    )
    assert seen[0] == seen[1], "both modes must name the same agent"
    assert agent_name("builder", "feat/auth", settings=seen[0]) == "feat-auth.builder"


def test_main_reads_config_toml_exactly_once_per_call(monkeypatch, tmp_path, capsys):
    """The read COUNT, which its neighbour above does not check.

    `test_main_loads_the_config_once_for_both_modes` compares the settings
    the two modes see; it would stay green against an implementation that
    read the file three times and agreed with itself every time. The
    constraint is about the count, and `dispatch.main()`'s own comment
    names a test as its guard -- so one has to actually count.

    The overlay is a SECOND file, and only the wait mode reads it -- the one
    mode whose judge uses the model it names, and only at OpenRouter. Both counts are held here.
    """
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG + '\n[llm]\nprovider = "openrouter"\n')
    write_role_fixture(root, "builder")
    reads: list[str] = []
    real = read_settings

    def counting(path, *args, **kwargs):
        reads.append(Path(path).name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr("lean_herdr.settings.read_settings", counting)
    _spy_dispatch(monkeypatch)

    _line([*BUILD_ARGS, "--model", "opus"], root, monkeypatch, capsys)

    assert reads.count("config.toml") == 1, reads
    assert reads.count("models.auto.toml") == 0, "the build mode has no use for it"

    reads.clear()
    _line(["builder", "--await", "--task-id", "T1"], root, monkeypatch, capsys)

    assert reads.count("config.toml") == 1, reads
    assert reads.count("models.auto.toml") == 1, "the wait mode reads it for the judge"


def _no_launch(monkeypatch):
    """Make the real launch path unreachable, loudly.

    A config-error test proves that main() STOPS before doing anything.
    Proving it by letting the launch path stand and trusting the guard is
    a trap: on 2026-09-03 a guard was momentarily removed to check that a
    test bites, main() ran on, and `dispatch()` split a real pane in the
    operator's live Herdr workspace and started a real `claude` there.
    A test may never be one edit away from that.
    """

    def stop(*_a, **_kw):
        raise AssertionError("main() reached the launch path past a config error")

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", stop)
    monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", stop)


def test_a_broken_config_is_one_json_line_with_ok_false(monkeypatch, tmp_path, capsys):
    """A present-but-wrong config is an error -- never a silent fallback.

    And it reaches the orchestrator the way every other failure does: exit 0,
    one JSON line, `ok: false`, `error` starting with `config_error:` and
    carrying the underlying reason. Not `dispatch_crashed:` -- nothing
    crashed, an operator wrote a wrong value -- and never a traceback or
    exit 1.
    """
    root = tmp_path / "repo"
    _write_config(root, '[default]\ndirection = "links"\n')
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    _no_launch(monkeypatch)

    code = main(
        ["builder", "--kind", "claude", "--model", "sonnet", "--role-file", "roles/builder.md"]
    )

    assert code == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    result = json.loads(lines[0])
    assert result["ok"] is False
    assert result["error"].startswith("config_error:"), result["error"]
    assert "direction" in result["error"], result["error"]


def test_a_broken_config_is_a_config_error_in_await_mode_too(monkeypatch, tmp_path, capsys):
    """`--await` reads the same config through the same code path -- a wrong
    file must not wear the `dispatch_crashed:` label there either."""
    root = tmp_path / "repo"
    _write_config(root, '[default]\ndirection = "links"\n')
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    _no_launch(monkeypatch)

    code = main(["builder", "--kind", "claude", "--await", "--task-id", "T1"])

    assert code == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    result = json.loads(lines[0])
    assert result["ok"] is False
    assert result["error"].startswith("config_error:"), result["error"]
    assert "direction" in result["error"], result["error"]


def test_a_broken_llm_block_is_a_config_error_too(monkeypatch, tmp_path, capsys):
    """`[llm]` is validated in main() beside `[default]`, for EVERY command.

    The commit generator swallows a broken file -- there a wrong value must
    not cost a commit. Here it has a reader, so it stays loud, and the
    operator learns of the typo on the next dispatch rather than through a
    pre-review that is silently `skipped` forever.
    """
    root = tmp_path / "repo"
    _write_config(root, '[llm]\neffort = "enormous"\n')
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    _no_launch(monkeypatch)

    code = main(
        ["builder", "--kind", "claude", "--model", "sonnet", "--role-file", "roles/builder.md"]
    )

    assert code == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    result = json.loads(lines[0])
    assert result["ok"] is False
    assert result["error"].startswith("config_error:"), result["error"]
    assert "effort" in result["error"], result["error"]


def test_a_broken_routing_line_fails_a_call_by_role_name_too(monkeypatch, tmp_path, capsys):
    """`[routing]` is checked on load, so the builder call meets the broken line."""
    root = tmp_path / "repo"
    _write_config(root, '[routing]\nrename = "Refactorer"\n')
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    _no_launch(monkeypatch)

    assert main(["builder", "--kind", "claude", "--model", "sonnet"]) == 0

    result = json.loads(capsys.readouterr().out.strip())
    assert result["ok"] is False
    assert result["error"].startswith("config_error: routing.rename: "), result["error"]


def test_a_broken_overlay_is_a_config_error_too(monkeypatch, tmp_path, capsys):
    """`models.auto.toml` is read in the wait mode through the SAME function as in
    llm.file_settings() -- and here, unlike there, it has a reader.

    The generator swallows a broken overlay, because a machine-written file
    must not cost a commit. The orchestrator gets told instead, so the
    operator learns the daily check wrote nonsense on the next dispatch.
    """
    root = tmp_path / "repo"
    _write_config(root, '[llm]\nprovider = "openrouter"\n')
    (root / OVERLAY_PATH).write_text('[llm]\neffort = "enormous"\n', encoding="utf-8")
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    _no_launch(monkeypatch)

    code = main(["builder", "--kind", "claude", "--await", "--task-id", "T1"])

    assert code == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    result = json.loads(lines[0])
    assert result["ok"] is False
    assert result["error"].startswith("config_error:"), result["error"]
    assert "effort" in result["error"], result["error"]
    assert "lean-herdr models apply" in result["error"], result["error"]


def test_the_overlay_reaches_dispatch_under_config_toml(monkeypatch, tmp_path):
    """The layering llm.file_settings() applies, out of the same function.

    Read the overlay in only one of the two and the commit generator and
    the pre-review judge would run on different models the moment one
    exists. The proof is `model`, the one key the overlay gives, under a
    config.toml that is silent on it.
    """
    root = tmp_path / "repo"
    _write_config(root, '[llm]\nprovider = "openrouter"\nprereview_model = "by/hand"\n')
    (root / OVERLAY_PATH).write_text('[llm]\nmodel = "auto/pick"\n', encoding="utf-8")
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    seen = []

    def spy(_request, **kwargs):
        seen.append(kwargs["llm_cfg"])
        return {"ok": True}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", spy)

    main(["builder", "--kind", "claude", "--await", "--task-id", "T1"])

    assert seen[0].model == "auto/pick"
    assert seen[0].prereview_model == "by/hand"


@pytest.mark.parametrize(
    ("argv", "seam"),
    [
        (["order", "--to", "builder-feat", "--message", "build it"], "create_order"),
        (["answer", "--task-id", "o-1", "--message", "yes"], "answer_order"),
        (["cancel", "--task-id", "o-1", "--message", "no longer"], "cancel_order"),
    ],
    ids=["order", "answer", "cancel"],
)
def test_the_log_commands_do_not_read_the_overlay(monkeypatch, tmp_path, capsys, argv, seam):
    """They write into the log and never ask a model, so the overlay has nothing to say.

    Reading it anyway turned a broken machine-written file into a refused order.
    """
    root = tmp_path / "repo"
    _write_config(root, "")
    (root / OVERLAY_PATH).write_text("[llm]\nmodel = 5\n", encoding="utf-8")
    answer = {"ok": True, "task_id": "o-1"}
    monkeypatch.setattr(f"lean_herdr.workers.dispatch.{seam}", lambda *a, **kw: answer)
    assert _line(argv, root, monkeypatch, capsys) == answer


def test_a_broken_config_wins_over_a_usage_error(monkeypatch, tmp_path, capsys):
    """Ordering DID shift, and this test is where that is written down.

    The config is read before missing_flags() now, because it can satisfy
    --model and --kind; reading it later would reject a call the file
    answers. So a config this process cannot read reaches the caller even
    when the command line is also wrong. That is the bigger of the two
    complaints, and the only one that would otherwise be silent -- the
    usage error is still there the next time the operator types it.
    """
    root = tmp_path / "repo"
    _write_config(root, '[default]\ndirection = "links"\n')
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)

    code = main(["builder", "--kind", "claude"])  # also missing --model

    assert code == 0
    result = json.loads(capsys.readouterr().out.strip())
    assert result["ok"] is False
    assert result["error"].startswith("config_error:"), result["error"]


#: A file that answers both duty flags on its own -- no --kind, no --model
#: on the command line, and the build still runs.
BUILDER_CONFIG = '[roles.builder]\nkind = "claude"\nmodel = "sonnet"\n'

#: Everything a builder build needs BESIDE the two flags under test -- the prompt
#: now comes with the role.
BUILD_ARGS = ["builder"]

#: Same model under both roles -- legal, and exactly what earns the warning.
SHARED_MODEL_CONFIG = (
    '[roles.builder]\nkind = "claude"\nmodel = "sonnet"\n'
    '[roles.reviewer]\nkind = "claude"\nmodel = "sonnet"\n'
)


def _line(argv, root, monkeypatch, capsys):
    """main(argv) against a config at `root` -- the one JSON line, parsed."""
    # The modes reached from here that are NOT spied write a real order log.
    # Kept inside tmp_path the way every other test in this project that
    # touches the store does -- otherwise it lands in the operator's own
    # lean-ctx data directory and the next run inherits it.
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(root.parent / "data"))
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    assert main(argv) == 0
    return json.loads(capsys.readouterr().out.strip())


def _spy_dispatch(monkeypatch) -> list[DispatchRequest]:
    """Catch the request main() builds, and launch nothing while doing it."""
    seen: list[DispatchRequest] = []

    def spy(request, **_kwargs):
        seen.append(request)
        return {"ok": True, "pane": "w1:p6", "agent_id": AGENT_ID}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", spy)
    return seen


def test_only_the_orchestrator_has_a_kind_without_a_file(monkeypatch, tmp_path, capsys):
    """`settings.KIND_BY_ROLE` reaches `--kind` too, and only for one role.

    `settings_for()` seeds `kind` from that table, so `settings.kind` is
    already `"opencode"` for the orchestrator with NO config file at all
    -- and the fill in `main()` therefore satisfies `--kind` for it. The
    builder gets `""` from the same call and is still refused. That is the
    asymmetry the table exists for, spelled out here so nobody later reads
    it as a leak: workers say their runtime or `dispatch` refuses, and the
    flag that costs money when nobody names it -- `--model` -- has no such
    table and is refused for BOTH.
    """
    root = tmp_path / "repo"
    _write_config(root, "")
    write_role_fixture(root, "orchestrator", "builder")
    _spy_dispatch(monkeypatch)

    orch = _line(["orchestrator", "--model", "x"], root, monkeypatch, capsys)
    work = _line([*BUILD_ARGS, "--model", "x"], root, monkeypatch, capsys)

    assert orch["ok"] is True, orch
    assert work["ok"] is False
    assert "--kind is required" in work["error"], work


def test_the_orchestrators_built_in_kind_does_not_excuse_a_model(monkeypatch, tmp_path, capsys):
    """The one built-in stops at `kind`. `--model` is still a duty flag."""
    root = tmp_path / "repo"
    _write_config(root, "")
    _spy_dispatch(monkeypatch)

    got = _line(["orchestrator"], root, monkeypatch, capsys)

    assert got["ok"] is False
    assert got["error"].startswith("usage_error: build mode needs --model"), got


def test_the_model_flag_beats_the_file(monkeypatch, tmp_path, capsys):
    """CLI > file, the precedence settings.py already promises."""
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)
    write_role_fixture(root, "builder")
    seen = _spy_dispatch(monkeypatch)

    _line([*BUILD_ARGS, "--model", "opus"], root, monkeypatch, capsys)

    assert [r.model for r in seen] == ["opus"]


def test_the_config_fills_a_missing_model_flag(monkeypatch, tmp_path, capsys):
    """No --model typed, `[roles.builder].model` set: the value reaches
    dispatch() in the request, and the call is not a usage error."""
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)
    write_role_fixture(root, "builder")
    seen = _spy_dispatch(monkeypatch)

    got = _line(BUILD_ARGS, root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert [r.model for r in seen] == ["sonnet"]


def test_the_kind_flag_beats_the_file(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)
    write_role_fixture(root, "builder")
    seen = _spy_dispatch(monkeypatch)

    _line([*BUILD_ARGS, "--kind", "opencode"], root, monkeypatch, capsys)

    assert [r.kind for r in seen] == ["opencode"]


def test_the_config_fills_a_missing_kind_flag(monkeypatch, tmp_path, capsys):
    """Workers have no built-in kind, so the file is the only other source."""
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)
    write_role_fixture(root, "builder")
    seen = _spy_dispatch(monkeypatch)

    got = _line(BUILD_ARGS, root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert [r.kind for r in seen] == ["claude"]


@pytest.mark.parametrize(
    ("kind", "drop", "expected"),
    [
        pytest.param("claude", "prompt", "config_error: no role prompt at ", id="prompt"),
        pytest.param("opencode", "block", "config_error: opencode.jsonc in ", id="block"),
        pytest.param("claude", "claude file", "config_error: no claude settings at ", id="claude"),
    ],
)
def test_a_role_that_cannot_run_is_refused_before_any_pane(
    monkeypatch, tmp_path, capsys, kind, drop, expected
):
    """All three are checked before `pane split`, and none of them starts anything.

    Herdr is a recording fake, not a stop sign: without the check dispatch() would
    run on, and its calls would show up in `proc.calls`.
    """
    root = tmp_path / "repo"
    _write_config(root, "")
    write_role_fixture(root, "builder")
    if drop == "prompt":
        role_prompt_path(root, "builder").unlink()
    elif drop == "claude file":
        claude_settings_path(root, "builder").unlink()
    else:
        (root / "opencode.jsonc").write_text('{"agents": {"reviewer": {}}}\n', encoding="utf-8")
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    proc = FakeProc()
    monkeypatch.setattr("lean_herdr.workers.dispatch.Herdr", lambda *a, **kw: Herdr(runner=proc))

    got = _line(["builder", "--kind", kind, "--model", "sonnet"], root, monkeypatch, capsys)

    assert got["ok"] is False
    assert got["error"].startswith(expected), got
    assert proc.calls == [], proc.flat()


def test_a_relative_role_file_is_resolved_against_the_repo_root(monkeypatch, tmp_path, capsys):
    """Handed on as typed, it would resolve in the pane's worktree, which may lack it."""
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)
    write_role_fixture(root, "builder")
    (root / "prompts").mkdir()
    (root / "prompts" / "strict.md").write_text("# Role: builder\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    seen = _spy_dispatch(monkeypatch)

    got = _line([*BUILD_ARGS, "--role-file", "prompts/strict.md"], root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert [r.role_file for r in seen] == [root / "prompts" / "strict.md"]


def test_without_a_role_file_the_role_brings_its_own_prompt(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)
    write_role_fixture(root, "builder")
    seen = _spy_dispatch(monkeypatch)

    got = _line(BUILD_ARGS, root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert got["role"] == "builder", got
    assert [r.role_file for r in seen] == [role_prompt_path(root, "builder")]


#: A work of the project's own, and the role [routing] names for it.
RENAME_CONFIG = (
    '[routing]\nrename = "refactorer"\n\n[roles.refactorer]\nkind = "claude"\nmodel = "haiku"\n'
)


def test_work_resolves_the_role_with_its_prompt_kind_and_model(monkeypatch, tmp_path, capsys):
    """`--work` behaves exactly like the call by the role it resolves to."""
    root = tmp_path / "repo"
    _write_config(root, RENAME_CONFIG)
    write_role_fixture(root, "refactorer")
    seen = _spy_dispatch(monkeypatch)

    got = _line(["--work", "rename"], root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert got["role"] == "refactorer", got
    assert [(r.role, r.kind, r.model, r.role_file) for r in seen] == [
        ("refactorer", "claude", "haiku", role_prompt_path(root, "refactorer"))
    ]


def test_work_implement_needs_no_routing_table(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)
    write_role_fixture(root, "builder")
    seen = _spy_dispatch(monkeypatch)

    got = _line(["--work", "implement"], root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert [r.role for r in seen] == ["builder"]


def test_work_under_await_rings_the_role_it_resolves_to(monkeypatch, tmp_path, capsys):
    """The wait mode must name the agent the build mode started -- same role, same name."""
    root = tmp_path / "repo"
    _write_config(root, RENAME_CONFIG)
    seen = _spy_dispatch(monkeypatch)

    _line(["--work", "rename", "--await", "--task-id", "o-1"], root, monkeypatch, capsys)

    assert [(r.role, r.kind) for r in seen] == [("refactorer", "claude")]


def test_a_work_nobody_routed_is_a_config_error(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _write_config(root, "")
    _no_launch(monkeypatch)

    got = _line(
        ["--work", "integrate", "--kind", "claude", "--model", "m"], root, monkeypatch, capsys
    )

    assert got == {"ok": False, "error": "config_error: no role for work 'integrate'"}


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        pytest.param(
            ["builder", "--work", "implement"],
            "usage_error: name a role or --work, not both",
            id="both",
        ),
        pytest.param(["--kind", "claude"], "usage_error: name a role or --work", id="neither"),
        pytest.param(
            ["order", "--to", "b", "--message", "x", "--work", "implement"],
            "usage_error: `order` does not take --work",
            id="with a log command",
        ),
    ],
)
def test_a_role_and_work_exclude_each_other(monkeypatch, tmp_path, capsys, argv, expected):
    root = tmp_path / "repo"
    _write_config(root, "")
    _no_launch(monkeypatch)
    monkeypatch.setattr(
        "lean_herdr.workers.dispatch.create_order",
        lambda *a, **kw: pytest.fail("an order was written"),
    )

    got = _line(argv, root, monkeypatch, capsys)

    assert got["ok"] is False
    assert got["error"].startswith(expected), got


def test_a_work_routed_to_a_log_command_is_a_config_error(monkeypatch, tmp_path, capsys):
    """`order` takes the positional slot instead of a role, so it can never be one."""
    root = tmp_path / "repo"
    _write_config(root, '[routing]\nsend = "order"\n')
    _no_launch(monkeypatch)
    monkeypatch.setattr(
        "lean_herdr.workers.dispatch.create_order",
        lambda *a, **kw: pytest.fail("an order was written"),
    )

    got = _line(["--work", "send", "--to", "b", "--message", "x"], root, monkeypatch, capsys)

    assert got == {
        "ok": False,
        "error": "config_error: routing.send: 'order' is a log command, not a role",
    }


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        pytest.param(
            ["../../../.claude/settings", "--kind", "claude", "--model", "m"],
            "usage_error: '../../../.claude/settings' is no role name",
            id="path-traversal",
        ),
        pytest.param(
            ["orch", "--kind", "claude", "--model", "m"],
            "usage_error: 'orch' is the orchestrator's agent name, not a role",
            id="the-orchestrators-own-agent-name",
        ),
    ],
)
def test_a_role_that_is_no_role_name_is_refused_before_any_pane(
    monkeypatch, tmp_path, capsys, argv, expected
):
    """Neither reaches `role_prompt_path`, `claude_settings_path`, or a worktree/pane/agent.

    Both a real prompt (via --role-file) AND the claude-settings file
    `role_problem` would look up for THIS role name are put in place first --
    for the traversal case that is `<root>/.claude/settings.json`, exactly the
    file the closed exploit used to hand `claude` as `--settings`. Without
    them, removing `_check_role_name` would still turn this red, but on the
    wrong line: `role_problem`'s incidental "no role prompt"/"no claude
    settings" pre-check, never the guard this test is about.
    """
    root = tmp_path / "repo"
    _write_config(root, "")
    write_role_fixture(root, "builder")
    claude = claude_settings_path(root, argv[0])
    claude.parent.mkdir(parents=True, exist_ok=True)
    claude.write_text("{}\n", encoding="utf-8")
    _no_launch(monkeypatch)

    prompt = role_prompt_path(root, "builder").relative_to(root)
    got = _line([*argv, "--role-file", str(prompt)], root, monkeypatch, capsys)

    assert got == {"ok": False, "error": expected}


def test_a_work_routed_to_the_orchestrators_agent_name_is_a_usage_error(
    monkeypatch, tmp_path, capsys
):
    """The same refusal reaches a role resolved from `--work`, not only a typed one.

    `write_role_fixture` puts a real prompt and claude-settings file at
    `orch`'s own paths -- the same incidental-failure gap as its neighbour
    above: without it, removing `_check_role_name` would still answer
    `config_error: no role prompt at ...`, not reach the guard.
    """
    root = tmp_path / "repo"
    _write_config(root, '[routing]\nsilence = "orch"\n')
    write_role_fixture(root, "orch")
    _no_launch(monkeypatch)

    got = _line(
        ["--work", "silence", "--kind", "claude", "--model", "m"], root, monkeypatch, capsys
    )

    assert got == {
        "ok": False,
        "error": "usage_error: 'orch' is the orchestrator's agent name, not a role",
    }


@pytest.mark.parametrize("role", ["builder", "reviewer", "orchestrator"])
def test_a_builtin_role_still_dispatches_past_the_role_name_check(
    monkeypatch, tmp_path, capsys, role
):
    root = tmp_path / "repo"
    _write_config(root, "")
    write_role_fixture(root, role)
    seen = _spy_dispatch(monkeypatch)

    got = _line([role, "--kind", "claude", "--model", "m"], root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert [r.role for r in seen] == [role]


def test_a_log_command_is_unaffected_by_the_role_name_check(monkeypatch, tmp_path, capsys):
    """`order` never reaches `_check_role_name` -- it takes the positional slot
    INSTEAD of a role, like every other log command."""
    root = tmp_path / "repo"
    _write_config(root, "")

    got = _line(["order", "--to", "b", "--message", "x"], root, monkeypatch, capsys)

    assert got["ok"] is True, got


def test_neither_flag_nor_file_is_still_a_usage_error(monkeypatch, tmp_path, capsys):
    """The duty stays a duty.

    A worker that quietly builds on its runtime's default model costs real
    money and nobody sees it -- so an unanswered --model is refused, not
    defaulted.
    """
    root = tmp_path / "repo"
    _write_config(root, '[roles.builder]\nkind = "claude"\n')
    _no_launch(monkeypatch)

    got = _line(BUILD_ARGS, root, monkeypatch, capsys)

    assert got["ok"] is False
    assert got["error"] == "usage_error: build mode needs --model", got


def test_await_does_not_take_a_model_from_the_file(monkeypatch, tmp_path, capsys):
    """`--model` is a STRAY flag under --await, so the file must not set it.

    Filling it would turn a valid wait call into
    `usage_error: --await does not take --model` -- with a value the wait
    mode never reads in the first place.
    """
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG)

    got = _line(["builder", "--await", "--task-id", "o-1"], root, monkeypatch, capsys)

    assert "usage_error" not in str(got.get("error", "")), got


def test_a_log_command_takes_no_kind_from_the_file(monkeypatch, tmp_path, capsys):
    """`order` refuses --kind as stray, so [default].kind must not reach it.

    Without the LOG_COMMANDS guard a single `[default] kind = "claude"`
    would break every `order`, `answer`, `cancel` and `remember` call in
    the project -- with a flag nobody typed.
    """
    root = tmp_path / "repo"
    _write_config(root, '[default]\nkind = "claude"\n')

    got = _line(
        ["order", "--to", "builder", "--message", "do it"],
        root,
        monkeypatch,
        capsys,
    )

    assert "does not take --kind" not in str(got.get("error", "")), got


def test_a_reviewer_build_carries_the_shared_model_warning(monkeypatch, tmp_path, capsys):
    """One model for two roles is allowed, but never silent.

    The orchestrator reads the REVIEWER's dispatch line, so that is the one
    line where the warning has a reader. `ok` is untouched.
    """
    root = tmp_path / "repo"
    _write_config(root, SHARED_MODEL_CONFIG)
    write_role_fixture(root, "reviewer")
    _spy_dispatch(monkeypatch)

    got = _line(["reviewer"], root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert len(got["warnings"]) == 1, got
    assert "blind spots" in got["warnings"][0], got


def test_a_builder_build_of_the_same_config_carries_no_warning(monkeypatch, tmp_path, capsys):
    """Same file, no reader: nothing reads the builder's line for this."""
    root = tmp_path / "repo"
    _write_config(root, SHARED_MODEL_CONFIG)
    write_role_fixture(root, "builder")
    _spy_dispatch(monkeypatch)

    got = _line(BUILD_ARGS, root, monkeypatch, capsys)

    assert got["ok"] is True, got
    assert "warnings" not in got, got


def test_the_warning_follows_the_role_behind_review(monkeypatch, tmp_path, capsys):
    """Whoever `[routing]` puts behind `review` carries it -- by work or by name."""
    root = tmp_path / "repo"
    _write_config(
        root,
        '[routing]\nreview = "auditor"\n\n'
        '[roles.builder]\nkind = "claude"\nmodel = "sonnet"\n\n'
        '[roles.auditor]\nkind = "claude"\nmodel = "sonnet"\n\n'
        '[roles.reviewer]\nkind = "claude"\nmodel = "sonnet"\n',
    )
    write_role_fixture(root, "auditor", "reviewer")
    _spy_dispatch(monkeypatch)

    by_work = _line(["--work", "review"], root, monkeypatch, capsys)
    by_name = _line(["auditor"], root, monkeypatch, capsys)
    off_duty = _line(["reviewer"], root, monkeypatch, capsys)

    assert len(by_work.get("warnings", [])) == 1, by_work
    assert "blind spots" in by_work["warnings"][0], by_work
    assert by_name.get("warnings") == by_work["warnings"], by_name
    assert "warnings" not in off_duty, off_duty


def test_the_plan_reviewer_build_carries_the_plan_writer_warning(monkeypatch, tmp_path, capsys):
    """`plan-review` judges the plan writer: the plan reviewer's line is where that warning has a reader."""
    root = tmp_path / "repo"
    _write_config(
        root,
        '[roles.plan-writer]\nkind = "claude"\nmodel = "opus"\n\n'
        '[roles.plan-reviewer]\nkind = "claude"\nmodel = "opus"\n',
    )
    write_role_fixture(root, "plan-writer", "plan-reviewer")
    _spy_dispatch(monkeypatch)

    judge = _line(["--work", "plan-review"], root, monkeypatch, capsys)
    writer = _line(["--work", "plan"], root, monkeypatch, capsys)

    assert len(judge.get("warnings", [])) == 1, judge
    assert "[roles.plan-reviewer]" in judge["warnings"][0], judge
    assert "warnings" not in writer, writer


def test_a_broken_table_the_warning_reads_stops_the_call_before_any_pane(
    monkeypatch, tmp_path, capsys
):
    """`model_warnings` reads every routed role's table -- before dispatch(), not after."""
    root = tmp_path / "repo"
    _write_config(
        root,
        '[routing]\nrename = "refactorer"\n\n'
        '[roles.refactorer]\ndirection = "links"\n\n'
        '[roles.reviewer]\nkind = "claude"\nmodel = "sonnet"\n',
    )
    write_role_fixture(root, "reviewer")
    _no_launch(monkeypatch)

    got = _line(["--work", "review"], root, monkeypatch, capsys)

    assert got["ok"] is False
    assert got["error"].startswith("config_error: refactorer: direction"), got


def test_a_worktree_dispatch_starts_the_pane_in_the_worktree(world, monkeypatch):
    h_proc, _ = world
    h_proc.replies = {
        **STARTED,
        ("worktree", "list"): {
            "result": {
                "source": {"repo_root": "/repo"},
                "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
            }
        },
    }
    result = run_dispatch(world, reg=registry(), request=req(worktree="feat/auth"))
    assert result["ok"] is True
    assert h_proc.called_with("--cwd", "/repo.feat-auth"), "the worker lives in the worktree"
    start = next(c for c in h_proc.calls if c[1:3] == ["agent", "start"])
    assert "builder-feat-auth" in start


def test_a_worktree_worker_gets_the_worktree_as_cwd_and_no_workspace_of_its_own(world):
    h_proc, _ = world
    h_proc.replies[("worktree", "list")] = {
        "result": {
            "source": {"repo_root": "/repo"},
            "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
        }
    }
    result = run_dispatch(world, reg=registry(), request=req(worktree="feat/auth"))
    assert result["ok"] is True, result
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--cwd") + 1] == "/repo.feat-auth"
    assert split[split.index("--pane") + 1] == "w1:p2", "the run's middle placeholder"
    assert not h_proc.called_with("worktree", "open")
    assert not h_proc.called_with("workspace", "create")


def test_a_new_worker_lands_in_the_runs_workspace_whatever_its_cwd(monkeypatch, tmp_path):
    """Spec A 1: not the caller's workspace (`--current` is gone), not one per branch."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = FakeLayout()
    workspace, _slot, _middle, _right = fake.three_columns(str(ROOT))
    fake.add_workspace("/repo.feat-x")
    h_proc = FakeProc(replies={**STARTED}, layout=fake)
    result = run_dispatch(
        (h_proc, tmp_path / "registry.json"), reg=registry(), cwd=Path("/repo.feat-x")
    )
    assert result["ok"] is True, result
    assert fake.panes[result["pane"]]["workspace_id"] == workspace
    assert fake.panes[result["pane"]]["cwd"] == "/repo.feat-x"


def test_reusing_a_worker_leaves_the_layout_alone(world):
    h_proc, _ = world
    idle = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}
    h_proc.replies[("agent", "list")] = {"result": {"agents": [RUN_ORCH, idle]}}
    result = run_dispatch(world, reg=registry())
    assert result["ok"] is True, result
    touched = [c[1:3] for c in h_proc.calls if c[1] in ("pane", "workspace")]
    for verb in (
        ["pane", "split"],
        ["pane", "layout"],
        ["pane", "close"],
        ["workspace", "list"],
        ["workspace", "create"],
    ):
        assert verb not in touched, touched


def test_a_reviewer_goes_right_a_builder_in_the_middle(world):
    h_proc, _ = world
    run_dispatch(world, reg=registry(), request=req(role="reviewer"))
    run_dispatch(world, reg=registry())
    targets = [c[c.index("--pane") + 1] for c in h_proc.calls if c[1:3] == ["pane", "split"]]
    assert targets == ["w1:p3", "w1:p2"]


def test_the_projects_routing_puts_its_review_role_right(world):
    h_proc, _ = world
    works = work_roles({"routing": {"review": "auditor"}})
    run_dispatch(world, reg=registry(), request=req(role="auditor"), works=works)
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--pane") + 1] == "w1:p3"


@pytest.mark.parametrize(
    ("name", "columns"),
    [
        ("builder", {MIDDLE}),
        ("builder-plan-shop", {MIDDLE}),
        ("plan-reviewer-plan-shop", {RIGHT}),
        ("feat-x.auditor", {RIGHT}),
        ("auditor-feat-x", set()),
        ("orch", set()),
        ("fast-review-x", {MIDDLE, RIGHT}),
    ],
)
def test_an_agents_name_tells_its_column(name, columns):
    raw = {
        "routing": {"review-final": "auditor", "patch": "fast", "review-fast": "fast-review"},
        "roles": {"auditor": {"name_template": "{branch}.{role}"}, "broken": {"name_template": 1}},
    }
    templates = name_templates(raw)
    assert "broken" not in templates
    assert columns_of_agent(name, works=work_roles(raw), templates=templates) == columns


def test_a_dispatch_reopens_the_column_beside_a_running_agent(monkeypatch, tmp_path):
    """The right column closed by hand while a builder runs: a reviewer lands right again."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = run_layout(str(ROOT))
    assert fake.agents is not None
    fake.agents.append({"name": "builder-plan-shop", "pane_id": "w1:p2"})
    fake.rename("w1:p2", "")
    fake.close("w1:p3")
    h_proc = FakeProc(replies={**STARTED}, layout=fake)
    result = run_dispatch(
        (h_proc, tmp_path / "registry.json"), reg=registry(), request=req(role="reviewer")
    )
    assert result["pane"] is not None and "layout" not in result
    xs = {pane: rect[0] for pane, rect in fake.rects_of("w1:p4").items()}
    assert sorted(xs, key=lambda pane: xs[pane]) == ["w1:p4", "w1:p2", result["pane"]]


def test_a_held_layout_lock_builds_no_pane(world, monkeypatch):
    monkeypatch.setattr(layout_module, "LOCK_TIMEOUT_S", 0.0)
    h_proc, _ = world
    with (state_dir(ROOT).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        result = run_dispatch(world, reg=registry())
    assert result == {"ok": False, "pane": None, "agent_id": None, "error": "layout_busy"}
    assert not h_proc.called_with("pane", "split")


def test_a_run_workspace_that_cannot_be_created_is_no_run_workspace(monkeypatch, tmp_path):
    """No `orch`, no workspace for the root, and `workspace create` refused: nothing split."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    h_proc = FakeProc(replies={**STARTED, ("workspace", "create"): {}}, layout=FakeLayout())
    result = run_dispatch((h_proc, tmp_path / "registry.json"), reg=registry())
    assert result == {"ok": False, "pane": None, "agent_id": None, "error": "no_run_workspace"}
    assert h_proc.called_with("workspace", "create"), h_proc.flat()
    assert not h_proc.called_with("pane", "split"), h_proc.flat()


def test_a_foreign_layout_is_named_degraded_in_the_answer(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = FakeLayout()
    fake.add_workspace(str(ROOT))
    h_proc = FakeProc(replies={**STARTED}, layout=fake)
    result = run_dispatch((h_proc, tmp_path / "registry.json"), reg=registry())
    assert result["ok"] is True and result["layout"] == "degraded", result


def test_a_dispatch_beside_a_lone_orch_is_not_degraded(monkeypatch, tmp_path):
    """Every pane but `orch`'s was closed by hand; this ended with `no_anchor_pane`."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = run_layout(str(ROOT))
    fake.close("w1:p2")
    fake.close("w1:p3")
    h_proc = FakeProc(replies={**STARTED}, layout=fake)
    result = run_dispatch((h_proc, tmp_path / "registry.json"), reg=registry())
    assert result["ok"] is True and "layout" not in result, result
    assert len(fake.rects_of("w1:p4")) == 3


def test_main_hands_dispatch_the_routing_and_the_workspace_table(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    write_role_fixture(root, "auditor")
    _write_config(root, '[routing]\nreview = "auditor"\n\n[workspace]\nlabel = "lh {repo}"\n')
    seen: list[dict] = []

    def spy(_request, **kwargs):
        seen.append(kwargs)
        return {"ok": True, "pane": "w1:p6", "agent_id": AGENT_ID}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    _line(["--work", "review", "--kind", "claude", "--model", "sonnet"], root, monkeypatch, capsys)
    assert seen[0]["works"]["review"] == "auditor"
    assert seen[0]["workspace_cfg"].label == "lh {repo}"


def test_a_worktree_dispatch_hands_the_roots_claude_settings_not_the_worktrees(
    monkeypatch, tmp_path
):
    """`agent_args()` is built with `root=root` (the canonical root), never the worktree's
    own cwd -- a worktree need not carry `.lean-ctx/lean-herdr/claude/<role>.json` at all,
    and the file dispatch() hands the agent is named by the ROLE, not by the branch-qualified
    agent name Herdr sees.
    """
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    write_role_fixture(tmp_path, "builder")
    worktree_path = tmp_path.parent / "repo.feat-auth"
    h_proc = FakeProc(
        replies={
            **STARTED,
            ("worktree", "list"): {
                "result": {
                    "source": {"repo_root": str(tmp_path)},
                    "worktrees": [
                        {
                            "branch": "feat/auth",
                            "path": str(worktree_path),
                        }
                    ],
                }
            },
        },
        layout=run_layout(str(tmp_path)),
    )
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps(registry()), encoding="utf-8")

    result = dispatch(
        req(worktree="feat/auth"),
        herdr=Herdr(runner=h_proc),
        root=tmp_path,
        registry_path=registry_path,
        waiter=lambda *a, **kw: AGENT_ID,
    )

    assert result["ok"] is True
    start = next(c for c in h_proc.calls if c[1:3] == ["agent", "start"])
    assert "builder-feat-auth" in start, "named by role AND branch on the herdr agent name"
    settings_arg = start[start.index("--settings") + 1]
    assert settings_arg == str(claude_settings_path(tmp_path, "builder")), start
    assert settings_arg != str(claude_settings_path(worktree_path, "builder"))


def test_a_missing_worktrunk_reports_worktrunk_missing(world, monkeypatch):
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: None)
    h_proc, _ = world
    h_proc.replies = {
        ("worktree", "list"): {"result": {"source": {"repo_root": "/repo"}, "worktrees": []}},
    }
    result = run_dispatch(world, reg=registry(), request=req(worktree="feat/new"))
    assert result["error"] == "worktrunk_missing"


def provisioned_world(monkeypatch, tmp_path, *, with_source: bool):
    """A root whose list names one skill for the builder, and the worktree dispatch lands in."""
    root, tree = tmp_path / "repo", tmp_path / "repo.feat-auth"
    (root / WORKTREE_FILES).parent.mkdir(parents=True)
    (root / WORKTREE_FILES).write_text(
        '[builder]\nfiles = [".claude/skills/herdr/SKILL.md"]\n', encoding="utf-8"
    )
    if with_source:
        skill = root / ".claude" / "skills" / "herdr" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("skill\n", encoding="utf-8")
    tree.mkdir()
    monkeypatch.setattr("lean_herdr.workers.dispatch.ensure_worktree", lambda *_a, **_kw: tree)
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    proc = FakeProc(replies={**STARTED}, layout=run_layout(str(root)))
    registry_file = tmp_path / "registry.json"
    registry_file.write_text(json.dumps(registry()), encoding="utf-8")
    result = dispatch(
        req(worktree="feat/auth"),
        herdr=Herdr(runner=proc),
        root=root,
        registry_path=registry_file,
        waiter=lambda *_a, **_kw: AGENT_ID,
    )
    return result, proc, tree


def test_a_worktree_dispatch_copies_the_roles_files_into_the_worktree(monkeypatch, tmp_path):
    result, _, tree = provisioned_world(monkeypatch, tmp_path, with_source=True)
    assert result["ok"] is True, result
    assert (tree / ".claude/skills/herdr/SKILL.md").read_text(encoding="utf-8") == "skill\n"


def test_a_missing_source_builds_no_worker(monkeypatch, tmp_path):
    result, proc, _ = provisioned_world(monkeypatch, tmp_path, with_source=False)
    assert result == {
        "ok": False,
        "pane": None,
        "agent_id": None,
        "error": "worktree_file_missing: .claude/skills/herdr/SKILL.md",
    }
    assert not proc.called_with("pane", "split")


def test_plan_flags_belong_to_a_log_command(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _spy_dispatch(monkeypatch)
    result = _line(
        ["builder", "--kind", "claude", "--model", "sonnet", "--plan", "shop"],
        root,
        monkeypatch,
        capsys,
    )
    assert result == {"ok": False, "error": "usage_error: --plan belongs to a log command"}


def test_an_agent_name_over_32_characters_is_refused_before_any_pane(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    write_role_fixture(root, "builder")
    _no_launch(monkeypatch)
    result = _line(
        [
            "builder",
            "--kind",
            "claude",
            "--model",
            "sonnet",
            "--worktree",
            "plan/a-slug-far-too-long-x",
        ],
        root,
        monkeypatch,
        capsys,
    )
    assert result == {
        "ok": False,
        "error": "config_error: agent name 'builder-plan-a-slug-far-too-long-x' has 34 characters, herdr allows 32",
    }


def test_an_agent_name_of_exactly_32_characters_still_dispatches(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    write_role_fixture(root, "builder")
    # No repository here: the spec names no card, and the target is the work branch.
    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: "# A spec\n")
    seen = _spy_dispatch(monkeypatch)
    result = _line(
        [
            "builder",
            "--kind",
            "claude",
            "--model",
            "sonnet",
            "--worktree",
            "plan/a-slug-far-too-long",
            "--spec",
            "docs/specs/x.md",
        ],
        root,
        monkeypatch,
        capsys,
    )
    assert result["ok"] is True
    assert result["target"] == seen[0].base == "main"
    assert len(seen) == 1


def test_a_worker_bin_directory_types_no_path_line(world, tmp_path):
    """`pylsp` comes with the install now: the pane's PATH stays what its shell built."""
    h_proc, path = world
    (tmp_path / ".lean-ctx" / "lean-herdr" / "bin").mkdir(parents=True)
    path.write_text(json.dumps(registry()), encoding="utf-8")
    dispatch(
        req(),
        herdr=Herdr(runner=h_proc),
        root=tmp_path,
        registry_path=path,
        waiter=lambda *a, **kw: AGENT_ID,
    )
    assert not any(call[1:3] == ["pane", "run"] for call in h_proc.calls)
    split = h_proc.calls[[call[1:3] for call in h_proc.calls].index(["pane", "split"])]
    assert not any(arg.startswith("PATH=") for arg in split)


def test_without_a_worker_bin_nothing_is_typed_into_the_pane(world, tmp_path):
    h_proc, path = world
    path.write_text(json.dumps(registry()), encoding="utf-8")
    dispatch(
        req(),
        herdr=Herdr(runner=h_proc),
        root=tmp_path,
        registry_path=path,
        waiter=lambda *a, **kw: AGENT_ID,
    )
    assert not any(call[1:3] == ["pane", "run"] for call in h_proc.calls)


# -- opencode's server ---------------------------------------------------------------


def oc_req(**kwargs) -> DispatchRequest:
    """An opencode worker on an OpenRouter model -- the kind that gets a server of its own."""
    return req(kind="opencode", model="openrouter/deepseek/deepseek-v3.2", **kwargs)


IDLE_WORKER = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}


def pane_lines(h_proc: FakeProc) -> list[str]:
    """Every line typed into a pane's shell, in order."""
    return [c[4] for c in h_proc.calls if c[1:3] == ["pane", "run"]]


def test_an_opencode_worker_gets_its_config_on_the_split_and_its_password_by_file(
    world, opencode_server
):
    h_proc, _ = world
    result = run_dispatch(world, reg=registry(), request=oc_req())
    assert result["ok"] is True, result
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert f"{CONFIG_ENV}={config_path('builder')}" in split
    assert not any(arg.startswith(f"{PASSWORD_ENV}=") for arg in split)
    secret = secret_path("builder").read_text(encoding="utf-8")
    assert secret not in " ".join(" ".join(c) for c in h_proc.calls), "never in argv"
    quoted = shlex.quote(str(secret_path("builder")))
    assert pane_lines(h_proc) == [
        f'export {PASSWORD_ENV}="$(cat {quoted})"',
        serve_line(opencode_server.port),
    ]
    assert opencode_server.seen[0][2] == secret, "the server is asked with the pane's password"


def test_the_password_line_comes_first_then_the_server(world, opencode_server, tmp_path):
    h_proc, path = world
    path.write_text(json.dumps(registry()), encoding="utf-8")
    dispatch(
        oc_req(),
        herdr=Herdr(runner=h_proc),
        root=tmp_path,
        registry_path=path,
        waiter=lambda *a, **kw: AGENT_ID,
    )
    lines = pane_lines(h_proc)
    assert lines[0].startswith(f"export {PASSWORD_ENV}=")
    assert lines[1:] == [serve_line(opencode_server.port)]
    verbs = [c[1:3] for c in h_proc.calls]
    runs = [i for i, verb in enumerate(verbs) if verb == ["pane", "run"]]
    assert verbs.index(["pane", "split"]) < runs[0] and runs[-1] < verbs.index(["agent", "start"])


def test_the_first_session_carries_role_model_and_the_workers_directory(world, opencode_server):
    h_proc, _ = world
    assert run_dispatch(world, reg=registry(), request=oc_req())["ok"] is True
    body = next(b for m, p, _pw, b in opencode_server.seen if (m, p) == ("POST", "/api/session"))
    assert body == {
        "agent": "builder",
        "model": {"providerID": "openrouter", "id": "deepseek/deepseek-v3.2"},
        "location": {"directory": "/repo"},
    }
    start = next(c for c in h_proc.calls if c[1:3] == ["agent", "start"])
    assert start[start.index("--") + 1 :] == [
        "--server",
        f"http://127.0.0.1:{opencode_server.port}",
        "--session",
        STUB_SESSION,
    ], "no --model, no --agent: opencode 2.0 refuses both"
    assert session_path("builder").read_text(encoding="utf-8") == STUB_SESSION


def test_a_worktree_worker_gets_the_roles_agent_and_config_and_the_worktrees_directory(
    world, opencode_server
):
    """Here name and role differ (`builder-feat-auth` vs `builder`), and so do worktree and root."""
    h_proc, _ = world
    h_proc.replies[("worktree", "list")] = {
        "result": {
            "source": {"repo_root": "/repo"},
            "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
        }
    }
    result = run_dispatch(world, reg=registry(), request=oc_req(worktree="feat/auth"))
    assert result["ok"] is True and result["agent"] == "builder-feat-auth", result
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert f"{CONFIG_ENV}={config_path('builder')}" in split, "the role's config, not the name's"
    body = next(b for m, p, _pw, b in opencode_server.seen if (m, p) == ("POST", "/api/session"))
    assert body["agent"] == "builder", "the role's agent, not the Herdr name"
    assert body["location"] == {"directory": "/repo.feat-auth"}, "the worktree, not the root"
    assert session_path("builder-feat-auth").read_text(encoding="utf-8") == STUB_SESSION


def test_a_failed_password_line_starts_no_server_and_no_agent(world, opencode_server):
    h_proc, _ = world
    h_proc.replies[("pane", "run")] = Completed(returncode=1, stderr="pane not found")
    result = run_dispatch(world, reg=registry(), request=oc_req())
    assert result == {"ok": False, "pane": "w1:p6", "agent_id": None, "error": "pane_run_failed"}
    assert len(pane_lines(h_proc)) == 1 and opencode_server.seen == []
    assert not any(c[1:3] == ["agent", "start"] for c in h_proc.calls)


def test_a_silent_server_gets_one_more_on_a_new_port_then_is_opencode_no_server(world, monkeypatch):
    h_proc, _ = world
    ports = iter([4100, 4200])
    monkeypatch.setattr(opencode_module, "free_port", lambda: next(ports))
    monkeypatch.setattr(opencode_module, "verify", lambda *a, **kw: False)
    result = run_dispatch(
        world,
        reg=registry(),
        request=oc_req(),
        waiter=lambda *a, **kw: pytest.fail("no waiter without a server"),
    )
    assert result == {
        "ok": False,
        "pane": "w1:p6",
        "agent_id": None,
        "error": "opencode_no_server",
    }
    assert pane_lines(h_proc)[1:] == [serve_line(4100), KILL_JOB_LINE, serve_line(4200)]
    assert not any(c[1:3] == ["agent", "start"] for c in h_proc.calls)


def test_a_claude_worker_gets_no_server_and_no_password_file(world):
    h_proc, _ = world
    assert run_dispatch(world, reg=registry())["ok"] is True
    assert not any(CONFIG_ENV in " ".join(c) for c in h_proc.calls)
    assert pane_lines(h_proc) == []
    assert not any("--server" in c for c in h_proc.calls)
    assert not secret_path("builder").exists()


def test_a_reused_opencode_worker_drops_its_session_file_and_gets_a_typed_clear(world):
    h_proc, _ = world
    h_proc.replies = {("agent", "list"): {"result": {"agents": [IDLE_WORKER]}}}
    opencode_module.ensure_files_dir()
    session_path("builder").write_text("ses_last_order", encoding="utf-8")
    assert run_dispatch(world, reg=registry(), request=oc_req())["ok"] is True
    assert not session_path("builder").exists()
    typed = next(c for c in h_proc.calls if c[1:3] == ["agent", "prompt"])
    assert typed[3:5] == ["builder", "/clear"] and "--wait" not in typed
    assert pane_lines(h_proc) == [], "the worker lives on, its server with it"


def test_a_blocked_opencode_worker_keeps_its_session_file_and_gets_no_clear(world):
    h_proc, _ = world
    h_proc.replies = {
        ("agent", "list"): {"result": {"agents": [{**IDLE_WORKER, "agent_status": "blocked"}]}},
        ("agent", "read"): "Allow this command?\n",
    }
    opencode_module.ensure_files_dir()
    session_path("builder").write_text("ses_last_order", encoding="utf-8")
    assert run_dispatch(world, reg=registry(), request=oc_req())["error"] == "agent_blocked"
    assert session_path("builder").exists(), "nothing happens to a worker waiting in a dialog"
    assert not h_proc.called_with("agent", "prompt")


# -- the provider choice (plan C) ------------------------------------------

OR_MODEL = "openrouter/deepseek/deepseek-v3.2"
FEEDBACK = {"refresh": "switched", "reload": None, "top": "gmicloud/fp8"}
EXISTING = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}
HOOK_CONFIG = Path("/data/opencode/builder.json")


def or_request(kind: str = "opencode") -> DispatchRequest:
    return req(kind=kind, model=OR_MODEL)


def hooked_launch(monkeypatch, feedback: dict | None) -> list[tuple]:
    """`hooks.launch` handing out a real launch -- its port leads to `opencode_server`."""
    seen: list[tuple] = []

    def launch(root, agent, role, model, providers_cfg, **kwargs):
        seen.append((root, agent, role, model, providers_cfg, kwargs))
        return opencode_module.prepare(agent, HOOK_CONFIG), feedback

    monkeypatch.setattr("lean_herdr.providers.hooks.launch", launch)
    return seen


def test_a_new_opencode_pane_starts_through_the_provider_hook(world, opencode_server, monkeypatch):
    seen = hooked_launch(monkeypatch, dict(FEEDBACK))
    cfg = ProvidersSettings(auto=True)
    result = run_dispatch(world, reg=registry(), request=or_request(), providers_cfg=cfg)
    assert result["ok"] is True, result
    assert result["providers"] == FEEDBACK
    assert seen == [(ROOT, "builder", "builder", OR_MODEL, cfg, {})]
    h_proc, _ = world
    assert h_proc.called_with("--env", f"{CONFIG_ENV}={HOOK_CONFIG}"), h_proc.flat()


def test_the_provider_feedback_rides_on_no_agent_id_too_and_never_sets_ok(
    world, opencode_server, monkeypatch
):
    hooked_launch(monkeypatch, dict(FEEDBACK))
    result = run_dispatch(world, reg=registry(), request=or_request(), agent_id=None)
    assert result["ok"] is False and result["error"] == "no_agent_id"
    assert result["providers"] == FEEDBACK


def test_an_opencode_pane_without_an_openrouter_model_carries_no_providers_key(
    world, opencode_server
):
    result = run_dispatch(world, reg=registry(), request=req(kind="opencode"))
    assert result["ok"] is True and "providers" not in result


def test_a_claude_pane_never_asks_the_provider_hook(world, monkeypatch):
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.launch",
        lambda *a, **k: pytest.fail("claude has no provider order"),
    )
    result = run_dispatch(world, reg=registry())
    assert result["ok"] is True and "providers" not in result


def reusing(world, monkeypatch, answer):
    """An existing `builder` in the listing, and `hooks.reuse` answering `answer`."""
    h_proc, _ = world
    h_proc.replies = {("agent", "list"): {"result": {"agents": [dict(EXISTING)]}}}
    seen: list[dict] = []

    def reuse(herdr, entry, role, model, providers_cfg, *, registry_path):
        seen.append(
            {
                "entry": dict(entry),
                "role": role,
                "model": model,
                "cfg": providers_cfg,
                "registry_path": registry_path,
                "typed_before": [c for c in h_proc.calls if c[1:3] == ["agent", "prompt"]],
            }
        )
        return answer

    monkeypatch.setattr("lean_herdr.providers.hooks.reuse", reuse)
    return seen


def test_a_reused_opencode_worker_passes_the_reuse_hook_and_is_cleared(world, monkeypatch):
    answer = Reuse({"refresh": "auto_off", "reload": None, "top": "a/fp8"}, None)
    seen = reusing(world, monkeypatch, answer)
    waited: list[dict] = []
    result = run_dispatch(
        world,
        reg=registry(),
        request=or_request(),
        waiter=lambda *a, **kw: (waited.append(kw), AGENT_ID)[1],
    )
    h_proc, path = world
    assert seen == [
        {
            "entry": EXISTING,
            "role": "builder",
            "model": OR_MODEL,
            "cfg": None,
            "registry_path": path,
            "typed_before": [],
        }
    ]
    assert result["providers"] == answer.providers
    assert any("/clear" in call for call in h_proc.calls), h_proc.flat()
    assert waited[0]["exclude"] is None


def test_the_reload_comes_before_the_clear_and_the_waiter_passes_over_the_old_id(
    world, monkeypatch
):
    """`location/reload` answers once the server rebuilt its locations; /clear only then."""
    answer = Reuse({"refresh": "switched", "reload": "reloaded", "top": "b/fp8"}, "mcp-old")
    seen = reusing(world, monkeypatch, answer)
    waited: list[dict] = []
    result = run_dispatch(
        world,
        reg=registry(),
        request=or_request(),
        waiter=lambda *a, **kw: (waited.append(kw), AGENT_ID)[1],
    )
    h_proc, _ = world
    assert result["ok"] is True and result["providers"]["reload"] == "reloaded"
    assert seen[0]["typed_before"] == [], "nothing is typed before the reload"
    typed = [c[3:5] for c in h_proc.calls if c[1:3] == ["agent", "prompt"]]
    assert typed == [["builder", "/clear"]]
    assert waited[0]["exclude"] == "mcp-old"


def test_the_reuse_hook_gets_the_default_registry_without_an_injected_one(world, monkeypatch):
    seen = reusing(world, monkeypatch, Reuse(None, None))
    h_proc, _ = world
    dispatch(
        or_request(),
        herdr=Herdr(runner=h_proc),
        root=ROOT,
        waiter=lambda *a, **kw: AGENT_ID,
    )
    assert seen[0]["registry_path"] == dispatch_module.default_registry_path()


def test_a_blocked_worker_never_reaches_the_reuse_hook(world, monkeypatch):
    """The hardening's block check stays first: no refresh, no reload, no clear (spec 1.2 D27)."""
    h_proc, _ = world
    h_proc.replies = {
        ("agent", "list"): {"result": {"agents": [dict(EXISTING, agent_status="blocked")]}},
        ("agent", "read"): "Allow this command?\n",
    }
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.reuse", lambda *a, **k: pytest.fail("no reuse while blocked")
    )
    result = run_dispatch(
        world,
        reg=registry(),
        request=or_request(),
        waiter=lambda *a, **kw: pytest.fail("no waiter for a worker in a dialog"),
    )
    assert result["error"] == "agent_blocked"
    assert not any("/clear" in call for call in h_proc.calls), h_proc.flat()


def test_a_reused_claude_worker_skips_the_reuse_hook(world, monkeypatch):
    h_proc, _ = world
    h_proc.replies = {("agent", "list"): {"result": {"agents": [dict(EXISTING)]}}}
    monkeypatch.setattr(
        "lean_herdr.providers.hooks.reuse",
        lambda *a, **k: pytest.fail("claude has no provider order"),
    )
    result = run_dispatch(world, reg=registry(), request=or_request(kind="claude"))
    assert result["ok"] is True and "providers" not in result
    assert any("/clear" in call for call in h_proc.calls), h_proc.flat()


def test_the_build_mode_hands_dispatch_the_providers_block(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG + "\n[providers]\nauto = true\nmin_uptime = 95\n")
    write_role_fixture(root, "builder")
    seen: dict = {}

    def spy(request, **kwargs):
        seen.update(kwargs)
        return {"ok": True, "pane": "w1:p6", "agent_id": AGENT_ID}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    _line(BUILD_ARGS, root, monkeypatch, capsys)
    assert seen["providers_cfg"] == ProvidersSettings(auto=True, min_uptime=95.0)


def test_a_broken_providers_block_is_a_config_error_before_any_start(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _write_config(root, BUILDER_CONFIG + "\n[providers]\nswitch_tolerance = 1\n")
    write_role_fixture(root, "builder")
    _no_launch(monkeypatch)
    answer = _line(BUILD_ARGS, root, monkeypatch, capsys)
    assert answer["ok"] is False
    assert answer["error"].startswith("config_error: providers.switch_tolerance"), answer


def test_the_reuse_hook_gets_the_providers_block_dispatch_got(world, monkeypatch):
    """Under `[providers].auto = true` a reused worker refreshes: the block reaches the hook."""
    seen = reusing(world, monkeypatch, Reuse(None, None))
    cfg = ProvidersSettings(auto=True)
    run_dispatch(world, reg=registry(), request=or_request(), providers_cfg=cfg)
    assert seen[0]["cfg"] is cfg


def test_a_reused_worker_reloads_through_the_real_hook_and_waits_past_its_old_id(
    world, opencode_server, monkeypatch
):
    """dispatch -> hooks.reuse -> the pane's own server -> /clear -> the waiter with `exclude`.

    Nothing between them is patched: the target top differs from the loaded one, the server
    found through the TUI's `--server` reloads, the load row follows, and lean-ctx's old entry
    -- still registered on the first poll -- is passed over for the one it registers anew.
    """
    h_proc, path = world
    h_proc.replies = {
        ("agent", "list"): {"result": {"agents": [dict(EXISTING)]}},
        ("pane", "process-info"): process_info(tui_argv(opencode_server.port)),
    }
    opencode_module.ensure_files_dir()
    secret_path("builder").write_text("pane-password", encoding="utf-8")
    slug = OR_MODEL.removeprefix("openrouter/")
    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(con, consumer_row("builder", slug, "novita/fp8"))
        store.open_load(con, "builder", "builder", slug, "gmicloud/fp8", at=10.0)
    con.close()
    reload = opencode_module.Server.reload
    typed_at_reload: list[list[str]] = []

    def reloading(server):
        typed_at_reload.extend(c for c in h_proc.calls if c[1:3] == ["agent", "prompt"])
        return reload(server)

    monkeypatch.setattr(opencode_module.Server, "reload", reloading)
    polls: list[float] = []

    def sleep(seconds: float) -> None:
        """Between two polls lean-ctx registers anew, and its old entry is gone."""
        polls.append(seconds)
        renewed = {"agents": [{"agent_id": "mcp-new", "pid": 42}]}
        path.write_text(json.dumps(renewed), encoding="utf-8")

    result = run_dispatch(
        world,
        reg=registry(),
        request=or_request(),
        waiter=lambda *a, **kw: dispatch_module.wait_for_agent_id(*a, sleep=sleep, **kw),
    )
    assert result["ok"] is True, result
    assert result["providers"] == {"refresh": "auto_off", "reload": "reloaded", "top": "novita/fp8"}
    assert [(method, route) for method, route, *_ in opencode_server.seen] == [
        ("POST", "/api/location/reload")
    ]
    assert typed_at_reload == [], "nothing is typed before the reload"
    typed = [c[3:5] for c in h_proc.calls if c[1:3] == ["agent", "prompt"]]
    assert typed == [["builder", "/clear"]]
    con = store.connect()
    loaded = store.current_load(con, "builder")
    con.close()
    assert loaded is not None and loaded["top_tag"] == "novita/fp8"
    assert (result["agent_id"], len(polls)) == ("mcp-new", 1), f"{AGENT_ID} passed over once"


# -- dispatch close (spec A 3.3) ------------------------------------------------------


def closing(monkeypatch, fake: FakeLayout, agents: dict[str, str]) -> tuple[Herdr, FakeProc]:
    """A herdr over `fake` whose `agent list` names `orch` and every name -> pane in `agents`."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    listing = [RUN_ORCH, *({"name": name, "pane_id": pane} for name, pane in agents.items())]
    proc = FakeProc(replies={("agent", "list"): {"result": {"agents": listing}}}, layout=fake)
    return Herdr(runner=proc), proc


def test_close_with_no_herdr_answer_is_no_herdr_server(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    proc = FakeProc(replies={("agent", "list"): {}})
    herdr = Herdr(runner=proc)
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {"ok": False, "error": "no_herdr_server"}
    assert not proc.called_with("pane", "close")


def test_close_takes_exact_names_never_a_suffix(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    mine = str(fake.split("w1:p2", "down", 0.5, "/repo.x", {}))
    other = str(fake.split("w1:p3", "down", 0.5, "/repo.feat-x", {}))
    herdr, _ = closing(monkeypatch, fake, {"builder-x": mine, "builder-feat-x": other})
    answer = close_worktree("x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {"ok": True, "closed": [{"agent": "builder-x", "pane": mine}]}
    assert mine not in fake.panes and other in fake.panes


def test_close_with_a_work_closes_only_that_roles_pane(monkeypatch, tmp_path):
    """A plan step's pane goes, the branch's other workers stay (spec C)."""
    fake = run_layout(str(ROOT))
    writer = str(fake.split("w1:p2", "down", 0.5, "/repo.plan-shop", {}))
    builder = str(fake.split("w1:p3", "down", 0.5, "/repo.plan-shop", {}))
    herdr, _ = closing(
        monkeypatch, fake, {"plan-writer-plan-shop": writer, "builder-plan-shop": builder}
    )
    answer = close_worktree(
        "plan/shop", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path, work="plan"
    )
    assert answer == {"ok": True, "closed": [{"agent": "plan-writer-plan-shop", "pane": writer}]}
    assert writer not in fake.panes and builder in fake.panes


def test_close_finds_a_role_known_only_from_its_roles_table(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, _ = closing(monkeypatch, fake, {"refactorer-feat-x": pane})
    raw = {"roles": {"refactorer": {"kind": "claude"}}}
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw=raw, orders_dir=tmp_path)
    assert answer == {"ok": True, "closed": [{"agent": "refactorer-feat-x", "pane": pane}]}


def test_close_with_an_open_order_closes_nothing_and_names_cancel(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, proc = closing(monkeypatch, fake, {"builder-feat-x": pane})
    order = {"to_agent": "builder-feat-x", "description": "d"}
    append("o-open", "created", "orch", order, orders=tmp_path)
    append("o-done", "created", "orch", order, orders=tmp_path)
    append("o-done", "completed", "builder-feat-x", {"message": "done"}, orders=tmp_path)
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {
        "ok": False,
        "error": "open_orders",
        "task_ids": ["o-open"],
        "hint": CANCEL_HINT,
    }
    assert "lean-herdr dispatch cancel" in CANCEL_HINT
    assert pane in fake.panes and not proc.called_with("pane", "close")


def test_close_without_agents_is_ok_and_can_run_twice(monkeypatch, tmp_path):
    herdr, proc = closing(monkeypatch, run_layout(str(ROOT)), {})
    first = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    second = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert first == second == {"ok": True, "closed": []}
    assert not proc.called_with("pane", "close")


def test_close_releases_its_agents_panes_and_leaves_the_placeholders(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    herdr, proc = closing(monkeypatch, fake, {})
    run = RunWorkspace("w1", anchor="w1:p4", left="w1:p4")
    builder = str(place(herdr, run, MIDDLE, cwd="/repo.feat-x", env={}).pane)
    reviewer = str(place(herdr, run, RIGHT, cwd="/repo.feat-x", env={}).pane)
    listing = [
        RUN_ORCH,
        {"name": "builder-feat-x", "pane_id": builder},
        {"name": "reviewer-feat-x", "pane_id": reviewer},
    ]
    proc.replies[("agent", "list")] = {"result": {"agents": listing}}
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer["ok"] is True, answer
    assert sorted(entry["agent"] for entry in answer["closed"]) == [
        "builder-feat-x",
        "reviewer-feat-x",
    ]
    labels = sorted(info["label"] for info in fake.panes.values())
    assert labels == sorted([ORCH_LABEL, *LABELS.values()])


def test_close_names_a_placeholder_it_could_not_open_as_layout_note(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    herdr, proc = closing(monkeypatch, fake, {})
    run = RunWorkspace("w1", anchor="w1:p4", left="w1:p4")
    builder = str(place(herdr, run, MIDDLE, cwd="/repo.feat-x", env={}).pane)
    listing = [RUN_ORCH, {"name": "builder-feat-x", "pane_id": builder}]
    proc.replies[("agent", "list")] = {"result": {"agents": listing}}
    proc.replies[("pane", "split")] = {}
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {
        "ok": True,
        "closed": [{"agent": "builder-feat-x", "pane": builder}],
        "layout_note": f"no placeholder could be opened for the middle column of {builder}",
    }


def test_close_with_an_unreadable_order_log_closes_nothing(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, proc = closing(monkeypatch, fake, {"builder-feat-x": pane})

    def broken(**_kw):
        raise OrderLogError("order_log_unreadable: orders")

    monkeypatch.setattr(dispatch_module, "task_ids", broken)
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {"ok": False, "error": "order_log_unreadable: orders"}
    assert pane in fake.panes and not proc.called_with("pane", "close")


def test_close_under_a_held_layout_lock_is_layout_busy(monkeypatch, tmp_path):
    monkeypatch.setattr(layout_module, "LOCK_TIMEOUT_S", 0.0)
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, proc = closing(monkeypatch, fake, {"builder-feat-x": pane})
    with (state_dir(ROOT).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {"ok": False, "error": "layout_busy"}
    assert pane in fake.panes and not proc.called_with("pane", "close")


def test_a_pane_that_will_not_close_is_pane_close_failed(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, proc = closing(monkeypatch, fake, {"builder-feat-x": pane})
    proc.replies[("pane", "close")] = Completed(returncode=1, stderr="refused")
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {
        "ok": False,
        "error": "pane_close_failed",
        "closed": [],
        "failed": [{"agent": "builder-feat-x", "pane": pane}],
    }


def test_close_needs_worktree_and_takes_no_flag_of_another_mode(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    assert _line(["close"], root, monkeypatch, capsys) == {
        "ok": False,
        "error": "usage_error: close needs --worktree",
    }
    assert _line(
        ["close", "--worktree", "feat/x", "--kind", "claude"], root, monkeypatch, capsys
    ) == {
        "ok": False,
        "error": "usage_error: `close` does not take --kind",
    }
    assert _line(["close", "--worktree", "feat/x", "--await"], root, monkeypatch, capsys) == {
        "ok": False,
        "error": "usage_error: `close` does not take --await",
    }


def test_main_routes_close_into_close_worktree(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    seen: list[tuple[str, Path]] = []

    def spy(branch, **kwargs):
        seen.append((branch, kwargs["root"]))
        return {"ok": True, "closed": []}

    monkeypatch.setattr("lean_herdr.workers.dispatch.close_worktree", spy)
    assert _line(["close", "--worktree", "feat/x"], root, monkeypatch, capsys) == {
        "ok": True,
        "closed": [],
    }
    assert seen == [("feat/x", root)]


def test_main_hands_close_its_work(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    seen: list[str | None] = []

    def spy(_branch, **kwargs):
        seen.append(kwargs.get("work"))
        return {"ok": True, "closed": []}

    monkeypatch.setattr("lean_herdr.workers.dispatch.close_worktree", spy)
    argv = ["close", "--worktree", "plan/shop", "--work", "plan-review"]
    assert _line(argv, root, monkeypatch, capsys) == {"ok": True, "closed": []}
    assert _line(["close", "--worktree", "plan/shop"], root, monkeypatch, capsys)["ok"] is True
    assert seen == ["plan-review", None]


def test_close_with_an_unknown_work_is_a_config_error(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    argv = ["close", "--worktree", "plan/shop", "--work", "nope"]
    assert _line(argv, root, monkeypatch, capsys) == {
        "ok": False,
        "error": "config_error: no role for work 'nope'",
    }


def test_main_hands_the_await_table_to_the_wait(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    (root / SETTINGS_PATH).parent.mkdir(parents=True)
    (root / SETTINGS_PATH).write_text("[await]\nnote_max_age_min = 5\n", encoding="utf-8")
    seen: list[AwaitSettings] = []

    def spy(_req, **kwargs):
        seen.append(kwargs["await_cfg"])
        return {"ok": True}

    monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", spy)
    argv = ["builder", "--kind", "claude", "--await", "--task-id", "o-1"]
    assert _line(argv, root, monkeypatch, capsys) == {"ok": True}
    assert seen == [AwaitSettings(note_max_age_min=5)]


@pytest.mark.parametrize(
    ("line", "error"),
    [
        ("note_max_age_min = 0", "await.note_max_age_min: 0 is not a whole number >= 1"),
        ("max_wait_min = 56", "await.max_wait_min: 56 is above 55"),
    ],
)
def test_a_broken_await_table_is_a_config_error(line, error, monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    (root / SETTINGS_PATH).parent.mkdir(parents=True)
    (root / SETTINGS_PATH).write_text(f"[await]\n{line}\n", encoding="utf-8")
    argv = ["builder", "--kind", "claude", "--await", "--task-id", "o-1"]
    assert _line(argv, root, monkeypatch, capsys) == {
        "ok": False,
        "error": f"config_error: {error}",
    }


def test_the_vault_decides_the_model_of_a_worker(monkeypatch, tmp_path):
    root = tmp_path / "repo"
    _write_config(root, '[roles.builder]\nkind = "claude"\nmodel = "haiku"\n')
    write_role_fixture(root, "builder")
    write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "opus"\n')
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    seen = []

    def spy(request, **_kwargs):
        seen.append((request.kind, request.model))
        return {"ok": True}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    main(["builder"])
    main(["builder", "--model", "sonnet"])
    assert seen == [("claude", "opus"), ("claude", "sonnet")], "the call beats the vault"


def test_a_vault_without_its_file_starts_nothing(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    _write_config(root, '[roles.builder]\nkind = "claude"\nmodel = "haiku"\n')
    write_role_fixture(root, "builder")
    target = write_vault(monkeypatch, tmp_path, None)
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
    _no_launch(monkeypatch)
    assert main(["builder"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False
    assert answer["error"].startswith("config_error: ") and str(target) in answer["error"]


def test_a_claude_start_without_a_model_omits_the_flag():
    prompt = ROOT / ".lean-ctx" / "lean-herdr" / "roles" / "orchestrator.md"
    assert agent_args("claude", "", prompt, "orchestrator", root=ROOT) == [
        "--append-system-prompt-file",
        "/repo/.lean-ctx/lean-herdr/roles/orchestrator.md",
        "--settings",
        "/repo/.lean-ctx/lean-herdr/claude/orchestrator.json",
    ]
