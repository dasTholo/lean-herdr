"""`lean-herdr board next`: which released card a run takes next, and what may go along with it.

Reads alone, so it takes no lock. `board take` judges by the same `Desk`, under the lock. To start,
a card needs less than the note behind its title says: a dependency that is merged into the card's
own target is solved, unless the human accepts it by hand.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent
from typing import Any

from lean_herdr.board import memory
from lean_herdr.board.board import NO_BOARD, Pass, all_warnings, doubled_id, look, no_card, told
from lean_herdr.board.columns import (
    ACCEPTANCE,
    DECISION,
    DONE,
    DROPPED,
    OPEN,
    PREPUSH,
    READY,
    WORKING,
    Run,
    column_of,
    title,
    waiting,
)
from lean_herdr.board.config import BoardPaths, board_paths
from lean_herdr.board.listing import blocks_all_of, blocks_of, chain, read_note, waits_of, way_round
from lean_herdr.board.overview import OrderView, all_views
from lean_herdr.board.ranking import order_key, read_ranks, read_traits
from lean_herdr.board.runs import Budget
from lean_herdr.board.texts import texts
from lean_herdr.orders.orderlog import state_dir
from lean_herdr.orders.orders import TAKE, counted
from lean_herdr.plan.landcfg import LandSettings
from lean_herdr.plan.plan import git_failed, object_at, read_at, run_git, spec_status, spec_tasks

SPECS_DIR = "docs/specs"
#: How many cards go along with the first one when no spec says which belong together.
COMPANIONS_MAX = 2
#: How long the search for specs and branches may wait for git. `take` holds the vault's lock
#: meanwhile, after the runs have had their own share of it.
SPECS_TIMEOUT_S = 2.0


@dataclass(frozen=True)
class Spec:
    path: str
    tasks: tuple[str, ...]


@dataclass(frozen=True)
class Bundle:
    """The cards one run takes, the leading one first."""

    cards: tuple[str, ...]
    target: str
    spec: str | None


class Desk:
    """One look at the board, and what a run may take from it.

    A refusal is a code and the card it is about: `waits_for: b-2 waits for b-1 (…)`.
    """

    def __init__(
        self, paths: BoardPaths, views: list[OrderView], *, root: Path, home: Path, runner: Any
    ) -> None:
        self.root = root
        self.state: Pass = look(paths, views, root=root, runner=runner)
        self.todo = self.state.todo = read_note("todo", paths.todo, paths, self.state.ids)
        self.state.doubled = self.state.ids.doubled(self.todo)
        self.cards = self.todo.cards
        self._memory = memory.load(home)
        #: git for this one look: all its calls share their time.
        self.git = Budget(runner, SPECS_TIMEOUT_S, time.monotonic)
        #: The runs whose cards `board take` recorded.
        self._taken = {v.order.plan for v in views if v.order.step == TAKE and counted([v.order])}

        self.traits, self._unclear = read_traits(self.todo, paths)
        blocks_all = blocks_all_of(self.todo, blocks_of(waits_of(self.todo)))
        self.ranks = read_ranks(self.todo, self.traits, blocks_all)
        #: The released cards, the most important one first.
        self.ready = sorted(
            (card.id for card in self.cards.values() if card.mark == READY),
            key=lambda i: order_key(self.ranks[i], self.traits[i], paths.types),
        )
        self._tags = self.todo.branch_tags(paths.branch_tag)
        named = {name for i in self.ready for name in self._tags[i]}
        self._branches = [
            branch
            for branch in dict.fromkeys([self.state.work, *sorted(named)])
            if object_at(root, f"refs/heads/{branch}", runner=self.git)
        ]
        self._specs = self._read_specs()
        #: What keeps each card from starting. One that is merged or dropped waits for nothing.
        self.waits = {
            card.id: [d for d in waiting(card, self.cards) if not self._merged(d, card.id)]
            if card.mark in (OPEN, READY, WORKING, PREPUSH)
            else []
            for card in self.cards.values()
        }

    # -- what the repository says --------------------------------------------------

    def _read_specs(self) -> dict[str, list[Spec]]:
        """The approved specs that name a released card, by card. Of a spec on several branches the
        first one counts, as when the run's target is resolved."""
        found: dict[str, list[Spec]] = {}
        seen: set[str] = set()
        ids = [word for task_id in self.ready for word in ("-e", task_id)]
        for ref in self._branches if ids else ():
            tree = f"refs/heads/{ref}"
            asked = ("grep", "-l", "-z", "-F", "-w", *ids, tree, "--", SPECS_DIR)
            proc = run_git(self.root, *asked, runner=self.git)
            if proc is None or proc.returncode not in (0, 1):
                raise git_failed(f"cannot search {SPECS_DIR} on {ref}", proc)
            for name in filter(None, proc.stdout.split("\0")):
                path = name.removeprefix(f"{tree}:")
                if path in seen:
                    continue
                seen.add(path)
                text = read_at(self.root, tree, path, runner=self.git) or ""
                if spec_status(text).casefold() != texts()["spec"]["approved"].casefold():
                    continue
                spec = Spec(path, spec_tasks(text))
                for task_id in spec.tasks:
                    found.setdefault(task_id, []).append(spec)
        return found

    def target(self, task_id: str) -> str | None:
        """The branch the card names. None: it names several."""
        names = self._tags.get(task_id) or (self.state.work,)
        return names[0] if len(names) == 1 else None

    def spec(self, task_id: str) -> str | None:
        """The one approved spec that names the card."""
        found = self._specs.get(task_id, ())
        return found[0].path if len(found) == 1 else None

    def _merged(self, task_id: str, waiter: str) -> bool:
        """Whether a dependency counts as solved for the start of `waiter` (spec 8 A)."""
        card, run = self.cards.get(task_id), self.state.runs.by_task.get(task_id)
        return (
            card is not None
            and card.mark == ACCEPTANCE
            and not card.by_hand
            and task_id not in self.state.doubled
            and run is not None
            and run.target in (ACCEPTANCE, DONE)
            and run.into == self.target(waiter)
        )

    # -- the runs there are ----------------------------------------------------------

    def open_runs(self) -> dict[str, Run]:
        """Every run that is not merged yet, by its slug."""
        runs = self.state.runs.by_task.values()
        return {run.slug: run for run in runs if run.target in (WORKING, PREPUSH)}

    def running(self) -> list[dict[str, Any]]:
        return [
            {
                "slug": slug,
                "phase": run.phase,
                "question": run.question,
                "trouble": run.trouble,
                "target": run.into,
                "tasks": list(self.state.runs.tasks[slug]),
                "taken": slug in self._taken,
            }
            for slug, run in self.open_runs().items()
        ]

    def held(self) -> str | None:
        """Why no run may begin now, whatever the cards say.

        A run that took its cards goes on first. It holds nobody up while it waits for the human,
        nor once the human has pulled every card of it back.
        """
        if self.state.damaged:
            # Any of them may have taken a card.
            return f"order_damaged: {', '.join(self.state.damaged)}"
        unread = [text for slug, text in self.state.runs.unread.items() if slug in self._taken]
        if unread:
            return unread[0]
        for slug, run in self.open_runs().items():
            halted = run.question is not None or run.trouble is not None
            tasks = self.state.runs.tasks[slug]
            marks = {self.cards[i].mark for i in tasks if i in self.cards}
            if slug in self._taken and not halted and marks - {OPEN, DROPPED}:
                return f"run_open: {slug}: {run.phase}"
        return None

    # -- one card ----------------------------------------------------------------------

    def _unfit(self, task_id: str) -> str | None:
        """Why no run may take this card, whatever goes along with it."""
        state, card = self.state, self.cards.get(task_id)
        if task_id.startswith(DECISION):
            return f"decision: {task_id} is the human's"
        if card is None:
            return no_card(self.todo, task_id) or f"unknown_task: {task_id}"
        if task_id in state.doubled:
            return doubled_id(state, task_id)
        if card.mark != READY:
            return f"not_ready: {task_id} ({title(card.mark)})"
        if state.runs.is_unknown(task_id):
            return f"run_unknown: {task_id}"
        run = state.runs.by_task.get(task_id)
        if run is not None and run.target in (WORKING, PREPUSH):
            return f"run_open: {task_id}: {run.slug}"
        if not card.done_when:
            return f"no_done_when: {task_id}"
        branch = self.target(task_id)
        if branch is None:
            return f"branch_conflict: {task_id} names {', '.join(self._tags[task_id])}"
        if branch not in self._branches and branch != LandSettings.main:
            return f"no_target_branch: {task_id} names {branch}"
        specs = self._specs.get(task_id, ())
        if len(specs) > 1:
            return f"spec_unclear: {task_id}: {', '.join(spec.path for spec in specs)}"
        return None

    def _waits(self, task_id: str, along: Collection[str]) -> str | None:
        """What the card waits for that is not in the same run. First of all what no run solves:
        a circle, and a card that is not released."""
        circle = way_round(task_id, self.waits)
        if circle is not None:
            return f"dependency_cycle: {' -> '.join(circle)}"
        direct = [i for i in self.waits[task_id] if i not in along]
        if not direct:
            return None
        every = dict.fromkeys(i for one in direct for i in (one, *chain(one, self.waits)))
        on_its_way = (READY, WORKING, PREPUSH, ACCEPTANCE)
        stuck = [i for i in every if self.cards.open_marks.get(i) not in on_its_way]
        names = ", ".join(f"{i} ({column_of(i, self.cards)})" for i in stuck or direct)
        return f"{'not_released' if stuck else 'waits_for'}: {task_id} waits for {names}"

    def _kin(self, first: str, other: str) -> str | None:
        """How a card belongs to the first one of a run. None: it does not."""
        if first in self.cards[other].depends:
            return "successor"
        if other in self.cards[first].depends:
            return "predecessor"
        both = [area for area in self.traits[first].areas if area in self.traits[other].areas]
        return f"area: {', '.join(both)}" if both else None

    # -- the cards of a run ------------------------------------------------------------

    def _of_spec(self, first: str, spec: Spec, others: Sequence[str]) -> list[str] | str:
        """Every card of the spec that no run has merged yet."""
        for task_id in others:
            if task_id not in spec.tasks:
                return f"not_in_spec: {task_id} is not in {spec.path}"
        left = []
        for task_id in spec.tasks:
            card = self.cards.get(task_id)
            over = self.state.ids.in_archive(task_id) if card is None else False
            if not over and (card is None or card.mark not in (ACCEPTANCE, DONE)):
                left.append(task_id)
        return [first, *(task_id for task_id in left if task_id != first)]

    def _chosen(self, first: str, others: Sequence[str]) -> list[str] | str:
        """The first card with those the caller names, as far as they belong to it."""
        if len(others) > COMPANIONS_MAX:
            return f"too_many: {len(others)} cards go along, {COMPANIONS_MAX} may"
        for task_id in others:
            why = self._unfit(task_id)
            if why is not None:
                return why
            path = self.spec(task_id)
            if path is not None:
                return f"has_spec: {task_id} runs with {path}"
            if self._kin(first, task_id) is None:
                return f"not_a_companion: {task_id} is no neighbour of {first} and in no area of it"
        return [first, *others]

    def bundle(self, first: str, others: Sequence[str] = ()) -> Bundle | str:
        """What a run led by `first` takes, or why it cannot begin. `others`: what the caller wants
        to go along. With a spec its cards go along, and none else."""
        why = self._unfit(first)
        if why is not None:
            return why
        others = [i for i in dict.fromkeys(others) if i != first]
        specs = self._specs.get(first, ())
        found = self._of_spec(first, specs[0], others) if specs else self._chosen(first, others)
        if isinstance(found, str):
            return found
        target = self.target(first) or ""
        for task_id in found:
            why = self._unfit(task_id)
            if why is None and self.target(task_id) != target:
                why = f"branch_conflict: {first} names {target}, {task_id} {self.target(task_id)}"
            why = why or self._waits(task_id, found)
            if why is not None:
                return why
        return Bundle(tuple(found), target, specs[0].path if specs else None)

    def companions(self, first: str) -> list[dict[str, Any]]:
        """Every card that may go along with `first`, which has no spec. `needs`: the other one it
        waits for, so it goes along only together with that one."""
        kin = {
            i: why
            for i in self.ready
            if i != first
            and self._unfit(i) is None
            and self.spec(i) is None
            and self.target(i) == self.target(first)
            and way_round(i, self.waits) is None
            and (why := self._kin(first, i))
        }
        needs = {i: [d for d in chain(i, self.waits) if d != first] for i in kin}
        return [
            {**self.card(i), "why": why, "needs": needs[i]}
            for i, why in kin.items()
            if len(needs[i]) < COMPANIONS_MAX and all(d in kin for d in needs[i])
        ]

    def card(self, task_id: str) -> dict[str, str]:
        """The card's own words: what lean-herdr wrote below it is not among them."""
        entry = self._memory.get(task_id)
        ours = {f"- {line}" for line in entry["lines"]} if entry is not None else set()
        below = [line for line in self.todo.block(task_id)[1:] if line.strip() not in ours]
        text = dedent("\n".join(below)).strip("\n")
        return {"id": task_id, "title": self.cards[task_id].title, "text": text}

    def warnings(self) -> list[str]:
        return told([*all_warnings(self.state, None), *self._unclear])


