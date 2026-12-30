import json
from pathlib import Path

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.adapters.worktree import (
    WORKTREE_FILES,
    ProvisionError,
    WorktrunkMissing,
    ensure_worktree,
    find_worktree,
    provision,
    repo_root_from,
    role_files,
    wt_switch,
)
from tests.doubles import Completed, FakeProc, which_stub

EMPTY_LISTING = {
    "result": {
        "source": {"repo_root": "/repo", "source_workspace_id": "w1"},
        "worktrees": [],
    }
}
LISTING_WITH_WORKTREES = {
    "result": {
        "source": {"repo_root": "/repo", "source_workspace_id": "w1"},
        "worktrees": [
            {"branch": "feat/auth", "path": "/repo.feat-auth"},
            {"branch": "feat/other", "path": "/repo.other"},
        ],
    }
}


@pytest.fixture
def h(monkeypatch) -> tuple[Herdr, FakeProc]:
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    proc = FakeProc()
    return Herdr(runner=proc), proc


def test_repo_root_comes_from_the_reply_not_from_pwd():
    assert repo_root_from(LISTING_WITH_WORKTREES) == Path("/repo")
    assert repo_root_from({"result": {}}) is None


def test_find_worktree_matches_the_branch():
    found = find_worktree(LISTING_WITH_WORKTREES, "feat/auth")
    assert found is not None
    assert found["path"] == "/repo.feat-auth"
    assert find_worktree(LISTING_WITH_WORKTREES, "does-not-exist") is None


def test_existing_worktree_is_reused(h):
    herdr, proc = h
    proc.replies = {("worktree", "list"): LISTING_WITH_WORKTREES}
    assert ensure_worktree("feat/auth", herdr=herdr, cwd="/repo") == Path("/repo.feat-auth")
    assert proc.calls == [["herdr", "worktree", "list", "--cwd", "/repo"]], "nothing opened"


def test_new_worktree_is_created_at_repo_root_and_opens_no_workspace(h, monkeypatch):
    herdr, proc = h
    proc.replies = {("worktree", "list"): EMPTY_LISTING}
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: "/usr/bin/wt")
    wt_calls: list[list[str]] = []

    def wt_runner(cmd, **kwargs):
        wt_calls.append(list(cmd))
        assert kwargs["cwd"] == "/repo", "wt switch runs at the repo root"
        return Completed(
            stdout=json.dumps(
                {"action": "created", "branch": "feat/auth", "path": "/repo.feat-auth"}
            )
        )

    target = ensure_worktree("feat/auth", herdr=herdr, cwd="/repo", runner=wt_runner)
    assert target == Path("/repo.feat-auth")
    assert wt_calls[0][:7] == [
        "wt",
        "switch",
        "--create",
        "feat/auth",
        "--base",
        "@",
        "--no-cd",
    ]
    assert "--yes" in wt_calls[0] and "--format" in wt_calls[0]
    assert not any(c[1] == "list" and "--format=json" in c for c in wt_calls), (
        "wt list output is never parsed — two schemas (W2)"
    )
    assert not proc.called_with("worktree", "open"), "wt switch alone makes the tree (M7)"


@pytest.mark.parametrize("branch", ["feat-x", "plan/Old/x"])
def test_a_leftover_branch_of_no_plan_stays_refused(h, monkeypatch, branch):
    """Its old commits must not become the base of a new task."""
    herdr, proc = h
    proc.replies = {("worktree", "list"): EMPTY_LISTING}
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: "/usr/bin/wt")
    calls: list[list[str]] = []

    def runner(cmd, **kwargs):
        calls.append(list(cmd))
        return Completed(returncode=1, stderr=f"Branch {branch} already exists")

    with pytest.raises(WorktrunkMissing, match="returned no path"):
        ensure_worktree(branch, herdr=herdr, cwd="/repo", runner=runner)
    assert [call[:4] for call in calls] == [["wt", "switch", "--create", branch]]


def test_the_branch_of_a_plan_gets_a_worktree_and_is_not_made_anew(h, monkeypatch):
    """`plan/<slug>` of an approved plan: `wt switch --create` refuses a branch that is there."""
    herdr, proc = h
    proc.replies = {("worktree", "list"): EMPTY_LISTING}
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: "/usr/bin/wt")
    calls: list[list[str]] = []

    def runner(cmd, **kwargs):
        calls.append(list(cmd))
        return Completed(stdout=json.dumps({"path": "/repo.plan-shop"}) if cmd[0] == "wt" else "")

    target = ensure_worktree("plan/shop", herdr=herdr, cwd="/repo", runner=runner)
    assert target == Path("/repo.plan-shop")
    assert calls == [
        ["git", "show-ref", "--verify", "--quiet", "refs/heads/plan/shop"],
        ["wt", "switch", "plan/shop", "--no-cd", "--format", "json", "--yes"],
    ]


def test_without_wt_it_is_a_clear_error(h, monkeypatch):
    herdr, proc = h
    proc.replies = {("worktree", "list"): EMPTY_LISTING}
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: None)
    with pytest.raises(WorktrunkMissing):
        ensure_worktree("feat/auth", herdr=herdr, cwd="/repo")


