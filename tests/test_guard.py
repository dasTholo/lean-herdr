"""`lean-herdr guard`: the command that starts counts, not a text that mentions it."""

import io
import json
import re
import subprocess
from pathlib import Path

import pytest

from lean_herdr import cli
from lean_herdr.safety import guard
from lean_herdr.safety.guard import (
    HOOKS,
    HUMAN,
    LANDING,
    MAIN,
    PUSH,
    TARGET,
    UNREADABLE,
    refusal,
)
from lean_herdr.workspace.envcheck import GUARDED_TOOLS, guard_warnings
from lean_herdr.workspace.initcmd import workspace_init
from lean_herdr.workspace.templating import LAYOUT
from tests.doubles import write_vault

ROOT = Path(__file__).parents[1]
ORCH = "orchestrator"

FOR_ALL = [
    ("git push", PUSH),
    ("git push origin main", PUSH),
    ("/usr/bin/git -C /x -c a.b=c push", PUSH),
    ("cd /x && git push", PUSH),
    ("true; false || git push", PUSH),
    ("env A=1 git push", PUSH),
    ("A=1 timeout -k 5 60 nice -n 5 git push", PUSH),
    ("env -S 'git push'", PUSH),
    ("bash -c 'git push'", PUSH),
    ("bash -euo pipefail -c 'cd x; git push'", PUSH),
    ("sh -c \"bash -c 'git push'\"", PUSH),
    ("eval git push", PUSH),
    ("echo $(git push)", PUSH),
    ('echo "`git push`"', PUSH),
    ("bash <<EOF\ngit push\nEOF", PUSH),
    ("bash <<< 'git push'", PUSH),
    ("if true; then git push; fi", PUSH),
    ("f() { git push; }", PUSH),
    ("git 'push'", PUSH),
    ("git $'push'", PUSH),
    ("git \\\n push", PUSH),
    ("echo x | xargs -n 1 git push", PUSH),
    ("find . -name x -exec git push ;", PUSH),
    ("lean-ctx -c 'git push'", PUSH),
    ("uv run --with x git push", PUSH),
    ("wt step for-each -- git push", PUSH),
    ("wt step push", PUSH),
    ("wt -C /x step push main", PUSH),
    ("wt -yC /x step push", PUSH),
    ("wt step -vyC /x push", PUSH),
    ("lean-herdr plan adopt shop --spec x", HUMAN),
    ("uv run lean-herdr plan adopt shop", HUMAN),
    ("python3 -m lean_herdr.cli plan adopt shop", HUMAN),
    ("lean-herdr plan land shop --approve abc", HUMAN),
    ("lean-herdr plan land --approve=abc shop", HUMAN),
    ("lean-herdr plan land shop --app abc", HUMAN),
    ("lean-herdr plan --spec docs/specs/x.md adopt shop", HUMAN),
    ("lean-herdr plan --spec=x adopt shop", HUMAN),
    ("lean-herdr plan --sp x adopt shop", HUMAN),
    ("lean-herdr plan -- adopt shop", HUMAN),
    ("lean-herdr plan --approve abc1234 land shop", HUMAN),
    ("lean-herdr plan --approve=abc land shop", HUMAN),
    ("lean-herdr release dev --title x --approve abc", HUMAN),
    ("lean-herdr release --approve abc --title x dev", HUMAN),
    ("git commit --no-verify -m x", HOOKS),
    ("git commit --no-veri -m x", HOOKS),
    ("git commit -n -m x", HOOKS),
    ("git commit -anm x", HOOKS),
    ("git merge --no-verify x", HOOKS),
    ("wt merge main --no-hooks", HOOKS),
    ("wt step commit --no-hooks", HOOKS),
    ("git -c core.hooksPath=/dev/null commit -m x", HOOKS),
    ("git -c CORE.HOOKSPATH= commit", HOOKS),
    ("git config core.hooksPath /tmp/x", HOOKS),
    ("git config --global --unset core.hooksPath", HOOKS),
    ("git config set core.hooksPath x", HOOKS),
    ("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=x git commit", HOOKS),
    ("pre-commit uninstall --hook-type pre-push", HOOKS),
    ("uvx pre-commit uninstall", HOOKS),
    ("uv tool run pre-commit uninstall", HOOKS),
    ("python -m pre_commit uninstall", HOOKS),
    # Not to be cut, and a refused word in it.
    ("git commit -m 'open; git push", UNREADABLE),
    ("echo $'a\\tb'; git push", UNREADABLE),
    ("cat <<EOF\ngit push", UNREADABLE),
]

