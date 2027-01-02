"""`lean-herdr obsidian install`: the Obsidian plugin out of this package into the human's vault.

It copies `lean_herdr/obsidian/` to `.obsidian/plugins/lean-herdr/` of the vault the machine file
names, and touches nothing else there: switching the plugin on is the human's, in Obsidian. The
command is the human's as well, so it refuses an agent of lean-herdr.

`installed.json` beside the plugin keeps the digests of what was written. A file that no longer
matches its digest was edited, and nothing is written over it without `--force`: half an update
would leave two versions that do not fit together.

`workspace check` compares the versions of the manifests. So whoever changes `main.js` raises
`version` in `manifest.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, NoReturn

from lean_herdr.board.vaultfs import VaultError, inside, write_note
from lean_herdr.plan.adopt import for_an_agent
from lean_herdr.settings import SettingsError, vault_dir
from lean_herdr.workers.dispatch import UsageError

SOURCE = Path(__file__).resolve().parent.parent / "obsidian"
FOLDER = ".obsidian/plugins/lean-herdr"
MANIFEST = "manifest.json"
#: The manifest comes last: it names the version, and a call that broke off must not look done.
FILES = ("main.js", MANIFEST)
RECORD = "installed.json"

ENABLE = (
    "Obsidian > Settings > Community plugins: turn on community plugins, then lean-herdr. "
    "After an update turn lean-herdr off and on again. It needs the plugin Herdr Mission Control."
)


def _refused(code: str, why: str, **rest: Any) -> dict[str, Any]:
    return {"ok": False, "error": f"{code}: {why}", **rest}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _object(data: bytes | None) -> dict[str, Any]:
    """The JSON object in `data`, `{}` for anything else."""
    try:
        found = json.loads(data or b"{}")
    except ValueError, RecursionError:
        return {}
    return found if isinstance(found, dict) else {}


def _is_text(data: bytes | None) -> bool:
    try:
        (data or b"").decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _version(data: bytes | None) -> str | None:
    version = _object(data).get("version")
    return version if isinstance(version, str) else None


def _numbers(version: str) -> tuple[int, ...] | None:
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)*", version):
        return None
    return tuple(map(int, version.split(".")))


def install(*, force: bool = False) -> dict[str, Any]:
    """Write the plugin into the vault, or say why not. Nothing is written on a refusal.

    Refusals: `human_only`, `no_vault`, `no_obsidian`, `edited` with the files, and the codes of
    `vaultfs.inside`: a folder behind a symlink is not the vault's.
    """
    if for_an_agent():
        return _refused("human_only", "what lies below .obsidian/ belongs to the human")
    vault = vault_dir()
    if vault is None or not vault.is_dir():
        why = "the machine's config.toml names no vault" if vault is None else f"{vault} is missing"
        return _refused("no_vault", why)
    if not (vault / ".obsidian").is_dir():
        return _refused("no_obsidian", f"{vault} has no .obsidian/ -- open it in Obsidian once")
    paths = {name: inside(vault, FOLDER, [name]) for name in (*FILES, RECORD)}
    shipped = {name: (SOURCE / name).read_bytes() for name in FILES}
    there = {name: _bytes(path) for name, path in paths.items()}
    record = _object(there[RECORD])
    edited = [
        name
        for name in FILES
        if (old := there[name]) not in (None, shipped[name]) and _digest(old) != record.get(name)
    ]
    # The record is read as text when it is written over: other bytes would stop the call halfway.
    if not _is_text(there[RECORD]):
        edited.append(RECORD)
    if edited and not force:
        where = f"{', '.join(edited)} in {vault / FOLDER}"
        why = f"{where} changed since the last install -- --force overwrites"
        return _refused("edited", why, edited=edited)
    record = {name: _digest(data) for name, data in shipped.items()}
    texts = {name: data.decode("utf-8") for name, data in shipped.items()}
    texts[RECORD] = json.dumps(record, indent=2) + "\n"
    written = []
    for name, text in texts.items():
        if name in edited:
            paths[name].unlink()
        if write_note(paths[name], lambda _old, text=text: text):
            written.append(name)
    return {
        "ok": True,
        "path": str(vault / FOLDER),
        "version": _version(shipped[MANIFEST]),
        "previous": _version(there[MANIFEST]),
        "written": written,
        "enable": ENABLE,
    }


def plugin_warnings() -> list[str]:
    """A line when the plugin in the vault is older than this package's. Not there: no line."""
    try:
        vault = vault_dir()
        there = None if vault is None else _bytes(vault / FOLDER / MANIFEST)
    except SettingsError, OSError:
        return []
    if there is None:
        return []
    old, new = _version(there) or "", _version(_bytes(SOURCE / MANIFEST)) or ""
    numbers = _numbers(old)
    if numbers is not None and numbers >= (_numbers(new) or ()):
        return []
    line = (
        f"the Obsidian plugin in {vault} is {old or 'of no readable version'}, this lean-herdr "
        f"ships {new} -- run: lean-herdr obsidian install"
    )
    return [line]


class _Parser(argparse.ArgumentParser):
    """A usage error is a JSON line and exit 0, as in workspace._Parser."""

    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="lean-herdr obsidian", description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("command", choices=["install"])
    p.add_argument("--force", action="store_true", help="overwrite files edited in the vault")
    return p


def main(argv: list[str] | None = None) -> int:
    """Output: one JSON line on stdout. Exit ALWAYS 0."""
    result: dict[str, Any]
    try:
        result = install(force=build_parser().parse_args(argv).force)
    except UsageError as exc:
        result = _refused("usage_error", str(exc))
    except SettingsError as exc:
        result = _refused("config_error", str(exc))
    except VaultError as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        result = _refused("obsidian_crashed", str(exc))
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0
