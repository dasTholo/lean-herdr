"""The seven columns, what each asks of a card, and how a card moves (spec 3 and 5.2).

Pure: a todo, the memory of the last pass and the runs in, the changes out. No file, no git.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from lean_herdr.board.blockers import blocker_list, note
from lean_herdr.board.texts import texts
from lean_herdr.board.todo import TAG, Card, Cards, Todo

OPEN, READY, WORKING, PREPUSH, ACCEPTANCE, DONE, DROPPED = " ", ">", "/", "p", "a", "x", "-"

#: Every column's name in the code and in `de.toml`, in the board's order.
COLUMNS = {
    "open": OPEN,
    "ready": READY,
    "working": WORKING,
    "prepush": PREPUSH,
    "acceptance": ACCEPTANCE,
    "done": DONE,
    "dropped": DROPPED,
}

#: Tasks with this prefix are the human's decisions: lean-herdr never moves them.
DECISION = "ent-"


@dataclass(frozen=True)
class Run:
    """What a plan run says about its cards. `target` is the column that fits its state."""

    slug: str
    target: str
    #: Where it stands, in words, and what is wrong with it or asked by it, if anything.
    phase: str
    question: str | None = None
    trouble: str | None = None
    #: `origin/<main>` is known here. Without it the merge is all lean-herdr can see.
    remote: bool = True
    #: The branch it is merged into.
    into: str = ""


@dataclass(frozen=True)
class Change:
    """One line of the history."""

    task: str
    old: str | None
    new: str
    trigger: str
    reason: str


def title(mark: str) -> str:
    """A column as the human reads it; an unknown mark as it stands."""
    names = texts()["columns"]
    return next((names[key] for key, value in COLUMNS.items() if value == mark), f"[{mark}]")


def mark_of(name: str) -> str | None:
    """The mark of a column named by its title or by its name in the code."""
    wanted = " ".join(name.split()).casefold()
    names = texts()["columns"]
    return next(
        (mark for key, mark in COLUMNS.items() if wanted in (key, names[key].casefold())), None
    )


def waiting(card: Card, cards: Cards) -> list[str]:
    """The dependencies of this card that are not settled, each once.

    One is settled when it stands on done, in this todo or in another one of the vault, or when no
    todo has it as a task but an archive has its id. An id that is in no note at all is not, nor
    is one this todo lacks while another todo cannot be read, unless the board's own archive has it.
    """
    open_ones = cards.unsettled | cards.lost | cards.unclear
    return [d for d in dict.fromkeys(card.depends) if d in open_ones]


def _blockers(card: Card, cards: Cards) -> list[tuple[str, str]]:
    """What the card waits for, each with its column."""
    words = texts()["waits"]

    def column(task_id: str) -> str:
        if task_id in cards.open_marks:
            return title(cards.open_marks[task_id])
        return words["unclear" if task_id in cards.unclear else "missing"]

    return [(d, column(d)) for d in waiting(card, cards)]


def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
    """What the column behind `mark` still asks of this card -- None when it may stand there.

    A task without a run may go to `working` and `done` by hand.
    """
    words = texts()["missing"]
    if mark not in COLUMNS.values():
        return words["mark"]
    if mark == READY:
        open_ones = _blockers(card, cards)
        lacks = [] if card.done_when else [words["done_when"]]
        lacks += [words["depends"].format(ids=blocker_list(open_ones))] if open_ones else []
        return ", ".join(lacks) or None
    if mark == DROPPED:
        return None if card.dropped else words["dropped"]
    if run is None:
        return words["run"] if mark in (PREPUSH, ACCEPTANCE) else None
    if mark == PREPUSH and run.target != PREPUSH:
        return words["prepush"].format(run=run.slug, phase=run.phase)
    if mark in (ACCEPTANCE, DONE) and run.target not in (ACCEPTANCE, DONE):
        return words["merged"].format(run=run.slug)
    if mark == ACCEPTANCE and run.target == DONE and not card.by_hand:
        return words["is_pushed"].format(run=run.slug)
    if mark == DONE and run.target == ACCEPTANCE and run.remote:
        return words["pushed"].format(run=run.slug)
    return None


def _follow(mark: str, before: list[str] | None, run: Run, *, by_hand: bool) -> tuple[str, ...]:
    """The columns a card goes through because its run moved on.

    Only a card in acceptance goes to done: whoever pulled it back keeps it open. A run merged
    and pushed between two passes takes the card along if it still stands where the run had
    put it -- nobody pulled that one back. `by_hand` cards end in acceptance: from there
    the human moves them.
    """
    if mark in (DONE, DROPPED):
        return ()
    if run.target != DONE:
        return () if mark == run.target else (run.target,)
    if mark == ACCEPTANCE:
        return () if by_hand else (DONE,)
    untouched = before is not None and before == [run.slug, mark] and mark in (WORKING, PREPUSH)
    if not untouched:
        return ()
    return (ACCEPTANCE,) if by_hand else (ACCEPTANCE, DONE)


def move(todo: Todo, task_id: str, mark: str, *, today: str) -> None:
    """Set the mark. The date of completion comes with done, unless the task has one, and
    goes with it."""
    left = todo.cards[task_id].mark
    todo.set_mark(task_id, mark)
    if mark == DONE:
        todo.set_field(task_id, "completion", today)
    elif left == DONE:
        todo.drop_field(task_id, "completion")


def entry_of(mark: str | None) -> dict[str, Any]:
    """What the memory keeps of a card: its column, its run's last state, the lines we wrote
    below it, and the column it was sent back from. No column: nobody has judged it yet.

    `back` is a list of that column and the reason once the reason was settled in the very pass that
    sent the card back: the line then stays until the card moves again.
    """
    return {"mark": mark, "run": None, "lines": [], "back": None}


def _by_hand(
    todo: Todo, card: Card, entry: dict[str, Any], run: Run | None, *, today: str
) -> list[Change]:
    """Rule 1: somebody moved the card. It stays, or it comes back with the reason."""
    trigger, before = texts()["trigger"], entry["mark"]
    lack = missing(card, card.mark, todo.cards, run)
    moved = Change(card.id, before, card.mark, trigger["hand"], "")
    if lack is None:
        entry.update(mark=card.mark, back=None)
        return [moved]
    # The Tasks plugin dates a card dragged to done: the move is undone, date and all.
    move(todo, card.id, before, today=today)
    entry["back"] = card.mark
    return [moved, Change(card.id, card.mark, before, trigger["self"], lack)]


def _double(others: Sequence[str]) -> str:
    return texts()["trouble"]["double"].format(notes=", ".join(others))


def _retell(
    todo: Todo, memory: dict[str, dict[str, Any]], task_id: str, others: Sequence[str]
) -> None:
    """A card whose run gave no answer keeps its lines. Only the word on its doubled id is
    brought up to date: it says nothing about the run (spec 5.5)."""
    words = texts()
    head = words["line"]["trouble"].format(text="")
    marker = words["trouble"]["double"].format(notes="")
    old = memory[task_id]["lines"] if task_id in memory else []
    lines = [line for line in old if not line.startswith(head)]
    said = next((line.removeprefix(head) for line in old if line.startswith(head)), "")
    # The run's own trouble stays: it stands before the word on the id.
    said = "" if said.startswith(marker) else said.rsplit(f"; {marker}", 1)[0]
    troubles = [said] if said else []
    if others:
        troubles.append(_double(others))
    if troubles:
        back = words["line"]["back"].partition("{")[0]
        at = next((n for n, line in enumerate(lines) if line.startswith(back)), len(lines))
        lines.insert(at, words["line"]["trouble"].format(text="; ".join(troubles)))
    if lines != old:
        todo.put_lines(task_id, old, lines)
        memory.setdefault(task_id, entry_of(None))["lines"] = lines


def _lines(
    todo: Todo,
    card: Card,
    entry: dict[str, Any],
    run: Run | None,
    others: Sequence[str],
    sent_for: str | None,
) -> list[str]:
    """What we have to say below the card, at most these four lines (spec 5.3).

    `sent_for`: why this very pass sent the card back, None when it did not.
    """
    words, lines = texts()["line"], []
    # One line of trouble for both kinds of it.
    troubles = [] if run is None or run.trouble is None else [run.trouble]
    if others:
        troubles.append(_double(others))
    if run is not None:
        lines.append(words["run"].format(run=run.slug, phase=run.phase))
        if run.question is not None:
            lines.append(words["question"].format(text=run.question))
    if troubles:
        lines.append(words["trouble"].format(text="; ".join(troubles)))
    if entry["back"] is None:
        return lines
    if isinstance(entry["back"], str):
        lack = missing(card, entry["back"], todo.cards, run)
        if lack is None and sent_for:
            entry["back"] = [entry["back"], sent_for]
        elif lack is None:
            entry["back"] = None
    else:
        lack = None
    if entry["back"] is not None:
        why = lack or entry["back"][1]
        lines.append(words["back"].format(column=title(entry["mark"]), missing=why))
    return lines


def _moves(
    todo: Todo, card: Card, entry: dict[str, Any], run: Run | None, *, today: str
) -> list[Change]:
    """The rules of spec 5.2 in their order, for one card."""
    changes: list[Change] = []
    state = None if run is None else [run.slug, run.target]
    if entry["mark"] is None:
        # Taken over as it stands. An open run is news all the same, or a task written right
        # before its run's first order would never leave its column.
        entry["mark"] = card.mark
        if run is not None and run.target in (ACCEPTANCE, DONE):
            entry["run"] = state
    elif card.mark != entry["mark"]:
        changes += _by_hand(todo, card, entry, run, today=today)
    # A run that cannot be found this time keeps its last state: found again, it is no news.
    if run is not None and state != entry["run"]:
        for mark in _follow(entry["mark"], entry["run"], run, by_hand=card.by_hand):
            reason = texts()["reason"]["run"].format(run=run.slug, phase=run.phase)
            changes.append(Change(card.id, entry["mark"], mark, texts()["trigger"]["self"], reason))
            move(todo, card.id, mark, today=today)
            entry.update(mark=mark, back=None)
        entry["run"] = state
    return changes


def settle(
    todo: Todo,
    memory: dict[str, dict[str, Any]],
    runs: Mapping[str, Run],
    *,
    unknown: Collection[str] = (),
    doubled: Mapping[str, Sequence[str]] | None = None,
    half_moved: Collection[str] = (),
    tag: str = TAG,
    today: str,
) -> list[Change]:
    """One pass over every card: `todo` and `memory` are brought up to date in place.

    First every move, then the words: what a card says about another one is true only then.

    `runs` maps a task to its newest run. `unknown` are tasks whose run could not be read:
    they keep their column and their lines until it can. `doubled` are tasks whose id another
    task carries too, with the notes it stands in: nobody can tell which one a run or a move
    means, so they stay where they are, and what happened meanwhile is judged afterwards.
    `half_moved` are tasks on their way into the archive: not a character of theirs changes.
    `tag` is the board's own: every card carries it.
    """
    changes: list[Change] = []
    for task_id in list(todo.cards):
        if task_id in half_moved:
            continue
        todo.tag(task_id, tag)
        if task_id.startswith(DECISION) or task_id in unknown or task_id in (doubled or {}):
            continue
        entry = memory.setdefault(task_id, entry_of(None))
        changes += _moves(todo, todo.cards[task_id], entry, runs.get(task_id), today=today)
    tell(todo, memory, runs, changes, unknown=unknown, doubled=doubled, half_moved=half_moved)
    return changes


def tell(
    todo: Todo,
    memory: dict[str, dict[str, Any]],
    runs: Mapping[str, Run],
    changes: Iterable[Change],
    *,
    unknown: Collection[str] = (),
    doubled: Mapping[str, Sequence[str]] | None = None,
    half_moved: Collection[str] = (),
) -> None:
    """Bring what lean-herdr says on and below every card up to date. Moves nothing.

    The arguments are those of `settle`, which ends with this, and the `changes` of this pass. A
    command that moves a card afterwards calls it again.
    """
    # Of a card still marked as sent back, the last change is the one that sent it.
    sent = {change.task: change.reason for change in changes}
    for task_id in list(todo.cards):
        if task_id in half_moved:
            continue
        decision = task_id.startswith(DECISION)
        others = (doubled or {}).get(task_id, ())
        if task_id in unknown and not decision:
            _retell(todo, memory, task_id, others)
        else:
            run = None if decision else runs.get(task_id)
            entry = memory.setdefault(task_id, entry_of(None))
            card = todo.cards[task_id]
            lines = _lines(todo, card, entry, run, others, sent.get(task_id))
            todo.put_lines(task_id, entry["lines"], lines)
            entry["lines"] = lines
            if decision and not lines:
                del memory[task_id]
        if not others:
            card = todo.cards[task_id]
            blockers = [] if card.mark in (DONE, DROPPED) else _blockers(card, todo.cards)
            todo.set_note(task_id, note(blockers, len(set(card.depends))))
