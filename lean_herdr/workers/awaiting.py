"""The wait mode: `lean-herdr dispatch <role> --await` waits for the event the worker writes itself.

Moved out of dispatch.py unchanged (spec A0 §5). This module imports from
dispatch; dispatch imports it only on the call, in main() -- a top-level
import there would close the cycle.
"""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.adapters import opencode, openrouter
from lean_herdr.adapters.bus import parse_time
from lean_herdr.adapters.dialogs import blocked_dialog
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.adapters.worktree import find_worktree
from lean_herdr.llm import llm
from lean_herdr.orders.ordercmd import order_result
from lean_herdr.orders.orderlog import Event, OrderLogError, read_events, state_dir
from lean_herdr.orders.orders import (
    QUIET_KINDS,
    Order,
    addenda_lines,
    counted,
    fold,
    last_note,
    message_from,
)
from lean_herdr.settings import AwaitSettings, LlmSettings, RoleSettings
from lean_herdr.workers.dispatch import agent_name, raw_agent_list

#: The wait mode asks the file, not the CLI: no process start per round.
POLL_INTERVAL_S = 1.0

#: `agent_gone` after this many answered rounds in a row without the worker (spec A 4).
GONE_ROUNDS = 2

#: The longest text of a note `no_reply` carries.
NOTE_MAX = 300

#: At most one ring per wait call, none for an order its worker already took up.
#: The payload lives in the order log.
#: Worded neutrally, because the same text also wakes a worker whose order
#: continues after a question -- then it is not new. English, like the role
#: prompt it is spoken into.
WAKE_PROMPT = (
    "Order {task_id} is waiting for you -- lean-herdr report next shows it, "
    "lean-herdr report show --task {task_id} its history."
)

#: Machine-readable verdict on the FIRST line of the completion message.
#: Replaces the bus field `category` that fell away: without it the
#: orchestrator would have to read prose to tell 'can be merged' from 'must
#: go back' -- exactly what this design rules out. `failed` will not do: a
#: reasoned rejection is not a failure. `VERDIKT:` is a protocol token, not
#: prose: .lean-ctx/lean-herdr/roles/reviewer.md writes exactly this literal, and every review
#: already written carries it -- so it stays as it is, English role prompts or
#: not. `VERDICT:` is deliberately NOT accepted.
VERDICT_RE = re.compile(r"VERDIKT:\s*(result|reject)\s*$")


@dataclass(frozen=True)
class AwaitRequest:
    role: str
    kind: str
    task_id: str
    worktree: str | None = None
    #: A fixed length for this call. None: the two limits of `[await]` end it.
    timeout_ms: int | None = None
    #: Run the cheap pre-review over the branch diff once the order is
    #: `completed`. Never a gate: only `reject` changes anything, and
    #: every failure of the pre-review's own machinery is `skipped`.
    prereview: bool = False


def verdict(message: str | None) -> str | None:
    """`VERDIKT: result` or `VERDIKT: reject` on the FIRST line -- else None.

    First line only, so that quoting the same words further down in the
    reasoning cannot flip the verdict.
    """
    lines = (message or "").lstrip().splitlines()
    hit = VERDICT_RE.match(lines[0]) if lines else None
    return hit.group(1) if hit else None


def order_verdict(order: Order) -> str | None:
    """The ruling of a completed order, from its worker's newest message -- else None.

    The one rule for the wait mode and for `lean-herdr overview`.
    """
    if order.state != "completed":
        return None
    return verdict(message_from(order, order.to_agent))


def _worker_root(worktree: str | None, *, herdr: Herdr, root: Path) -> Path:
    """The directory a worker of this dispatch runs in.

    The build mode splits its pane in `ensure_worktree(...)` and
    `claude_session_path()` slugs exactly that cwd into
    `~/.claude/projects/<slug>`. Looking for a worktree worker's error under
    the repo-root slug would never find it, and every crash would come back
    as `no_reply` -- which the orchestrator retries instead of escalating.

    Falls back to the root when the worktree cannot be resolved: a missing
    reason is bad, an exception out of the wait mode would be worse.

    Read-only: this only runs on the timeout path, purely to locate a log --
    never to fix the situation. It looks the branch up via `worktree_list()`
    / `find_worktree()` instead of `ensure_worktree()`, which would CREATE a
    worktree that a failed build or a cleaned-up workspace left missing. A
    wait call must not create anything as a side effect of diagnosing one.
    """
    if not worktree:
        return root
    try:
        entry = find_worktree(herdr.worktree_list(root), worktree)
        path = entry.get("path") if isinstance(entry, dict) else None
    except TypeError, AttributeError, KeyError:
        return root
    return Path(path) if path else root


