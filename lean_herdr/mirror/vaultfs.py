"""Writing into the vault: only where lean-herdr may, and never over a newer note."""

from __future__ import annotations

import contextlib
import fcntl
import re
import secrets
import shutil
import time
from collections.abc import Callable, Generator, Sequence
from pathlib import Path

LOCK_FILE = "mirror.lock"
#: More than the holder may wait for herdr (`overview.AGENTS_TIMEOUT_S`).
LOCK_TIMEOUT_S = 5.0
LOCK_INTERVAL_S = 0.05

#: One folder or file name: no separator, no leading dot, nothing a wiki link reads.
NAME_RE = re.compile(r"\w[\w .-]*")


class VaultError(RuntimeError):
    """This note cannot be written. The message starts with a code."""


@contextlib.contextmanager
def mirror_lock(
    directory: Path,
    *,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.monotonic,
) -> Generator[None]:
    """One writer per project: the log is read and the notes are written under this lock."""
    with (directory / LOCK_FILE).open("a") as handle:
        deadline = now() + LOCK_TIMEOUT_S
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if now() >= deadline:
                    raise VaultError("mirror_busy: another process writes the notes") from None
                sleep(LOCK_INTERVAL_S)
        # Closing the handle frees the lock.
        yield


def inside(vault: Path, folder: str, names: Sequence[str]) -> Path:
    """`<vault>/<folder>/<names...>`, refused when a name or a symlink leads elsewhere."""
    if not vault.is_dir():
        raise VaultError(f"vault_missing: {vault}")
    for name in names:
        if not NAME_RE.fullmatch(name):
            raise VaultError(f"bad_note_name: {name!r}")
    path = (vault.resolve() / folder).joinpath(*names)
    if path.parent.resolve() != path.parent or path.is_symlink():
        raise VaultError(f"outside_mirror: {path} is or lies behind a symlink")
    return path


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def write_note(path: Path, build: Callable[[str | None], str]) -> bool:
    """`build(<the note, or None>)` onto disk, through a temp file and a rename.

    The note is read again right before the rename. If it changed meanwhile, everything
    starts over, once. True: written; False: the note already says that.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    for _attempt in range(2):
        old = _read(path)
        new = build(None if old is None else old.decode("utf-8")).encode("utf-8")
        if new == old:
            return False
        # A leading dot: Obsidian does not list the file.
        tmp = path.parent / f".lean-herdr-{secrets.token_hex(8)}"
        try:
            with tmp.open("xb") as handle:
                handle.write(new)
            if old is not None:
                shutil.copymode(path, tmp)
            if _read(path) == old:
                tmp.replace(path)
                return True
        finally:
            tmp.unlink(missing_ok=True)
    raise VaultError(f"note_busy: {path.name} changed twice while it was written")


def create_once(path: Path, text: str) -> bool:
    """Write `text` unless something is there already. True: created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError:
        return False
    return True
