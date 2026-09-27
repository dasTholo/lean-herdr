"""One dispatch = one call.

Pure mechanics: the script asks no model and makes no assignment decision.
Who gets which task is decided by the orchestrator, before it comes in
here.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from lean_herdr import llm
from lean_herdr.adapters import opencode, openrouter
from lean_herdr.adapters.bus import (
    BusError,
    agents_in_registry,
    canonical_root,
    parse_time,
    read_registry,
)
from lean_herdr.adapters.dialogs import BLOCKED, blocked_dialog, dialog_text
from lean_herdr.adapters.herdr import (
    FIRST_START_TIMEOUT_MS,
    Herdr,
    timeout_ms_for,
)
from lean_herdr.adapters.join import resolve_agent_id
from lean_herdr.adapters.leanctx import LeanCtx
from lean_herdr.adapters.worktree import (
    WorktreeOpenFailed,
    WorktrunkMissing,
    anchor_pane,
    ensure_worktree,
    find_worktree,
)

# The write path lives next door since this file grew past comfort (plan 3g).
# Not because it crossed the 800-production-LOC ceiling -- it never has; the
# split happened at 371 production LOC and the file has been readable since.
# `order_result` went with it -- both sides need that result shape, and
# keeping it here would have made the import circular. Public, not
# `_await_result`: a name imported across a module boundary must not claim
# to be private, and the shape serves the write path as much as the wait.
from lean_herdr.orders.ordercmd import (
    ORCHESTRATOR_AGENT,
    OrderRequest,
    answer_order,
    cancel_order,
    create_order,
    order_result,
    plan_flag_problem,
)
from lean_herdr.orders.orderlog import OrderLogError, lean_ctx_data_dir, read_events, state_dir
from lean_herdr.orders.orders import Order, fold, message_from
from lean_herdr.settings import (
    DEFAULT_PROFILE,
    KINDS,
    PROFILE_BY_ROLE,
    ROLE_RE,
    SETTINGS_PATH,
    LlmSettings,
    ProvidersSettings,
    RoleSettings,
    SettingsError,
    claude_settings_path,
    llm_settings,
    llm_settings_layered,
    model_warnings,
    providers_settings,
    read_settings,
    role_for_work,
    role_problem,
    role_prompt_path,
    settings_for,
)

#: Derived, not copied: production reads `cfg.ready_timeout_s`, so a second
#: literal here would drift away from the real default unnoticed.
AGENT_READY_TIMEOUT_S = RoleSettings.ready_timeout_s
AGENT_READY_INTERVAL_S = 0.5

#: The wait mode asks the file, not the CLI: no process start per round.
POLL_INTERVAL_S = 1.0

#: The two variables the build mode stamps on the pane it splits and
#: `lean-herdr report` reads back out of its environment. ONE definition each
#: (M3): report.py IMPORTS these names rather than spelling the strings a
#: second time, and the `env=` dict of the pane split below is built from
#: them. A second spelling on either side is silent in the worst way --
#: the pane carries one variable, the worker reads another, every order
#: runs into the void and the wait mode reports `no_reply`.
AGENT_ENV = "LEAN_HERDR_AGENT"
ROLE_ENV = "LEAN_CTX_ROLE"

#: How long `--await` waits without the flag. One value for the parser AND
#: for AwaitRequest -- two copies would drift apart unnoticed.
DEFAULT_TIMEOUT_MS = 300_000

#: At most one ring per wait call, none for an order its worker already took up.
#: The payload lives in the order log.
#: Worded neutrally, because the same text also wakes a worker whose order
#: continues after a question -- then it is not new. English, like the role
#: prompt it is spoken into.
WAKE_PROMPT = (
    "Order {task_id} is waiting for you -- lean-herdr report next shows it, "
    "lean-herdr report show --task {task_id} its history."
)

#: Words the positional slot takes INSTEAD of a role. They write into the
#: log: no worker, no kind, no model, no worktree. Every other value is a
#: role and builds one or waits for one. (`remember` joins them in task 5.)
LOG_COMMANDS = ("order", "answer", "cancel", "remember")

#: Machine-readable verdict on the FIRST line of the completion message.
#: Replaces the bus field `category` that fell away: without it the
#: orchestrator would have to read prose to tell 'can be merged' from 'must
#: go back' -- exactly what this design rules out. `failed` will not do: a
#: reasoned rejection is not a failure. `VERDIKT:` is a protocol token, not
#: prose: .lean-ctx/lean-herdr/roles/reviewer.md writes exactly this literal, and every review
#: already written carries it -- so it stays as it is, English role prompts or
#: not. `VERDICT:` is deliberately NOT accepted.
VERDICT_RE = re.compile(r"VERDIKT:\s*(result|reject)\s*$")

#: herdr's agent names are `[a-z][a-z0-9_-]{0,31}`: 32 characters at most. A longer
#: name is refused by herdr after the pane already exists, so `_build` checks first.
HERDR_NAME_MAX = 32

#: A project's own binaries for its workers -- `bin/pylsp` for Python. Present, the
#: directory goes in front of the worker pane's PATH; absent, the PATH stays as it is.
WORKER_BIN = Path(".lean-ctx") / "lean-herdr" / "bin"


@dataclass(frozen=True)
class DispatchRequest:
    role: str
    kind: str
    model: str
    role_file: Path
    worktree: str | None = None
    profile: str | None = None


def profile_for(
    role: str, override: str | None = None, *, settings: RoleSettings | None = None
) -> str:
    """CLI flag beats file beats built-in default."""
    return (
        override
        or (settings or RoleSettings(profile=PROFILE_BY_ROLE.get(role, DEFAULT_PROFILE))).profile
    )


def agent_name(
    role: str, worktree: str | None = None, *, settings: RoleSettings | None = None
) -> str:
    """The reuse key is (branch, role), never the branch alone.

    One worktree carries several workers -- builder and reviewer -- and a
    reviewer dispatch onto the same branch must never hit the running
    builder. That the template carries both placeholders is checked by
    settings.py at load time; here they are only filled in.
    """
    if not worktree:
        return role
    template = (settings or RoleSettings()).name_template
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", worktree).strip("-").lower()
    return template.format(role=role, branch=slug)


def agent_args(kind: str, model: str, role_file: Path, role: str, *, root: Path) -> list[str]:
    """Native arguments. Role prompts travel as a FILE, never as text (H2).

    A claude worker is told the ROLE through its native arguments, never the
    prompt file's stem: an `--role-file` override changes the prompt and
    nothing else. It also gets its role's settings file -- `deny` beats every
    `allow` from every source, so that file can only narrow what
    `.claude/settings.json` grants. opencode's native arguments carry no role
    at all (`[]`, below); it travels instead through `opencode.start(role=...)`.
    """
    if kind == "claude":
        return [
            "--model",
            model,
            "--append-system-prompt-file",
            str(role_file),
            "--settings",
            str(claude_settings_path(root, role)),
        ]
    if kind == "opencode":
        # opencode 2.0's TUI refuses `--model` and `--agent`: the first session,
        # created over the pane's server, carries both (`opencode.start`). The
        # role prompt hangs on agent.<role>.prompt in opencode.jsonc.
        return []
    raise ValueError(f"unknown kind: {kind}")


def default_registry_path() -> Path:
    """The registry inside the SAME lean-ctx install the rest of us read.

    `bus.REGISTRY_PATH` is the hardcoded XDG default, while
    `orderlog.lean_ctx_data_dir()` honours `LEAN_CTX_DATA_DIR`, a legacy
    `~/.lean-ctx` and `XDG_*`. Both name the same `agents/` directory, so
    without this the build mode read an absent registry -- a full
    `ready_timeout_s` stall ending in `no_agent_id`.

    One resolution, not two (M3): this builds on the same function
    `orderlog.state_dir()` builds on, never on a second copy of the
    precedence.
    """
    return lean_ctx_data_dir() / "agents" / "registry.json"


def wait_for_agent_id(
    herdr: Herdr,
    name: str,
    *,
    registry_path: str | Path | None = None,
    timeout_s: float = AGENT_READY_TIMEOUT_S,
    interval_s: float = AGENT_READY_INTERVAL_S,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.monotonic,
    exclude: str | None = None,
) -> str | None:
    """Wait for the MCP server of the freshly started agent.

    Blocks in the shell call, not in the model -- that is the cheap part.

    `exclude` is the agent_id a reload left behind (spec 6.5): lean-ctx starts anew on
    `location/reload`, and its old registry entry outlives the old process for a moment,
    so only ANOTHER id is the reloaded one.
    """
    path = registry_path if registry_path is not None else default_registry_path()
    deadline = now() + timeout_s
    while True:
        agents = herdr.agent_list()
        pane = next((a.get("pane_id") for a in agents if a.get("name") == name), None)
        if pane:
            info = herdr.pane_process_info(str(pane))
            try:
                registry = read_registry(path)
            except BusError:
                registry = {}
            agent_id = resolve_agent_id(agents, info, agents_in_registry(registry), name=name)
            if agent_id and agent_id != exclude:
                return agent_id
        if now() >= deadline:
            return None
        sleep(interval_s)


def _result(ok: bool, pane: str | None, agent_id: str | None, **rest: Any) -> dict[str, Any]:
    return {"ok": ok, "pane": pane, "agent_id": agent_id, **rest}


def dispatch(
    req: DispatchRequest,
    *,
    herdr: Herdr,
    root: Path,
    cwd: Path | None = None,
    registry_path: str | Path | None = None,
    waiter: Callable[..., str | None] = wait_for_agent_id,
    settings: RoleSettings | None = None,
    providers_cfg: ProvidersSettings | None = None,
) -> dict[str, Any]:
    """Build one worker. Never raises; the result carries `ok`.

    Creates NO task and does not wait. This process can do neither:
    `ctx_task create` requires a registered, long-lived MCP agent
    (tools/ctx_task.rs:12), and a `lean-ctx call` is exactly not that.

    Per worker, the worst case now costs FIRST_START_TIMEOUT_MS (12 s) plus
    the interrupt deadline (PANE_FREE_TIMEOUT_S, 6 s) plus `ready_timeout_s`
    for the second attempt plus `ready_timeout_s` again for the waiter --
    about 108 s at the 45 s default. An opencode worker pays for its server
    before the TUI starts: up to two attempts, each a `verify` of up to
    `ready_timeout_s` plus the first session's SESSION_TIMEOUT_S (12 s) --
    2 x (45 + 12) = 114 s more at the default, about 222 s in all. And the
    orchestrator builds its workers serially, one `dispatch()` call after
    another. That is deliberate, the same trade `start_orchestrator` makes
    for the same reason: a warm project pays none of it, because the first
    attempt carries and the rest of the chain never runs.
    """
    cfg = settings or RoleSettings(profile=PROFILE_BY_ROLE.get(req.role, DEFAULT_PROFILE))
    name = agent_name(req.role, req.worktree, settings=cfg)
    target_cwd = cwd if cwd is not None else root
    # None means: split in our own workspace (--current). Only the worktree
    # case sets an anchor.
    target_pane: str | None = None
    if req.worktree:
        try:
            target = ensure_worktree(req.worktree, herdr=herdr, cwd=root)
        except WorktrunkMissing:
            return _result(False, None, None, error="worktrunk_missing")
        except WorktreeOpenFailed as exc:
            # Do not carry on: a pane in the right directory that teardown
            # does not know about is worse than a clean abort.
            return _result(False, None, None, error=f"worktree_open_failed: {exc}")
        target_cwd = target.path
        target_pane = anchor_pane(herdr, target.workspace_id)
        if target_pane is None:
            return _result(False, None, None, error="no_anchor_pane")

    # On the call, never at module level (spec 1.3): `report` imports this module on
    # every worker step. `feedback` answers only for opencode on an `openrouter/` model.
    from lean_herdr.providers import hooks

    feedback: dict[str, Any] | None = None
    exclude: str | None = None
    existing = next((a for a in herdr.agent_list() if a.get("name") == name), None)
    if existing:
        pane = str(existing.get("pane_id") or "")
        # `/clear` goes in through `agent prompt`, which types into the pane: into a
        # waiting dialog it would answer it. The listing in hand already says so.
        if existing.get("agent_status") == BLOCKED:
            return _result(
                False, pane, None, error="agent_blocked", dialog=dialog_text(herdr, pane)
            )
        # Reset between two tasks: /clear caps the context at the base load
        # and triggers NO lifecycle change (H4). opencode drops its session file first.
        if req.kind == "opencode":
            # A changed target order reloads the pane's server first (spec 6.5): the reload
            # answers once the locations are rebuilt, so the session after /clear starts on
            # the new services. lean-ctx starts anew with it -- `exclude` is its old agent_id.
            registry = registry_path if registry_path is not None else default_registry_path()
            reused = hooks.reuse(
                herdr, existing, req.role, req.model, providers_cfg, registry_path=registry
            )
            feedback, exclude = reused.providers, reused.exclude
        opencode.clear(herdr, req.kind, name)
    else:
        # opencode only: a password and a port for the pane's server, and the role's
        # target order (spec 6.5). The config path rides on the split's env below; the
        # password never does.
        launch = opencode.NO_SERVER
        if req.kind == "opencode":
            launch, feedback = hooks.launch(root, name, req.role, req.model, providers_cfg)
        pane = (
            herdr.pane_split(
                target_cwd,
                pane=target_pane,
                direction=cfg.direction,
                ratio=cfg.ratio,
                focus=cfg.focus,
                env={
                    "LEAN_CTX_TOOL_PROFILE": profile_for(req.role, req.profile, settings=cfg),
                    ROLE_ENV: req.role,
                    # The worker's own name, so `lean-herdr report` does not have to
                    # derive it. Derivation from role plus branch disagrees with
                    # this side whenever the dispatch carried no `--worktree`:
                    # here the agent is `builder`, there it would be
                    # `builder-feat-x`, and an order under the wrong name
                    # reaches nobody.
                    AGENT_ENV: name,
                    **launch.env,
                },
            )
            or ""
        )
        if not pane:
            return _result(False, None, None, error="pane_split_failed")

        bin_dir = root / WORKER_BIN
        # Typed into the pane's shell rather than passed as `pane split --env PATH=...`:
        # zsh's startup files put their own directories in front of an inherited PATH,
        # and a line typed right after the split runs after them (measured 2026-09-15).
        # The agent and its lean-ctx server inherit the result. POSIX syntax: zsh, bash.
        # The password line follows, both before the server; either failing starts nothing.
        path_line = f'export PATH={shlex.quote(str(bin_dir))}:"$PATH"' if bin_dir.is_dir() else ""
        for line in (path_line, launch.setup):
            if line and not herdr.pane_run(pane, line):
                return _result(False, pane, None, error="pane_run_failed")
        started = opencode.start(
            herdr,
            name,
            launch,
            pane=pane,
            agent_args=agent_args(req.kind, req.model, req.role_file, req.role, root=root),
            role=req.role,
            model=req.model,
            cwd=target_cwd,
            retry=True,
            verify_timeout_s=cfg.ready_timeout_s,
            kind=req.kind,
            first_timeout_ms=FIRST_START_TIMEOUT_MS,
            retry_timeout_ms=timeout_ms_for(cfg.ready_timeout_s),
            blocked=lambda started_pane: blocked_dialog(herdr, pane=started_pane),
        )
        if not started["ok"]:
            # `agent_start_failed` is Herdr refusing after 0.0 s;
            # `opencode_stuck` is opencode's first bootstrap in this project
            # hanging, twice. ONE mechanism with `workspace up` -- a worktree
            # is a new project to opencode, so a worker meets the very same
            # hang the orchestrator does. `agent_blocked` carries the `dialog`
            # a human has to answer; nothing here answers it.
            # `opencode_no_server` / `opencode_no_session`: the pane's server
            # stayed silent or made no first session, on two ports.
            rest = {key: value for key, value in started.items() if key != "ok"}
            return _result(False, pane, None, **rest)

    extra = {} if feedback is None else {"providers": feedback}
    agent_id = waiter(
        herdr, name, registry_path=registry_path, timeout_s=cfg.ready_timeout_s, exclude=exclude
    )
    if not agent_id:
        return _result(False, pane, None, error="no_agent_id", **extra)
    # This is the end. The orchestrator creates the order itself, with
    # exactly this `agent` as `--to`: the worker resolves the very same name
    # out of its environment, so the two sides cannot drift. `agent_id`
    # stays in the answer as the readiness receipt -- the agent came up and
    # registered with lean-ctx -- and for the escalation line of the role
    # prompt.
    return _result(True, pane, agent_id, agent=name, **extra)


@dataclass(frozen=True)
class AwaitRequest:
    role: str
    kind: str
    task_id: str
    worktree: str | None = None
    timeout_ms: int = DEFAULT_TIMEOUT_MS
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


def _worker_root(worktree: str | None, *, herdr: Herdr, root: Path) -> Path:
    """The directory a worker of this dispatch runs in.

    The build mode splits its pane in `ensure_worktree(...).path` and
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
        ruling = verdict(message)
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
    a worker yet -- a log whose first event is not `created`.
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
        deadline = now() + req.timeout_ms / 1000.0
        has_rung, captured, rang_at = False, False, 0.0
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
                        from lean_herdr.plancmd import prereview_input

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
                    outcome.update(
                        llm.prereview_result(
                            description,
                            branch=req.worktree,
                            worktree_list=worktrees,
                            settings=llm_cfg,
                            runner=runner,
                            request=request,
                            **judged,
                        )
                    )
                return (result := outcome)
            dialog = blocked_dialog(herdr, name=name)
            if dialog is not None:
                # Every round, and BEFORE the bell: `agent prompt` types into the pane,
                # and typed into a dialog it would answer it. The worker waits for a
                # human -- one `agent list` per round is the price of saying so now
                # instead of `no_reply` after the deadline.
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
                if events[-1].kind != "working":
                    # Wall-clock seconds, taken BEFORE the bell: the session the typed
                    # prompt creates must not predate them (`last_error` compares).
                    rang_at = time.time()
                    herdr.agent_prompt(name, WAKE_PROMPT.format(task_id=req.task_id), wait=False)
            elif req.kind == "opencode" and not captured:
                # The order's session, from the pane's server, once it runs -- only reads.
                captured = opencode.capture_session(herdr, name) is not None
            if now() >= deadline:
                break
            sleep(interval_s)

        # No state change before the deadline. The truth lives in the session
        # store, not in the lifecycle (H1): a crashed worker leaves the task
        # sitting on `created` or `working`.
        listing, worker = herdr.agent_list(), _worker_root(req.worktree, herdr=herdr, root=root)
        error = opencode.last_error(
            herdr, req.kind, name, listing, worker, role=req.role, rang_at=rang_at
        )
        if error:
            return (
                result := order_result(
                    False, req.task_id, state=state, error=f"agent_error: {error}"
                )
            )
        return (result := order_result(False, req.task_id, state=state, error="no_reply"))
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


