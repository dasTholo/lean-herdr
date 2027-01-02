"""`uv run tests/run_tests.py`: the whole suite with karva, and with pytest when karva is not green.

karva (https://github.com/MatthewMckee4/karva) is twice as fast and still alpha, so its word counts
for green alone. On anything else -- a failing test, a crash, no karva -- pytest runs the whole suite
again and decides. The gates before a merge and a push run pytest itself: a repeat catches a false
red, never a false green.

With arguments this is `uv run pytest <arguments>`.
"""

import os
import shutil
import subprocess
import sys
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


def main(argv: list[str], *, root: Path = ROOT) -> int:
    pytest = [sys.executable, "-m", "pytest"]
    if argv:
        return subprocess.run([*pytest, *argv], cwd=root, check=False).returncode
    # karva is built from source, which takes cargo.
    if shutil.which("cargo") is None or shutil.which("uv") is None:
        print("run_tests: karva needs uv and cargo; pytest runs instead", flush=True)
    else:
        warm_up(root)
        # A worker's own karva variables would reach this one.
        env = {key: value for key, value in os.environ.items() if not key.startswith("KARVA")}
        code = subprocess.run(karva_command(), cwd=root, env=env, check=False).returncode
        if code == 0:
            print("run_tests: karva is green", flush=True)
            return 0
        print(f"run_tests: karva ended with {code}; pytest decides", flush=True)
    code = subprocess.run(pytest, cwd=root, check=False).returncode
    print(f"run_tests: pytest {'is green' if code == 0 else f'ended with {code}'}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
