"""The plan runs behind the cards: which tasks a run works on, and which column fits it.

A run names its tasks in the frontmatter of its spec, read from `main` (spec 4). Its state is
what `plan next` answers, plus whether `main` and `origin/main` carry the plan. No network.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lean_herdr.board.columns import ACCEPTANCE, DONE, PREPUSH, WORKING, Run
from lean_herdr.board.overview import OrderView
from lean_herdr.board.texts import clean, texts
from lean_herdr.orders.orders import PLAN_SLUG_RE
from lean_herdr.plan.plan import plan_path, run_git, show
from lean_herdr.plan.plancmd import next_answer

REMOTE_MAIN = "refs/remotes/origin/main"

_ITEM = re.compile(r"\s*-\s+(.+)")


@dataclass
class Runs:
    """Every task's newest run, and what could not be read."""

    by_task: dict[str, Run] = field(default_factory=dict)
    #: Tasks whose run gave no answer this time.
    unknown: set[str] = field(default_factory=set)
    #: slug -> why its state could not be read.
    unread: dict[str, str] = field(default_factory=dict)
    #: slug -> the tasks its spec names, and the warning about a run whose spec names none.
    #: Both are news only to whoever asks about that run (spec 4).
    tasks: dict[str, tuple[str, ...]] = field(default_factory=dict)
    no_tasks: dict[str, str] = field(default_factory=dict)


def spec_tasks(text: str) -> tuple[str, ...]:
    """`tasks` out of a spec's frontmatter: `[a-1, b-2]`, or one `- a-1` per line."""
    lines = text.removeprefix("\ufeff").splitlines()
    if not lines or lines[0].rstrip() != "---":
        return ()
    head = []
    for line in lines[1:]:
        if line.rstrip() == "---":
            break
        head.append(line)
    at = next((n for n, line in enumerate(head) if line.startswith("tasks:")), None)
    if at is None:
        return ()
    value = head[at].removeprefix("tasks:").partition(" #")[0].strip()
    found = value.strip("[]").split(",") if value else []
    if not value:
        for line in head[at + 1 :]:
            item = _ITEM.fullmatch(line)
            if item is None:
                break
            found.append(item[1])
    return tuple(dict.fromkeys(filter(None, (name.strip().strip("\"'") for name in found))))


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
    remote: bool,
    runner: Any,
) -> Run | str:
    """The state of one run, `views` oldest first -- or why there is no saying."""
    words = texts()["phase"]
    answer, plan = next_answer(root, slug, data, [v.order for v in views], runner=runner)
    if not answer["ok"]:
        return str(answer["error"])
    if answer.get("done"):
        pushed = remote and show(root, REMOTE_MAIN, plan_path(slug), runner=runner) is not None
        target, phase = (DONE, words["pushed"]) if pushed else (ACCEPTANCE, words["merged"])
        return Run(slug, target, phase, remote=remote)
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
        remote,
    )


def read_runs(
    views: Sequence[OrderView], data: dict[str, Any], *, root: Path, runner: Any = subprocess.run
) -> Runs:
    """Every run in the log. `views` newest first, as `overview.all_views` hands them.

    The newest run is the one whose first order is the newest. Of two runs on one task the
    newest counts, so an older one is not even asked for its state.
    """
    grouped: dict[str, list[OrderView]] = {}
    for view in views:
        if view.events and view.order.plan and PLAN_SLUG_RE.fullmatch(view.order.plan):
            grouped.setdefault(view.order.plan, []).insert(0, view)
    found = Runs()
    ref = run_git(root, "rev-parse", "--verify", "--quiet", REMOTE_MAIN, runner=runner)
    remote = ref is not None and ref.returncode == 0
    for slug, mine in sorted(grouped.items(), key=lambda kv: kv[1][0].order.id, reverse=True):
        spec = next((v.order.spec for v in reversed(mine) if v.order.spec), None)
        text = show(root, "main", spec, runner=runner) if spec else None
        tasks = spec_tasks(text) if text is not None else ()
        found.tasks[slug] = tasks
        if not tasks:
            found.no_tasks[slug] = f"no_tasks: {slug}: {_no_tasks(spec, text)}"
        new = [t for t in tasks if t not in found.by_task and t not in found.unknown]
        if not new:
            continue
        run = read_run(slug, mine, data, root=root, remote=remote, runner=runner)
        if isinstance(run, str):
            found.unknown.update(new)
            found.unread[slug] = f"run_unknown: {slug}: {run}"
        else:
            found.by_task.update(dict.fromkeys(new, run))
    return found


def _no_tasks(spec: str | None, text: str | None) -> str:
    if spec is None:
        return "no order of this run names a spec"
    if text is None:
        return f"main carries no {spec}"
    return f"{spec} names no tasks in its frontmatter"
