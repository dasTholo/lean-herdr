"""One dispatch = one call.

Pure mechanics: the script asks no model and makes no assignment decision.
Who gets which task is decided by the orchestrator, before it comes in
here.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, NoReturn

from lean_herdr.adapters import opencode
from lean_herdr.adapters.bus import (
    BusError,
    agents_in_registry,
    canonical_root,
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
    ProvisionError,
    WorktrunkMissing,
    ensure_worktree,
    provision,
    role_files,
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
    plan_flag_problem,
    refreshed,
    written,
)
from lean_herdr.orders.orderlog import (
    OrderLogError,
    lean_ctx_data_dir,
    read_events,
    state_dir,
    task_ids,
)
from lean_herdr.orders.orders import fold
from lean_herdr.settings import (
    DEFAULT_PROFILE,
    KINDS,
    PROFILE_BY_ROLE,
    ROLE_RE,
    ProvidersSettings,
    RoleSettings,
    SettingsError,
    WorkspaceSettings,
    await_settings,
    claude_settings_path,
    llm_settings,
    llm_settings_layered,
    model_warnings,
    project_settings,
    providers_settings,
    role_for_work,
    role_problem,
    role_prompt_path,
    settings_for,
    work_roles,
    workspace_settings,
)
from lean_herdr.workers import layout

#: Derived, not copied: production reads `cfg.ready_timeout_s`, so a second
#: literal here would drift away from the real default unnoticed.
AGENT_READY_TIMEOUT_S = RoleSettings.ready_timeout_s
AGENT_READY_INTERVAL_S = 0.5

#: The two variables the build mode stamps on the pane it splits and
#: `lean-herdr report` reads back out of its environment. ONE definition each
#: (M3): report.py IMPORTS these names rather than spelling the strings a
#: second time, and the `env=` dict of the pane split below is built from
#: them. A second spelling on either side is silent in the worst way --
#: the pane carries one variable, the worker reads another, every order
#: runs into the void and the wait mode reports `no_reply`.
AGENT_ENV = "LEAN_HERDR_AGENT"
#: Our own name, never `LEAN_CTX_ROLE`: lean-ctx has built-in roles and one of them is
#: called `reviewer`. It offers 7 of 16 tools and no ctx_shell (3.12.30), so a pane that
#: carried ours under that name could not review. The profile alone decides the tools.
ROLE_ENV = "LEAN_HERDR_ROLE"
#: What the pane's agent was started with. `report start` stamps both into the order: a
#: reused worker keeps them, whatever the config says by then.
MODEL_ENV = "LEAN_HERDR_MODEL"
EFFORT_ENV = "LEAN_HERDR_EFFORT"

#: What `claude --effort` takes.
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")

#: Words the positional slot takes INSTEAD of a role: no worker, no kind, no model. The
#: first five write into the log; `close` closes the panes of a branch (spec A 3.3).
#: Every other value is a role and builds one or waits for one.
LOG_COMMANDS = ("order", "add", "answer", "cancel", "remember", "close")

#: What a teardown blocked by an open order runs first (spec A 3.3).
CANCEL_HINT = "close each with: lean-herdr dispatch cancel --task-id <id> --message <why>"

#: herdr's agent names are `[a-z][a-z0-9_-]{0,31}`: 32 characters at most. A longer
#: name is refused by herdr after the pane already exists, so `_build` checks first.
HERDR_NAME_MAX = 32


@dataclass(frozen=True)
class DispatchRequest:
    role: str
    kind: str
    model: str
    role_file: Path
    worktree: str | None = None
    profile: str | None = None
    effort: str = ""
    #: What git starts a new branch from.
    base: str = "@"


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


def name_templates(raw: dict[str, Any]) -> dict[str, str]:
    """The name template of every role that is routed or has a table.

    A role with a broken table is left out: its agents are then not recognised, which costs
    no other role its dispatch.
    """
    found: dict[str, str] = {}
    for role in sorted(set(work_roles(raw).values()) | set(raw.get("roles") or {})):
        try:
            found[role] = settings_for(role, raw).name_template
        except SettingsError:
            continue
    return found


def columns_of_agent(
    name: str, *, works: Mapping[str, str], templates: Mapping[str, str]
) -> set[layout.Column]:
    """The columns of every role `agent_name` could have built `name` for.

    More than one role may fit (`builder` and `builder-small`): they count as an answer only
    when they share a column, which the caller decides.
    """
    found: set[layout.Column] = set()
    for role, template in templates.items():
        pattern = re.escape(template.format(role=role, branch="\0")).replace("\0", "[a-z0-9-]+")
        if name == role or re.fullmatch(pattern, name):
            found.add(layout.column_for(role, works))
    return found


def effort_problem(kind: str, effort: str, role: str, data: dict[str, Any]) -> str | None:
    """Why this runtime cannot start with this effort. None: it can, or none is set.

    The one place that knows what a runtime takes; `agent_args` hands the value over.
    `data` are the settings it was read from: a value of [default] is changed elsewhere.
    """
    if not effort:
        return None
    if kind != "claude":
        own = ((data.get("roles") or {}).get(role) or {}).get("effort")
        source = f"[roles.{role}]" if own else "[default]"
        why = f"effort={effort!r} from {source}, kind={kind!r} takes none"
        return f"effort_unsupported: {role}: {why}"
    if effort not in CLAUDE_EFFORTS:
        return f"config_error: {role}: effort={effort!r}, allowed: {list(CLAUDE_EFFORTS)}"
    return None


def agent_args(
    kind: str, model: str, role_file: Path, role: str, *, root: Path, effort: str = ""
) -> list[str]:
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
            # Only the orchestrator may come without a model: `dispatch` refuses a worker.
            *(["--model", model] if model else []),
            *(["--effort", effort] if effort else []),
            "--append-system-prompt-file",
            str(role_file),
            "--settings",
            str(claude_settings_path(root, role)),
        ]
    if kind == "opencode":
        # opencode 2.0's TUI refuses `--model` and `--agent`: the first session,
        # created over the pane's server, carries both (`opencode.start`). The
        # role prompt hangs on agents.<role>.system in opencode.jsonc.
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
    works: Mapping[str, str] | None = None,
    workspace_cfg: WorkspaceSettings | None = None,
    templates: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Build one worker. Never raises; the result carries `ok`.

    `works` maps every work to its role (`work_roles`) and decides the column;
    `workspace_cfg` labels a workspace the run has to create. `templates` maps a role to its
    name template (`name_templates`): a running agent's name tells the column it stands in.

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
    if req.worktree:
        # Only a directory now: the pane lands in the run's workspace (spec A 1). What git does
        # not carry into it -- ignored skills, an uncommitted config -- comes from the main
        # checkout, before any pane exists (spec B).
        try:
            target_cwd = ensure_worktree(req.worktree, herdr=herdr, cwd=root, base=req.base)
            provision(root, target_cwd, role_files(root, req.role))
        except WorktrunkMissing:
            return _result(False, None, None, error="worktrunk_missing")
        except ProvisionError as exc:
            return _result(False, None, None, error=str(exc))

    # On the call, never at module level (spec 1.3): `report` imports this module on
    # every worker step. `feedback` answers only for opencode on an `openrouter/` model.
    from lean_herdr.providers import hooks

    feedback: dict[str, Any] | None = None
    exclude: str | None = None
    shape: dict[str, Any] = {}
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
        # The run's workspace and the agent's column (spec A 2): `direction` and `ratio`
        # no longer reach herdr (A10), `focus` still does.
        routed = work_roles() if works is None else works
        placed = layout.place_worker(
            herdr,
            root,
            layout.column_for(req.role, routed),
            cwd=target_cwd,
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
                **({MODEL_ENV: req.model} if req.model else {}),
                **({EFFORT_ENV: req.effort} if req.effort else {}),
                **launch.env,
            },
            settings=workspace_cfg or WorkspaceSettings(),
            focus=cfg.focus,
            columns_of=partial(
                columns_of_agent,
                works=routed,
                templates=name_templates({}) if templates is None else templates,
            ),
        )
        if placed.pane is None:
            return _result(False, None, None, error=placed.error or "pane_split_failed")
        pane = placed.pane
        if placed.degraded:
            shape["layout"] = "degraded"
        if placed.note:
            shape["layout_note"] = placed.note

        # The password line, typed before the server starts; failing, it starts nothing.
        if launch.setup and not herdr.pane_run(pane, launch.setup):
            return _result(False, pane, None, error="pane_run_failed")
        started = opencode.start(
            herdr,
            name,
            launch,
            pane=pane,
            agent_args=agent_args(
                req.kind, req.model, req.role_file, req.role, root=root, effort=req.effort
            ),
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

    extra = {**shape, **({} if feedback is None else {"providers": feedback})}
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


def raw_agent_list(herdr: Herdr) -> list[dict[str, Any]] | None:
    """`agent list`, read raw, its entries that are objects. None means herdr gave no valid
    answer -- no list at all under `result.agents` -- never confused with a real, possibly
    empty, list.

    `agent_list()` flattens "server dead" and "zero agents" onto the same `[]` via
    `agents or ()`; only the raw reply tells the two apart, the same way
    `start_orchestrator` reads `workspace list` raw. `dispatch close` and the wait mode's
    rounds (M5) read it here.
    """
    node = herdr.run("agent", "list").get("result")
    agents = node.get("agents") if isinstance(node, dict) else None
    return [a for a in agents if isinstance(a, dict)] if isinstance(agents, list) else None


def close_worktree(
    branch: str,
    *,
    herdr: Herdr,
    root: Path,
    raw: dict[str, Any],
    orders_dir: str | Path | None = None,
    work: str | None = None,
) -> dict[str, Any]:
    """`dispatch close --worktree <branch>`: close the panes of the branch's agents (spec A 3.3).

    The teardown's step between the merge and `wt remove`. The candidates are exact names,
    `agent_name(role, branch)` for every routed role and every `[roles.<role>]` table --
    never a suffix, which would hit `builder-x` and `builder-feat-x` alike. An open order
    to any of them closes nothing: `open_orders` names it, and `dispatch cancel` ends it.
    A pane's opencode server dies with the pane (M1). Idempotent. Raises only the
    SettingsError of a broken role table or an unknown work, which `main` answers as
    `config_error`.
    """
    # With a work, the one role behind it -- a plan step's pane closes while the branch's
    # other workers keep running (spec C). Resolved before herdr is asked.
    roles = (
        {role_for_work(work, raw)}
        if work is not None
        else set(work_roles(raw).values()) | set(raw.get("roles") or {})
    )
    names = {agent_name(role, branch, settings=settings_for(role, raw)) for role in roles}
    agents = raw_agent_list(herdr)
    if agents is None:
        return {"ok": False, "error": "no_herdr_server"}
    hits = {
        str(a["pane_id"]): str(a["name"])
        for a in agents
        if a.get("name") in names and a.get("pane_id")
    }
    if not hits:
        return {"ok": True, "closed": []}
    try:
        directory = orders_dir if orders_dir is not None else state_dir(root)
        orders = [fold(read_events(t, orders=directory)) for t in task_ids(orders=directory)]
    except OrderLogError as exc:
        return {"ok": False, "error": str(exc)}
    agents = set(hits.values())
    blocking = sorted(o.id for o in orders if o.to_agent in agents and o.is_open)
    if blocking:
        return {"ok": False, "error": "open_orders", "task_ids": blocking, "hint": CANCEL_HINT}
    try:
        with layout.locked(root):
            released = layout.release(herdr, list(hits), cwd=root)
    except layout.LayoutError as exc:
        return {"ok": False, "error": str(exc)}
    closed = [{"agent": hits[pane], "pane": pane} for pane in released.closed]
    # A placeholder that would not open or take its label: the panes are closed all the same.
    note = {"layout_note": released.note} if released.note else {}
    if released.failed:
        failed = [{"agent": hits[pane], "pane": pane} for pane in released.failed]
        return {
            "ok": False,
            "error": "pane_close_failed",
            "closed": closed,
            "failed": failed,
            **note,
        }
    return {"ok": True, "closed": closed, **note}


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
        help="a role -- builder | reviewer | orchestrator | … -- or order | add | answer | cancel | remember | close",
    )
    # A role or --work, exactly one; role_or_work() says which is wrong. Not
    # argparse: a JSON line, not exit 2.
    p.add_argument(
        "--work",
        default=None,
        help="a kind of work; [routing] names its role -- with `close`, only that role's panes close",
    )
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
    p.add_argument(
        "--worktree",
        default=None,
        help="branch; the pane runs in its worktree -- with `close`, the branch whose panes close",
    )
    p.add_argument(
        "--prereview",
        action="store_true",
        help="only with --await and --worktree: judge the branch diff first",
    )
    p.add_argument("--profile", default=None, help="overrides the role's default profile")
    # `default=None`: only that tells a `--timeout-ms` given in build mode from one
    # left out, and under `--await` a fixed length from the two limits of `[await]`.
    p.add_argument(
        "--timeout-ms",
        type=int,
        default=None,
        help=(
            "only with --await: wait at most this long; without it the wait ends after "
            "[await].note_max_age_min minutes without a new event in the order, or after "
            "[await].max_wait_min minutes in all"
        ),
    )
    p.add_argument("--to", default=None, help="required with `order`: the worker's agent name")
    p.add_argument("--after", default=None, help="only with `order`: the predecessor's task id")
    p.add_argument(
        "--message", default=None, help="required with every command that writes into the log"
    )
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
    p.add_argument(
        "--spec",
        default=None,
        help="the spec to plan: `order --step plan`, and a run's first worker",
    )
    return p


def _given(*pairs: tuple[str, Any]) -> str:
    """The flags of that list that were actually given, as one phrase."""
    return " and ".join(flag for flag, value in pairs if value is not None)


def role_or_work(args: argparse.Namespace) -> str | None:
    """A role name or `--work`, exactly one. The complaint, or None.

    Checked before the config is read, unlike missing_flags(): no file can
    answer it, and `--work` has to become a role before settings_for() can read
    that role's table. With a log command `--work` is a stray flag like any other;
    `close --work` names the role whose panes close.
    """
    if args.command in LOG_COMMANDS:
        # `close` alone reads --work: it narrows the panes to the role behind it (spec C).
        if args.work is None or args.command == "close":
            return None
        return f"`{args.command}` does not take --work"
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


def _close_problem(args: argparse.Namespace) -> str | None:
    """`close` takes `--worktree` and nothing else (spec A 3.3)."""
    stray = _given(
        ("--kind", args.kind),
        ("--model", args.model),
        ("--role-file", args.role_file),
        ("--profile", args.profile),
        ("--timeout-ms", args.timeout_ms),
        ("--prereview", args.prereview or None),
        ("--task-id", args.task_id),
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
        return f"`close` does not take {stray}"
    return None if args.worktree else "close needs --worktree"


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
        if args.command == "close":
            return _close_problem(args)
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
        # add, answer and cancel: same two flags, and none takes --to/--after.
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
        ("--spec", args.spec if args.waiting else None),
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
    problem = effort_problem(args.kind, settings.effort, args.command, raw)
    if problem:
        return {"ok": False, "error": problem}
    # On the call: the target reads the board, and the board's modules reach this one.
    from lean_herdr.plan.plan import PlanError
    from lean_herdr.plan.target import for_worktree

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
    try:
        target, base = for_worktree(root, args.worktree, args.spec)
    except (PlanError, OrderLogError) as exc:
        return {"ok": False, "error": str(exc)}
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
            effort=settings.effort,
            base=base,
        ),
        herdr=Herdr(),
        root=root,
        cwd=root,
        settings=settings,
        providers_cfg=providers_settings(raw),
        works=work_roles(raw),
        workspace_cfg=workspace_settings(raw),
        templates=name_templates(raw),
    )
    result = {
        **result,
        "role": args.command,
        "model": args.model,
        "effort": settings.effort or None,
        "target": target,
    }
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
        # the build mode started, and the name comes from here. The config's
        # path is RELATIVE to the canonical root -- anchored on anything else
        # the file would silently not be found as soon as `lean-herdr dispatch`
        # runs from a subdirectory or a worktree.
        #
        # BEFORE missing_flags(), and that is new: the file can now SATISFY
        # --model and --kind, so reading it afterwards would reject a call the
        # config answers. The price is real and accepted: a broken config value
        # now reaches the caller as `config_error:` even when the command line
        # ALSO has a usage error. Of the two that is the bigger one, and the
        # one that would otherwise stay silent.
        root = canonical_root()
        raw = project_settings(root)
        if args.work is not None and args.command is None:
            # From here on the resolved role IS the command: settings_for,
            # missing_flags(), both modes and the warning read one name.
            args.command = role_for_work(args.work, raw)
            # The log commands take the positional slot INSTEAD of a role -- a routed one
            # would turn --work into a log write.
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
            # The log commands are left out on purpose: they REFUSE --kind and --model as stray flags, and a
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
                result = written(result, root=root)
            elif args.command == "add":
                # On the call: it imports this module.
                from lean_herdr.workers.addendum import add_addendum

                result = add_addendum(
                    args.task_id, args.message, root=root, herdr=Herdr(), actor=sender
                )
                result = written(result, root=root)
            elif args.command == "answer":
                result = answer_order(args.task_id, args.message, root=root, actor=sender)
                result = written(result, root=root)
            elif args.command == "cancel":
                result = cancel_order(args.task_id, args.message, root=root, actor=sender)
                result = written(result, root=root)
            elif args.command == "remember":
                result = remember_branch(args.key, args.message, root=root)
            elif args.command == "close":
                result = close_worktree(
                    args.worktree, herdr=Herdr(), root=root, raw=raw, work=args.work
                )
                # A branch that is only named like a run is not that run's: it warns of none.
                slug = args.worktree.removeprefix("plan/")
                result = refreshed(result, root=root, only=slug if slug != args.worktree else "")
            elif args.waiting:
                # Imported on the call: awaiting imports this module (spec A0 §5).
                from lean_herdr.workers.awaiting import AwaitRequest, await_task

                result = await_task(
                    AwaitRequest(
                        role=args.command,
                        kind=args.kind,
                        task_id=args.task_id,
                        worktree=args.worktree,
                        timeout_ms=args.timeout_ms,
                        prereview=args.prereview,
                    ),
                    herdr=Herdr(),
                    root=root,
                    settings=settings,
                    llm_cfg=llm_cfg,
                    await_cfg=await_settings(raw),
                )
                if result.get("error") == "agent_gone":
                    # No event tells the board: the worker that would write it is gone.
                    result = refreshed(result, root=root)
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