def _result_for_state(order: Order) -> dict[str, Any] | None:
    """The return for this state -- or None if we keep waiting.

    `input-required` returns even though is_terminal() does not call it
    terminal: only the orchestrator can answer, and it is asleep inside
    this very call. Without this return the script would wait for
    something that cannot happen without it.
    """
    message = message_from(order, order.to_agent)
    if order.state == "completed":
        result = order_result(True, order.id, state=order.state, message=message or "")
        ruling = order_verdict(order)
        if ruling:
            result["verdict"] = ruling
        return result
    if order.state == "failed":
        return order_result(
            False,
            order.id,
            state=order.state,
            error=f"agent_failed: {message or 'no reason given'}",
        )
    if order.state == "canceled":
        return order_result(False, order.id, state=order.state, error="task_canceled")
    if order.state == "input-required":
        return order_result(
            False,
            order.id,
            state=order.state,
            error="input_required",
            message=message or "",
        )
    return None


def _rounds(order: Order, orders_dir: str | Path) -> list[Order]:
    """Every round of this order's work up to it, oldest first.

    A run names its work in every order. Outside of one each round names the order before it, a
    review of the work among them: what the same worker got is the work.
    """
    if order.plan is not None:
        # On the call: plancmd imports this module.
        from lean_herdr.plan.plancmd import same_work
        from lean_herdr.plan.target import plan_orders

        rounds = same_work(counted(plan_orders(order.plan, orders_dir=orders_dir)), order)
        own = next((n for n, one in enumerate(rounds, 1) if one.id == order.id), None)
        return rounds[:own]
    found, one = [order], order
    while one.after and one.after not in [seen.id for seen in found]:
        one = fold(read_events(one.after, orders=orders_dir))
        found.append(one)
    return [one for one in reversed(found) if one.to_agent == order.to_agent]


def _judged_by(order: Order, description: str, orders_dir: str | Path) -> str:
    """What the pre-review measures the diff by. Work that follows an addendum of any round is
    not to be rejected for it. A damaged order beside this one costs the other rounds alone."""
    try:
        rounds = _rounds(order, orders_dir)
    except OrderLogError:
        rounds = [order]
    return "\n".join([description, *(line for one in rounds for line in addenda_lines(one))])


