"""`lean-herdr board sync | list | next | take | show | move | add | archive`: the todo as a board.

One JSON line with `ok`, exit ALWAYS 0. `sync`, `move` and `add` are one pass over the whole todo, with
the command's own change on top: read and written under one lock. `archive` is a module of its own.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from lean_herdr.adapters.bus import BusError, canonical_root
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.board import memory
from lean_herdr.board.archive import archive_done
from lean_herdr.board.columns import (
    COLUMNS,
    DECISION,
    DROPPED,
    OPEN,
    READY,
    Change,
    Run,
    entry_of,
    mark_of,
    missing,
    move,
    settle,
    tell,
    title,
)
from lean_herdr.board.config import BoardPaths, board_paths
from lean_herdr.board.ids import VaultIds, vault_ids
from lean_herdr.board.overview import OrderView, all_views
from lean_herdr.board.ranking import NORMAL, PRIORITIES, own_types, refusal
from lean_herdr.board.runs import Runs, read_runs
from lean_herdr.board.solo import write_solo
from lean_herdr.board.texts import clean, texts
from lean_herdr.board.todo import Todo, TodoError, tag_names
from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
from lean_herdr.orders.orderlog import OrderLogError, state_dir
from lean_herdr.plan.adopt import for_an_agent
from lean_herdr.plan.landcfg import land_settings
from lean_herdr.plan.plan import PlanError
from lean_herdr.plan.target import tagged
from lean_herdr.settings import SettingsError, project_settings
from lean_herdr.workers.dispatch import UsageError, _Parser

#: Warnings one answer carries at most.
WARNINGS_MAX = 5

NO_BOARD = "no_board: the vault's config.toml has no [board.<repo>] for this repository"

#: What would break the one line of a new task, or let it carry a field, a link or an embed.
_REFUSED = ("::", "[[", "```", "<!--")


@dataclass
class Pass:
    """One pass while it runs. `todo` and `memory` are fresh on every attempt to write."""

    ids: VaultIds
    runs: Runs
    today: str
    #: The board's table: its tags and types.
    paths: BoardPaths
    #: The branch of a card without a branch tag.
    work: str
    #: Orders whose log cannot be read: the pass goes on without them.
    damaged: list[str] = field(default_factory=list)
    todo: Todo = field(default_factory=lambda: Todo(""))
    memory: dict[str, dict[str, Any]] = field(default_factory=dict)
    doubled: dict[str, list[str]] = field(default_factory=dict)
    changes: list[Change] = field(default_factory=list)


#: A command's own part of a pass: it changes `todo`, `memory` and `changes`, and answers.
Act = Callable[[Pass], dict[str, Any]]


def told(warnings: list[str]) -> list[str]:
    """The warnings of one answer, shortened to WARNINGS_MAX and a count of the rest."""
    more = len(warnings) - WARNINGS_MAX
    return warnings[:WARNINGS_MAX] + ([f"{more} more warnings"] if more > 0 else [])


def all_warnings(state: Pass, only: str | None) -> list[str]:
    """What this answer says about the ids and the runs. `only`: the run it is about.

    That a spec names no task, or one that is not there, is told in an answer about that very
    run and nowhere else (spec 4). A run that cannot be read is told by a pass over all, too.
    A card in the board's archive is no concern of either.
    """
    runs = state.runs
    found = [
        text
        for slug, text in runs.unread.items()
        if only in (None, slug) and not _put_away(state, slug)
    ]
    if only is not None:
        found += [runs.no_tasks[only]] if only in runs.no_tasks else []
        found += [
            f"unknown_task: {only}: {t}"
            for t in runs.tasks.get(only, ())
            if t not in state.todo.cards
            and not state.ids.in_archive(t)
            and no_card(state.todo, t) is None
        ]
    found += _redirected(state, only)
    # First of all what no run is to blame for: nothing else tells the human.
    twice = [doubled_id(state, task_id) for task_id in state.doubled]
    lines = [text for _, text in _refused_lines(state.todo)]
    damaged = [f"order_damaged: {task_id}" for task_id in state.damaged]
    return [*twice, *lines, *state.ids.problems, *damaged, *found]


def _put_away(state: Pass, slug: str) -> bool:
    """Whether every task of a run has left the todo for the board's archive."""
    tasks = state.runs.tasks.get(slug, ())
    gone = (t not in state.todo.cards and state.ids.in_archive(t) for t in tasks)
    return bool(tasks) and all(gone)