def remember_branch(
    key: str,
    value: str,
    *,
    root: Path,
    client: LeanCtx | None = None,
) -> dict[str, Any]:
    """The orchestrator's ONE entry for a finished branch. Never raises.

    Not `ok: false` when lean-ctx is missing: a memory entry is not the
    deliverable, and a failed dispatch at the very end of a green branch
    would read like a failed branch. The reason travels in `remembered`.
    """
    ctx = client or LeanCtx(root)
    answer = ctx.knowledge_remember(key=key, value=value)
    return {
        "ok": True,
        "key": key,
        "remembered": answer.ok,
        **({} if answer.ok else {"reason": answer.error or "unknown"}),
    }


class UsageError(Exception):
    """A parser complaint -- raised instead of ending the process."""


class _Parser(argparse.ArgumentParser):
    """argparse ends a usage error with exit 2 and one line on stderr.

    Same reason as missing_flags(): the orchestrator reads `ok` on stdout and
    would see no output at all. A missing `--kind`, a missing `role`, an
    invalid choice and an unknown flag all run through error(), so redirecting
    it alone gives every operator error one shape. `--help` goes through
    exit(), not error(), and stays untouched.
    """

    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="lean-herdr dispatch", description="Build or wait -- one call.")
    p.add_argument(
        "command",
        nargs="?",
        default=None,
        help="a role -- builder | reviewer | orchestrator | … -- or order | answer | cancel | remember",
    )
    # A role or --work, exactly one; role_or_work() says which is wrong. Not
    # argparse: a JSON line, not exit 2.
    p.add_argument("--work", default=None, help="a kind of work; [routing] names its role")
    # No longer `required=True`: `order` and `cancel` take no kind, and
    # argparse would refuse a perfectly valid call. missing_flags() enforces it
    # for the two modes that DO need it -- there it answers with a JSON line
    # instead of exit 2.
    p.add_argument("--kind", default=None, choices=KINDS)
    # `--await` would yield the dest `await` -- a keyword, unreachable as
    # args.await. The dest MUST be set.
    p.add_argument(
        "--await",
        dest="waiting",
        action="store_true",
        help="wait for a task to finish instead of building a worker",
    )
    p.add_argument("--task-id", default=None, help="required with --await")
    p.add_argument("--model", default=None, help="required in build mode")
    p.add_argument(
        "--role-file",
        default=None,
        type=Path,
        help="build mode: the prompt file; default .lean-ctx/lean-herdr/roles/<role>.md",
    )
    p.add_argument("--worktree", default=None, help="branch; the pane runs in its worktree")
    p.add_argument(
        "--prereview",
        action="store_true",
        help="only with --await and --worktree: judge the branch diff first",
    )
    p.add_argument("--profile", default=None, help="overrides the role's default profile")
    # `default=None`, not the number: only that tells a `--timeout-ms` given
    # in build mode from one left out. main() fills the value in.
    p.add_argument(
        "--timeout-ms",
        type=int,
        default=None,
        help=f"only with --await (default {DEFAULT_TIMEOUT_MS})",
    )
    p.add_argument("--to", default=None, help="required with `order`: the worker's agent name")
    p.add_argument("--after", default=None, help="only with `order`: the predecessor's task id")
    p.add_argument("--message", default=None, help="required with `order` and `cancel`")
    # `--from` needs `dest=` for the same reason as `--await`: `from` is a
    # keyword and would be unreachable as args.from.
    p.add_argument(
        "--from",
        dest="from_agent",
        default=None,
        help=f"the sender stamped into the event (default {ORCHESTRATOR_AGENT})",
    )
    p.add_argument("--key", default=None, help="required with `remember`")
    p.add_argument(
        "--plan", default=None, help="only with `order`: the plan slug this order belongs to"
    )
    p.add_argument(
        "--step",
        default=None,
        help="only with `order`: plan | plan-review | implement | review; without --plan implement | review",
    )
    p.add_argument(
        "--plan-task", default=None, help="only with `order --plan`: the task number, or branch"
    )
    p.add_argument("--spec", default=None, help="only with `order --step plan`: the spec to plan")
    return p


