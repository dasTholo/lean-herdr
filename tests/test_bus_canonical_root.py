import subprocess
from pathlib import Path

import pytest

from lean_herdr.adapters.bus import canonical_root, checkout_root


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo_with_worktree(tmp_path: Path) -> tuple[Path, Path]:
    main = tmp_path / "main"
    main.mkdir()
    _git("init", "-b", "main", cwd=main)
    _git("config", "user.email", "t@example.invalid", cwd=main)
    _git("config", "user.name", "Test", cwd=main)
    (main / "seed.txt").write_text("seed\n")
    _git("add", "seed.txt", cwd=main)
    _git("commit", "-m", "seed", cwd=main)
    linked = tmp_path / "main.feat"
    _git("worktree", "add", "-b", "feat", str(linked), cwd=main)
    return main.resolve(), linked.resolve()


def test_canonical_root_in_the_main_checkout(repo_with_worktree):
    main, _ = repo_with_worktree
    assert canonical_root(main) == main


def test_canonical_root_from_a_linked_worktree(repo_with_worktree):
    """The one test that catches the homemade bus split (B12)."""
    main, linked = repo_with_worktree
    assert canonical_root(linked) == main
    assert canonical_root(linked) != linked


def test_canonical_root_without_a_repo_raises(tmp_path: Path):
    from lean_herdr.adapters.bus import BusError

    with pytest.raises(BusError):
        canonical_root(tmp_path)


@pytest.mark.parametrize(
    "cause",
    [
        pytest.param(FileNotFoundError(2, "No such file or directory", "git"), id="git missing"),
        pytest.param(subprocess.TimeoutExpired(cmd=["git"], timeout=5.0), id="git hung"),
        pytest.param(
            UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid start byte"), id="undecodable"
        ),
    ],
)
def test_a_git_that_cannot_answer_is_git_unusable(monkeypatch, tmp_path, cause):
    """Three ways git fails to answer at all, and each one used to leave raw.

    Raw, they walked past every `main()`'s BusError rung and came out as
    `workspace_crashed:` or `models_crashed:` -- or, in `init`, next to a
    `not_a_git_repo` that sends the operator to `git init` for a missing binary.
    """
    from lean_herdr.adapters.bus import BusError, GitUnusable

    def refuse(*_args, **_kwargs):
        raise cause

    monkeypatch.setattr(subprocess, "run", refuse)
    with pytest.raises(GitUnusable, match="^git_unusable: ") as caught:
        canonical_root(tmp_path)
    assert isinstance(caught.value, BusError)
    assert caught.value.__cause__ is cause


def test_no_repository_is_a_bus_error_of_its_own(tmp_path: Path):
    """git answered, and its answer was "no". That is not git being unusable."""
    from lean_herdr.adapters.bus import BusError, GitUnusable, NoRepository

    with pytest.raises(BusError) as caught:
        canonical_root(tmp_path)
    assert isinstance(caught.value, NoRepository) and not isinstance(caught.value, GitUnusable)


@pytest.mark.parametrize("broken", ["config", "link", "GIT_DIR"])
def test_a_repository_git_cannot_read_is_not_none(monkeypatch, tmp_path: Path, broken):
    from lean_herdr.adapters.bus import BusError, GitUnusable, NoRepository

    if broken == "config":
        _git("init", cwd=tmp_path)
        (tmp_path / ".git" / "config").write_text("[core\n")
    elif broken == "GIT_DIR":
        monkeypatch.setenv("GIT_DIR", str(tmp_path / "gone"))
    else:
        (tmp_path / ".git").write_text("gitdir: gone\n")
    with pytest.raises(BusError) as caught:
        canonical_root(tmp_path)
    assert not isinstance(caught.value, (NoRepository, GitUnusable))


def test_git_is_asked_in_the_language_its_answer_is_read_in(monkeypatch, tmp_path: Path):
    asked = []
    real = subprocess.run
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **kw: asked.append(kw["env"]["LC_ALL"]) or real(cmd, **kw)
    )
    real(["git", "init", "-q"], cwd=tmp_path, check=True)
    assert canonical_root(tmp_path) == tmp_path.resolve() and asked == ["C"]


def test_checkout_root_is_the_checkout_somebody_stands_in(repo_with_worktree):
    for root in repo_with_worktree:
        below = root / "a" / "b"
        below.mkdir(parents=True)
        assert checkout_root(root) == checkout_root(below) == root


def test_checkout_root_without_a_repo_raises(tmp_path: Path):
    from lean_herdr.adapters.bus import BusError

    with pytest.raises(BusError):
        checkout_root(tmp_path)
