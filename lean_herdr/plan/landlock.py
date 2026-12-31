"""One landing or release at a time per repository, the `wt merge` of a killed landing included."""

from __future__ import annotations

import fcntl
import os
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any


class LandError(Exception):
    """A step that did not work. `rest` goes into the answer."""

    def __init__(self, code: str, why: str, **rest: Any) -> None:
        super().__init__(f"{code}: {why}")
        self.rest = rest


def _lock(orders_dir: str | Path) -> Path:
    return Path(orders_dir).parent / "land.lock"


def _began(pid: int) -> str | None:
    """When a process began, in the kernel's count. None: it has ended, or there is no /proc."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    # The name of the program stands in parentheses and may hold some itself.
    state, *rest = text.rpartition(")")[2].split()
    return None if state in "ZX" else rest[18]


def mark(orders_dir: str | Path) -> None:
    """Name this process in the lock file. The child calls it right before it becomes `wt merge`.

    The lock itself ends with `plan land`, and a killed one leaves its merge running. The time tells
    the process from a later one with the same number.
    """
    pid = os.getpid()
    with suppress(OSError):
        _lock(orders_dir).write_text(f"{pid} {_began(pid) or ''}", encoding="ascii")


@contextmanager
def alone(orders_dir: str | Path) -> Generator[None]:
    """One landing or release at a time per repository."""
    with _lock(orders_dir).open("a+", encoding="utf-8", errors="replace") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LandError("land_running", "another landing is at work") from None
        handle.seek(0)
        pid, _, began = handle.read().partition(" ")
        if began and pid.isdecimal() and _began(int(pid)) == began:
            why = f"another landing was killed, and its `wt merge` still runs as process {pid}"
            raise LandError("land_running", why)
        handle.truncate(0)
        yield