def _given(*pairs: tuple[str, Any]) -> str:
    """The flags of that list that were actually given, as one phrase."""
    return " and ".join(flag for flag, value in pairs if value is not None)


def role_or_work(args: argparse.Namespace) -> str | None:
    """A role name or `--work`, exactly one. The complaint, or None.

    Checked before the config is read, unlike missing_flags(): no file can
    answer it, and `--work` has to become a role before settings_for() can read
    that role's table. With a log command `--work` is a stray flag like any other.
    """
    if args.command in LOG_COMMANDS:
        return f"`{args.command}` does not take --work" if args.work is not None else None
    if args.command is None and args.work is None:
        return "name a role or --work"
    if args.command is not None and args.work is not None:
        return f"name a role or --work, not both: {args.command} and --work {args.work}"
    return None


def _check_role_name(role: str) -> None:
    """`role` names a worker `dispatch` could build -- or a UsageError.

    Neither the positional slot nor a role `--work` resolves to is held to
    `ROLE_RE` anywhere upstream, and the role becomes part of two paths
    (`role_prompt_path`, `claude_settings_path`) before `dispatch()` ever
    opens a worktree or a pane -- a `../../..` in it reaches outside them.
    Equal to `ORCHESTRATOR_AGENT`, it would additionally name the started
    agent like the running orchestrator: `dispatch()` reuses ANY existing
    agent under the name it is given and sends it `/clear` (this module,
    `existing`), so a build under that name would silence the orchestrator
    instead of starting a worker.
    """
    if not ROLE_RE.fullmatch(role):
        raise UsageError(f"'{role}' is no role name")
    if role == ORCHESTRATOR_AGENT:
        raise UsageError(f"'{role}' is the orchestrator's agent name, not a role")


