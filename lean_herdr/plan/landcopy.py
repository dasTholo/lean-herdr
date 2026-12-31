"""`plan land` runs from a copy of this package, because its own merge reinstalls lean-herdr.

The hook after a merge replaces the installed package, its interpreter and the `lean-herdr`
command in the background while `plan land` still closes, removes and pushes. The copy has
all three: the package, a launcher for the base interpreter outside the tool's venv, and a
`lean-herdr` command that git's own hook finds first on the PATH during the push.

The launcher runs with `-I` and puts the copy on `sys.path` itself. A `PYTHONPATH` would be
inherited by the tests the merge starts, and they would test this copy.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]

#: The `bin/` of the copy this process runs from. None: it runs from the installed package.
BIN: Path | None = None

_LAUNCHER = """\
import sys

sys.path.insert(0, {copy!r})

from pathlib import Path

from lean_herdr import cli
from lean_herdr.plan import landcopy

landcopy.BIN = Path({copy!r}, "bin")
raise SystemExit(cli.main())
"""


def _interpreter() -> str:
    """The interpreter the venv was made from: it outlives the venv."""
    base = Path(sys.base_prefix) / "bin" / f"python{sys.version_info[0]}.{sys.version_info[1]}"
    return str(base) if base.is_file() else sys.executable


@contextmanager
def copied(package: Path = PACKAGE) -> Generator[Path]:
    """A copy of the package for one with-block; yields its `lean-herdr` command."""
    with tempfile.TemporaryDirectory(prefix="lean-herdr-land-") as name:
        copy = Path(name)
        shutil.copytree(
            package, copy / "lean_herdr", ignore=shutil.ignore_patterns("__pycache__", ".tmp-*")
        )
        launcher = copy / "launch.py"
        launcher.write_text(_LAUNCHER.format(copy=name), encoding="utf-8")
        command = copy / "bin" / "lean-herdr"
        command.parent.mkdir()
        command.write_text(
            f"#!/bin/sh\nexec '{_interpreter()}' -I '{launcher}' \"$@\"\n", encoding="utf-8"
        )
        command.chmod(0o755)
        yield command


def rerun(argv: list[str]) -> int:
    """`lean-herdr plan <argv>` from a copy. Its one line becomes ours; no line is an error."""
    with copied() as command:
        done = subprocess.run(
            [str(command), "plan", *argv],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    try:
        json.loads(done.stdout)
        line = done.stdout
    except ValueError:
        said = " ".join(done.stderr.split())[-2000:]
        error = f"plan_crashed: plan land ended with {done.returncode} and no answer: {said}"
        line = json.dumps({"ok": False, "error": error}, ensure_ascii=False) + "\n"
    sys.stdout.write(line)
    return 0
