"""`lean-herdr plan adopt`: the human approves a finished plan, and the run starts at task 1.

The approval is an order in the log like any other: a completed `plan` order with the spec and
the commit the plan was checked on. Its created event carries `approved`, which no `dispatch
order` can write, and it is addressed to the human: no worker and no pane belong to it.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from lean_herdr.orders.orderlog import append, new_task_id
from lean_herdr.orders.orders import Order
from lean_herdr.plan.landcfg import land_settings
from lean_herdr.plan.plan import (
    PlanError,
    load_plan,
    plan_branch,
    plan_path,
    run_git,
    show,
)
from lean_herdr.plan.target import Target, of_run, read_spec, recorded
from lean_herdr.workers.dispatch import AGENT_ENV, ROLE_ENV

#: Sender and addressee of an approval. No agent of lean-herdr runs under this name.
HUMAN = "human"


def for_an_agent() -> bool:
    """Whether an agent of lean-herdr runs this. What is the human's asks here: adopt, land, release."""
    return bool(os.environ.get(AGENT_ENV) or os.environ.get(ROLE_ENV))


def _refused(code: str, why: str, **rest: Any) -> dict[str, Any]:
    return {"ok": False, "error": f"{code}: {why}", **rest}


def _strict(runner: Any) -> Callable[..., Any]:
    """`runner`, but a git that gives no answer is a PlanError and not a missing file."""

    def run(cmd: list[str], **kwargs: Any) -> Any:
        try:
            return runner(cmd, **kwargs)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            if cmd[0] != "git":
                raise
            why = f"git_failed: git {cmd[1]} gave no answer: {type(exc).__name__}"
            raise PlanError(why) from exc

    return run


def _object(root: Path, name: str, *, runner: Any) -> str | None:
    """The object git knows under `name`. None: there is none, which git says with exit 1.

    Every other exit is git's own failure, a PlanError.
    """
    found = run_git(root, "rev-parse", "--verify", "--quiet", name, runner=runner)
    if found is None or found.returncode not in (0, 1):
        why = "" if found is None else " ".join((found.stderr or "").split())
        raise PlanError(f"git_failed: cannot look up {name}: {why}")
    return found.stdout.strip() if found.returncode == 0 else None


def adopt(
    root: Path,
    slug: str,
    spec: str,
    data: dict[str, Any],
    orders: list[Order],
    *,
    orders_dir: str | Path,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Record the approval of the plan at the tip of `plan/<slug>`, or say why not.

    `orders` are this slug's orders. Approvals among them are no obstacle: until a task is
    ordered the human may approve a changed plan again, and the newest approval counts.
    Refusals: `plan_merged`, `orders_exist`, `no_branch`, `no_plan`, `no_spec`,
    `check_failed` with the errors of `plan check`, `branch_conflict` and `no_target_branch`
    from `target.resolve`, and `git_failed` when git gave no answer or failed itself: then
    nobody knows whether anything is missing.
    """
    try:
        return _adopt(root, slug, spec, data, orders, orders_dir=orders_dir, runner=_strict(runner))
    except PlanError as exc:
        return {"ok": False, "error": str(exc)}


def _adopt(
    root: Path,
    slug: str,
    spec: str,
    data: dict[str, Any],
    orders: list[Order],
    *,
    orders_dir: str | Path,
    runner: Any,
) -> dict[str, Any]:
    branch, path = plan_branch(slug), plan_path(slug)
    cfg, into = land_settings(root.name), recorded(root, orders, spec, runner=runner)
    target = (
        Target(into, (into,), tuple(dict.fromkeys((into, cfg.work)))) if into else of_run([], cfg)
    )
    for ref in target.merged_in:
        if _object(root, f"{ref}:{path}", runner=runner) is not None:
            return _refused("plan_merged", f"{ref} already carries {path}")
    ids = [order.id for order in orders if not order.approved]
    if ids:
        return _refused("orders_exist", f"plan {slug} already has orders", task_ids=ids)
    head = _object(root, f"refs/heads/{branch}^{{commit}}", runner=runner)
    if head is None:
        return _refused("no_branch", f"there is no branch {branch}")
    looked = (_object(root, f"{ref}:{spec}", runner=runner) for ref in target.spec_in)
    found = next(filter(None, looked), None)
    # A directory is an object, too.
    kind = run_git(root, "cat-file", "-t", found, runner=runner) if found else None
    if kind is not None and kind.returncode != 0:
        return _refused("git_failed", f"cannot read {spec}")
    if kind is None or kind.stdout.strip() != "blob":
        return _refused("no_spec", f"no {spec} on {' or '.join(target.spec_in)}")
    if read_spec(root, spec, target.spec_in, runner=runner) is None:
        # It is there. When the target was looked up it went unread, too, and so did its cards.
        return _refused("git_failed", f"cannot read {spec}")
    if _object(root, f"{head}:{path}", runner=runner) is None:
        return _refused("no_plan", f"{branch} carries no {path}")
    try:
        # The commit, not the branch: what was checked is what gets approved.
        plan = load_plan(root, slug, data, ref=head, merged=target.merged_in, runner=runner)
    except PlanError as exc:
        if not str(exc).startswith("no_plan:"):
            raise
        # The plan is there, as we just saw.
        return _refused("git_failed", f"cannot read {path} at {head}")
    if plan.errors:
        why = f"plan check finds {len(plan.errors)} errors in {path}"
        return _refused("check_failed", why, errors=[error.as_json() for error in plan.errors])
    task_id = new_task_id()
    created = {
        "to_agent": HUMAN,
        "description": f"Plan {slug} approved by the human",
        "plan": slug,
        "step": "plan",
        "spec": spec,
        "approved": True,
        **({"target": into} if into else {}),
    }
    append(task_id, "created", HUMAN, created, orders=orders_dir)
    done = {"message": f"approved at {head}", "head": head, "changes": []}
    append(task_id, "completed", HUMAN, done, orders=orders_dir)
    return {
        "ok": True,
        "task_id": task_id,
        "slug": slug,
        "spec": spec,
        "head": head,
        "target": target.branch,
    }


def plan_changed(
    root: Path, slug: str, orders: list[Order], *, runner: Any = subprocess.run
) -> bool:
    """Whether the plan on the branch is no longer the approved one, before task 1 is ordered.

    `orders` oldest first. Always False for a run without an approval. A branch without a
    plan is not "changed": `plan next` names that itself. PlanError when git cannot tell.
    """
    plans = [order for order in orders if order.step == "plan"]
    if not plans or not plans[-1].approved or any(o.step == "implement" for o in orders):
        return False
    path, branch, head = plan_path(slug), plan_branch(slug), plans[-1].done_head
    tip = run_git(root, "show", f"{branch}:{path}", runner=runner)
    if tip is None:
        raise PlanError(f"git_failed: cannot read {path} on {branch}")
    if tip.returncode != 0:
        return False
    approved = show(root, str(head), path, runner=runner)
    if approved is None:
        raise PlanError(f"git_failed: cannot read the approved {path} at {head}")
    return approved != tip.stdout