def _note_age_min(note: Event | None, wall_now: float) -> int | None:
    """Whole minutes since the order's newest note -- None without one (spec A)."""
    stamp = None if note is None else parse_time(note.at)
    return None if stamp is None else int((wall_now - stamp.timestamp()) // 60)


def _note_text(note: Event | None) -> str | None:
    """What the note says, on one line of at most `NOTE_MAX` characters."""
    line = "" if note is None else " ".join(note.message.split())
    line = line if len(line) <= NOTE_MAX else line[: NOTE_MAX - 1].rstrip() + "…"
    return line or None


def _wait_end(
    started: float, quiet_since: float, timeout_ms: int | None, cfg: AwaitSettings
) -> tuple[float, dict[str, str]]:
    """When this wait ends on the monotonic clock, and what `no_reply` says about it.

    With `timeout_ms` the length is fixed and no `reason` is given. Without it the earlier of
    two limits counts: silence in the order, or the longest wait of one call.
    """
    if timeout_ms is not None:
        return started + timeout_ms / 1000.0, {}
    silent = quiet_since + cfg.note_max_age_min * 60.0
    longest = started + cfg.max_wait_min * 60.0
    if silent <= longest:
        return silent, {"reason": "silent"}
    return longest, {"reason": "max_wait"}


def await_task(
    req: AwaitRequest,
    *,
    herdr: Herdr,
    root: Path,
    orders_dir: str | Path | None = None,
    interval_s: float = POLL_INTERVAL_S,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.monotonic,
    settings: RoleSettings | None = None,
    runner: Any = subprocess.run,
    #: The HTTP injection for the pre-review's model call. `runner` above
    #: still drives `wt step diff`; without this second seam a
    #: `--prereview` test would reach the real network.
    request: Any = openrouter.request,
    #: `[llm]` out of the SAME file main() read for `settings`, and
    #: validated there -- so a wrong value is `config_error:` on stdout
    #: instead of a stderr line nobody reads. None means: no file was
    #: read, take the built-in constants.
    llm_cfg: LlmSettings | None = None,
    #: `[await]` out of the SAME file main() read for `settings`; None: the built-in values.
    await_cfg: AwaitSettings | None = None,
    #: Wall-clock seconds a note's `at` is aged against; `now` above stays monotonic.
    wall: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Wait for the event the worker writes itself.

    The waiting stays in the script: no CLI, no registration, no model step
    per round. Never raises; the result carries `ok`.

    The bell rings `order.to_agent` -- the name the order is actually
    addressed to, never one derived a second time here. `settings` and
    `--worktree` decide what `agent_name()` produces, and a `--await` call
    that spells either differently than the build call did would ring
    `builder` while the worker is `builder-feat-x`. `Herdr.run()` swallows
    every error and returns {} (herdr.py:52-70), so that miss is SILENT:
    the full timeout, then `no_reply`. One truth, not two (M3).

    The derivation stays as the fallback for the one moment no order names
    a worker yet -- a log whose first event is not `created`. A worker missing
    from two answered rounds of `agent list` in a row ends the wait with
    `agent_gone` -- `detail` carries its session's error when there is one.

    With `req.timeout_ms` a run-out wait ends at once with `no_reply`, a fresh progress note
    or not. Without it the wait ends after `note_max_age_min` without a new event in the
    order, or after `max_wait_min` in all, and `no_reply` names which one as `reason`. The
    silence counts from the start of this call, on the monotonic clock: neither a suspended
    machine nor a note from before the call ends it early. `no_reply` and `agent_error`
    carry `last_note_age_min`, None when the worker wrote none; `no_reply` also carries
    the text of that note as `last_note` and what herdr says of the agent as
    `agent_status`, None when it says nothing.
    """
    derived = agent_name(req.role, req.worktree, settings=settings)
    name = derived
    #: Every exit assigns it, so `finally` can add `bound` to whatever leaves (spec C 7).
    result: dict[str, Any] = {}
    try:
        try:
            # ONCE, before the loop. state_dir() resolves canonical_root()
            # through git; inside the loop that would be a subprocess per poll
            # round -- exactly the cost the wait mode exists to avoid.
            directory = orders_dir if orders_dir is not None else state_dir(root)
        except OrderLogError as exc:
            return (result := order_result(False, req.task_id, error=str(exc)))
        limits = await_cfg if await_cfg is not None else AwaitSettings()
        started = quiet_since = now()
        #: Events seen so far; None before the first round, whose events all predate the call.
        known: int | None = None
        has_rung, captured, rang_at, missing = False, False, 0.0, 0
        #: The worker's entry from the last answered round that listed it: the listing
        #: that ends the wait no longer does, and claude's session id lives in it.
        seen: dict[str, Any] | None = None
        state = ""
        while True:
            try:
                events = read_events(req.task_id, orders=directory)
            except OrderLogError as exc:
                return (result := order_result(False, req.task_id, error=str(exc)))
            if not events:
                # The orchestrator wrote the `created` event BEFORE this call,
                # and append() renames the finished file into place before it
                # returns. Nothing here means the id is wrong -- waiting will
                # not change that.
                return (result := order_result(False, req.task_id, error="task_not_found"))
            order = fold(events)
            state = order.state
            name = order.to_agent or derived
            outcome = _result_for_state(order)
            if outcome is not None:
                if req.prereview and order.state == "completed":
                    # Beside `verdict`, never instead of it: that key belongs
                    # to the strong reviewer and its VERDIKT: protocol, and a
                    # second writer on it would be exactly the confusion
                    # VERDICT_RE exists to prevent.
                    worktrees = herdr.worktree_list(root)
                    description = order.description
                    judged: dict[str, Any] = {}
                    if order.plan is not None:
                        # Imported on the call: plancmd imports this module, directly
                        # and through planrun.
                        from lean_herdr.plan.plancmd import prereview_input

                        chosen = prereview_input(
                            order,
                            root=root,
                            branch=req.worktree,
                            worktree_list=worktrees,
                            runner=runner,
                        )
                        if chosen.skip is not None:
                            outcome.update({"prereview": "skipped", "prereview_note": chosen.skip})
                            return (result := outcome)
                        description = chosen.order
                        judged = {"base": chosen.base, "plan": chosen.plan}
                    elif order.target:
                        judged = {"base": order.target}
                    outcome.update(
                        llm.prereview_result(
                            _judged_by(order, description, directory),
                            branch=req.worktree,
                            worktree_list=worktrees,
                            settings=llm_cfg,
                            runner=runner,
                            request=request,
                            **judged,
                        )
                    )
                return (result := outcome)
            # One `agent list` per round, read raw: a round herdr did not answer counts for
            # nothing, two answered rounds in a row without the worker end the wait (spec
            # A 4) -- a pane closed by hand, a crash, a worker never built. The same listing
            # tells a dialog, BEFORE the bell: `agent prompt` types into the pane, and typed
            # into a dialog it would answer it.
            # Raw: `Herdr.agent_list()` turns a dead socket into `[]`, every agent gone.
            listing = raw_agent_list(herdr)
            if listing is not None:
                entry = next((a for a in listing if a.get("name") == name), None)
                missing = 0 if entry is not None else missing + 1
                seen = entry if entry is not None else seen
                if missing >= GONE_ROUNDS:
                    worker = _worker_root(req.worktree, herdr=herdr, root=root)
                    # opencode reads its session from `<name>.session`, not the listing.
                    last = [seen] if seen is not None and req.kind != "opencode" else listing
                    detail = opencode.last_error(
                        herdr, req.kind, name, last, worker, role=req.role, rang_at=rang_at
                    )
                    gone = {"detail": detail} if detail else {}
                    return (
                        result := order_result(
                            False, req.task_id, state=state, error="agent_gone", **gone
                        )
                    )
            dialog = blocked_dialog(herdr, name=name, listing=listing or [])
            if dialog is not None:
                return (
                    result := order_result(
                        False, req.task_id, state=state, error="agent_blocked", dialog=dialog
                    )
                )
            if not has_rung:
                # Exactly once, and without --wait: whoever sleeps through the
                # first ring will not wake for the second. That is what the
                # timeout is for. A follow-up wait on an order its worker already
                # took up -- the newest event is the worker's own `working` -- rings
                # nothing: the typed prompt would queue a second turn behind the
                # running one (spec C 4). After `answered` the worker waits for it.
                has_rung = True
                # `rang_at` floors `last_error`'s store search. Without a bell of this call's own
                # it is the order's `created` event: the first wait's bell made its session later.
                stamp = parse_time(events[0].at) if events[0].kind == "created" else None
                rang_at = stamp.timestamp() if stamp else 0.0
                # A note is the worker's own word that it runs, and an addendum rang on its own:
                # neither is the newest event here.
                newest = next((e.kind for e in reversed(events) if e.kind not in QUIET_KINDS), "")
                if newest != "working":
                    # Wall-clock seconds, taken BEFORE the bell: the session the typed
                    # prompt creates must not predate them (`last_error` compares).
                    rang_at = time.time()
                    herdr.agent_prompt(name, WAKE_PROMPT.format(task_id=req.task_id), wait=False)
            elif req.kind == "opencode" and not captured:
                # The order's session, from the pane's server, once it runs -- only reads.
                captured = opencode.capture_session(herdr, name) is not None
            moment = now()
            if known is not None and len(events) != known:
                quiet_since = moment
            known = len(events)
            ends_at, reason = _wait_end(started, quiet_since, req.timeout_ms, limits)
            if moment >= ends_at:
                break
            sleep(interval_s)

        # No state change before the deadline. The truth lives in the session
        # store, not in the lifecycle (H1): a crashed worker leaves the task
        # sitting on `created` or `working`.
        newest_note = last_note(events)
        note: dict[str, Any] = {"last_note_age_min": _note_age_min(newest_note, wall())}
        listing, worker = herdr.agent_list(), _worker_root(req.worktree, herdr=herdr, root=root)
        error = opencode.last_error(
            herdr, req.kind, name, listing, worker, role=req.role, rang_at=rang_at
        )
        if error:
            return (
                result := order_result(
                    False, req.task_id, state=state, error=f"agent_error: {error}", **note
                )
            )
        entry = next((a for a in listing if a.get("name") == name), {})
        note |= {
            "last_note": _note_text(newest_note),
            "agent_status": entry.get("agent_status") or None,
        }
        return (
            result := order_result(
                False, req.task_id, state=state, error="no_reply", **note, **reason
            )
        )
    finally:
        # Every exit, opencode's only: the order's session -- from the start, or captured in a
        # round above -- is bound to its agent, so part D can read its requests (spec 7.2). The
        # hook reads `<name>.session` alone: a blocked agent is bound like any other (D27).
        # Its answer rides on the result as `bound`; None for claude (spec C 7).
        bound = None
        if req.kind == "opencode":
            from lean_herdr.providers import hooks

            bound = hooks.bind(name)
        result["bound"] = bound
