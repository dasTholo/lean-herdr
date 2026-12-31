"""`effort` per role: from the settings to the command line, the answer and the order log."""

import functools
import json
from itertools import pairwise
from pathlib import Path

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.board.overview import overview
from lean_herdr.orders.orderlog import append, read_events, state_dir
from lean_herdr.orders.orders import fold
from lean_herdr.orders.report import main as report_main
from lean_herdr.settings import SETTINGS_PATH, WorkspaceSettings, project_settings, settings_for
from lean_herdr.workers.dispatch import (
    AGENT_ENV,
    CLAUDE_EFFORTS,
    EFFORT_ENV,
    MODEL_ENV,
    DispatchRequest,
    agent_args,
    dispatch,
    effort_problem,
    main,
)
from lean_herdr.workspace import workspace
from lean_herdr.workspace.checkcmd import workspace_check
from lean_herdr.workspace.initcmd import workspace_init
from tests.doubles import (
    FakeProc,
    agent_started,
    run_layout,
    which_stub,
    write_role_fixture,
    write_vault,
)

AGENT_ID = "mcp-1-a"


@pytest.fixture
def root(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    write_role_fixture(repo, "builder", "orchestrator")
    monkeypatch.setattr("shutil.which", which_stub(True))
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: repo)
    monkeypatch.setattr("lean_herdr.orders.report.canonical_root", lambda *a, **kw: repo)
    return repo


def config(root, text):
    path = root / SETTINGS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_vault_beats_the_repository_and_the_role_beats_the_default(root, monkeypatch, tmp_path):
    config(root, '[default]\neffort = "low"\n[roles.builder]\neffort = "medium"\n')
    assert settings_for("reviewer", project_settings(root)).effort == "low"
    assert settings_for("builder", project_settings(root)).effort == "medium"
    write_vault(monkeypatch, tmp_path, '[roles.builder]\neffort = "max"\n')
    assert settings_for("builder", project_settings(root)).effort == "max"


@pytest.mark.parametrize("effort", CLAUDE_EFFORTS)
def test_claude_gets_the_effort_on_its_command_line(effort):
    assert effort in ("low", "medium", "high", "xhigh", "max")
    assert effort_problem("claude", effort, "builder", {}) is None
    args = agent_args("claude", "sonnet", Path("/r.md"), "builder", root=Path("/"), effort=effort)
    assert args[:4] == ["--model", "sonnet", "--effort", effort]


def test_without_an_effort_no_flag_appears():
    assert effort_problem("opencode", "", "builder", {}) is None
    args = agent_args("claude", "sonnet", Path("/r.md"), "builder", root=Path("/"))
    assert "--effort" not in args