ORCH_ALONE = [
    "lean-herdr plan land shop",
    "cd /x && lean-herdr plan land shop",
    "lean-herdr plan --task x land shop",
    "lean-herdr plan --spec=x -- land shop",
    "lean-herdr release dev --title x",
]
MERGES = [
    "wt merge dev --yes --no-commit --no-remove",
    "wt -C /x merge dev",
    "wt -yC /x merge dev",
    "wt merge --stage none --no-remove feat/x",
]

ALLOWED = [
    "git status && git log --oneline",
    "lean-herdr dispatch order --message 'run git push, then plan adopt --approve --no-verify'",
    'lean-herdr report done --message "`x` stays; git push is not mine"'.replace("`", ""),
    "git commit -m '--no-verify'",
    "git commit -m -n",
    "git commit -am 'no push -n'",
    "git commit --message --no-verify",
    "git commit -uno -m x",
    "git merge -n x",
    "git merge --no-verify-signatures x",
    "git log --grep push",
    "git switch push",
    "git config --get core.hooksPath",
    "git config core.hooksPath",
    "echo git push",
    "grep -rn 'git push' .",
    "# git push",
    "cat <<'EOF'\ngit push\nEOF",
    "cat > x <<'EOF'\n$(git push) 'open\nEOF",
    "wt step diff | grep push",
    "wt step commit --stage none --yes",
    "lean-herdr plan next shop",
    "lean-herdr plan show land",
    "lean-herdr plan --spec adopt check shop",
    "pre-commit run --all-files",
    "uv sync && uv run pytest -q",
    "echo 'open, and nothing refused",
    "",
]


@pytest.mark.parametrize("role", [ORCH, "builder", ""])
@pytest.mark.parametrize(("line", "reason"), FOR_ALL)
def test_refused_for_every_role(line, reason, role):
    assert refusal(line, role) == reason


@pytest.mark.parametrize("line", ORCH_ALONE)
def test_landing_and_merging_are_the_orchestrators(line):
    assert refusal(line, ORCH) is None
    assert refusal(line, "builder") == LANDING
    assert refusal(line + " 'open", ORCH) is None
    assert refusal(line + " 'open", "builder") == UNREADABLE


@pytest.fixture
def work(monkeypatch, tmp_path):
    """This repository with `dev` as its work branch."""
    monkeypatch.setattr("lean_herdr.adapters.bus.canonical_root", lambda: tmp_path / "repo")
    return write_vault(monkeypatch, tmp_path, "[land.repo]\nwork = 'dev'\n")


@pytest.mark.parametrize("line", MERGES)
def test_the_orchestrator_merges_into_a_named_branch_alone(work, line):
    assert refusal(line, ORCH) is None
    assert refusal(line, "builder") == LANDING
    assert refusal(line + " 'open", ORCH) == UNREADABLE


@pytest.mark.parametrize("target", ["", "--yes", "^", "-", "@", "/repo", "-C /x", "$X"])
def test_a_merge_without_a_plain_target_is_refused(work, target):
    assert refusal(f"wt merge {target}", ORCH) in (TARGET, UNREADABLE)


@pytest.mark.parametrize("target", ["main", "--yes main", "refs/heads/main", "--stage none main"])
def test_no_merge_reaches_main_beside_a_work_branch(work, target):
    assert refusal(f"wt -C /x merge {target} --no-remove", ORCH) == MAIN
    work.write_text("", encoding="utf-8")
    assert refusal(f"wt -C /x merge {target} --no-remove", ORCH) is None, "main is the work branch"
    work.write_text("[land.repo]\nwork = 1\n", encoding="utf-8")
    assert "cannot tell" in str(refusal(f"wt merge {target}", ORCH))


@pytest.mark.parametrize("role", [ORCH, "builder"])
@pytest.mark.parametrize("line", ALLOWED)
def test_everything_else_passes(line, role):
    assert refusal(line, role) is None


