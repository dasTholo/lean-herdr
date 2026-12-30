"""`lean-herdr plan adopt`: the human approves a finished plan, and the run starts at task 1.

The approval is an order in the log like any other: a completed `plan` order with the spec and
the commit the plan was checked on. Its created event carries `approved`, which no `dispatch
order` can write, and it is addressed to the human: no worker and no pane belong to it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from lean_herdr.orders.orderlog import append, new_task_id
from lean_herdr.orders.orders import Order
from lean_herdr.plan.plan import (
    PlanError,
    load_plan,
    plan_branch,
    plan_path,
    run_git,
    show,
)

#: Sender and addressee of an approval. No agent of lean-herdr runs under this name.
HUMAN = "human"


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
    ordered the human may approve a changed plan again, and the newest approval counts.
    Refusals: `plan_merged`, `orders_exist`, `no_branch`, `no_plan`, `no_spec`,
    `check_failed` with the errors of `plan check`.
    """
    branch, path = plan_branch(slug), plan_path(slug)
    if show(root, "main", path, runner=runner) is not None:
        return _refused("plan_merged", f"main already carries {path}")
    ids = [order.id for order in orders if not order.approved]
    if ids:
        return _refused("orders_exist", f"plan {slug} already has orders", task_ids=ids)
    ref = f"refs/heads/{branch}^{{commit}}"
    tip = run_git(root, "rev-parse", "--verify", "--quiet", ref, runner=runner)
    if tip is None or tip.returncode != 0:
        return _refused("no_branch", f"there is no branch {branch}")
    head = tip.stdout.strip()
    # A blob: `git show main:<directory>` would succeed, too.
    found = run_git(root, "cat-file", "blob", f"main:{spec}", runner=runner)
    if found is None or found.returncode != 0:
        return _refused("no_spec", f"main carries no {spec}")
    try:
        # The commit, not the branch: what was checked is what gets approved.
        plan = load_plan(root, slug, data, ref=head, runner=runner)
    except PlanError as exc:
        return {"ok": False, "error": str(exc)}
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
    }
    append(task_id, "created", HUMAN, created, orders=orders_dir)
    done = {"message": f"approved at {head}", "head": head, "changes": []}
    append(task_id, "completed", HUMAN, done, orders=orders_dir)
    return {"ok": True, "task_id": task_id, "slug": slug, "spec": spec, "head": head}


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
