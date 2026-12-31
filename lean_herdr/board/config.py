"""Which notes of the vault are the board of a repository: `[board.<repo>]` (spec 5.4)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any

from lean_herdr.board.todo import TAG
from lean_herdr.board.vaultfs import VaultError, inside
from lean_herdr.settings import SettingsError, vault_dir, vault_tables

BRANCH_TAG, TYPE_TAG, AREA_TAG = "#branch", "#typ", "#teil"
TYPES = ("bug", "feature", "deps", "docs", "chore", "research")


@dataclass(frozen=True)
class BoardPaths:
    """The notes of one board, each inside the vault, and the tags of its cards."""

    todo: Path
    archive: Path
    solo: Path
    tag: str = TAG
    #: `<branch_tag>/<branch>` on a card names the branch its run is merged into.
    branch_tag: str = BRANCH_TAG
    #: `<type_tag>/<type>` names what a card is, one of `types`; their order ranks the cards.
    type_tag: str = TYPE_TAG
    types: tuple[str, ...] = TYPES
    #: `<area_tag>/<area>` names a part of the project a card touches.
    area_tag: str = AREA_TAG
    #: The finished orders without a plan. None: they stand in `solo` with the others.
    solo_archive: Path | None = None

    @property
    def read_tags(self) -> tuple[str, ...]:
        """The tags that are read off a card and stand in no title."""
        return self.branch_tag, self.type_tag, self.area_tag


#: The keys every table needs, and those that may stand beside them.
KEYS = ("todo", "archive", "solo")
SOLO_ARCHIVE = "solo_archive"
EXTRA = (SOLO_ARCHIVE, "tag", "branch_tag", "type_tag", "types", "area_tag")
#: The tags a name stands below, and what they are without a key.
_READ_TAGS = {"branch_tag": BRANCH_TAG, "type_tag": TYPE_TAG, "area_tag": AREA_TAG}
#: One level below `#lh` at most: `tag includes #lh` finds every project, `#lh/<name>` one. Digits
#: alone are no tag to Obsidian.
_TAG = re.compile(rf"{TAG}(?:/(?=.*[^\d])[\w-]+)?")
_READ_TAG = re.compile(r"#(?=[^/]*[^\d/])[\w-]+(?:/[\w-]+)*")
_TYPE = re.compile(r"[\w-]+")


def _boards() -> tuple[Path, Path, dict[str, Any]] | None:
    """The vault, its config.toml and every `[board.<repo>]` as it stands. None: no vault."""
    vault, tables = vault_dir(), vault_tables()
    if vault is None or tables is None:
        return None
    path, data = tables
    boards = data.get("board", {})
    if not isinstance(boards, dict):
        raise SettingsError(f"{path}: board is not a table, but {type(boards).__name__}")
    return vault, path, boards


def _nested(one: str, other: str) -> bool:
    """Whether two tags are the same or one lies below the other. Obsidian ignores their case."""
    a, b = f"{one}/".casefold(), f"{other}/".casefold()
    return a.startswith(b) or b.startswith(a)


def _read_tags(where: str, table: dict[str, Any]) -> dict[str, str]:
    """`branch_tag`, `type_tag` and `area_tag`: a card's tag must never count as two of them."""
    tags = {key: table.get(key, default) for key, default in _READ_TAGS.items()}
    for key, tag in tags.items():
        if not isinstance(tag, str) or not _READ_TAG.fullmatch(tag) or _nested(tag, TAG):
            raise SettingsError(f"{where}.{key}: {tag!r} is no tag, or one of {TAG}")
    for (key, tag), (other, second) in combinations(tags.items(), 2):
        if _nested(tag, second):
            raise SettingsError(f"{where}.{other}: {second!r} and {key} {tag!r} overlap")
    return tags


def _types(where: str, table: dict[str, Any]) -> tuple[str, ...]:
    types = table.get("types", list(TYPES))
    named = isinstance(types, list) and all(
        isinstance(t, str) and _TYPE.fullmatch(t) for t in types
    )
    if not named or not types or len({t.casefold() for t in types}) != len(types):
        raise SettingsError(f"{where}.types: {types!r} is no list of different names")
    return tuple(types)


def _notes(table: dict[str, Any]) -> dict[str, Any]:
    """The entries of a table that name a note."""
    return {key: table[key] for key in (*KEYS, SOLO_ARCHIVE) if key in table}


def _paths(vault: Path, path: Path, repo: str, boards: dict[str, Any]) -> BoardPaths:
    table = boards[repo]
    if not isinstance(table, dict) or set(table) - set(EXTRA) != set(KEYS):
        raise SettingsError(f"{path}: board.{repo} needs exactly the keys {list(KEYS)}")
    notes = _notes(table)
    for key, value in notes.items():
        if not isinstance(value, str) or not value.endswith(".md"):
            raise SettingsError(f"{path}: board.{repo}.{key}: {value!r} is no path of a note")
    if len(set(notes.values())) != len(notes):
        # `solo` is written whole from the log: on the todo's path it would replace the todo.
        raise SettingsError(f"{path}: board.{repo}: {list(notes)} must name different notes")
    for name, other in boards.items():
        # As the table says it, right or wrong: a name in there has one spelling (`inside`).
        theirs = _notes(other) if name != repo and isinstance(other, dict) else {}
        if SOLO_ARCHIVE in notes and notes[SOLO_ARCHIVE] in theirs.values():
            taken = f"{notes[SOLO_ARCHIVE]!r} is a note of board.{name}"
            raise SettingsError(f"{path}: board.{repo}.{SOLO_ARCHIVE}: {taken}")
    tag = table.get("tag", TAG)
    if not isinstance(tag, str) or not _TAG.fullmatch(tag):
        raise SettingsError(f"{path}: board.{repo}.tag: {tag!r} is neither {TAG} nor {TAG}/<name>")
    where = f"{path}: board.{repo}"
    tags, types = _read_tags(where, table), _types(where, table)
    found = {key: inside(vault, "", value.split("/")) for key, value in notes.items()}
    notes_of = (found["todo"], found["archive"], found["solo"])
    put_away = found.get(SOLO_ARCHIVE)
    return BoardPaths(*notes_of, tag=tag, types=types, solo_archive=put_away, **tags)


def board_paths(repo: str) -> BoardPaths | None:
    """The board of `repo`. None: no vault, or no table for this repository.

    A table that is there and wrong is a SettingsError. Only the board's own callers read it,
    so it costs a warning and never a dispatch.
    """
    found = _boards()
    if found is None or repo not in found[2]:
        return None
    vault, path, boards = found
    return _paths(vault, path, repo, boards)


def other_boards(repo: str) -> tuple[Path, list[BoardPaths], list[str]]:
    """The vault, the boards of all other repositories, and what is wrong with their tables.

    Only for a `repo` that has a board itself.
    """
    found = _boards()
    if found is None:
        raise SettingsError("this machine names no vault")
    vault, path, boards = found
    others, broken = [], []
    for name in boards:
        if name == repo:
            continue
        try:
            others.append(_paths(vault, path, name, boards))
        except (SettingsError, VaultError) as exc:
            broken.append(str(exc))
    return vault.resolve(), others, broken
