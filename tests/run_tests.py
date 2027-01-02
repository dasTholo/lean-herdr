"""`uv run tests/run_tests.py`: the whole suite with karva, and with pytest when karva is not green.

karva (https://github.com/MatthewMckee4/karva) is twice as fast and still alpha, so its word counts
for green alone. What it saw fail, pytest repeats and decides. When karva breaks off, cannot load a
module or is not there, pytest runs the whole suite. The gates before a merge and a push run pytest
itself: a repeat catches a false red, never a false green.

With arguments this is `uv run pytest <arguments>`.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: A commit, not a release: 0.0.1-alpha.14 knows neither `request.param` in a fixture nor `ids` that
#: are no list (fixed in #1731 and #1837). Take the first release that has both.
KARVA = (
    "karva @ git+https://github.com/MatthewMckee4/karva@92541286fb3bda82f5dbcb035f5890d528161a1b"
)
#: How long each test took. Without it karva spreads the tests badly and takes four times as long.
CACHE = ".karva_cache"


def karva_command() -> list[str]:
    """karva has no setting that leaves tests out, so the filter stands on every call: an integration
    test changes the herdr of whoever runs it."""
    return [
        *("uv", "run", "--with", KARVA, "karva", "test"),
        *("--status-level", "fail", "--output-format", "concise", "--timeout", "120"),
        *("-E", "not tag(integration)"),
    ]


def warm_up(root: Path) -> None:
    """A new worktree takes over the timings of the main one."""
    if (root / CACHE).exists():
        return
    asked = ("git", "rev-parse", "--path-format=absolute", "--git-common-dir")
    found = subprocess.run(asked, cwd=root, capture_output=True, text=True, check=False)
    timings = Path(found.stdout.strip()).parent / CACHE
    if found.returncode == 0 and timings.is_dir():
        shutil.copytree(timings, root / CACHE, dirs_exist_ok=True)


def to_repeat(report: Path, root: Path) -> list[str] | None:
    """The test functions karva saw fail, as pytest names them, every case of each. None: karva does
    not vouch for the rest -- no report, a module it could not load, a count that does not fit."""
    try:
        said = json.loads(report.read_text(encoding="utf-8"))
        tests = said["tests"]
        if said.get("run_diagnostics") or said["stats"]["total"] != len(tests):
            return None
        red = [test for test in tests if test["status"] not in ("passed", "skipped")]
        named = [(test["module"].replace(".", "/") + ".py", test["name"]) for test in red]
    except OSError, ValueError, KeyError, TypeError, AttributeError:
        return None
    if not all((root / path).is_file() for path, _ in named):
        return None
    # Behind the name stand the arguments of the case, in words pytest does not know.
    found = [f"{path}::{name.partition('(')[0]}" for path, name in named]
    return list(dict.fromkeys(found)) or None


def with_karva(root: Path) -> tuple[int, list[str] | None]:
    """karva's exit code, and what pytest has to repeat. None: the whole suite."""
    warm_up(root)
    # A worker's own karva variables would reach this one.
    env = {key: value for key, value in os.environ.items() if not key.startswith("KARVA")}
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder) / "report.json"
        command = [*karva_command(), "--result-output", str(report), "--result-format", "json"]
        code = subprocess.run(command, cwd=root, env=env, check=False).returncode
        # 1 is what karva says of failed tests. Anything else is a karva that broke off.
        return code, to_repeat(report, root) if code == 1 else None


def main(argv: list[str], *, root: Path = ROOT) -> int:
    def pytest(*args: str) -> int:
        command = [sys.executable, "-m", "pytest", *args]
        return subprocess.run(command, cwd=root, check=False).returncode

    if argv:
        return pytest(*argv)
    failed = None
    # karva is built from source, which takes cargo.
    if shutil.which("cargo") is None or shutil.which("uv") is None:
        print("run_tests: karva needs uv and cargo; pytest runs instead", flush=True)
    else:
        code, failed = with_karva(root)
        if code == 0:
            print("run_tests: karva is green", flush=True)
            return 0
        what = "the whole suite" if failed is None else f"the {len(failed)} that failed"
        print(f"run_tests: karva ended with {code}; pytest repeats {what}", flush=True)
    code = pytest(*(failed or ()))
    if failed and code in (4, 5):
        print("run_tests: pytest does not know these tests; it runs the whole suite", flush=True)
        code = pytest()
    print(f"run_tests: pytest {'is green' if code == 0 else f'ended with {code}'}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