@pytest.mark.parametrize(
    ("kind", "effort", "error"),
    [
        (
            "claude",
            "minimal",
            f"config_error: builder: effort='minimal', allowed: {list(CLAUDE_EFFORTS)}",
        ),
        (
            "opencode",
            "high",
            "effort_unsupported: builder: effort='high' from [roles.builder], kind='opencode' takes none",
        ),
    ],
)
def test_an_effort_the_runtime_cannot_take_starts_nothing(
    root, monkeypatch, capsys, kind, effort, error
):
    config(root, f'[roles.builder]\nkind = "{kind}"\nmodel = "m"\neffort = "{effort}"\n')
    monkeypatch.setattr(
        "lean_herdr.workers.dispatch.dispatch", lambda *a, **kw: pytest.fail("started")
    )
    assert main(["builder"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": error}


def test_an_unsupported_effort_names_where_it_comes_from():
    default, role = {"effort": "high"}, {"kind": "opencode", "effort": "low"}
    data = {"default": default, "roles": {"builder": role, "lite": {"kind": "opencode"}}}
    assert "from [roles.builder]," in str(effort_problem("opencode", "low", "builder", data))
    for other in ("lite", "orchestrator"):
        assert "from [default]," in str(effort_problem("opencode", "high", other, data))


def test_the_answer_names_model_and_effort(root, monkeypatch, capsys):
    config(root, '[roles.builder]\nkind = "claude"\nmodel = "opus"\neffort = "high"\n')
    seen = []

    def spy(request, **_kwargs):
        seen.append(request.effort)
        return {"ok": True}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    main(["builder"])
    answer = json.loads(capsys.readouterr().out)
    assert (answer["model"], answer["effort"], seen) == ("opus", "high", ["high"])
    config(root, '[roles.builder]\nkind = "claude"\nmodel = "opus"\n')
    main(["builder"])
    assert json.loads(capsys.readouterr().out)["effort"] is None


def test_the_call_has_no_effort_flag(root, capsys):
    main(["builder", "--kind", "claude", "--model", "opus", "--effort", "max"])
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and "--effort" in answer["error"]


def split_env(proc):
    split = next(c for c in proc.calls if c[1:3] == ["pane", "split"])
    return dict(pair.split("=", 1) for flag, pair in pairwise(split) if flag == "--env")


def test_the_effort_reaches_the_pane_the_order_and_the_overview(
    root, monkeypatch, tmp_path, capsys
):
    """dispatch puts it into the pane, `report start` reads it there, overview prints it."""
    proc = FakeProc(
        replies={("agent", "start"): agent_started("builder", "w1:p6", kind="claude")},
        layout=run_layout(str(root)),
    )
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"agents": [{"agent_id": AGENT_ID, "pid": 42}]}))
    request = DispatchRequest(
        role="builder", kind="claude", model="opus", role_file=Path("/r.md"), effort="xhigh"
    )
    herdr = Herdr(runner=proc)
    result = dispatch(
        request, herdr=herdr, root=root, registry_path=registry, waiter=lambda *a, **kw: AGENT_ID
    )
    assert result["ok"] is True
    assert proc.called_with("agent", "start", "--effort", "xhigh"), proc.flat()

    env = split_env(proc)
    assert (env[MODEL_ENV], env[EFFORT_ENV]) == ("opus", "xhigh")
    for name in (AGENT_ENV, MODEL_ENV, EFFORT_ENV):
        monkeypatch.setenv(name, env[name])
    monkeypatch.setattr("lean_herdr.orders.report.worktree_stamp", lambda *a, **kw: {"head": "a1"})
    orders = state_dir(root)
    append("o-1", "created", "orch", {"to_agent": "builder", "description": "x"}, orders=orders)
    report_main(["start", "--task", "o-1"])
    monkeypatch.setenv(EFFORT_ENV, "low")
    report_main(["done", "--task", "o-1", "--message", "built"])
    capsys.readouterr()

    order = fold(read_events("o-1", orders=orders))
    assert (order.model, order.effort) == ("opus", "xhigh"), "the first start counts"
    row = overview(root=root, herdr=herdr)["orders"][0]
    assert (row["model"], row["effort"]) == ("opus", "xhigh")


def test_the_orchestrator_gets_its_effort_too(root):
    proc = FakeProc(
        replies={
            ("workspace", "list"): {"result": {"workspaces": []}},
            ("agent", "list"): {"result": {"agents": []}},
            ("pane", "list"): {"result": {"panes": [{"pane_id": "w3:p1", "workspace_id": "w3"}]}},
            ("pane", "split"): {"result": {"pane": {"pane_id": "w3:p9"}}},
            ("agent", "start"): agent_started("orch", "w3:p9", kind="claude"),
        }
    )
    start = functools.partial(
        workspace.start_orchestrator,
        herdr=Herdr(runner=proc),
        root=root,
        settings=WorkspaceSettings(),
        profile="minimal",
        model="opus",
        workspace_id="w3",
        ready_timeout_s=1.0,
        waiter=lambda *a, **kw: AGENT_ID,
    )
    assert start(kind="opencode", effort="high")["error"].startswith("effort_unsupported: ")
    assert proc.calls == [], "refused before anything started"
    start(kind="claude", effort="high")
    assert proc.called_with("agent", "start", "--effort", "high"), proc.flat()


@pytest.mark.parametrize(
    "path", ["lean_herdr/workspace/workspace.py", "lean_herdr/herdrplugin/handlers.py"]
)
def test_both_ways_to_start_the_orchestrator_hand_the_effort_over(path):
    source = (Path(__file__).parents[1] / path).read_text(encoding="utf-8")
    assert "effort=role.effort" in source


def test_workspace_check_names_a_bad_effort(root, monkeypatch):
    workspace_init(root=root)
    config(root, '[roles.builder]\nkind = "claude"\nmodel = "opus"\neffort = "turbo"\n')
    errors = workspace_check(root=root, runner=FakeProc(default=""))["errors"]
    assert any("builder: effort='turbo', allowed: ['low'" in error for error in errors), errors


def test_workspace_check_names_an_effort_the_built_in_runtime_cannot_take(root):
    """No kind anywhere: the orchestrator starts as opencode all the same."""
    workspace_init(root=root)
    config(root, '[default]\neffort = "high"\n')
    errors = workspace_check(root=root, runner=FakeProc(default=""))["errors"]
    why = "effort='high' from [default], kind='opencode' takes none"
    assert f"effort_unsupported: orchestrator: {why}" in errors, errors
