"""The three commands that WRITE into the order log.

Split out of dispatch.py the moment that file crossed the project's 800
production LOC limit -- the move section 3g of the order-log plan named in
advance for exactly this measurement. The signatures are unchanged; only
their home is new, and `dispatch.main()` still routes the positional slot
here.

`order_result` came along: it is the shape of an order result, and both
sides of the split need it. Leaving it in dispatch.py would have made the
import circular. It is public for exactly that reason -- it used to carry
a leading underscore while being imported across a module boundary, which
promised a privacy it never had.

`ORCHESTRATOR_AGENT` is imported here, not defined: `settings` owns the name,
because `handlers` -> `workspace` -> `dispatch` -> `ordercmd` closes into an
import cycle while `handlers` owns it, and this module binds the name at
IMPORT time. It stays reachable from here for the one reason that is left --
`dispatch.py` imports it from this module. It is the sender `order` stamps:
the bootstrap starts the orchestrator pane under exactly this herdr agent
name and the workers' role prompts compare against exactly this string, so
it is imported, never spelled a second time (M3). `--from` overrides it for
a differently named pane.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.orders.orderlog import (
    LogMoved,
    OrderLogError,
    append,
    new_task_id,
    read_events,
    state_dir,
)
from lean_herdr.orders.orders import (
    PLAN_SLUG_RE,
    PLAN_STEPS,
    PLAN_TASK_RE,
    TAKE,
    Order,
    fold,
    is_terminal,
)
from lean_herdr.settings import ORCHESTRATOR_AGENT, SettingsError


def order_result(ok: bool, task_id: str, **rest: Any) -> dict[str, Any]:
    """The shape every order answer takes -- the write side's and the wait
    mode's alike. Public: awaiting.py imports it."""
    return {"ok": ok, "task_id": task_id, **rest}


def _warned(result: dict[str, Any], tell: Callable[[], list[str]]) -> dict[str, Any]:
    """`result` with what `tell` warns of. The board never turns an answer into a failure."""
    try:
        warnings = tell()
    except Exception as exc:  # noqa: BLE001 -- the board never holds up an order
        warnings = [f"board_failed: {exc}"]
    return {**result, "warnings": [*result.get("warnings", []), *warnings]} if warnings else result


def written(result: dict[str, Any], *, root: Path) -> dict[str, Any]:
    """`result` of a write into the log, once the vault's board shows it.

    The hooks are imported on the call, inside the `try`: they reach awaiting and dispatch,
    and dispatch imports this module.
    """

    def tell() -> list[str]:
        from lean_herdr.board.hooks import after_write

        return after_write(result["task_id"], root=root)

    return _warned(result, tell) if result.get("ok") else result


def refreshed(result: dict[str, Any], *, root: Path, only: str = "") -> dict[str, Any]:
    """`result` of a command that wrote nothing into the log but may have moved a run.

    `only` names the run whose warnings belong into this answer.
    """

    def tell() -> list[str]:
        from lean_herdr.board.hooks import refresh

        return refresh(root=root, only=only)

    return _warned(result, tell)


@dataclass(frozen=True)
class OrderRequest:
    to_agent: str
    message: str
    after: str | None = None
    #: The claimed sender. The workers compare it against the one name
    #: their role prompt trusts, so the default must be the name the
    #: bootstrap actually starts the orchestrator under.
    actor: str = ORCHESTRATOR_AGENT
    #: The plan run this order belongs to -- see `plan_flag_problem` for what goes together.
    plan: str | None = None
    step: str | None = None
    plan_task: str | None = None
    spec: str | None = None


#: The steps an order outside a plan may name (spec C 7): the log then says what the worker does.
SOLO_STEPS = ("implement", "review")


def plan_flag_problem(
    plan: str | None, step: str | None, plan_task: str | None, spec: str | None
) -> str | None:
    """Why these plan fields cannot go on an order -- None when they can.

    Without `plan` an order may name `implement` or `review` as its step and nothing else of
    a plan (spec C 7). With it, `plan` and `step` come together, `plan_task` belongs to
    `implement` and `review` and only to them, and `spec` belongs to `plan` and only to it.
    One producer for `dispatch.missing_flags` and `create_order` (M3).
    """
    if plan is None:
        if plan_task is not None:
            return "--plan-task needs --plan"
        if spec is not None:
            return "--spec needs --plan"
        if step is None or step in SOLO_STEPS:
            return None
        if step in PLAN_STEPS:
            return f"--step {step} needs --plan"
        return f"--step {step!r} is none of {', '.join(SOLO_STEPS)}"
    if step is None:
        return "--plan and --step go together"
    if not PLAN_SLUG_RE.fullmatch(plan):
        return f"--plan {plan!r} is no plan slug ({PLAN_SLUG_RE.pattern})"
    if step not in PLAN_STEPS:
        return f"--step {step!r} is none of {', '.join(PLAN_STEPS)}"
    if step in ("implement", "review"):
        if plan_task is None:
            return f"--step {step} needs --plan-task"
        if plan_task != "branch" and not PLAN_TASK_RE.fullmatch(plan_task):
            return f"--plan-task {plan_task!r} is neither a task number nor branch"
    elif plan_task is not None:
        return f"--step {step} does not take --plan-task"
    if step == "plan" and not spec:
        return "--step plan needs --spec"
    if step != "plan" and spec is not None:
        return f"--step {step} does not take --spec"
    return None