def missing_flags(args: argparse.Namespace) -> str | None:
    """Mode-dependent flag validation -- deliberately NOT via argparse.

    `required=True` ends the process with exit 2 and one line on stderr.
    The orchestrator reads `ok` on stdout; a typo would look to it like no
    output at all. The same holds for the flags of the OTHER modes:
    argparse accepts every one of them everywhere, and the mode that does
    not read them drops them without a word -- `--timeout-ms` in build
    mode, though its own help says "only with --await", and
    `--model`/`--role-file`/`--profile` under `--await`. A non-positive
    `--timeout-ms` bought exactly one ring and an immediate `no_reply`.
    """
    if args.command in LOG_COMMANDS:
        if args.waiting:
            return f"`{args.command}` does not take --await"
        stray = _given(
            ("--kind", args.kind),
            ("--model", args.model),
            ("--role-file", args.role_file),
            ("--profile", args.profile),
            ("--worktree", args.worktree),
            ("--timeout-ms", args.timeout_ms),
            # `store_true` hands out False, not None -- `or None` is what
            # makes _given() see it at all.
            ("--prereview", args.prereview or None),
        )
        if stray:
            return f"`{args.command}` does not take {stray}"
        if args.key and args.command != "remember":
            return "--key belongs to `remember`"
        if args.command == "order":
            stray = _given(("--task-id", args.task_id))
            if stray:
                return f"`{args.command}` does not take {stray}"
            missing = [
                flag
                for flag, value in (("--to", args.to), ("--message", args.message))
                if not value
            ]
            if missing:
                return f"order needs {' and '.join(missing)}"
            return plan_flag_problem(args.plan, args.step, args.plan_task, args.spec)
        plan_flags = _given(
            ("--plan", args.plan),
            ("--step", args.step),
            ("--plan-task", args.plan_task),
            ("--spec", args.spec),
        )
        if plan_flags:
            return f"`{args.command}` does not take {plan_flags}"
        if args.command == "remember":
            stray = _given(
                ("--task-id", args.task_id),
                ("--to", args.to),
                ("--after", args.after),
                ("--from", args.from_agent),
            )
            if stray:
                return f"`{args.command}` does not take {stray}"
            missing = [
                flag
                for flag, value in (
                    ("--key", args.key),
                    ("--message", args.message),
                )
                if not value
            ]
            return f"remember needs {' and '.join(missing)}" if missing else None
        # answer and cancel: same two flags, and neither takes --to/--after.
        stray = _given(("--to", args.to), ("--after", args.after))
        if stray:
            return f"`{args.command}` does not take {stray}"
        missing = [
            flag
            for flag, value in (
                ("--task-id", args.task_id),
                ("--message", args.message),
            )
            if not value
        ]
        return f"{args.command} needs {' and '.join(missing)}" if missing else None
    # The role modes take none of the log commands' flags. Worded
    # generically, not as a list: the list grows (task 5 adds --key) and an
    # enumeration would be wrong the next time.
    stray = _given(
        ("--to", args.to),
        ("--after", args.after),
        ("--message", args.message),
        ("--from", args.from_agent),
        ("--key", args.key),
        ("--plan", args.plan),
        ("--step", args.step),
        ("--plan-task", args.plan_task),
        ("--spec", args.spec),
    )
    if stray:
        return f"{stray} belongs to a log command"
    if not args.kind:
        return "--kind is required"
    if args.waiting:
        if not args.task_id:
            return "--await needs --task-id"
        stray = _given(
            ("--model", args.model),
            ("--role-file", args.role_file),
            ("--profile", args.profile),
        )
        if stray:
            return f"--await does not take {stray}"
        if args.timeout_ms is not None and args.timeout_ms <= 0:
            return f"--timeout-ms must be positive, not {args.timeout_ms}"
        if args.prereview and not args.worktree:
            return "--prereview needs --worktree"
        return None
    if not args.model:
        return "build mode needs --model"
    # `--task-id` belongs to `--await`; in build mode argparse takes it and
    # the mode drops it without a word. Last gap of the stray-flag doctrine.
    stray = _given(
        ("--task-id", args.task_id),
        ("--timeout-ms", args.timeout_ms),
        ("--prereview", args.prereview or None),
    )
    return f"build mode does not take {stray}" if stray else None


