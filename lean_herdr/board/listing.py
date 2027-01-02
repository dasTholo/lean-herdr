"""`lean-herdr board list`: every task with its section, its run and the chains it stands in.

Reads alone: the todo, the memory and the history stay as they are, so it takes no lock.
"""

from __future__ import annotations

import subprocess
from collections import deque
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from lean_herdr.board.board import NO_BOARD, all_warnings, look, no_column, run_json, told
from lean_herdr.board.columns import COLUMNS, DONE, mark_of, title, waiting
from lean_herdr.board.config import BoardPaths, board_paths
from lean_herdr.board.ids import VaultIds
from lean_herdr.board.overview import all_views
from lean_herdr.board.ranking import order_key, own_types, read_ranks, read_traits, refusal
from lean_herdr.board.todo import Todo, TodoError, task_ids
from lean_herdr.board.vaultfs import VaultError
from lean_herdr.orders.orderlog import state_dir

#: A task's id, and the ids one step further along the chain.
Steps = Mapping[str, Sequence[str]]


def read_note(name: str, path: Path, paths: BoardPaths, ids: VaultIds | None = None) -> Todo:
    """A note of the board. The error names no text of it: a decoding error would quote some."""
    others = ()
    if ids is not None:
        others = (ids.elsewhere, ids.open_marks, ids.todos_unread, ids.own_archive)
    try:
        return Todo(path.read_text(encoding="utf-8"), paths.read_tags, *others)
    except (OSError, UnicodeError) as exc:
        raise VaultError(f"{name}_unreadable: {type(exc).__name__}") from exc


def waits_of(todo: Todo) -> dict[str, list[str]]:
    """What each card still waits for, in the note's order, an id that is not in it at the end.

    A card on done waits for nothing, whatever another task with its id does.
    """
    place = {task_id: n for n, task_id in enumerate(dict.fromkeys(task_ids(todo.text)))}
    return {
        card.id: sorted(waiting(card, todo.cards), key=lambda i: place.get(i, len(place)))
        if card.mark != DONE
        else []
        for card in todo.cards.values()
    }


def blocks_of(waits: Steps) -> dict[str, list[str]]:
    """The other way round: the cards that wait for a task, in the note's order."""
    found: dict[str, list[str]] = {}
    for task_id, others in waits.items():
        for other in others:
            found.setdefault(other, []).append(task_id)
    return found


def chain(start: str, steps: Steps) -> list[str]:
    """Everything `start` leads to, each id once and `start` itself never.

    Every task is followed by its own chain before the next one comes.
    """
    found: dict[str, None] = {}
    stack = [*reversed(steps.get(start, ()))]
    while stack:
        task_id = stack.pop()
        if task_id != start and task_id not in found:
            found[task_id] = None
            stack += reversed(steps.get(task_id, ()))
    return list(found)


def way_round(start: str, waits: Steps) -> list[str] | None:
    """A shortest way from `start` back to it, both ends named. None: there is none."""
    came: dict[str, str] = {}
    queue = deque([start])
    while queue:
        task_id = queue.popleft()
        for other in waits.get(task_id, ()):
            if other == start:
                way = [start]
                while task_id != start:
                    way.append(task_id)
                    task_id = came[task_id]
                return [start, *reversed(way)]
            if other not in came:
                came[other] = task_id
                queue.append(other)
    return None


def blocks_all_of(todo: Todo, blocks: Steps) -> dict[str, list[str]]:
    """Every card that waits for a card, over every step. Nothing waits for one that is done."""
    return {
        card.id: chain(card.id, blocks) if card.mark != DONE else [] for card in todo.cards.values()
    }


def _cycles(waits: Steps, blocks: Steps) -> list[list[str]]:
    """One shortest cycle of each group of tasks that all depend on each other.

    Not every cycle: a few dozen tasks can form more of them than any search gets through.
    """
    found: list[list[str]] = []
    seen: set[str] = set()
    for start in waits:
        if start in seen:
            continue
        group = {start, *chain(start, waits)} & {start, *chain(start, blocks)}
        seen |= group
        rounds = [way for i in waits if i in group and (way := way_round(i, waits))]
        if rounds:
            found.append(min(rounds, key=len))
    return found


def _unknown(todo: Todo) -> list[str]:
    """Dependencies on an id no note of the vault has."""
    return [
        f"unknown_dependency: {card.id} -> {task_id}"
        for card in todo.cards.values()
        for task_id in dict.fromkeys(card.depends)
        if task_id in todo.cards.lost
    ]


def list_tasks(
    *,
    root: Path,
    column: str | None = None,
    section: str | None = None,
    archive: bool = False,
    kind: str | None = None,
    priority: str | None = None,
    ranked: bool = False,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """`board list`. The filters choose the rows; counts, ranks and chains are of the whole todo."""
    paths = board_paths(root.name)
    if paths is None:
        return {"ok": False, "error": NO_BOARD}
    mark = None if column is None else mark_of(column)
    if column is not None and mark is None:
        return {"ok": False, "error": no_column(column)}
    if kind is not None:
        (kind,) = own_types([kind], paths.types)
    refused = refusal(kind, priority, paths.types)
    if refused is not None:
        return {"ok": False, "error": refused}
    state = look(paths, all_views(orders_dir=state_dir(root)), root=root, runner=runner)
    todo = read_note("todo", paths.todo, paths, state.ids)
    try:
        cards = list(todo.cards.values()) if section is None else todo.inside(section)
    except TodoError as exc:
        return {"ok": False, "error": str(exc)}
    archived = read_note("archive", paths.archive, paths).cards.values() if archive else ()

    state.todo, state.doubled = todo, state.ids.doubled(todo)
    waits = waits_of(todo)
    blocks = blocks_of(waits)
    blocks_all = blocks_all_of(todo, blocks)
    traits, unclear = read_traits(todo, paths)
    ranks = read_ranks(todo, traits, blocks_all)
    if ranked:
        cards.sort(key=lambda card: order_key(ranks[card.id], traits[card.id], paths.types))
    counts = dict.fromkeys(map(title, COLUMNS.values()), 0)
    for card in todo.cards.values():
        counts[title(card.mark)] = counts.get(title(card.mark), 0) + 1
    tasks = [
        {
            "id": card.id,
            "title": card.title,
            "column": title(card.mark),
            "section": todo.heading(card),
            "type": traits[card.id].type,
            "priority": traits[card.id].priority,
            "priority_effective": ranks[card.id].priority,
            "areas": list(traits[card.id].areas),
            "waits_for": [i for i in waits[card.id] if i != card.id],
            "waits_for_all": chain(card.id, waits),
            "blocks_all": blocks_all[card.id],
            **(
                {"run_unknown": True}
                if state.runs.is_unknown(card.id)
                else {"run": run_json(state.runs.by_task.get(card.id))}
            ),
        }
        for card in cards
        if mark in (None, card.mark)
        and kind in (None, traits[card.id].type)
        and priority in (None, traits[card.id].priority)
    ]
    answer: dict[str, Any] = {"ok": True, "counts": counts, "tasks": tasks}
    if archive:
        answer["archived"] = [
            {"id": card.id, "title": card.title, "done": card.completion} for card in archived
        ]
    cycles = [f"dependency_cycle: {' -> '.join(way)}" for way in _cycles(waits, blocks)]
    warnings = told([*cycles, *all_warnings(state, None), *_unknown(todo), *unclear])
    return {**answer, **({"warnings": warnings} if warnings else {})}
