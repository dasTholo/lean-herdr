"""What the board remembers between two passes, and the history of every move.

Both lie in the project's state directory beside the order log, never in the vault. The
caller holds `vaultfs.vault_lock`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lean_herdr.board.columns import Change, title
from lean_herdr.board.vaultfs import VaultError

MEMORY_FILE = "board.json"
HISTORY_FILE = "board-history.jsonl"

#: What an entry carries, see `columns.entry_of`.
_KEYS = {"mark", "run", "lines", "back"}


def load(home: Path) -> dict[str, dict[str, Any]]:
    """The entry of every card seen so far. A damaged file is an error, never an empty one:
    every card would count as new and lose the lines we know as ours."""
    path = home / MEMORY_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise VaultError(f"board_state_unreadable: {path}: {exc}") from exc
    whole = isinstance(data, dict) and all(
        isinstance(entry, dict) and set(entry) == _KEYS for entry in data.values()
    )
    if not whole:
        raise VaultError(f"board_state_unreadable: {path}: not the board's own format")
    return data


def save(home: Path, memory: dict[str, dict[str, Any]]) -> None:
    path = home / MEMORY_FILE
    text = json.dumps(memory, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def record(home: Path, changes: Iterable[Change], *, at: str | None = None) -> None:
    """Append every change to the history, one JSON line each."""
    stamp = at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        json.dumps(
            {
                "at": stamp,
                "task": change.task,
                "from": None if change.old is None else title(change.old),
                "to": title(change.new),
                "trigger": change.trigger,
                "reason": change.reason,
            },
            ensure_ascii=False,
        )
        for change in changes
    ]
    if lines:
        with (home / HISTORY_FILE).open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")


def history(home: Path, task_id: str) -> list[dict[str, Any]]:
    """Every recorded move of one task, oldest first."""
    try:
        text = (home / HISTORY_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    rows = (json.loads(line) for line in text.splitlines() if line.strip())
    return [row for row in rows if row.get("task") == task_id]
