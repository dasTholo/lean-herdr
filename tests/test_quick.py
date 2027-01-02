"""`tests/quick.py`: karva first, and pytest decides whenever karva is not green."""

import subprocess
import sys

import pytest

from tests import quick


@pytest.fixture
def calls(monkeypatch):
    """Every program quick starts, with the exit code `codes` names for it."""
    made, codes = [], {"karva": 0, "pytest": 0}

    def run(cmd, **_kwargs):
        name = "git" if cmd[0] == "git" else "karva" if "karva" in cmd else "pytest"
        made.append((name, list(cmd)))
        return subprocess.CompletedProcess(cmd, codes.get(name, 1), stdout="", stderr="")

    monkeypatch.setattr(quick.subprocess, "run", run)
    monkeypatch.setattr(quick.shutil, "which", lambda name: f"/bin/{name}")
    return made, codes


def started(made):
    return [name for name, _ in made if name != "git"]


def test_green_from_karva_is_enough(calls, tmp_path):
    made, _ = calls
    assert quick.main([], root=tmp_path) == 0
    assert started(made) == ["karva"]


@pytest.mark.parametrize("karva", [1, 2, 101, -9])
@pytest.mark.parametrize("decides", [0, 1])
def test_pytest_decides_when_karva_is_not_green(calls, tmp_path, karva, decides):
    made, codes = calls
    codes |= {"karva": karva, "pytest": decides}
    assert quick.main([], root=tmp_path) == decides
    assert started(made) == ["karva", "pytest"]
    assert made[-1][1] == [sys.executable, "-m", "pytest"], "the whole suite, not the failures"


@pytest.mark.parametrize("absent", ["cargo", "uv"])
def test_without_the_tools_to_build_karva_pytest_runs(calls, tmp_path, monkeypatch, absent):
    made, codes = calls
    codes["pytest"] = 1
    monkeypatch.setattr(quick.shutil, "which", lambda name: None if name == absent else name)
    assert quick.main([], root=tmp_path) == 1
    assert started(made) == ["pytest"]


def test_arguments_go_to_pytest_alone(calls, tmp_path):
    made, codes = calls
    codes["pytest"] = 5
    assert quick.main(["-q", "tests/test_guard.py"], root=tmp_path) == 5
    assert made == [("pytest", [sys.executable, "-m", "pytest", "-q", "tests/test_guard.py"])]


def test_karva_never_runs_an_integration_test(calls, tmp_path):
    made, _ = calls
    quick.main([], root=tmp_path)
    command = next(cmd for name, cmd in made if name == "karva")
    assert command[command.index("-E") + 1] == "not tag(integration)"


def test_a_new_worktree_takes_over_the_timings(tmp_path):
    main, tree = tmp_path / "main", tmp_path / "tree"
    git = ("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid")
    subprocess.run([*git, "init", "-q", str(main)], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "start"], cwd=main, check=True)
    subprocess.run([*git, "worktree", "add", "-q", str(tree)], cwd=main, check=True)
    quick.warm_up(tree)
    assert not (tree / quick.CACHE).exists(), "no timings, nothing to take over"
    (main / quick.CACHE).mkdir()
    (main / quick.CACHE / "durations").write_text("old", encoding="utf-8")
    quick.warm_up(tree)
    copied = tree / quick.CACHE / "durations"
    assert copied.read_text(encoding="utf-8") == "old"
    copied.write_text("own", encoding="utf-8")
    quick.warm_up(tree)
    assert copied.read_text(encoding="utf-8") == "own", "its own timings stay"
