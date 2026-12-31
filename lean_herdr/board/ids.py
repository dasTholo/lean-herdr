"""Which ids the vault has given away, over every board in it (spec 5.5).

The Tasks plugin knows no projects: an id on two tasks anywhere in the vault is one too many.
Ids, the marks of open tasks and names of notes are all that leaves here, never a text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from lean_herdr.board.config import BoardPaths, other_boards
from lean_herdr.board.todo import Todo, ids_in, open_marks, task_ids


@dataclass
class VaultIds:
    """The ids outside the todo at hand. That one is read again on every attempt to write."""

    #: The todo at hand, as a note is named to the human.
    own: str
    #: An id, and the notes with a task that carries it.
    notes: dict[str, list[str]] = field(default_factory=dict)
    #: Every id that stands anywhere in them: a new one must not repeat any.
    taken: set[str] = field(default_factory=set)
    #: The mark of every task in the other todos that is not done, by its id. What an archive says
    #: about a task does not count here.
    open_marks: dict[str, str] = field(default_factory=dict)
    #: What could not be read. While there is one, no id is sure to be free.
    problems: list[str] = field(default_factory=list)

    @property
    def elsewhere(self) -> set[str] | None:
        """Every id outside the todo at hand. None: a note went unread, so one may be missing."""
        return None if self.problems else self.taken

    def doubled(self, todo: Todo) -> dict[str, list[str]]:
        """The todo's tasks whose id is not theirs alone, and the notes of the other ones."""
        found = {}
        for task_id in todo.cards:
            own = [self.own] if task_id in todo.duplicates else []
            if own or task_id in self.notes:
                found[task_id] = own + self.notes.get(task_id, [])
        return found


def _name(path: Path, vault: Path) -> str:
    return path.relative_to(vault).with_suffix("").as_posix()


def vault_ids(repo: str, paths: BoardPaths) -> VaultIds:
    """Every todo and archive of the vault but the todo of `repo` itself."""
    vault, others, broken = other_boards(repo)
    found = VaultIds(own=_name(paths.todo, vault))
    found.problems += [f"ids_unreadable: {text}" for text in broken]
    notes = [paths.archive, *(note for other in others for note in (other.todo, other.archive))]
    todos = {other.todo for other in others}
    # Two boards may share an archive: once is enough, or each id in it would be double.
    for note in dict.fromkeys(notes):
        if note == paths.todo:
            continue
        name = _name(note, vault)
        try:
            text = note.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            found.problems.append(f"ids_unreadable: {name}: {type(exc).__name__}")
            continue
        found.taken.update(ids_in(text))
        if note in todos:
            found.open_marks = open_marks(text) | found.open_marks
        for task_id in dict.fromkeys(task_ids(text)):
            found.notes.setdefault(task_id, []).append(name)
    return found