def _redirected(state: Pass, only: str | None) -> list[str]:
    """Runs whose cards name another branch by now. The recorded target holds to the end."""
    tags = state.todo.branch_tags(state.paths.branch_tag)
    named = {
        slug: tagged(state.runs.tasks.get(slug, ()), tags, state.work)
        for slug in state.runs.recorded
        if only in (None, slug)
    }
    return [
        f"target_changed: {slug} stays on {state.runs.recorded[slug]}, its cards name {', '.join(now)}"
        for slug, now in named.items()
        if now and now != [state.runs.recorded[slug]]
    ]


def _refused_lines(todo: Todo) -> list[tuple[tuple[str, ...], str]]:
    """Each task line that names an id and is no card: its ids, and why. The reason is the
    warning about the line and the refusal to act on it."""
    several = [
        (ids, f"ambiguous_id: {', '.join(ids)} stand on one task line") for ids in todo.ambiguous
    ]
    early = [((i,), f"id_not_at_end: {i}, line {number}") for i, number in todo.misplaced]
    return several + early


def no_card(todo: Todo, task_id: str) -> str | None:
    return next((text for ids, text in _refused_lines(todo) if task_id in ids), None)


def doubled_id(state: Pass, task_id: str) -> str:
    """The warning, and the refusal of a move: the id and every note it stands in."""
    notes = dict.fromkeys([state.ids.own, *state.doubled[task_id]])
    return f"duplicate_id: {task_id}: {', '.join(notes)}"


def _damaged(view: OrderView) -> bool:
    """Whether the log of this order cannot be read. One without an event yet is only new: its
    directory is there a moment before its first event."""
    error = view.row.get("error")
    return error is not None and not error.startswith("log_empty: ")


def look(
    paths: BoardPaths, views: list[OrderView], *, root: Path, runner: Any = subprocess.run
) -> Pass:
    """A pass before it has read the todo: the ids of the vault and the runs."""
    return Pass(
        ids=vault_ids(root.name, paths),
        runs=read_runs(views, project_settings(root), root=root, runner=runner),
        today=datetime.now().astimezone().date().isoformat(),
        paths=paths,
        work=land_settings(root.name).work,
        damaged=[view.order.id for view in views if _damaged(view)],
    )


def _read(text: str, ids: VaultIds) -> Todo:
    others = (ids.elsewhere, ids.open_marks, ids.todos_unread, ids.own_archive)
    return Todo(text, (), *others)