def next_card(*, root: Path, runner: Any = subprocess.run) -> dict[str, Any]:
    """`board next`. Writes nothing."""
    paths = board_paths(root.name)
    if paths is None:
        return {"ok": False, "error": NO_BOARD}
    orders_dir = state_dir(root)
    views = all_views(orders_dir=orders_dir)
    desk = Desk(paths, views, root=root, home=orders_dir.parent, runner=runner)
    found: Bundle | None = None
    skipped = []
    for task_id in desk.ready:
        bundle = desk.bundle(task_id)
        if isinstance(bundle, str):
            named = desk.cards[task_id].title
            skipped.append({"id": task_id, "title": named, "reason": bundle})
        elif found is None:
            found = bundle
    held = desk.held()
    answer: dict[str, Any] = {"ok": True, "next": None}
    if held is not None:
        answer["held"] = held
    elif found is not None:
        answer["next"] = _told(desk, found)
    answer |= {"running": desk.running(), "skipped": skipped}
    warnings = desk.warnings()
    return {**answer, **({"warnings": warnings} if warnings else {})}


def _told(desk: Desk, bundle: Bundle) -> dict[str, Any]:
    first, *others = bundle.cards
    traits = desk.traits[first]
    return {
        **desk.card(first),
        "section": desk.todo.heading(desk.cards[first]),
        "type": traits.type,
        "priority": traits.priority,
        "priority_effective": desk.ranks[first].priority,
        "areas": list(traits.areas),
        "target": bundle.target,
        "spec": bundle.spec,
        # With a spec nobody chooses: its cards run together.
        "with": [desk.card(task_id) for task_id in others],
        "companions": desk.companions(first) if bundle.spec is None else [],
    }
