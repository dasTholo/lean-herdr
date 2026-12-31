"""`lean-herdr dispatch add`: something more for an order that stands in the log already.

The addendum is an event of its own and leaves the state alone. `lean-herdr report` hands it to the
worker at the latest when that reports done, so the bell below is a courtesy: a busy agent may miss it.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from lean_herdr.adapters.dialogs import blocked_dialog
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.ordercmd import order_result
from lean_herdr.orders.orderlog import LogMoved, OrderLogError, append, read_events, state_dir
from lean_herdr.orders.orders import ADDENDUM_KIND, Order, fold, is_terminal
from lean_herdr.settings import ORCHESTRATOR_AGENT
from lean_herdr.workers.dispatch import ROLE_ENV, raw_agent_list

#: Typed into the worker's pane, as the wait mode's bell is.
ADDENDUM_PROMPT = (
    "Order {task_id} has an addendum -- lean-herdr report show --task {task_id} shows it. "
    "It answers no question you asked."
)


def _not_rung(order: Order, herdr: Herdr) -> str | None:
    """Ring the worker of a begun order. None: herdr took it, else why nobody was rung."""
    if order.state == "created":
        return "the order has not begun: its worker finds the addendum with it"
    listing = raw_agent_list(herdr)
    if listing is None:
        return "no_herdr_server"
    if all(agent.get("name") != order.to_agent for agent in listing):
        return "agent_gone"
    if blocked_dialog(herdr, name=order.to_agent, listing=listing) is not None:
        return "agent_blocked"
    text = ADDENDUM_PROMPT.format(task_id=order.id)
    return None if herdr.agent_ring(order.to_agent, text) else "herdr did not take the bell"


def add_addendum(
    task_id: str,
    message: str,
    *,
    root: Path,
    herdr: Herdr,
    orders_dir: str | Path | None = None,
    actor: str = ORCHESTRATOR_AGENT,
) -> dict[str, Any]:
    """Add to an order that is created, at work or waiting for an answer. Never raises.

    `woken` says whether herdr took the bell, `wake_note` why not. The addendum counts either way.
    A worker's pane is refused: only the orchestrator and the human add to an order.
    """
    if os.environ.get(ROLE_ENV, "orchestrator") != "orchestrator":
        why = "only the orchestrator and the human add to an order"
        return order_result(False, task_id, error=f"not_yours: {why}")
    try:
        directory = orders_dir if orders_dir is not None else state_dir(root)
        while True:
            events = read_events(task_id, orders=directory)
            if not events:
                return order_result(False, task_id, error="task_not_found")
            order = fold(events)
            if is_terminal(order.state):
                why = f"usage_error: {task_id} is already {order.state}"
                return order_result(False, task_id, state=order.state, error=why)
            given = {"message": message}
            try:
                append(task_id, ADDENDUM_KIND, actor, given, orders=directory, behind=len(events))
            except LogMoved:
                continue
            break
    except OrderLogError as exc:
        return order_result(False, task_id, error=str(exc))
    why_not = _not_rung(order, herdr)
    woken = {"woken": why_not is None, **({} if why_not is None else {"wake_note": why_not})}
    return order_result(True, task_id, state=order.state, message=message, **woken)
