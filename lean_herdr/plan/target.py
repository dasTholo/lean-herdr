"""The target of a run: the branch it starts from and is merged into.

It comes from the branch tags of the cards the spec names, `[land.<repo>] work` without one. The
run's first order records it, and from then on the log alone counts: agents never read the todo.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.adapters.bus import canonical_root
from lean_herdr.board.config import board_paths
from lean_herdr.board.todo import Todo
from lean_herdr.board.vaultfs import VaultError
from lean_herdr.orders.orderlog import read_events, state_dir, task_ids
from lean_herdr.orders.orders import PLAN_SLUG_RE, Order, counted, fold
from lean_herdr.plan.landcfg import LandSettings, land_settings
from lean_herdr.plan.plan import (
    PlanError,
    object_at,
    plan_branch,
    read_at,
    run_git,
    show,
    spec_tasks,
)

#: The branch tags of every card, by its id.
Tags = Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class Target:
    """The branch a run is merged into, and where to look for the run and for its spec."""

    branch: str
    #: The run is merged once one of these carries its plan.
    merged_in: tuple[str, ...]
    #: Where its spec is searched, in this order.
    spec_in: tuple[str, ...]


def of_run(orders: Iterable[Order], cfg: LandSettings) -> Target:
    """What the orders say that count, `orders` oldest first.

    A run from before the target was recorded counts as merged in `work` and in `main` alike.
    """
    branch = next((order.target for order in counted(orders) if order.target), None)
    if branch is None:
        both = tuple(dict.fromkeys((cfg.work, cfg.main)))
        return Target(cfg.work, both, both)
    return Target(branch, (branch,), tuple(dict.fromkeys((branch, cfg.work))))


def read_spec(
    root: Path,
    spec: str,
    refs: Iterable[str],
    *,
    runner: Any,
    read: Callable[..., str | None] = show,
) -> str | None:
    """The spec out of the first of these branches that carries it. `read_at` as `read`: a
    PlanError when git fails, and not the next branch."""
    return next(
        (text for ref in refs if (text := read(root, ref, spec, runner=runner)) is not None), None
    )


def tagged(tasks: Iterable[str], tags: Tags, work: str) -> list[str]:
    """Every branch the cards of these tasks name, a card without a branch tag naming `work`."""
    known = (tags[task] or (work,) for task in tasks if task in tags)
    return sorted({branch for names in known for branch in names})


def _tags(repo: str) -> Tags:
    paths = board_paths(repo)
    if paths is None:
        return {}
    return Todo(paths.todo.read_text(encoding="utf-8")).branch_tags(paths.branch_tag)


def resolve(root: Path, spec: str, *, runner: Any = subprocess.run) -> str:
    """The target of a run that has no order yet. PlanError when it must not start.

    The target of a feature's own branch is not known before its spec is read, and the spec may
    stand on that branch alone: after `work` every branch a tag names is asked for it.
    """
    work = land_settings(root.name).work
    try:
        tags = _tags(root.name)
    except (VaultError, OSError, UnicodeError) as exc:
        # The name of the error alone: a decoding error would quote the note.
        raise PlanError(f"todo_unreadable: {type(exc).__name__}") from exc
    refs = dict.fromkeys([work, *sorted({name for names in tags.values() for name in names})])
    text = read_spec(root, spec, refs, runner=runner, read=read_at)
    if text is None:
        raise PlanError(f"no_spec: no {spec} on {' or '.join(refs)}")
    found = tagged(spec_tasks(text), tags, work) or [work]
    if len(found) > 1:
        raise PlanError(f"branch_conflict: the cards of {spec} name {', '.join(found)}")
    (branch,) = found
    there = branch == LandSettings.main or object_at(root, f"refs/heads/{branch}", runner=runner)
    if not there:
        raise PlanError(f"no_target_branch: there is no branch {branch}; lean-herdr makes none")
    return branch


def plan_orders(slug: str, *, orders_dir: str | Path) -> list[Order]:
    """This plan's orders, oldest first -- `task_ids` lists the log newest first."""
    folded = (
        fold(read_events(task_id, orders=orders_dir))
        for task_id in reversed(task_ids(orders=orders_dir))
    )
    return [order for order in folded if order.plan == slug]


def recorded(
    root: Path, orders: Sequence[Order], spec: str | None, *, runner: Any = subprocess.run
) -> str | None:
    """The target to write into a run's next order. None: the run is older than this record.

    A run whose orders were all canceled before their start has none yet, like a new one.
    A spec outside the repository is a PlanError: git would only fail on its name.
    """
    if spec and not (root / spec).resolve().is_relative_to(root.resolve()):
        raise PlanError(f"spec_outside: {spec} lies outside the repository")
    mine = counted(orders)
    if mine:
        return next((order.target for order in mine if order.target), None)
    return resolve(root, spec, runner=runner) if spec else land_settings(root.name).work


def for_worktree(
    root: Path, worktree: str | None, spec: str | None, *, runner: Any = subprocess.run
) -> tuple[str, str]:
    """`(target, base)` for a worker's branch; `base` is what git starts a new branch from.

    A run starts from its target. The branch of a single order starts from what the main checkout
    stands on, as ever: it carries the role prompts.
    """
    cfg = land_settings(root.name)
    slug = (worktree or "").removeprefix(plan_branch(""))
    if not worktree or slug == worktree:
        return cfg.work, "@"
    orders = counted(plan_orders(slug, orders_dir=state_dir(root)))
    if not orders and not spec:
        raise PlanError(f"usage_error: the first worker of {worktree} needs --spec")
    branch = recorded(root, orders, spec, runner=runner) or cfg.work
    return branch, branch


def of_checkout(cwd: Path, *, runner: Any = subprocess.run) -> str | None:
    """The branch the change in this checkout goes to: its run's target, else the work branch.

    None: the repository has no such branch, so nobody named one.
    """
    root = canonical_root(cwd)
    cfg = land_settings(root.name)
    here = run_git(cwd, "branch", "--show-current", runner=runner)
    branch = here.stdout.strip() if here else ""
    slug = branch.removeprefix(plan_branch(""))
    of_a_run = PLAN_SLUG_RE.fullmatch(slug) and slug != branch
    orders = plan_orders(slug, orders_dir=state_dir(root)) if of_a_run else []
    target = of_run(orders, cfg).branch
    known = object_at(root, f"refs/heads/{target}", runner=runner)
    return target if known else None


def place(order: Order, cwd: Path, *, runner: Any = subprocess.run) -> str:
    """One line for the worker: where it works, on what, and where that goes. Empty: unknown."""
    if order.target is None:
        return ""
    here = run_git(cwd, "branch", "--show-current", runner=runner)
    branch = plan_branch(order.plan) if order.plan else (here.stdout.strip() if here else "")
    listed = run_git(cwd, "worktree", "list", "--porcelain", runner=runner)
    path = ""
    for line in listed.stdout.splitlines() if listed else ():
        if line.startswith("worktree "):
            path = line.removeprefix("worktree ")
        elif branch and line == f"branch refs/heads/{branch}":
            return (
                f"branch: {branch}, target: {order.target}, worktree: {path}\n"
                f"`wt step diff {order.target}` shows what the branch changes"
            )
    return f"target: {order.target}"
