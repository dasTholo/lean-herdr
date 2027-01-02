"""What a sequence of events MEANS. Knows nothing about files.

lean_herdr/orders/orderlog.py stores events; this module reads them as an order.
The cut buys the design its testability: fold() is a pure function over a
list, so the whole order path is testable without a file system.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from lean_herdr.orders.orderlog import Event

#: The seven kinds an event may carry. `answered` is the one ctx_task did
#: not have: there the orchestrator's reply hid inside the `message` of an
#: update(state="working"), which orchestrator.md had to explain in six
#: lines -- plus a warning that `action: "message"` writes into a store no
#: ctx_task call ever prints. Here the answer is an event of its own, and
#: both explanations fall away.
EVENT_KINDS = (
    "created",
    "working",
    "input-required",
    "answered",
    "completed",
    "failed",
    "canceled",
)

#: States after which no further event arrives.
TERMINAL_STATES = frozenset({"completed", "failed", "canceled"})

#: kind -> the state it puts the order in. `answered` is the only kind whose
#: name is not its state: the orchestrator answered, so the worker is
#: working again. Every other kind names its own state.
_STATE_OF: dict[str, str] = {kind: kind for kind in EVENT_KINDS} | {"answered": "working"}

#: A worker's progress note (`lean-herdr report note`, spec A). It changes neither the
#: state nor the messages of its order: `fold` passes over it, `last_note` finds it,
#: and the wait mode ages it to decide whether to wait on.
NOTE_KIND = "note"
#: What the orchestrator hands in later (`dispatch add`). It leaves the state alone and
#: answers no question.
ADDENDUM_KIND = "addendum"
#: `report` handed the worker every addendum in front of this event. A report the worker
#: writes says the same with `DELIVERED: true` in its payload.
DELIVERED_KIND = DELIVERED = "delivered"
#: The kinds that leave an order where it stands.
QUIET_KINDS = frozenset({NOTE_KIND, ADDENDUM_KIND, DELIVERED_KIND})


#: The four steps of a plan run an order can belong to (`dispatch order --step`).
PLAN_STEPS = ("plan", "plan-review", "implement", "review")
#: The step of the order `plan land` writes. No worker gets one, so `dispatch` takes none.
LAND = "land"
#: And the one `release` writes. It belongs to no plan.
RELEASE = "release"
#: And the one `board take` writes: the cards of a run, before anybody works on it. It stays open
#: until the run has begun, so `dispatch cancel` gives the cards back.
TAKE = "take"

#: A plan slug. `plan/<slug>` is the branch, and the longest agent name built on it,
#: `plan-reviewer-plan-<slug>`, has to stay within herdr's 32 characters -- hence the
#: 12-character bound. Single hyphens only, never a run of them nor one at either
#: end: `agent_name()` squashes runs of `-` and strips them at the ends, so `a--b`
#: and `a-b` (or `shop-` and `shop`) would name the very same agent, and a dispatch
#: for one plan would `/clear` and reuse the other plan's running agent.
PLAN_SLUG_MAX = 12
PLAN_SLUG_RE = re.compile(rf"(?=.{{1,{PLAN_SLUG_MAX}}}\Z)[a-z][a-z0-9]*(?:-[a-z0-9]+)*")

#: A task number on an order: decimal, no leading zero. `str.isdigit` lets "²" through,
#: and `int("²")` raises.
PLAN_TASK_RE = re.compile(r"[1-9][0-9]*")


def is_terminal(state: str) -> bool:
    return state in TERMINAL_STATES


@dataclass(frozen=True)
class TakenCard:
    """A card as it stood when a run took it. What the human writes later is not in here."""

    id: str
    title: str
    #: The lines below the card, without lean-herdr's own.
    text: str


@dataclass(frozen=True)
class Order:
    """One order, folded out of its events.

    `from_agent` is the actor of the `created` event. The role prompts rest
    on it: "exactly one sender may give you work" cannot be checked without
    naming the sender.

    `messages` keeps (actor, text) for every event that carried one. The
    order TEXT is not in there -- it rides in `description`, off the
    `created` event. That is the quiet win over the task store, where the
    first message carried the creator's role and blindly taking the last
    one handed our own order back as the worker's answer.

    The event KIND is deliberately not kept beside them. It had no reader:
    `message_from()` is the only consumer and asks by actor, and the one
    place that could have used it -- `awaiting._result_for_state()` -- is
    frozen verbatim by the design's five reserves. A third slot nobody
    reads only invites the misreading that the closing message is filtered
    by kind. `show_order()` prints every event with its kind straight off
    `read_events()`, so nothing is lost.
    """

    id: str
    from_agent: str = ""
    to_agent: str = ""
    state: str = ""
    description: str = ""
    after: str | None = None
    #: The plan run this order belongs to. Outside a plan `plan`, `plan_task` and `spec` are
    #: None, and `step` is None or names `implement` or `review` (spec C 7).
    #: `plan_task` is a task number as text ("3") or "branch".
    plan: str | None = None
    step: str | None = None
    plan_task: str | None = None
    spec: str | None = None
    #: A plan order nobody worked on: the human approved the plan (`lean-herdr plan adopt`).
    approved: bool = False
    #: The branch this work is merged into. None: written before the log recorded it.
    target: str | None = None
    #: The cards of a `take` order, the one that leads the run first.
    cards: tuple[TakenCard, ...] = ()

    #: `head` of the first `working` event -- the one that moves the order out of
    #: `created` -- None when that event carried none (or no commit id). `head` and
    #: `changes` of the `completed` event (`report done`) follow the same rule for
    #: `done_head`; `done_changes` None: nothing is known -- no stamp, or a `wt_error`
    #: instead of one.
    start_head: str | None = None
    done_head: str | None = None
    done_changes: tuple[str, ...] | None = None
    #: What the worker's agent was started with, off the same first `working` event.
    model: str | None = None
    effort: str | None = None
    messages: tuple[tuple[str, str], ...] = ()
    #: What came in later, as (time, sender, text), oldest first.
    addenda: tuple[tuple[str, str, str], ...] = ()
    #: A worker took it up, whatever became of it afterwards.
    begun: bool = False

    @property
    def is_open(self) -> bool:
        return bool(self.state) and not is_terminal(self.state)


def fold(events: Iterable[Event]) -> Order:
    """Events -> Order. The state is the LAST transition, never a field.

    The log is append-only: a state is never overwritten, only a new event
    appended. An unknown kind is kept verbatim as the state and is never
    terminal -- word for word the rule normalize_state() held for the task
    store. A format change must run into the timeout, visibly, instead of
    into a false success.
    """
    order = Order(id="")
    for event in events:
        order = _apply(order, event)
    return order


def _text(value: Any) -> str | None:
    """A payload value as text, or None for an absent or empty one."""
    return str(value) if value else None


#: A head as `wt list` stamps it: an abbreviated or full SHA-1/SHA-256 commit id,
#: lowercase hex only, the way `wt list` prints it -- a ref name such as `HEAD` or
#: `main` is not a head, because those move. Hex-only also keeps the value safe at
#: `git show <head>:…`, `git log <head>..HEAD` and `wt step diff <head>`, where a
#: leading `-` would read as an option.
COMMIT_RE = re.compile(r"[0-9a-f]{7,64}")


def _commit(value: Any) -> str | None:
    """A payload head, or None for an absent one and for one no commit id looks like."""
    return value if isinstance(value, str) and COMMIT_RE.fullmatch(value) else None


def _cards(value: Any) -> tuple[TakenCard, ...]:
    """The cards in a payload, and none for anything `board take` does not write."""
    rows = value if isinstance(value, list) else []
    return tuple(
        TakenCard(str(row["id"]), str(row.get("title", "")), str(row.get("text", "")))
        for row in rows
        if isinstance(row, dict) and row.get("id")
    )


def _apply(order: Order, event: Event) -> Order:
    if event.kind == ADDENDUM_KIND:
        added = (event.at, event.actor, event.message.strip())
        return replace(order, addenda=(*order.addenda, added))
    if event.kind in QUIET_KINDS:
        return order
    messages = order.messages
    text = event.message.strip()
    if text:
        messages = (*messages, (event.actor, text))
    if event.kind == "created":
        after: Any = event.payload.get("after")
        return replace(
            order,
            id=event.task_id or order.id,
            from_agent=event.actor,
            to_agent=str(event.payload.get("to_agent", "")),
            description=str(event.payload.get("description", "")),
            after=str(after) if after else None,
            plan=_text(event.payload.get("plan")),
            step=_text(event.payload.get("step")),
            plan_task=_text(event.payload.get("plan_task")),
            spec=_text(event.payload.get("spec")),
            approved=event.payload.get("approved") is True,
            target=_text(event.payload.get("target")),
            cards=_cards(event.payload.get("cards")),
            state=_STATE_OF["created"],
            messages=messages,
        )
    start_head, model, effort = order.start_head, order.model, order.effort
    if event.kind == "working" and order.state == "created":
        start_head = _commit(event.payload.get("head"))
        model, effort = _text(event.payload.get("model")), _text(event.payload.get("effort"))
    done_head, done_changes = order.done_head, order.done_changes
    if event.kind == "completed":
        done_head = _commit(event.payload.get("head"))
        changes = event.payload.get("changes")
        done_changes = tuple(str(flag) for flag in changes) if isinstance(changes, list) else None
    return replace(
        order,
        id=order.id or event.task_id,
        state=_STATE_OF.get(event.kind, event.kind),
        messages=messages,
        start_head=start_head,
        done_head=done_head,
        done_changes=done_changes,
        model=model,
        effort=effort,
        begun=order.begun or event.kind != "canceled",
    )


def message_from(order: Order, actor: str) -> str | None:
    """Newest message from that actor -- otherwise None."""
    for who, text in reversed(order.messages):
        if who == actor:
            return text
    return None


def last_note(events: Iterable[Event]) -> Event | None:
    """The newest note among the events -- None when there is none."""
    notes = [event for event in events if event.kind == NOTE_KIND]
    return notes[-1] if notes else None


def undelivered(events: Iterable[Event]) -> list[Event]:
    """The addenda `report` has not handed the worker yet, oldest first."""
    waiting: list[Event] = []
    for event in events:
        if event.kind == ADDENDUM_KIND:
            waiting.append(event)
        elif event.kind == DELIVERED_KIND or event.payload.get(DELIVERED) is True:
            waiting.clear()
    return waiting


def addenda_lines(order: Order) -> list[str]:
    """What came in later for this order, one entry each, oldest first."""
    return [f"addendum to {order.id}, {at} <- {actor}: {text}" for at, actor, text in order.addenda]


def counted(orders: Iterable[Order]) -> list[Order]:
    """The orders a run counts: not one that was canceled before a worker began it."""
    return [order for order in orders if order.begun or order.state != "canceled"]


def newest_open(orders: Iterable[Order], agent: str) -> Order | None:
    """The one order this agent should look at -- or None.

    `ctx_task list` filtered server-side by the calling process's registered
    agent_id ("No tasks found for this agent", measured). A log of our own
    has no such filter, so it is spelled out here -- and stays a pure
    function over already-folded orders. The caller hands them in
    newest-first.
    """
    return next((o for o in orders if o.to_agent == agent and o.is_open), None)
