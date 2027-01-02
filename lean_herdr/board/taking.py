"""`lean-herdr board take`: a run takes its cards, and the order log keeps them as they stand.

One `created` event is the whole record, written under the vault's lock: whoever comes second reads
it there. No worker gets this order, and the run's own orders follow it with the same slug.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lean_herdr.board.board import NO_BOARD
from lean_herdr.board.choosing import Desk
from lean_herdr.board.config import board_paths
from lean_herdr.board.overview import OrderView, all_views
from lean_herdr.board.vaultfs import vault_lock
from lean_herdr.orders.ordercmd import written
from lean_herdr.orders.orderlog import append, new_task_id, state_dir
from lean_herdr.orders.orders import PLAN_SLUG_MAX, TAKE, counted
from lean_herdr.plan.adopt import HUMAN, for_an_agent
from lean_herdr.plan.landcfg import land_settings
from lean_herdr.plan.plan import object_at, plan_branch, plan_path
from lean_herdr.settings import ORCHESTRATOR_AGENT
from lean_herdr.workers.dispatch import AGENT_ENV


def _slugs(task_id: str) -> Sequence[str]:
    """What a run led by this card may be called: the id itself, then `-2`, `-3` and so on."""
    name = "-".join(filter(None, task_id.lower().split("-")))
    name = name if name[:1].isalpha() else f"c{name}"
    ends = ["", *(f"-{n}" for n in range(2, 100))]
    return [name[: PLAN_SLUG_MAX - len(end)].rstrip("-") + end for end in ends]


def _free_slug(
    task_id: str, target: str, views: Sequence[OrderView], *, root: Path, runner: Any
) -> str | None:
    """The first of them no run has had: none in the log, no branch and no plan that was merged."""
    used = {view.order.plan for view in views if counted([view.order])}
    cfg = land_settings(root.name)
    branches = dict.fromkeys((target, cfg.work, cfg.main))
    for slug in _slugs(task_id):
        names = [
            f"refs/heads/{plan_branch(slug)}",
            *(f"refs/heads/{branch}:{plan_path(slug)}" for branch in branches),
        ]
        if slug not in used and not any(object_at(root, n, runner=runner) for n in names):
            return slug
    return None


def _actor() -> str:
    """Who takes the cards, for the log. The orchestrator's pane names its role alone."""
    return os.environ.get(AGENT_ENV) or (ORCHESTRATOR_AGENT if for_an_agent() else HUMAN)


def take_cards(
    first: str, others: Sequence[str] = (), *, root: Path, runner: Any = subprocess.run
) -> dict[str, Any]:
    """`board take`. Every check of `board next` once more, on what the lock lets nobody change."""
    paths = board_paths(root.name)
    if paths is None:
        return {"ok": False, "error": NO_BOARD}
    orders_dir = state_dir(root)
    home = orders_dir.parent
    with vault_lock(home.parent):
        views = all_views(orders_dir=orders_dir)
        desk = Desk(paths, views, root=root, home=home, runner=runner)
        held = desk.held()
        if held is not None:
            return {"ok": False, "error": held}
        bundle = desk.bundle(first, others)
        if isinstance(bundle, str):
            return {"ok": False, "error": bundle}
        if bundle.spec is None and for_an_agent():
            return {"ok": False, "error": f"no_spec: {first}"}
        slug = _free_slug(first, bundle.target, views, root=root, runner=desk.git)
        if slug is None:
            return {"ok": False, "error": f"no_slug: every name for a run of {first} is used"}
        cards = [desk.card(task_id) for task_id in bundle.cards]
        given = {
            "to_agent": ORCHESTRATOR_AGENT,
            "description": f"The run {slug} takes {', '.join(bundle.cards)}",
            "plan": slug,
            "step": TAKE,
            "target": bundle.target,
            "cards": cards,
            **({"spec": bundle.spec} if bundle.spec else {}),
        }
        task_id = new_task_id()
        append(task_id, "created", _actor(), given, orders=orders_dir)
    said = {"target": bundle.target, "spec": bundle.spec, "cards": cards}
    # Outside the lock: the pass that moves the cards takes it itself.
    return written({"ok": True, "task_id": task_id, "slug": slug, **said}, root=root)
