"""The plan runs behind the cards: which tasks a run works on, and which column fits it.

A run names its tasks in the frontmatter of its spec, read from its target or from `work`, and in
the order that took its cards. Its state is what `plan next` answers, plus whether `origin/<main>`
carries the plan. No network.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lean_herdr.board.columns import ACCEPTANCE, DONE, PREPUSH, WORKING, Run
from lean_herdr.board.overview import OrderView
from lean_herdr.board.texts import clean, texts
from lean_herdr.orders.orders import LAND, PLAN_SLUG_RE, TAKE, counted
from lean_herdr.plan.landcfg import land_settings
from lean_herdr.plan.plan import plan_path, run_git, show, spec_tasks
from lean_herdr.plan.plancmd import next_answer
from lean_herdr.plan.target import of_run, read_spec

#: How long reading the runs may wait for git and lean-md, all calls of one pass together.
RUNS_TIMEOUT_S = 4.0


@dataclass
class Runs:
    """Every task's newest run, and what could not be read."""

    by_task: dict[str, Run] = field(default_factory=dict)
    #: Tasks whose run gave no answer this time.
    unknown: set[str] = field(default_factory=set)
    #: The time ran out before every spec was read: any task without a run may have one.
    unsure: bool = False
    #: slug -> why its state could not be read.
    unread: dict[str, str] = field(default_factory=dict)
    #: slug -> the tasks it took or its spec names, and the warning about a run without any.
    #: Both are news only to whoever asks about that run (spec 4).
    tasks: dict[str, tuple[str, ...]] = field(default_factory=dict)
    no_tasks: dict[str, str] = field(default_factory=dict)
    #: slug -> the recorded target of a run that is not merged yet.
    recorded: dict[str, str] = field(default_factory=dict)

    def is_unknown(self, task_id: str) -> bool:
        """Whether this task has, or may have, a run that could not be read."""
        return task_id in self.unknown or (self.unsure and task_id not in self.by_task)


class _Budget:
    """A runner that gives every call what is left of the `limit` they share.

    `expired` stays set from the first call that got no answer in time. Some callers take such a
    call for a missing file or branch, others for a git that failed: whatever they conclude after it
    does not count.
    """

    def __init__(self, runner: Any, limit: float, now: Callable[[], float]) -> None:
        self._runner, self._now = runner, now
        self._deadline = now() + limit
        self.expired = False

    def __call__(self, cmd: Sequence[str], **kwargs: Any) -> Any:
        left = self._deadline - self._now()
        try:
            if left <= 0:
                raise subprocess.TimeoutExpired(cmd, 0)
            return self._runner(cmd, **{**kwargs, "timeout": min(left, kwargs["timeout"])})
        except subprocess.TimeoutExpired:
            self.expired = True
            raise


def question_of(view: OrderView) -> str | None:
    """What the worker asks, while the order waits for the answer. Not the newest message: a
    progress note may stand behind the question."""
    if view.order.state != "input-required":
        return None
    asked = (e.message for e in reversed(view.events) if e.kind == "input-required")
    return clean(next(asked, ""))


def trouble_of(view: OrderView) -> str | None:
    """An open order whose agent is gone, or a failed one. A silent herdr is no trouble."""
    words = texts()["trouble"]
    if view.order.is_open and view.row["agent_alive"] is False:
        return words["gone"].format(agent=clean(view.order.to_agent))
    if view.order.state == "failed":
        return clean(words["failed"].format(text=view.row["last_message"] or view.order.id))
    return None


def _phase(answer: dict[str, Any], total: int) -> str:
    """Where the run stands, for a human: the task and the step, or what it waits for."""
    words = texts()["phase"]
    if answer.get("escalate"):
        step = words["escalate"]
    else:
        step = words[str(answer.get("of") or answer["step"])]
    task = answer.get("task")
    if isinstance(task, int):
        return f"{words['task'].format(task=task, total=total)}, {step}"
    return f"{words['branch']}, {step}" if task == "branch" else step