def _end_take(earlier: Sequence[Order], *, orders_dir: str | Path) -> None:
    """End the open `take` order of a run that has begun: its cards cannot be given back any more.

    `earlier`: the orders the run has. An order nobody began yet may still be canceled, and the
    cards with it. Whatever fails here leaves the take open, and the run's next order ends it.
    """
    began = next((order.id for order in earlier if order.begun and order.step != TAKE), None)
    if began is None:
        return
    for order in earlier:
        if order.step != TAKE or not order.is_open:
            continue
        said = {"message": f"the run began with {began}"}
        try:
            events = read_events(order.id, orders=orders_dir)
            if fold(events).is_open:
                actor = ORCHESTRATOR_AGENT
                append(order.id, "completed", actor, said, orders=orders_dir, behind=len(events))
        except OrderLogError:
            continue


def create_order(
    req: OrderRequest,
    *,
    root: Path,
    orders_dir: str | Path | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    """Write the `created` event. Never raises; the result carries `ok`.

    THIS is the step the ctx_task design could not take from a script:
    `ctx_task create` demanded a registered, long-lived MCP agent, which a
    `lean-ctx call` is exactly not. A log of our own has no such rule, so
    the write path is a script call -- and unit-testable at last.

    `--after` is checked, not merely stored: an id nobody wrote would make
    `lean-herdr report next` fold in nothing, silently, and the worker would
    lose the predecessor's wording without ever learning why.

    The target branch is settled with a run's first order and copied into every later one.
    """
    # On the call: the target reads the board, and the board's modules reach this one.
    from lean_herdr.plan.plan import PlanError
    from lean_herdr.plan.target import plan_orders, recorded

    if not req.to_agent:
        return {"ok": False, "error": "usage_error: order needs --to"}
    if not req.message:
        return {"ok": False, "error": "usage_error: order needs --message"}
    problem = plan_flag_problem(req.plan, req.step, req.plan_task, req.spec)
    if problem:
        return {"ok": False, "error": f"usage_error: {problem}"}
    try:
        directory = orders_dir if orders_dir is not None else state_dir(root)
        if req.after and not read_events(req.after, orders=directory):
            return {"ok": False, "error": f"task_not_found: {req.after}"}
        new_id = task_id or new_task_id()
        earlier = plan_orders(req.plan, orders_dir=directory) if req.plan else []
        target = recorded(root, earlier, req.spec)
        payload: dict[str, Any] = {
            "to_agent": req.to_agent,
            "description": req.message,
        }
        if req.after:
            payload["after"] = req.after
        for key, value in (
            ("plan", req.plan),
            ("step", req.step),
            ("plan_task", req.plan_task),
            ("spec", req.spec),
            ("target", target),
        ):
            if value is not None:
                payload[key] = value
        append(new_id, "created", req.actor, payload, orders=directory)
        _end_take(earlier, orders_dir=directory)
    except (OrderLogError, PlanError) as exc:
        return {"ok": False, "error": str(exc)}
    except SettingsError as exc:
        return {"ok": False, "error": f"config_error: {exc}"}
    return {"ok": True, "task_id": new_id, "to_agent": req.to_agent, "target": target}


def answer_order(
    task_id: str,
    message: str,
    *,
    root: Path,
    orders_dir: str | Path | None = None,
    actor: str = ORCHESTRATOR_AGENT,
) -> dict[str, Any]:
    """Answer a question the worker asked. Never raises.

    `answered` is the event ctx_task did not have. There the reply hid
    inside the `message` of an update(state="working"), which
    orchestrator.md had to explain in six lines -- plus a warning that
    `action: "message"` writes into a store no ctx_task call ever prints.
    Here it is an event of its own, and both explanations fall away.

    The order goes back to `working` by itself: orders._STATE_OF maps
    `answered` to that state, so there is no second call and no transition
    the orchestrator could forget.
    """
    try:
        directory = orders_dir if orders_dir is not None else state_dir(root)
        while True:
            events = read_events(task_id, orders=directory)
            if not events:
                return order_result(False, task_id, error="task_not_found")
            order = fold(events)
            if order.state != "input-required":
                return order_result(
                    False,
                    task_id,
                    state=order.state,
                    error=(
                        f"usage_error: {task_id} is {order.state or '<unknown>'}, "
                        "not input-required -- nobody asked anything"
                    ),
                )
            said = {"message": message}
            try:
                append(task_id, "answered", actor, said, orders=directory, behind=len(events))
            except LogMoved:
                continue  # somebody wrote in between: decide again
            break
    except OrderLogError as exc:
        return order_result(False, task_id, error=str(exc))
    return order_result(True, task_id, state="working", message=message)


def cancel_order(
    task_id: str,
    message: str,
    *,
    root: Path,
    orders_dir: str | Path | None = None,
    actor: str = ORCHESTRATOR_AGENT,
) -> dict[str, Any]:
    """Close an order that got stuck. Never raises.

    An honest loss, named: `ctx_task cancel` let ONLY the creator close a
    task (handle_cancel). Our log enforces nothing of the kind -- the rule
    moved into the role prompt. We traded an enforced access rule for an
    agreed one.

    Nobody else cleans up, and that is intended. There is no
    `cleanup_old(72)` here: the log stays until a human deletes it, and an
    order left non-terminal is the evidence that a run broke off.
    """
    try:
        directory = orders_dir if orders_dir is not None else state_dir(root)
        while True:
            events = read_events(task_id, orders=directory)
            if not events:
                return order_result(False, task_id, error="task_not_found")
            order = fold(events)
            if is_terminal(order.state):
                return order_result(
                    False,
                    task_id,
                    state=order.state,
                    error=f"usage_error: {task_id} is already {order.state}",
                )
            said = {"message": message}
            try:
                append(task_id, "canceled", actor, said, orders=directory, behind=len(events))
            except LogMoved:
                continue  # somebody wrote in between: decide again
            break
    except OrderLogError as exc:
        return order_result(False, task_id, error=str(exc))
    return order_result(True, task_id, state="canceled", message=message)
