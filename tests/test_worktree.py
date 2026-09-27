import json
from pathlib import Path

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.adapters.worktree import (
    WorktrunkMissing,
    ensure_worktree,
    find_worktree,
    repo_root_from,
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
