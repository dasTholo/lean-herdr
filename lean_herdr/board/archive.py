"""`lean-herdr board archive`: the done cards go from the todo into the board's archive note.

First the archive, then the todo. Killed in between, a card stands in both, and the next call takes
it out of the todo; at no time does it stand in neither. This is no pass over the board: every
line but the ones that move stays as it is. Ids, headings and reasons are all that leaves here, never
a text of a note, not even in an error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lean_herdr.board.columns import DECISION, DONE
from lean_herdr.board.config import BoardPaths, board_paths
from lean_herdr.board.ids import VaultIds, vault_ids
from lean_herdr.board.todo import Card, Todo, task_ids
from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
from lean_herdr.orders.orderlog import state_dir
from lean_herdr.settings import SettingsError


@dataclass
class _Sorted:
    """The done cards of the todo, by what is to happen to them."""

    #: Not in the archive yet.
    new: list[Card] = field(default_factory=list)
    #: In the archive already, char for char: a call was killed before it wrote the todo.
    there: list[Card] = field(default_factory=list)
    #: They stay, each with the reason.
    kept: list[tuple[Card, str]] = field(default_factory=list)


def _note(path: Path) -> Todo:
    """A note with its own line ends, which `read_text` would lose."""
    return Todo(path.read_bytes().decode("utf-8"))


def _sort(todo: Todo, archive: Todo, ids: VaultIds) -> _Sorted:
    found, taken = _Sorted(), set(task_ids(archive.text))
    for card in todo.cards.values():
        if card.mark != DONE:
            continue
        if card.id.startswith(DECISION):
            found.kept.append((card, "decision"))
        elif card.id in todo.duplicates or ids.strangers(card.id):
            found.kept.append((card, "duplicate_id"))
        elif todo.has_open_subtask(card.id):
            found.kept.append((card, "open_subtask"))
        elif card.id not in taken:
            found.new.append(card)
        elif _same(card.id, todo, archive):
            found.there.append(card)
        else:
            found.kept.append((card, "other_text"))
    return found


def _same(task_id: str, todo: Todo, archive: Todo) -> bool:
    """Whether the archive has exactly this card, and once."""
    return (
        task_id in archive.cards
        and task_id not in archive.duplicates
        and archive.block(task_id) == todo.block(task_id)
    )


def _fill(archive: Todo, todo: Todo, ids: VaultIds) -> None:
    """Put every card that goes into the archive in memory, or fail if one would be none there."""
    new = _sort(todo, archive, ids).new
    for card in new:
        archive.take_over(todo, card)
    # Behind a code block nobody closed, for one, a task is only text.
    lost = [card.id for card in new if not _same(card.id, todo, archive)]
    if lost:
        raise VaultError(f"archive_unclear: {', '.join(lost)} would be no task there")


def _into_archive(paths: BoardPaths, ids: VaultIds) -> None:
    def build(old: str | None) -> str:
        if old is None:
            raise VaultError(f"archive_missing: {paths.archive.name}")
        archive = Todo(old)
        _fill(archive, _note(paths.todo), ids)
        return archive.text

    write_note(paths.archive, build)


def _out_of_todo(paths: BoardPaths, ids: VaultIds) -> dict[str, Any]:
    """Only what the archive has on disk by now goes. A card somebody changed since then stays, and
    one that came to done since then waits for the next call."""
    answer: dict[str, Any] = {}

    def build(old: str | None) -> str:
        nonlocal answer
        if old is None:
            raise VaultError(f"todo_missing: {paths.todo.name}")
        todo = Todo(old)
        found = _sort(todo, _note(paths.archive), ids)
        answer = _answer(todo, found.there, found.kept)
        for card in found.there:
            todo.cut(card.id)
        return todo.text

    write_note(paths.todo, build)
    return answer


def _answer(todo: Todo, gone: list[Card], kept: list[tuple[Card, str]]) -> dict[str, Any]:
    def named(card: Card) -> dict[str, Any]:
        return {"id": card.id, "section": todo.heading(card)}

    return {
        "ok": True,
        "archived": [named(card) for card in gone],
        "kept": [{**named(card), "reason": reason} for card, reason in kept],
    }


def _archive(root: Path, paths: BoardPaths, *, dry_run: bool) -> dict[str, Any]:
    ids = vault_ids(root.name, paths)
    if ids.problems:
        # An id in there could be one of these cards.
        return {"ok": False, "error": "; ".join(ids.problems)}
    if not dry_run:
        _into_archive(paths, ids)
        return _out_of_todo(paths, ids)
    # The same two steps in memory, so it refuses what the real call would refuse.
    todo, archive = _note(paths.todo), _note(paths.archive)
    _fill(archive, todo, ids)
    found = _sort(todo, archive, ids)
    return _answer(todo, found.there, found.kept)


def archive_done(*, root: Path, dry_run: bool = False) -> dict[str, Any]:
    """Move every done card into the archive, or name what would move and write nothing at all.

    A repository without a board has nothing to move, which is no error.
    """
    paths = board_paths(root.name)
    answer: dict[str, Any] = {"ok": True, "archived": [], "kept": []}
    try:
        if paths is not None and dry_run:
            answer = _archive(root, paths, dry_run=True)
        elif paths is not None:
            # The one lock of all projects, as for a pass.
            with vault_lock(state_dir(root).parent.parent):
                answer = _archive(root, paths, dry_run=False)
    except VaultError, SettingsError:
        raise
    except Exception as exc:
        # A decoding error quotes the note.
        raise VaultError(f"archive_failed: {type(exc).__name__}") from exc
    return {**answer, "dry_run": dry_run}
