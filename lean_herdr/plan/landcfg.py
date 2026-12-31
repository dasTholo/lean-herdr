"""`[land.<repo>]` in the vault's config.toml: the branches of a repository, and what `plan land` may do.

In the vault and nowhere else: a run could write the repository's own file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lean_herdr.settings import SettingsError, vault_tables

KEYS = ("main", "merge", "protect", "push", "work")


@dataclass(frozen=True)
class LandSettings:
    #: Where finished runs are merged to, and the branch a release goes to.
    work: str = "main"
    main: str = "main"
    merge: bool = False
    push: bool = False
    #: Path patterns on top of `land.PROTECTED`.
    protect: tuple[str, ...] = ()


def _table(repo: str) -> tuple[str, dict[str, Any]]:
    """Where the table of `repo` stands, for an error, and what is in it. No vault: nothing."""
    found = vault_tables()
    if found is None:
        return "", {}
    path, data = found
    tables = data.get("land", {})
    if not isinstance(tables, dict):
        raise SettingsError(f"{path}: land is not a table, but {type(tables).__name__}")
    table, where = tables.get(repo, {}), f"{path}: land.{repo}"
    if not isinstance(table, dict):
        raise SettingsError(f"{where} is not a table, but {type(table).__name__}")
    unknown = sorted(set(table) - set(KEYS))
    if unknown:
        raise SettingsError(f"{where}: unknown keys {unknown}; allowed: {list(KEYS)}")
    return where, table


def land_settings(repo: str) -> LandSettings:
    """What the vault says about `repo`."""
    where, table = _table(repo)
    names = {key: table.get(key, "main") for key in ("work", "main")}
    for key, name in names.items():
        if not isinstance(name, str) or not name or name.startswith("-") or name.split() != [name]:
            raise SettingsError(f"{where}: {key} = {name!r} is no branch")
    merge, push = table.get("merge", False), table.get("push", False)
    protect = table.get("protect", [])
    if not isinstance(merge, bool) or not isinstance(push, bool):
        raise SettingsError(f"{where}: merge and push are true or false")
    if not isinstance(protect, list) or not all(isinstance(p, str) and p for p in protect):
        raise SettingsError(f"{where}: protect is not a list of path patterns")
    if push and not merge:
        raise SettingsError(f"{where}: push = true needs merge = true")
    return LandSettings(**names, merge=merge, push=push, protect=tuple(protect))
