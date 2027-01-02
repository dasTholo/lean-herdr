"""`tests/run_tests.py`: karva first, and pytest decides whenever karva is not green."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests import run_tests


@pytest.fixture
def calls(monkeypatch):
    """Every program run_tests starts. `codes` names the exit code of each, and karva's report."""
    made: list[tuple[str, list[str]]] = []
    codes: dict[str, Any] = {"karva": 0, "pytest": 0, "report": None}

    def run(cmd, **_kwargs):
        name = "git" if cmd[0] == "git" else "karva" if "karva" in cmd else "pytest"
        made.append((name, list(cmd)))
        if name == "karva" and codes["report"] is not None:
            where = Path(cmd[cmd.index("--result-output") + 1])
            where.write_text(json.dumps(codes["report"]), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, codes.get(name, 1), stdout="", stderr="")

    monkeypatch.setattr(run_tests.subprocess, "run", run)
    monkeypatch.setattr(run_tests.shutil, "which", lambda name: f"/bin/{name}")
    return made, codes


def started(made):
    return [name for name, _ in made if name != "git"]


def test_green_from_karva_is_enough(calls, tmp_path):
    made, _ = calls
    assert run_tests.main([], root=tmp_path) == 0
    assert started(made) == ["karva"]


def report(*tests, **more):
    """What karva writes: `(module, name, status)` of every test."""
    rows = [{"module": module, "name": name, "status": status} for module, name, status in tests]
    return {"stats": {"total": len(rows)}, "tests": rows, **more}


RED = (
    ("tests.test_a", "test_param(v='a[b]')", "failed"),
    ("tests.test_a", "test_param(v='(c)')", "error"),
    ("tests.test_a", "test_good", "passed"),
    ("tests.test_a", "test_left_out", "skipped"),
    ("tests.providers.test_b", "TestThing::test_method", "failed"),
)


@pytest.fixture
def root(tmp_path):
    (tmp_path / "tests/providers").mkdir(parents=True)
    for name in ("tests/test_a.py", "tests/providers/test_b.py"):
        (tmp_path / name).touch()
    return tmp_path


@pytest.mark.parametrize("decides", [0, 1])
def test_pytest_repeats_what_karva_saw_fail_and_decides(calls, root, decides):
    made, codes = calls
    codes |= {"karva": 1, "pytest": decides, "report": report(*RED)}
    assert run_tests.main([], root=root) == decides
    assert started(made) == ["karva", "pytest"]
    assert made[-1][1][3:] == [
        "tests/test_a.py::test_param",
        "tests/providers/test_b.py::TestThing::test_method",
    ]


@pytest.mark.parametrize(
    ("karva", "said"),
    [
        pytest.param(1, None, id="no report"),
        pytest.param(1, [], id="no object"),
        pytest.param(1, report(*RED, run_diagnostics=[{"code": "x"}]), id="a module did not load"),
        pytest.param(1, report(*RED, stats={"total": 6}), id="a test is missing"),
        pytest.param(1, report(("tests.test_a", "test_good", "passed")), id="red without a test"),
        pytest.param(1, report(("tests.gone", "test_x", "failed")), id="no such file"),
        pytest.param(2, report(*RED), id="usage error"),
        pytest.param(-9, report(*RED), id="killed"),
    ],
)
def test_pytest_runs_everything_when_karva_does_not_vouch_for_the_rest(calls, root, karva, said):
    made, codes = calls
    codes |= {"karva": karva, "report": said}
    assert run_tests.main([], root=root) == 0
    assert started(made) == ["karva", "pytest"]
    assert made[-1][1] == [sys.executable, "-m", "pytest"]


def test_names_pytest_does_not_know_lead_to_the_whole_suite(calls, root):
    made, codes = calls
    codes |= {"karva": 1, "pytest": 4, "report": report(*RED)}
    assert run_tests.main([], root=root) == 4
    assert started(made) == ["karva", "pytest", "pytest"]
    assert made[-1][1] == [sys.executable, "-m", "pytest"]


@pytest.mark.parametrize("absent", ["cargo", "uv"])
def test_without_the_tools_to_build_karva_pytest_runs(calls, tmp_path, monkeypatch, absent):
    made, codes = calls
    codes["pytest"] = 1
    monkeypatch.setattr(run_tests.shutil, "which", lambda name: None if name == absent else name)
    assert run_tests.main([], root=tmp_path) == 1
    assert started(made) == ["pytest"]


def test_arguments_go_to_pytest_alone(calls, tmp_path):
    made, codes = calls
    codes["pytest"] = 5
    assert run_tests.main(["-q", "tests/test_guard.py"], root=tmp_path) == 5
    assert made == [("pytest", [sys.executable, "-m", "pytest", "-q", "tests/test_guard.py"])]


def test_karva_never_runs_an_integration_test(calls, tmp_path):
    made, _ = calls
    run_tests.main([], root=tmp_path)
    command = next(cmd for name, cmd in made if name == "karva")
    assert command[command.index("-E") + 1] == "not tag(integration)"


def test_a_new_worktree_takes_over_the_timings(tmp_path):
    main, tree = tmp_path / "main", tmp_path / "tree"
    git = ("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid")
    subprocess.run([*git, "init", "-q", str(main)], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "start"], cwd=main, check=True)
    subprocess.run([*git, "worktree", "add", "-q", str(tree)], cwd=main, check=True)
    run_tests.warm_up(tree)
    assert not (tree / run_tests.CACHE).exists(), "no timings, nothing to take over"
    (main / run_tests.CACHE).mkdir()
    (main / run_tests.CACHE / "durations").write_text("old", encoding="utf-8")
    run_tests.warm_up(tree)
    copied = tree / run_tests.CACHE / "durations"
    assert copied.read_text(encoding="utf-8") == "old"
    copied.write_text("own", encoding="utf-8")
    run_tests.warm_up(tree)
    assert copied.read_text(encoding="utf-8") == "own", "its own timings stay"
