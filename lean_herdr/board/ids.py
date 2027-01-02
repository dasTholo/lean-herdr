"""Which ids the vault has given away, over every board in it (spec 5.5).

The Tasks plugin knows no projects: an id on two tasks anywhere in the vault is one too many.
Ids, the marks of open tasks, names of notes and digests of archived cards are all that leaves
here, never a text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

from lean_herdr.board.columns import DECISION, DONE
from lean_herdr.board.config import BoardPaths, other_boards
from lean_herdr.board.todo import Todo, ids_in, open_marks, task_ids


@dataclass
class VaultIds:
    """The ids outside the todo at hand. That one is read again on every attempt to write."""

    #: The todo at hand, as a note is named to the human.
    own: str
    #: The archive note of the same board.
    archive: str = ""
    #: An id, and the notes with a task that carries it.
    notes: dict[str, list[str]] = field(default_factory=dict)
    #: Every id that stands anywhere in them: a new one must not repeat any.
    taken: set[str] = field(default_factory=set)
    #: The mark of every task in the other todos that is not done, by its id. What an archive says
    #: about a task does not count here.
    open_marks: dict[str, str] = field(default_factory=dict)
    #: What could not be read. While there is one, no id is sure to be free.
    problems: list[str] = field(default_factory=list)
    #: Another todo is among it, or a table that names one: `open_marks` may lack a task.
    todos_unread: bool = False
    #: The digest of every card in the board's own archive.
    archived: dict[str, str] = field(default_factory=dict)

    @property
    def elsewhere(self) -> set[str] | None:
        """Every id outside the todo at hand. None: a note went unread, so one may be missing."""
        return None if self.problems else self.taken

    def in_archive(self, task_id: str) -> bool:
        """Whether the board's own archive has a task with this id."""
        return self.archive in self.notes.get(task_id, ())

    @property
    def own_archive(self) -> set[str]:
        """The ids of every task in the board's own archive. Empty while it cannot be read."""
        return {task_id for task_id in self.notes if self.in_archive(task_id)}

    def strangers(self, task_id: str) -> list[str]:
        """The notes with a task of this id, the board's own two left out."""
        return [note for note in self.notes.get(task_id, ()) if note != self.archive]

    def half_moved(self, todo: Todo) -> set[str]:
        """The cards `board archive` has put into the archive and not yet taken out of the todo.

        It finds them again by their text, so a pass must not touch them."""
        return {
            card.id
            for card in todo.cards.values()
            if card.mark == DONE
            and not card.id.startswith(DECISION)
            and card.id not in todo.duplicates
            and not self.strangers(card.id)
            and self.archived.get(card.id) == _digest(todo, card.id)
        }

    def doubled(self, todo: Todo) -> dict[str, list[str]]:
        """The todo's tasks whose id is not theirs alone, and the notes of the other ones."""
        found = {}
        for task_id in todo.cards:
            own = [self.own] if task_id in todo.duplicates else []
            if own or task_id in self.notes:
                found[task_id] = own + self.notes.get(task_id, [])
        return found


def _digest(todo: Todo, task_id: str) -> str:
    return sha256("\n".join(todo.block(task_id)).encode("utf-8")).hexdigest()


def _name(path: Path, vault: Path) -> str:
    return path.relative_to(vault).with_suffix("").as_posix()


def vault_ids(repo: str, paths: BoardPaths) -> VaultIds:
    """Every todo and archive of the vault but the todo of `repo` itself."""
    vault, others, broken = other_boards(repo)
    found = VaultIds(own=_name(paths.todo, vault), archive=_name(paths.archive, vault))
    found.problems += [f"ids_unreadable: {text}" for text in broken]
    found.todos_unread = bool(broken)
    notes = [paths.archive, *(note for other in others for note in (other.todo, other.archive))]
    todos = {other.todo for other in others}
    # Two boards may share an archive: once is enough, or each id in it would be double.
    for note in dict.fromkeys(notes):
        if note == paths.todo:
            continue
        name = _name(note, vault)
        try:
            text = note.read_bytes().decode("utf-8")
        except (OSError, UnicodeError) as exc:
            found.problems.append(f"ids_unreadable: {name}: {type(exc).__name__}")
            found.todos_unread = found.todos_unread or note in todos
            continue
        found.taken.update(ids_in(text))
        if note in todos:
            found.open_marks = open_marks(text) | found.open_marks
        if note == paths.archive:
            kept = Todo(text)
            clean = kept.cards.keys() - kept.duplicates
            found.archived = {task_id: _digest(kept, task_id) for task_id in clean}
        for task_id in dict.fromkeys(task_ids(text)):
            found.notes.setdefault(task_id, []).append(name)
    return found
