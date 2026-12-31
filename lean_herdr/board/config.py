"""Which notes of the vault are the board of a repository: `[board.<repo>]` (spec 5.4)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.board.todo import TAG
from lean_herdr.board.vaultfs import VaultError, inside
from lean_herdr.settings import SettingsError, vault_dir, vault_tables

BRANCH_TAG = "#branch"


@dataclass(frozen=True)
class BoardPaths:
    """The three notes of one board, each inside the vault, and the tags of its cards."""

    todo: Path
    archive: Path
    solo: Path
    tag: str = TAG
    #: `<branch_tag>/<branch>` on a card names the branch its run is merged into.
    branch_tag: str = BRANCH_TAG


#: The keys every table needs, and those that may stand beside them.
KEYS = ("todo", "archive", "solo")
EXTRA = ("tag", "branch_tag")
#: One level below `#lh` at most: `tag includes #lh` finds every project, `#lh/<name>` one. Digits
#: alone are no tag to Obsidian.
_TAG = re.compile(rf"{TAG}(?:/(?=.*[^\d])[\w-]+)?")
_BRANCH_TAG = re.compile(r"#(?=[^/]*[^\d/])[\w-]+(?:/[\w-]+)*")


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


def _paths(vault: Path, path: Path, repo: str, table: object) -> BoardPaths:
    if not isinstance(table, dict) or set(table) - set(EXTRA) != set(KEYS):
        raise SettingsError(f"{path}: board.{repo} needs exactly the keys {list(KEYS)}")
    notes = {key: value for key, value in table.items() if key not in EXTRA}
    for key, value in notes.items():
        if not isinstance(value, str) or not value.endswith(".md"):
            raise SettingsError(f"{path}: board.{repo}.{key}: {value!r} is no path of a note")
    if len(set(notes.values())) != len(KEYS):
        # `solo` is written whole from the log: on the todo's path it would replace the todo.
        raise SettingsError(f"{path}: board.{repo}: {list(KEYS)} must name different notes")
    tag = table.get("tag", TAG)
    if not isinstance(tag, str) or not _TAG.fullmatch(tag):
        raise SettingsError(f"{path}: board.{repo}.tag: {tag!r} is neither {TAG} nor {TAG}/<name>")
    branch_tag = table.get("branch_tag", BRANCH_TAG)
    of_family = isinstance(branch_tag, str) and f"{branch_tag}/".startswith(f"{TAG}/")
    if not isinstance(branch_tag, str) or not _BRANCH_TAG.fullmatch(branch_tag) or of_family:
        raise SettingsError(
            f"{path}: board.{repo}.branch_tag: {branch_tag!r} is no tag, or one of {TAG}"
        )
    found = {key: inside(vault, "", value.split("/")) for key, value in notes.items()}
    return BoardPaths(**found, tag=tag, branch_tag=branch_tag)


def board_paths(repo: str) -> BoardPaths | None:
    """The board of `repo`. None: no vault, or no table for this repository.

    A table that is there and wrong is a SettingsError. Only the board's own callers read it,
    so it costs a warning and never a dispatch.
    """
    found = _boards()
    if found is None or repo not in found[2]:
        return None
    vault, path, boards = found
    return _paths(vault, path, repo, boards[repo])


def other_boards(repo: str) -> tuple[Path, list[BoardPaths], list[str]]:
    """The vault, the boards of all other repositories, and what is wrong with their tables.

    Only for a `repo` that has a board itself.
    """
    found = _boards()
    if found is None:
        raise SettingsError("this machine names no vault")
    vault, path, boards = found
    others, broken = [], []
    for name, table in boards.items():
        if name == repo:
            continue
        try:
            others.append(_paths(vault, path, name, table))
        except (SettingsError, VaultError) as exc:
            broken.append(str(exc))
    return vault.resolve(), others, broken