def update_todo(
    paths: BoardPaths,
    views: list[OrderView],
    act: Act | None = None,
    *,
    root: Path,
    home: Path,
    only: str | None = None,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """One pass over the todo. The caller holds the lock and read `views` under it.

    The note first, then the memory, then the history: a crash in between leaves a card where
    the note says, and the next pass takes it for a move by hand that lacks nothing.
    """
    state = look(paths, views, root=root, runner=runner)
    answer: dict[str, Any] = {}

    def build(old: str | None) -> str:
        nonlocal answer
        if old is None:
            raise VaultError(f"todo_missing: {paths.todo}")
        state.todo = _read(old, state.ids)
        if state.todo.cards.lost:
            # The other notes were read before the runs. A card may have gone to one since.
            state.ids = vault_ids(root.name, paths)
            state.todo = _read(old, state.ids)
        state.memory = memory.load(home)
        state.doubled = state.ids.doubled(state.todo)
        half_moved = state.ids.half_moved(state.todo)
        unread = set(filter(state.runs.is_unknown, state.todo.cards))
        state.changes = settle(
            state.todo,
            state.memory,
            state.runs.by_task,
            unknown=unread,
            doubled=state.doubled,
            half_moved=half_moved,
            tag=state.paths.tag,
            today=state.today,
        )
        answer = {"ok": True}
        if act is not None:
            answer = act(state)
            # Other cards may wait for the one it moved.
            tell(
                state.todo,
                state.memory,
                state.runs.by_task,
                unknown=unread,
                doubled=state.doubled,
                half_moved=half_moved,
            )
        return state.todo.text

    write_note(paths.todo, build)
    memory.save(home, state.memory)
    memory.record(home, state.changes)
    moved = [{"id": c.task, "from": _name(c.old), "to": title(c.new)} for c in state.changes]
    warnings = told(all_warnings(state, only))
    return {**answer, "moved": moved, **({"warnings": warnings} if warnings else {})}


def _name(mark: str | None) -> str | None:
    return None if mark is None else title(mark)


def run_board(
    act: Act | None = None,
    *,
    root: Path,
    herdr: Herdr | None = None,
    only: str | None = None,
    runner: Any = subprocess.run,
) -> dict[str, Any] | None:
    """One pass, from the lock to the history. None: this repository has no board."""
    paths = board_paths(root.name)
    if paths is None:
        return None
    orders_dir = state_dir(root)
    home = orders_dir.parent
    # One lock for all projects: no other one gives out an id between our look and our write.
    with vault_lock(home.parent):
        # Read under the lock: whoever writes last writes the newest state.
        views = all_views(orders_dir=orders_dir, herdr=herdr)
        try:
            write_solo(paths.solo, views, paths.tag, paths.solo_archive)
            failed = []
        except (VaultError, OSError, UnicodeError) as exc:
            failed = [f"solo_failed: {exc}"]
        try:
            answer = update_todo(paths, views, act, root=root, home=home, only=only, runner=runner)
        except (SettingsError, VaultError, OSError, UnicodeError) as exc:
            if not failed:
                raise
            # The callers tell only what is raised, so it names both failures.
            kind = SettingsError if isinstance(exc, SettingsError) else VaultError
            raise kind("; ".join([str(exc), *failed])) from exc
    return {**answer, "warnings": [*failed, *answer.get("warnings", [])]} if failed else answer


def no_column(name: str) -> str:
    """The refusal of a column nobody knows."""
    names = ", ".join(title(m) for m in COLUMNS.values())
    return f"unknown_column: {name!r} is none of {names}"


def run_json(run: Run | None) -> dict[str, Any] | None:
    """A task's run, as `show` and `list` answer it."""
    if run is None:
        return None
    said = {key: getattr(run, key) for key in ("slug", "phase", "question", "trouble")}
    return {**said, "target": run.into}


def move_card(task_id: str, column: str, reason: str) -> Act:
    """`board move`: the conditions of a move by hand, but a refusal leaves the card alone."""

    def act(state: Pass) -> dict[str, Any]:
        mark = mark_of(column)
        if mark is None:
            return {"ok": False, "error": no_column(column)}
        if task_id.startswith(DECISION):
            return {"ok": False, "error": f"decision: {task_id} is the human's to move"}
        if mark == READY and for_an_agent():
            why = f"only the human releases a card: {task_id} is theirs to drag there"
            return {"ok": False, "error": f"human_only: {why}"}
        card = state.todo.cards.get(task_id)
        if card is None and (why := no_card(state.todo, task_id)):
            return {"ok": False, "error": why}
        if card is None or state.runs.is_unknown(task_id):
            code = "unknown_task" if card is None else "run_unknown"
            return {"ok": False, "error": f"{code}: {task_id}"}
        if task_id in state.doubled:
            return {"ok": False, "error": doubled_id(state, task_id)}
        run = state.runs.by_task.get(task_id)
        lack = None if mark == DROPPED else missing(card, mark, run)
        if lack is not None:
            return {
                "ok": False,
                "id": task_id,
                "column": title(card.mark),
                "error": f"not_yet: {lack}",
            }
        entry, before = state.memory[task_id], card.mark
        if mark == DROPPED and not card.dropped:
            state.todo.add_line(task_id, f"{texts()['todo']['dropped']} {clean(reason)}")
        if mark != before:
            move(state.todo, task_id, mark, today=state.today)
            trigger = texts()["trigger"]["command"]
            state.changes.append(Change(task_id, before, mark, trigger, clean(reason)))
            # What sent the card back earlier no longer matters: it stands somewhere else.
            back = [] if entry["back"] is None else entry["lines"][-1:]
            lines = [line for line in entry["lines"] if line not in back]
            state.todo.put_lines(task_id, entry["lines"], lines)
            entry.update(mark=mark, back=None, lines=lines)
        return {"ok": True, "id": task_id, "column": title(mark)}

    return act


def add_card(
    section: str,
    name: str,
    done_when: str,
    prefix: str | None = None,
    *,
    kind: str | None = None,
    priority: str | None = None,
) -> Act:
    """`board add`: an open task with the next id that is free in the whole vault."""

    def act(state: Pass) -> dict[str, Any]:
        paths = state.paths
        # The title may name a type itself: a card must not start with two.
        named = tag_names(name, paths.type_tag)
        kinds = own_types([*named, *([kind] if kind is not None else [])], paths.types)
        for one in kinds or [None]:
            refused = refusal(one, priority, paths.types)
            if refused is not None:
                return {"ok": False, "error": refused}
        if len(kinds) > 1:
            return {"ok": False, "error": f"ambiguous_type: {', '.join(kinds)}"}
        text = name if named or kind is None else f"{name} {paths.type_tag}/{kinds[0]}"
        if state.ids.problems:
            # An id in there could be given out twice.
            return {"ok": False, "error": "; ".join(state.ids.problems)}
        try:
            task_id = state.todo.next_id(section, (*state.ids.taken, *state.memory), prefix)
            field = None if priority == NORMAL else priority
            state.todo.add(section, task_id, text, done_when, paths.tag, field)
        except TodoError as exc:
            return {"ok": False, "error": str(exc)}
        state.memory[task_id] = entry_of(OPEN)
        words = texts()
        reason = words["reason"]["added"]
        state.changes.append(Change(task_id, None, OPEN, words["trigger"]["command"], reason))
        return {"ok": True, "id": task_id, "column": title(OPEN)}

    return act


def show_card(task_id: str, *, root: Path, runner: Any = subprocess.run) -> dict[str, Any]:
    """`board show`: column, run and history of one task. Writes nothing."""
    paths = board_paths(root.name)
    if paths is None:
        return {"ok": False, "error": NO_BOARD}
    try:
        todo = Todo(paths.todo.read_text(encoding="utf-8"), paths.read_tags)
    except OSError as exc:
        return {"ok": False, "error": f"todo_unreadable: {exc}"}
    card = todo.cards.get(task_id)
    if card is None and (why := no_card(todo, task_id)):
        return {"ok": False, "error": why}
    if card is None or task_id in todo.duplicates:
        code = "unknown_task" if card is None else "duplicate_id"
        return {"ok": False, "error": f"{code}: {task_id}"}
    orders_dir = state_dir(root)
    runs = read_runs(
        all_views(orders_dir=orders_dir), project_settings(root), root=root, runner=runner
    )
    if runs.is_unknown(task_id):
        # "No run" would be a guess: there is one, and it cannot be read.
        return {"ok": False, "error": f"run_unknown: {task_id}"}
    return {
        "ok": True,
        "id": task_id,
        "title": card.title,
        "column": title(card.mark),
        "run": run_json(runs.by_task.get(task_id)),
        "history": memory.history(orders_dir.parent, task_id),
    }


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="lean-herdr board", description="The vault's todo as a kanban board.")
    commands = p.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="bring every task of this repository up to date")
    every = commands.add_parser("list", help="every task with its run and what it waits for")
    every.add_argument("--column", help="only the tasks of this column")
    every.add_argument("--section", help="only the tasks below this heading")
    every.add_argument("--archive", action="store_true", help="the finished tasks as well")
    every.add_argument("--type", help="only the tasks of this type")
    every.add_argument("--priority", help="only the tasks with this priority of their own")
    every.add_argument("--ranked", action="store_true", help="what comes next stands first")
    commands.add_parser("next", help="the released task a run takes next, and why not another")
    take = commands.add_parser("take", help="begin a run: record its cards in the order log")
    take.add_argument("id", help="the released task that leads the run")
    take.add_argument(
        "--with", dest="others", nargs="+", action="extend", default=[], metavar="ID",
        help="released tasks that go along",
    )  # fmt: skip
    show = commands.add_parser("show", help="column, run and history of one task")
    show.add_argument("id")
    to = commands.add_parser("move", help="move a task, under the conditions of its column")
    to.add_argument("id")
    to.add_argument("column", help=", ".join(COLUMNS))
    to.add_argument("--reason", required=True)
    add = commands.add_parser("add", help="a new open task with the next free id")
    add.add_argument("--section", required=True, help="the heading it goes under, as it stands")
    add.add_argument("--title", required=True)
    add.add_argument("--done-when", required=True)
    add.add_argument("--prefix", help="the letters of the id, if the section's tasks do not tell")
    add.add_argument("--type", help="one of the types in the board's table")
    add.add_argument("--priority", help=", ".join(PRIORITIES))
    away = commands.add_parser("archive", help="move every done task into the archive note")
    away.add_argument("--dry-run", action="store_true", help="name them and write nothing")
    return p


