"""`lean-herdr overview`: every order of the project in one JSON line. Writes nothing.

`--run <slug>` and `--task <id>` show only the orders of this run, or only this order.

The rows are also what the vault's board is made of, so the command and the board cannot
disagree about an order.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from lean_herdr.adapters.bus import BusError, canonical_root
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.orderlog import (
    Event,
    OrderLogError,
    lean_ctx_data_dir,
    read_events,
    state_dir,
    task_ids,
)
from lean_herdr.orders.orders import Order, fold
from lean_herdr.workers.awaiting import order_verdict
from lean_herdr.workers.dispatch import UsageError, _Parser, raw_agent_list

#: `agent list` is local and fast; a hung herdr must not hold up a report.
AGENTS_TIMEOUT_S = 2.0


@dataclass(frozen=True)
class OrderView:
    """One order: the row `overview` prints, and what the board needs besides it."""

    row: dict[str, Any]
    order: Order
    events: tuple[Event, ...] = ()


def live_agents(herdr: Herdr | None = None) -> frozenset[str] | None:
    """The names herdr lists. None: herdr gave no answer, which is not "no agents"."""
    listing = raw_agent_list(herdr if herdr is not None else Herdr(timeout=AGENTS_TIMEOUT_S))
    return None if listing is None else frozenset(str(a.get("name") or "") for a in listing)


def _row(task_id: str, **known: Any) -> dict[str, Any]:
    empty = dict.fromkeys(
        (
            "run",
            "step",
            "plan_task",
            "target",
            "to_agent",
            "model",
            "effort",
            "after",
            "created_at",
            "updated_at",
            "last_message",
            "verdict",
            "agent_alive",
        )
    )
    return {"task_id": task_id, **empty, **known}


def view_of(task_id: str, *, orders_dir: Path, agents: frozenset[str] | None) -> OrderView:
    """One order. A damaged one carries `error` instead of `state` and hides no other."""
    try:
        events = tuple(read_events(task_id, orders=orders_dir))
        if not events:
            raise OrderLogError(f"log_empty: {task_id}")
    except OrderLogError as exc:
        return OrderView(row=_row(task_id, error=str(exc)), order=Order(id=task_id))
    order = fold(events)
    row = _row(
        task_id,
        run=order.plan,
        step=order.step,
        plan_task=order.plan_task,
        target=order.target,
        to_agent=order.to_agent,
        model=order.model,
        effort=order.effort,
        state=order.state,
        after=order.after,
        created_at=events[0].at,
        updated_at=events[-1].at,
        last_message=next((e.message for e in reversed(events) if e.message.strip()), None),
        verdict=order_verdict(order),
        agent_alive=None if agents is None else order.to_agent in agents,
    )
    return OrderView(row=row, order=order, events=events)


def all_views(*, orders_dir: Path, herdr: Herdr | None = None) -> list[OrderView]:
    """Every order in the log, newest first.

    The log first, then the agents: an order is written after its worker started, so a
    listing taken before the log could miss the worker of a fresh order.
    """
    views = [
        view_of(task_id, orders_dir=orders_dir, agents=None)
        for task_id in task_ids(orders=orders_dir)
    ]
    agents = live_agents(herdr)
    if agents is None:
        return views
    return [
        replace(view, row={**view.row, "agent_alive": view.order.to_agent in agents})
        if view.events
        else view
        for view in views
    ]


def _orders_dir(root: Path) -> Path:
    """`state_dir`, without what it writes on first use: the directory, and a marker that is
    missing or empty. A marker with a path in it goes to `state_dir`, which checks it."""
    home = lean_ctx_data_dir() / "lean-herdr" / root.name
    marker = home / "root"
    try:
        named = marker.is_file() and marker.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise OrderLogError(f"log_unreadable: {marker}: {exc}") from exc
    return state_dir(root) if named else home / "orders"


def overview(
    *, root: Path, herdr: Herdr | None = None, run: str | None = None, task: str | None = None
) -> dict[str, Any]:
    """Every order, or only those of `run`, or only `task`. A filter without a hit is an error.

    Nobody can say which run a damaged order belongs to: with `run`, `damaged` names those.
    """
    rows = [view.row for view in all_views(orders_dir=_orders_dir(root), herdr=herdr)]
    answer: dict[str, Any] = {"ok": True, "repo": root.name}
    if run is not None:
        damaged = [row["task_id"] for row in rows if "error" in row]
        answer |= {"damaged": damaged} if damaged else {}
        rows = [row for row in rows if row["run"] == run]
    elif task is not None:
        rows = [row for row in rows if row["task_id"] == task]
    if not rows and (run is not None or task is not None):
        missing = f"run_not_found: {run}" if run is not None else f"task_not_found: {task}"
        return {**answer, "ok": False, "error": missing}
    return {**answer, "orders": rows}


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="lean-herdr overview", description="Every order of the project.")
    only = p.add_mutually_exclusive_group()
    only.add_argument("--run", metavar="SLUG", help="only the orders of this plan run")
    only.add_argument("--task", metavar="ID", help="only this order")
    return p


def main(argv: list[str] | None = None) -> int:
    """Output: one JSON line on stdout. Exit ALWAYS 0."""
    result: dict[str, Any]
    try:
        args = build_parser().parse_args(argv)
        result = overview(root=canonical_root(), run=args.run, task=args.task)
    except UsageError as exc:
        result = {"ok": False, "error": f"usage_error: {exc}"}
    except (OrderLogError, BusError) as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        result = {"ok": False, "error": f"overview_crashed: {exc}"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0