def read_run(
    slug: str,
    views: Sequence[OrderView],
    data: dict[str, Any],
    *,
    root: Path,
    remote: str | None,
    runner: Any,
) -> Run | str:
    """The state of one run, `views` oldest first -- or why there is no saying.

    `remote` is git's name for `origin/<main>`; None: this machine knows none.
    """
    words = texts()["phase"]
    answer, plan = next_answer(root, slug, data, [v.order for v in views], runner=runner)
    if not answer["ok"]:
        return str(answer["error"])
    if answer.get("done"):
        pushed = remote and show(root, remote, plan_path(slug), runner=runner) is not None
        target, phase = (DONE, words["pushed"]) if pushed else (ACCEPTANCE, words["merged"])
        return Run(slug, target, phase, remote=remote is not None, into=answer["target"])
    # Neither a landing nor a take has an agent that could be gone; `plan land` says itself what
    # went wrong.
    views = [view for view in views if view.order.step not in (LAND, TAKE)]
    question = next((q for q in map(question_of, reversed(views)) if q is not None), None)
    trouble = next((t for v in reversed(views) if v.order.is_open and (t := trouble_of(v))), None)
    if trouble is None and answer.get("escalate"):
        stuck = next((v for v in views if v.order.id == answer.get("task_id")), None)
        trouble = (trouble_of(stuck) if stuck is not None else None) or clean(
            texts()["trouble"]["escalate"].format(reason=answer["reason"])
        )
    return Run(
        slug,
        PREPUSH if answer.get("step") == "merge" else WORKING,
        _phase(answer, len(plan.tasks) if plan is not None else 0),
        question,
        trouble,
        remote is not None,
        answer["target"],
    )


def read_runs(
    views: Sequence[OrderView],
    data: dict[str, Any],
    *,
    root: Path,
    runner: Any = subprocess.run,
    now: Callable[[], float] = time.monotonic,
) -> Runs:
    """Every run in the log. `views` newest first, as `overview.all_views` hands them.

    An order that was canceled before its start belongs to none, as `plan next` has it.
    The newest run is the one whose first order is the newest. Of two runs on one task the
    newest counts, so an older one is not even asked for its state. Runs that are not read
    within RUNS_TIMEOUT_S are unread, and so is whatever task they work on.
    """
    grouped: dict[str, list[OrderView]] = {}
    for view in views:
        slug = view.order.plan or ""
        if view.events and PLAN_SLUG_RE.fullmatch(slug) and counted([view.order]):
            grouped.setdefault(slug, []).insert(0, view)
    found = Runs()
    budget = _Budget(runner, RUNS_TIMEOUT_S, now)
    late = f"git and lean-md took longer than {RUNS_TIMEOUT_S:g} s"
    cfg = land_settings(root.name)
    remote = f"refs/remotes/origin/{cfg.main}"
    ref = run_git(root, "rev-parse", "--verify", "--quiet", remote, runner=budget)
    known = remote if ref is not None and ref.returncode == 0 else None
    for slug, mine in sorted(grouped.items(), key=lambda kv: kv[1][0].order.id, reverse=True):
        spec = next((v.order.spec for v in reversed(mine) if v.order.spec), None)
        target = of_run([v.order for v in mine], cfg)
        text = read_spec(root, spec, target.spec_in, runner=budget) if spec else None
        if budget.expired:
            found.unsure = True
            found.unread[slug] = f"run_unknown: {slug}: {late}"
            continue
        taken = [card.id for view in mine for card in view.order.cards]
        named = spec_tasks(text) if text is not None else ()
        tasks = tuple(dict.fromkeys([*taken, *named]))
        found.tasks[slug] = tasks
        if not tasks:
            found.no_tasks[slug] = f"no_tasks: {slug}: {_no_tasks(spec, text, target.spec_in)}"
        new = [t for t in tasks if t not in found.by_task and t not in found.unknown]
        if not new:
            continue
        run = read_run(slug, mine, data, root=root, remote=known, runner=budget)
        if budget.expired:
            run = late
        if isinstance(run, str):
            found.unknown.update(new)
            found.unread[slug] = f"run_unknown: {slug}: {run}"
        else:
            found.by_task.update(dict.fromkeys(new, run))
            if run.target in (WORKING, PREPUSH) and any(v.order.target for v in mine):
                found.recorded[slug] = run.into
    return found


def _no_tasks(spec: str | None, text: str | None, refs: Sequence[str]) -> str:
    if spec is None:
        return "no order of this run names a spec"
    if text is None:
        return f"no {spec} on {' or '.join(refs)}"
    return f"{spec} names no tasks in its frontmatter"