def _build(
    args: argparse.Namespace, root: Path, raw: dict[str, Any], settings: RoleSettings
) -> dict[str, Any]:
    """`main`'s build branch: resolve the prompt, check it can run, then dispatch.

    A PURE move out of `main` (M3) -- the file had grown past comfort with the
    build branch nested five levels deep. Identical behavior, identical answers.
    """
    # Against the ROOT, not $PWD: claude resolves a relative prompt path in
    # the pane's cwd, and that is the worktree, which need not carry the
    # file. An absolute --role-file passes through `/` untouched.
    prompt = root / args.role_file if args.role_file else role_prompt_path(root, args.command)
    # Before dispatch(), so before ensure_worktree and `pane split`: a
    # worker without its prompt or its runtime's file is a pane that
    # starts, never reports, and costs the orchestrator a `no_reply`.
    problem = role_problem(root, args.command, args.kind, prompt)
    if problem:
        return {"ok": False, "error": f"config_error: {problem}"}
    name = agent_name(args.command, args.worktree, settings=settings)
    if len(name) > HERDR_NAME_MAX:
        return {
            "ok": False,
            "error": (
                f"config_error: agent name {name!r} has {len(name)} characters, "
                f"herdr allows {HERDR_NAME_MAX}"
            ),
        }
    # Additive, and only where a reader exists: the orchestrator reads the
    # dispatch line of the role behind `review` or `plan-review` -- by `--work`
    # or by that role's name -- and each carries only the warnings that name it
    # as the checker, `[roles.<role>]`. `ok` is untouched: a warning, never a
    # refusal. Computed BEFORE dispatch(): `model_warnings` reads the table of
    # every OTHER routed role too, but only when a checker has a model AND does
    # not set `shares_reviewed_model` -- otherwise it returns before touching
    # them. Only then can a broken routed table stop the call while no pane
    # exists yet, instead of costing the answer of a worker already started.
    checkers = {role_for_work("review", raw), role_for_work("plan-review", raw)}
    marker = f"[roles.{args.command}]"
    notes = (
        [line for line in model_warnings(raw) if marker in line] if args.command in checkers else []
    )
    result = dispatch(
        DispatchRequest(
            role=args.command,
            kind=args.kind,
            model=args.model,
            role_file=prompt,
            worktree=args.worktree,
            profile=args.profile,
        ),
        herdr=Herdr(),
        root=root,
        cwd=root,
        settings=settings,
        providers_cfg=providers_settings(raw),
    )
    result = {**result, "role": args.command}
    if notes:
        result = {**result, "warnings": notes}
    return result