def _plain(flag: str, text: str) -> str:
    """The text of a new task on one line, or a UsageError."""
    line = " ".join(text.split())
    refused = next((sign for sign in _REFUSED if sign in line), None)
    if not line or refused is not None:
        raise UsageError(f"{flag} is empty" if not line else f"{flag} must not carry {refused!r}")
    return line


def _run(args: argparse.Namespace) -> dict[str, Any]:
    root = canonical_root()
    if args.command == "show":
        return show_card(args.id, root=root)
    if args.command == "list":
        others = (args.column, args.section, args.type, args.priority)
        if args.archive and (args.ranked or any(other is not None for other in others)):
            raise UsageError("--archive takes no other option")
        # Not at the top: `listing` builds on this module.
        from lean_herdr.board.listing import list_tasks

        return list_tasks(
            root=root,
            column=args.column,
            section=args.section,
            archive=args.archive,
            kind=args.type,
            priority=args.priority,
            ranked=args.ranked,
        )
    if args.command == "next":
        from lean_herdr.board.choosing import next_card

        return next_card(root=root)
    if args.command == "take":
        from lean_herdr.board.taking import take_cards

        return take_cards(args.id, args.others, root=root)
    if args.command == "archive":
        return archive_done(root=root, dry_run=args.dry_run)
    act: Act | None = None
    if args.command == "move":
        if not args.reason.strip():
            raise UsageError("--reason is empty")
        act = move_card(args.id, args.column, args.reason)
    elif args.command == "add":
        name, done_when = _plain("--title", args.title), _plain("--done-when", args.done_when)
        if args.prefix is not None and not re.fullmatch(r"[A-Za-z]+", args.prefix):
            raise UsageError("--prefix takes letters alone")
        act = add_card(
            args.section, name, done_when, args.prefix, kind=args.type, priority=args.priority
        )
    answer = run_board(act, root=root)
    if answer is not None:
        return answer
    # Without a board there is nothing to bring up to date, which is no error (spec 5.4).
    return {"ok": True, "moved": []} if act is None else {"ok": False, "error": NO_BOARD}


def main(argv: list[str] | None = None) -> int:
    """Output: one JSON line on stdout. Exit ALWAYS 0."""
    result: dict[str, Any]
    try:
        result = _run(build_parser().parse_args(argv))
    except UsageError as exc:
        result = {"ok": False, "error": f"usage_error: {exc}"}
    except SettingsError as exc:
        result = {"ok": False, "error": f"config_error: {exc}"}
    except (BusError, OrderLogError, PlanError, VaultError) as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        result = {"ok": False, "error": f"board_crashed: {exc}"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0
