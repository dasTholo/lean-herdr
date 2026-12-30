"""The notes in the vault: after every write into the log, and all of them on `sync`.

Without a vault on this machine there is no mirror. An error here never holds up an
order: it becomes a warning on an answer that stays `ok`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from lean_herdr.adapters.bus import BusError, canonical_root
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.mirror.notes import (
    done_block,
    merge,
    order_block,
    order_name,
    order_values,
    run_block,
    run_label,
    run_values,
    texts,
)
from lean_herdr.mirror.overview import OrderView, all_views
from lean_herdr.mirror.vaultfs import (
    NAME_RE,
    VaultError,
    create_once,
    inside,
    mirror_lock,
    write_note,
)
from lean_herdr.orders.orderlog import read_events, state_dir
from lean_herdr.settings import SettingsError, vault_dir

#: How long a report may wait for Obsidian to show its notice.
NOTICE_TIMEOUT_S = 2.0

#: Warnings one answer carries at most; an unwritable vault would name every note.
WARNINGS_MAX = 5


def _problem(view: OrderView) -> str | None:
    """Why this order gets no note: a damaged log, or a name no note and no link may carry."""
    if not view.events:
        return f"order_damaged: {view.row['error']}"
    names = (run_label(view), order_name(view))
    bad = next((name for name in names if not NAME_RE.fullmatch(name)), None)
    return None if bad is None else f"bad_note_name: {view.order.id}: {bad!r}"


class _Writer:
    """The notes of one project, written one by one. A note that fails is a warning."""

    def __init__(self, vault: Path, repo: str) -> None:
        self.vault, self.repo = vault, repo
        self.written = 0
        self.warnings: list[str] = []

    def note(self, run: str, name: str, values: Mapping[str, Any], block: str) -> None:
        try:
            path = inside(self.vault, texts()["names"]["folder"], (self.repo, run, f"{name}.md"))
            whole = True

            def build(old: str | None) -> str:
                nonlocal whole
                text, whole = merge(old, values, block)
                return text

            self.written += write_note(path, build)
            if not whole:
                self.warnings.append(f"no_markers: {path.name} -- only its frontmatter is current")
        except (VaultError, OSError, UnicodeError) as exc:
            self.warnings.append(f"note_failed: {name}: {exc}")

    def order(self, view: OrderView) -> None:
        self.note(run_label(view), order_name(view), order_values(view), order_block(view))

    def run(self, run: str, newest_first: Sequence[OrderView]) -> None:
        views = list(reversed(newest_first))
        names = texts()["names"]
        done = names["done"].format(run=run)
        folder = f"{names['folder']}/{self.repo}/{run}"
        # The done note first: the run note embeds it.
        if not all(view.order.is_open for view in views):
            self.note(run, done, run_values(views), done_block(views, folder=folder))
        block = run_block(views, folder=folder, done_note=done)
        self.note(run, names["run"].format(run=run), run_values(views), block)

    def told(self) -> list[str]:
        more = len(self.warnings) - WARNINGS_MAX
        return self.warnings[:WARNINGS_MAX] + ([f"{more} more warnings"] if more > 0 else [])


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


def after_write(
    task_id: str,
    *,
    root: Path,
    herdr: Herdr | None = None,
    runner: Any = subprocess.run,
) -> list[str]:
    """Bring the note of this order and of its run up to date. Answers the warnings."""
    vault = vault_dir()
    if vault is None:
        return []
    orders_dir = state_dir(root)
    # The event, not the state: a progress note leaves a question open and asks nothing new.
    newest = read_events(task_id, orders=orders_dir)[-1:]
    try:
        writer = _Writer(vault, root.name)
        with mirror_lock(orders_dir.parent):
            # Read under the lock: whoever writes last writes the newest state.
            views = [
                v for v in all_views(orders_dir=orders_dir, herdr=herdr) if _problem(v) is None
            ]
            mine = next((v for v in views if v.order.id == task_id), None)
            if mine is None:
                return [f"mirror_failed: {task_id} cannot be shown as a note"]
            writer.order(mine)
            run = run_label(mine)
            writer.run(run, [v for v in views if run_label(v) == run])
        return writer.told()
    finally:
        for event in newest:
            _notice(event.kind, task_id, runner)


def sync(*, root: Path, herdr: Herdr | None = None) -> dict[str, Any] | None:
    """Every note of the project, new from the log. None: this machine names no vault.

    Never raises: `workspace up` calls it with a running orchestrator behind it.
    """
    try:
        vault = vault_dir()
        if vault is None:
            return None
        orders_dir = state_dir(root)
        writer = _Writer(vault, root.name)
        names = texts()["names"]
        with mirror_lock(orders_dir.parent):
            try:
                base = inside(vault, names["folder"], (names["base"],))
                create_once(base, texts()["base"]["text"].lstrip())
            except (VaultError, OSError) as exc:
                writer.warnings.append(f"board_failed: {exc}")
            runs: dict[str, list[OrderView]] = {}
            for view in all_views(orders_dir=orders_dir, herdr=herdr):
                problem = _problem(view)
                if problem is not None:
                    writer.warnings.append(problem)
                    continue
                writer.order(view)
                runs.setdefault(run_label(view), []).append(view)
            for run, views in runs.items():
                writer.run(run, views)
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        return {"ok": False, "error": f"mirror_failed: {exc}"}
    return {
        "ok": True,
        "repo": root.name,
        "written": writer.written,
        "warnings": writer.told(),
    }


def main(argv: list[str] | None = None) -> int:
    """`lean-herdr mirror sync`. Output: one JSON line on stdout. Exit ALWAYS 0."""
    result: dict[str, Any]
    try:
        if argv != ["sync"]:
            result = {"ok": False, "error": "usage_error: lean-herdr mirror sync"}
        else:
            result = sync(root=canonical_root()) or {
                "ok": False,
                "error": "no_vault: this machine's config.toml names no vault",
            }
    except (BusError, SettingsError) as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        result = {"ok": False, "error": f"mirror_crashed: {exc}"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0