def main(argv: list[str] | None = None) -> int:
    """Output: one JSON line on stdout. Exit ALWAYS 0.

    The orchestrator reads `ok`, not the exit code -- so a failure does not
    abort its shell call.
    """
    result: dict[str, Any]
    try:
        args = build_parser().parse_args(argv)
        clash = role_or_work(args)
        if clash:
            raise UsageError(clash)
        # Read once, hand to both modes: the wait mode has to ring the agent
        # the build mode started, and the name comes from here. SETTINGS_PATH
        # is RELATIVE -- anchored on anything but the canonical root the file
        # would silently not be found as soon as `lean-herdr dispatch` runs
        # from a subdirectory or a worktree.
        #
        # BEFORE missing_flags(), and that is new: the file can now SATISFY
        # --model and --kind, so reading it afterwards would reject a call the
        # config answers. The price is real and accepted: a broken config value
        # now reaches the caller as `config_error:` even when the command line
        # ALSO has a usage error. Of the two that is the bigger one, and the
        # one that would otherwise stay silent.
        root = canonical_root()
        raw = read_settings(root / SETTINGS_PATH)
        if args.work is not None:
            # From here on the resolved role IS the command: settings_for,
            # missing_flags(), both modes and the warning read one name.
            args.command = role_for_work(args.work, raw)
            # `order`, `answer`, `cancel` and `remember` take the positional slot
            # INSTEAD of a role -- a routed one would turn --work into a log write.
            if args.command in LOG_COMMANDS:
                raise SettingsError(
                    f"routing.{args.work}: {args.command!r} is a log command, not a role"
                )
        # By now `args.command` carries the role either way -- typed or
        # resolved from `--work` -- and nothing before this point has put it
        # into a path or started a worktree, a pane or an agent.
        if args.command not in LOG_COMMANDS:
            _check_role_name(args.command)
        settings = settings_for(args.command, raw)
        # `[llm]` is validated for EVERY command, in the one consumer that has a
        # reader for the complaint: a SettingsError here leaves main() as
        # `config_error: <reason>`. llm.file_settings() swallows the same error
        # -- there it would cost a commit -- so without this a typo in `[llm]`
        # would be silent everywhere.
        #
        # The overlay only where it is USED: the wait mode hands `llm_cfg` to the
        # pre-review judge, and there it takes the SAME layering
        # llm.file_settings() applies, out of the same function -- otherwise the
        # commit generator and the judge would run on different models. The build
        # mode and the log commands never read a model out of `[llm]`, so a broken
        # overlay must not cost them a dispatch. `raw` is handed in either way, so
        # config.toml is still read exactly once
        # (test_main_reads_config_toml_exactly_once_per_call counts both files).
        llm_cfg = llm_settings_layered(root, raw) if args.waiting else llm_settings(raw)
        if args.command not in LOG_COMMANDS:
            # Precedence, at ONE place, and only for the role modes:
            #   kind:  --kind  > [roles.<role>].kind  -> else missing_flags()
            #   model: --model > [roles.<role>].model -> else missing_flags()
            # `settings.kind` carries settings.KIND_BY_ROLE, so for the
            # ORCHESTRATOR the built-in `opencode` satisfies --kind with no
            # config file at all. That asymmetry is the point of that table
            # and not a leak: workers have no built-in kind, so they still
            # say it or `dispatch` refuses. --model has no such table, and it
            # is --model that costs money when nobody names it.
            # `order`/`answer`/`cancel`/`remember` are left out on purpose:
            # they REFUSE --kind and --model as stray flags, and a
            # `[default].kind` would otherwise turn every one of them into a
            # usage error nobody typed.
            args.kind = args.kind or settings.kind
            if not args.waiting:
                # Build mode only. Under --await a --model is itself a stray
                # flag, so filling it from the file would break a valid wait
                # call -- with a value the wait mode never even reads.
                args.model = args.model or settings.model
        missing = missing_flags(args)
        if missing:
            result = {"ok": False, "error": f"usage_error: {missing}"}
        else:
            sender = args.from_agent or ORCHESTRATOR_AGENT
            if args.command == "order":
                result = create_order(
                    OrderRequest(
                        to_agent=args.to,
                        message=args.message,
                        after=args.after,
                        actor=sender,
                        plan=args.plan,
                        step=args.step,
                        plan_task=args.plan_task,
                        spec=args.spec,
                    ),
                    root=root,
                )
            elif args.command == "answer":
                result = answer_order(args.task_id, args.message, root=root, actor=sender)
            elif args.command == "cancel":
                result = cancel_order(args.task_id, args.message, root=root, actor=sender)
            elif args.command == "remember":
                result = remember_branch(args.key, args.message, root=root)
            elif args.waiting:
                result = await_task(
                    AwaitRequest(
                        role=args.command,
                        kind=args.kind,
                        task_id=args.task_id,
                        worktree=args.worktree,
                        timeout_ms=args.timeout_ms or DEFAULT_TIMEOUT_MS,
                        prereview=args.prereview,
                    ),
                    herdr=Herdr(),
                    root=root,
                    settings=settings,
                    llm_cfg=llm_cfg,
                )
            else:
                result = _build(args, root, raw, settings)
    except UsageError as exc:
        result = {"ok": False, "error": f"usage_error: {exc}"}
    except SettingsError as exc:
        result = {"ok": False, "error": f"config_error: {exc}"}
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        result = {"ok": False, "error": f"dispatch_crashed: {exc}"}
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0