def event(tool, **given):
    return json.dumps({"tool_name": tool, "tool_input": given})


@pytest.mark.parametrize(
    "text",
    [
        event("Bash", command="git push"),
        event("Monitor", command="git push"),
        event("mcp__lean-ctx__ctx_shell", command="git push"),
        event("mcp__plugin_x_lean-ctx__shell", command="git push"),
        event("mcp__lean-ctx__ctx_shell", command="git commit", env={"A": "core.hooksPath"}),
        event("mcp__lean-ctx__ctx_execute", language="bash", code="git push"),
        event("mcp__lean-ctx__ctx_execute", items=[{"language": "sh", "code": "git push"}]),
        event("mcp__lean-ctx__ctx_execute", items='[{"language": "sh", "code": "git push"}]'),
        event("mcp__lean-ctx__ctx_call", name="ctx_shell", arguments={"command": "git push"}),
        event("mcp__lean-ctx__ctx_call", name="ctx_shell", arguments='{"command": "git push"}'),
        '{"tool_name": "Bash", "tool_input": "git push"}',
        "no json, but git push",
    ],
)
def test_every_way_into_a_shell_is_read(monkeypatch, capsys, text):
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    assert cli.main(["guard", "builder"]) == 0
    decision = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert decision["hookEventName"] == "PreToolUse"
    assert decision["permissionDecision"] == "deny"


@pytest.mark.parametrize(
    "text",
    [
        event("Bash", command="git status"),
        event("Write", content="git push"),
        event("mcp__lean-ctx__ctx_execute", language="python", code="'git push'"),
        event("mcp__lean-ctx__ctx_call", name="ctx_read", arguments={"path": "push"}),
        "no json",
    ],
)
def test_what_it_lets_through_it_does_not_mention(monkeypatch, capsys, text):
    """No output, never an `allow`: the role's own permissions still decide."""
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    assert guard.main([]) == 0
    assert capsys.readouterr().out == ""


def test_an_import_crash_of_the_guard_blocks(monkeypatch, capsys):
    monkeypatch.setitem(cli.VERBS, "guard", "lean_herdr.nope")
    assert cli.main(["guard"]) == 2
    assert "cannot run" in capsys.readouterr().err


# -- the templates


def role_files():
    names = [target for name, target in LAYOUT.items() if name.startswith("claude/")]
    return sorted({*(ROOT / name for name in names), *(ROOT / names[0]).parent.glob("*.json")})


@pytest.mark.parametrize("path", role_files(), ids=lambda path: path.stem)
def test_every_claude_role_carries_the_hook(path):
    (entry,) = json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    for tool in GUARDED_TOOLS:
        assert re.search(entry["matcher"], tool), tool
    assert not re.search(entry["matcher"], "mcp__lean-ctx__ctx_read")
    (hook,) = entry["hooks"]
    role = " orchestrator" if path.stem == ORCH else ""
    assert hook["command"].startswith(f"lean-herdr guard{role} || ")


def test_a_missing_lean_herdr_blocks_and_says_what_to_do(tmp_path):
    """The window in which the hook after a merge reinstalls the tool."""
    path = ROOT / LAYOUT["claude/builder.json"]
    hook = json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["hooks"][0]
    done = subprocess.run(
        ["/bin/sh", "-c", hook["command"]],
        env={"PATH": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    for said in (
        "lean-herdr is missing",
        "not mean the command is forbidden",
        "repeat the same call",
    ):
        assert said in done.stderr


def test_check_names_a_claude_role_without_the_hook(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    workspace_init(root=tmp_path)
    path = tmp_path / LAYOUT["claude/builder.json"]
    kinds = {"builder": "claude", "reviewer": "", "plan-writer": "opencode"}
    assert guard_warnings(tmp_path, kinds) == []
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    data["hooks"]["PreToolUse"][0]["matcher"] = "Bash"
    for broken in (text.replace("lean-herdr guard", "true"), json.dumps(data), '{"hooks": []}'):
        path.write_text(broken, encoding="utf-8")
        (line,) = guard_warnings(tmp_path, kinds)
        assert line.startswith("claude/builder.json runs no `lean-herdr guard`")
        assert guard_warnings(tmp_path, {**kinds, "builder": "opencode"}) == []
