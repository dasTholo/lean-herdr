"""The board from inside other commands: after a write into the log, and wherever a run moves.

Without a board for the repository nothing happens here. `ordercmd.written` and
`ordercmd.refreshed` turn whatever goes wrong into a warning on their answer.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.board.board import run_board
from lean_herdr.board.config import board_paths
from lean_herdr.board.texts import texts
from lean_herdr.orders.orderlog import read_events, state_dir
from lean_herdr.orders.orders import fold

#: How long a report may wait for Obsidian to show its notice.
NOTICE_TIMEOUT_S = 2.0


def _notice(kind: str, task_id: str, runner: Any) -> None:
    """A hint in Obsidian. An Obsidian that does not answer shows none."""
    text = texts()["notice"].get(kind)
    if text is None:
        return
    try:
        runner(
            ["obs-herdr", "workspace", "notice", text.format(task_id=task_id)],
            capture_output=True,
            timeout=NOTICE_TIMEOUT_S,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return


def refresh(*, root: Path, only: str | None = None, herdr: Herdr | None = None) -> list[str]:
    """One pass over the board. Answers its warnings; `only` is the run they may be about."""
    answer = run_board(root=root, herdr=herdr, only=only)
    return [] if answer is None else answer.get("warnings", [])


def after_write(
    task_id: str,
    *,
    root: Path,
    herdr: Herdr | None = None,
    runner: Any = subprocess.run,
) -> list[str]:
    """A pass after a write into this order's log, and a notice for a question or a failure."""
    if board_paths(root.name) is None:
        return []
    events = read_events(task_id, orders=state_dir(root))
    try:
        return refresh(root=root, only=fold(events).plan or "", herdr=herdr)
    finally:
        # The event, not the state: a progress note leaves a question open and asks nothing new.
        for event in events[-1:]:
            _notice(event.kind, task_id, runner)


def sync(*, root: Path, herdr: Herdr | None = None) -> dict[str, Any] | None:
    """The whole answer of a pass, for `workspace up`. None: no board. Never raises: a running
    orchestrator stands behind that call."""
    try:
        return run_board(root=root, herdr=herdr)
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        return {"ok": False, "error": f"board_failed: {exc}"}