def test_wt_switch_without_a_path_in_the_reply_is_none(monkeypatch):
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: "/usr/bin/wt")
    assert wt_switch("f", cwd="/repo", runner=lambda *a, **k: Completed(stdout="{}")) is None


def test_a_worktree_herdr_lists_without_a_workspace_is_just_its_path(h):
    """M6: `worktree list` names the path of a tree only `wt switch` made."""
    herdr, proc = h
    proc.replies = {
        ("worktree", "list"): {
            "result": {
                "source": {"repo_root": "/repo"},
                "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
            }
        }
    }
    assert ensure_worktree("feat/auth", herdr=herdr, cwd="/repo") == Path("/repo.feat-auth")
    assert not proc.called_with("worktree", "open")


def test_wt_switch_passes_base_at_by_default(monkeypatch):
    """A worker's worktree branches off the current HEAD, not the default
    branch — otherwise it lacks whatever the caller's own branch introduced
    (here: the role prompts, without which a worker starts without a prompt
    and never reports back).
    """
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: "/usr/bin/wt")
    calls: list[list[str]] = []

    def runner(cmd, **kwargs):
        calls.append(list(cmd))
        return Completed(stdout=json.dumps({"path": "/repo.feat-x"}))

    wt_switch("feat/x", cwd="/repo", runner=runner)
    assert calls[0][:6] == ["wt", "switch", "--create", "feat/x", "--base", "@"]


def test_wt_switch_base_is_overridable(monkeypatch):
    monkeypatch.setattr("lean_herdr.adapters.worktree.shutil.which", lambda _b: "/usr/bin/wt")
    calls: list[list[str]] = []

    def runner(cmd, **kwargs):
        calls.append(list(cmd))
        return Completed(stdout=json.dumps({"path": "/repo.feat-x"}))

    wt_switch("feat/x", cwd="/repo", runner=runner, base="main")
    assert calls[0][:6] == ["wt", "switch", "--create", "feat/x", "--base", "main"]


REPO = Path(__file__).resolve().parents[1]


def write_list(root: Path, text: str) -> None:
    (root / WORKTREE_FILES).parent.mkdir(parents=True, exist_ok=True)
    (root / WORKTREE_FILES).write_text(text, encoding="utf-8")


def test_role_files_reads_the_roles_table(tmp_path):
    write_list(tmp_path, '[builder]\nfiles = ["a/x.md", "b.toml"]\n')
    assert role_files(tmp_path, "builder") == ["a/x.md", "b.toml"]
    assert role_files(tmp_path, "reviewer") == []


def test_without_the_list_nothing_is_named(tmp_path):
    assert role_files(tmp_path, "builder") == []


@pytest.mark.parametrize(
    "text",
    ["[builder\n", '[builder]\nfiles = "a.md"\n', "builder = 1\n", "[builder]\nfiles = [1]\n"],
)
def test_a_broken_list_is_an_error_never_an_empty_one(tmp_path, text):
    write_list(tmp_path, text)
    with pytest.raises(ProvisionError, match="worktree_files_unreadable"):
        role_files(tmp_path, "builder")


def test_provision_copies_only_what_the_worktree_lacks(tmp_path):
    root, tree = tmp_path / "repo", tmp_path / "repo.feat-x"
    for rel, text in (("skills/a/SKILL.md", "a\n"), ("cfg.toml", "main\n")):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    tree.mkdir()
    (tree / "cfg.toml").write_text("worktree\n", encoding="utf-8")
    assert provision(root, tree, ["skills/a/SKILL.md", "cfg.toml"]) == ["skills/a/SKILL.md"]
    assert (tree / "skills/a/SKILL.md").read_text(encoding="utf-8") == "a\n"
    assert (tree / "cfg.toml").read_text(encoding="utf-8") == "worktree\n", "never overwritten"


def test_a_missing_source_copies_nothing_and_names_it(tmp_path):
    root, tree = tmp_path / "repo", tmp_path / "repo.feat-x"
    root.mkdir()
    tree.mkdir()
    (root / "a.md").write_text("a\n", encoding="utf-8")
    with pytest.raises(ProvisionError, match="worktree_file_missing: gone.md"):
        provision(root, tree, ["a.md", "gone.md"])
    assert not (tree / "a.md").exists()


@pytest.mark.parametrize("rel", ["../escape.md", "/etc/hostname"])
def test_a_path_out_of_the_repository_is_refused(tmp_path, rel):
    with pytest.raises(ProvisionError, match="worktree_file_outside"):
        provision(tmp_path / "repo", tmp_path / "tree", [rel])


def test_the_shipped_list_hands_every_worker_the_same_files():
    lists = {
        role: role_files(REPO, role)
        for role in ("builder", "reviewer", "plan-writer", "plan-reviewer")
    }
    assert len({tuple(files) for files in lists.values()}) == 1, lists
    assert ".lean-ctx/lean-herdr/config.toml" in lists["builder"]
    assert ".claude/skills/herdr/SKILL.md" in lists["builder"]
