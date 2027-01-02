"""`lean-herdr plan adopt`: the human approves a finished plan, and the run starts at task 1.

The approval is an order in the log like any other: a completed `plan` order with the spec and
the commit the plan was checked on. Its created event carries `approved`, which no `dispatch
order` can write, and it is addressed to the human: no worker and no pane belong to it.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from lean_herdr.orders.orderlog import append, new_task_id
from lean_herdr.orders.orders import TAKE, Order, counted
from lean_herdr.plan.landcfg import land_settings
from lean_herdr.plan.plan import (
    PlanError,
    git_failed,
    load_plan,
    object_at,
    plan_branch,
    plan_path,
    read_at,
    run_git,
)
from lean_herdr.plan.target import Target, of_run, recorded
from lean_herdr.workers.dispatch import AGENT_ENV, ROLE_ENV

#: Sender and addressee of an approval. No agent of lean-herdr runs under this name.
HUMAN = "human"


def for_an_agent() -> bool:
    """Whether an agent of lean-herdr runs this. What is the human's asks here: adopt, land, release."""
    return bool(os.environ.get(AGENT_ENV) or os.environ.get(ROLE_ENV))


def _refused(code: str, why: str, **rest: Any) -> dict[str, Any]:
    return {"ok": False, "error": f"{code}: {why}", **rest}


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
    ordered the human may approve a changed plan again, and the newest approval counts. Neither is
    an order that was canceled before its start: `plan next` does not count it either. Nor is the
    one that took the run's cards.
    Refusals: `plan_merged`, `orders_exist`, `no_branch`, `no_plan`, `no_spec`,
    `check_failed` with the errors of `plan check`, `spec_outside`, `branch_conflict` and
    `no_target_branch` from `target.recorded`, and `git_failed` when git gave no answer or
    failed itself: then nobody knows whether anything is missing.
    """
    try:
        return _adopt(root, slug, spec, data, orders, orders_dir=orders_dir, runner=runner)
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
        if object_at(root, f"{ref}:{path}", runner=runner) is not None:
            return _refused("plan_merged", f"{ref} already carries {path}")
    ids = [o.id for o in counted(orders) if not o.approved and o.step != TAKE]
    if ids:
        return _refused("orders_exist", f"plan {slug} already has orders", task_ids=ids)
    head = object_at(root, f"refs/heads/{branch}^{{commit}}", runner=runner)
    if head is None:
        return _refused("no_branch", f"there is no branch {branch}")
    looked = (object_at(root, f"{ref}:{spec}", runner=runner) for ref in target.spec_in)
    found = next(filter(None, looked), None)
    if found is not None:
        # A directory is an object, too.
        kind = run_git(root, "cat-file", "-t", found, runner=runner)
        if kind is None or kind.returncode != 0:
            raise git_failed(f"cannot read {spec}", kind)
        found = found if kind.stdout.strip() == "blob" else None
    if found is None:
        return _refused("no_spec", f"no {spec} on {' or '.join(target.spec_in)}")
    if object_at(root, f"{head}:{path}", runner=runner) is None:
        return _refused("no_plan", f"{branch} carries no {path}")
    # The commit, not the branch: what was checked is what gets approved.
    plan = load_plan(
        root, slug, data, ref=head, merged=target.merged_in, rendered=True, runner=runner
    )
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
    tip = read_at(root, branch, path, runner=runner)
    if tip is None:
        return False
    approved = run_git(root, "show", f"{head}:{path}", runner=runner)
    if approved is None or approved.returncode != 0:
        # It was there when it was approved, so a missing one is a failure as well.
        raise git_failed(f"cannot read the approved {path} at {head}", approved)
    return approved.stdout != tip
