"""`lean-herdr plan check | next | show | adopt | land | brief` -- a plan run as the orchestrator and its workers see it.

One JSON line with `ok`, exit ALWAYS 0, like `dispatch` and `report`: the orchestrator reads
`ok`, not the exit code. What comes next is `planrun`'s decision; this module reads the log,
runs `plan check` where `planrun` needs its result, and prints.

`brief` is the one plain-text output (spec 6.2): the text a worker works from, or one line
on stderr with exit 1 -- a worker's shell reads the exit code, not JSON.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.adapters.bus import BusError, canonical_root
from lean_herdr.adapters.worktree import find_worktree
from lean_herdr.orders.ordercmd import refreshed, written
from lean_herdr.orders.orderlog import OrderLogError, read_events, state_dir
from lean_herdr.orders.orders import LAND, PLAN_SLUG_RE, Order, addenda_lines, counted, fold
from lean_herdr.orders.report import order_text
from lean_herdr.plan import landcopy
from lean_herdr.plan.adopt import adopt, for_an_agent, plan_changed
from lean_herdr.plan.landcfg import LandSettings, land_settings
from lean_herdr.plan.plan import (
    MAIN,
    Plan,
    PlanError,
    load_plan,
    outline,
    plan_branch,
    plan_path,
    read_at,
    read_source,
    run_git,
    structure,
)
from lean_herdr.plan.planrun import next_step, task_summary
from lean_herdr.plan.rendering import BriefError, render
from lean_herdr.plan.target import Target, of_run, plan_orders, read_spec
from lean_herdr.settings import (
    STAGES,
    SettingsError,
    project_settings,
    settings_for,
    work_roles,
)
from lean_herdr.workers.dispatch import UsageError, _Parser

SUBCOMMANDS = ("check", "next", "show", "adopt", "land", "brief")

#: One brief per step, rendered whole in the worker's worktree (spec section 4).
BRIEFS_DIR = Path(".lean-ctx") / "lean-herdr" / "briefs"


def _lines(cwd: Path, *args: str, runner: Any) -> list[str]:
    """The output lines of one git command in `cwd`; none when it fails."""
    proc = run_git(cwd, *args, runner=runner)
    return proc.stdout.splitlines() if proc is not None and proc.returncode == 0 else []


def _review_base(
    orders: list[Order], number: int, target: str, *, cwd: Path, runner: Any
) -> tuple[str, str]:
    """`(sha, note)`: where task `number`'s changes start, and what stood in for a missing stamp.

    The `report start` head of the task's FIRST implement order; without it the `report done`
    head of the task before; without that the merge base with `target` (spec section 6.4).
    """
    implements = [o for o in orders if o.step == "implement" and o.plan_task == str(number)]
    first = implements[0].start_head if implements else None
    if first:
        return first, ""
    previous = [
        o.done_head or ""
        for o in orders
        if o.step == "implement" and o.plan_task == str(number - 1) and o.done_head
    ]
    if previous:
        return previous[
            -1
        ], f"(no start head on task {number}: the done head of task {number - 1} stands in)"
    base = _lines(cwd, "merge-base", target, "HEAD", runner=runner)
    if not base:
        raise BriefError(
            f"no_base: task {number} has no start head, and no merge base with {target}"
        )
    return base[0], f"(no start head on task {number}: the merge base with {target} stands in)"


def _diff_section(sha: str, note: str, *, cwd: Path, runner: Any) -> str:
    commits = _lines(cwd, "log", "--oneline", f"{sha}..HEAD", runner=runner)
    status = _lines(cwd, "status", "--porcelain", "--untracked-files=all", runner=runner)
    untracked = [line[3:] for line in status if line.startswith("?? ")]
    lines = ["## Diff", "", f"`wt step diff {sha}` {note}".rstrip(), "", "Commits:"]
    lines += [f"- {commit}" for commit in commits] or ["- none"]
    lines += ["", "Untracked files, in no commit:"]
    lines += [f"- {path}" for path in untracked] or ["- none"]
    return "\n".join(lines)


def same_work(orders: list[Order], order: Order) -> list[Order]:
    """The orders of the work this one does or reviews, itself among them if it does it."""
    step = "plan" if order.step in ("plan", "plan-review") else "implement"
    task = None if order.plan_task == "branch" else order.plan_task
    return [one for one in orders if one.step == step and task in (None, one.plan_task)]


def _addenda(orders: list[Order], order: Order) -> list[str]:
    """What came in later for the other orders of the same work, oldest first; none: no section.

    The review of the work needs them, and so does its next round. An order's own stand with it.
    """
    others = [one for one in same_work(orders, order) if one.id != order.id]
    lines = [f"- {line}" for one in others for line in addenda_lines(one)]
    said = "The orchestrator added this to the work later. It counts like the order itself:"
    return ["\n".join(["## Addenda", "", said, "", *lines])] if lines else []


def _own_change(order: Order, target: Target) -> str:
    """The diff an implement order is measured by: from the head `report start` stamped on it."""
    since = f"`wt step diff {order.start_head or target.branch}`"
    return (
        f"## Your change\n\n{since} shows what you changed since this order began. Use it wherever "
        "this brief says `wt step diff`: without a commit it shows the whole branch, and measures it "
        "from the default branch."
    )


def _take_over(orders: list[Order], target: Target, *, root: Path, cwd: Path, runner: Any) -> str:
    """Put the spec into the worktree when the run's branch lacks it; empty: nothing to do.

    The brief does it, not the worker: not every runtime lets one read another branch.
    """
    spec = next((order.spec for order in reversed(orders) if order.spec), None)
    there = run_git(cwd, "cat-file", "-e", f"HEAD:{spec}", runner=runner) if spec else None
    if spec is None or there is None or there.returncode == 0:
        return ""
    text = read_spec(root, spec, target.spec_in, runner=runner)
    path = cwd / spec
    if text is None or not path.resolve().is_relative_to(cwd.resolve()):
        return ""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return f"## Spec\n\n`{spec}` is new on this branch: `git add` it, too, for your first commit."


def _task_list(root: Path, slug: str, merged: Sequence[str], *, runner: Any) -> str:
    ref, text = read_source(root, slug, merged=merged, runner=runner)
    plan = structure(slug, ref, outline(root, text, runner=runner))
    return "\n".join(["## Tasks", "", *(f"- {task.title}" for task in plan.tasks)])


def _works(data: dict[str, Any]) -> str:
    """The works a plan may route to, with the role and model behind each -- no stages."""
    lines = ["## Works", ""]
    for work, role in sorted(work_roles(data).items()):
        if work not in STAGES:
            model = settings_for(role, data).model or "(runtime default)"
            lines.append(f"- `{work}` -> {role}, model {model}")
    return "\n".join(lines)


def _finding_line(finding: dict[str, Any]) -> str:
    where = f"line {finding['line']}" + (f" ({finding['phase']})" if "phase" in finding else "")
    return f"- [{finding['kind']}] {where}: {finding['message']}"


def compose_brief(
    order: Order,
    *,
    root: Path,
    cwd: Path,
    orders_dir: str | Path,
    data: dict[str, Any],
    runner: Any = subprocess.run,
) -> str:
    """The text a worker works from, for one plan order (spec section 6.5).

    `root` is the repository root (log, `git show`, `plan check`), `cwd` the worker's
    worktree (every render, the commit list, the untracked files).
    """
    if order.plan is None or order.step is None:
        raise BriefError(f"order {order.id} belongs to no plan")
    slug, step, task = order.plan, order.step, order.plan_task
    path = plan_path(slug)
    orders = counted(plan_orders(slug, orders_dir=orders_dir))
    target = of_run(orders, land_settings(root.name))
    parts = [render(cwd, BRIEFS_DIR / f"{step}.lmd.md", runner=runner)]
    if step == "implement" and task != "branch":
        parts.append(render(cwd, path, phase="constraints", runner=runner))
        parts.append(render(cwd, path, phase=f"task-{task}", runner=runner))
        parts.append(_own_change(order, target))
    elif step == "implement":
        parts.append(render(cwd, path, phase="constraints", runner=runner))
        parts.append(_own_change(order, target))
    elif step == "review" and task != "branch":
        parts.append(render(cwd, path, phase="constraints", runner=runner))
        parts.append(render(cwd, path, phase=f"task-{task}", runner=runner))
        number = int(task or 0)
        sha, note = _review_base(orders, number, target.branch, cwd=cwd, runner=runner)
        parts.append(_diff_section(sha, note, cwd=cwd, runner=runner))
    elif step == "review":
        parts.append(render(cwd, path, phase="constraints", runner=runner))
        parts.append(_task_list(root, slug, target.merged_in, runner=runner))
        since = f"everything since the branch left {target.branch}"
        parts.append(f"## Diff\n\n`wt step diff {target.branch}` -- {since}")
    elif step == "plan":
        parts.append(f"## Plan\n\n`{path}` on branch `{plan_branch(slug)}`\n\nSpec: `{order.spec}`")
        parts.append(_works(data))
    else:
        checked = check_result(root, slug, data, merged=target.merged_in, runner=runner)
        if "error" in checked:
            raise BriefError(str(checked["error"]))
        lines = ["## plan check", "", "Errors:"]
        lines += [_finding_line(finding) for finding in checked["errors"]] or ["- none"]
        lines += ["", "Warnings:"]
        lines += [_finding_line(finding) for finding in checked["warnings"]] or ["- none"]
        parts.append(f"## Plan\n\n`{path}` on branch `{plan_branch(slug)}`")
        parts.append("\n".join(lines))
    if step in ("plan", "implement"):
        spec = _take_over(orders, target, root=root, cwd=cwd, runner=runner)
        parts += [spec] if spec else []
    parts += _addenda(orders, order)
    parts.append("## Order\n\n" + order_text(order, orders_dir=orders_dir, cwd=cwd))
    return "\n\n".join(parts)


def _brief_failed(message: str) -> int:
    """One line on stderr, however many the message spans -- git's stderr can span several."""
    sys.stderr.write(" ".join(message.split()) + "\n")
    return 1


def _worktree_top(cwd: Path, *, runner: Any) -> Path:
    """The top of the worktree `cwd` lies in; `cwd` itself when git does not say.

    A worker may run `plan brief` from a subdirectory, and every render path is relative
    to the top of its worktree.
    """
    lines = _lines(cwd, "rev-parse", "--show-toplevel", runner=runner)
    top = lines[0].strip() if lines else ""
    return Path(top) if top else cwd


def brief_main(argv: list[str], *, runner: Any = subprocess.run) -> int:
    """`plan brief --task o-…`: the brief on stdout and exit 0, or one line on stderr and exit 1."""
    try:
        args = build_parser().parse_args(argv)
        complaint = missing_flags(args)
        if complaint:
            return _brief_failed(f"usage_error: {complaint}")
        cwd = _worktree_top(Path.cwd(), runner=runner)
        root = canonical_root(cwd)
        orders_dir = state_dir(root)
        order = fold(read_events(args.task, orders=orders_dir))
        if not order.state:
            return _brief_failed(f"task_not_found: {args.task}")
        data = _settings(root)
        text = compose_brief(
            order, root=root, cwd=cwd, orders_dir=orders_dir, data=data, runner=runner
        )
    except UsageError as exc:
        return _brief_failed(f"usage_error: {exc}")
    except SettingsError as exc:
        return _brief_failed(f"config_error: {exc}")
    except (BriefError, PlanError, OrderLogError, BusError) as exc:
        return _brief_failed(str(exc))
    except Exception as exc:  # noqa: BLE001 -- one line on stderr, never a traceback
        return _brief_failed(f"brief_crashed: {exc}")
    sys.stdout.write(text + "\n")
    return 0


def _findings(plan: Plan) -> dict[str, Any]:
    return {
        "errors": [finding.as_json() for finding in plan.errors],
        "warnings": [finding.as_json() for finding in plan.warnings],
    }


def check_result(
    root: Path,
    slug: str,
    data: dict[str, Any],
    *,
    merged: Sequence[str] = MAIN,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """`plan check`: the committed plan against lean-md and spec section 3. Warnings never cost `ok`."""
    try:
        plan = load_plan(root, slug, data, merged=merged, rendered=True, runner=runner)
    except PlanError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": not plan.errors, "slug": slug, "ref": plan.ref, **_findings(plan)}


def _checks(
    root: Path,
    slug: str,
    data: dict[str, Any],
    orders: list[Order],
    *,
    merged: Sequence[str],
    rendered: bool,
    runner: Any,
) -> dict[str, list[dict[str, Any]]]:
    """The errors of `plan check` at the head each completed plan order reported done on.

    Without a stamped head the branch tip stands in. A head that carries no plan is a
    finding of its own; any other PlanError -- lean-md without `outline` -- propagates.

    A plan order a completed plan-review follows is not checked again: that review was only
    dispatched after a clean check, and today's `[routing]`, lean-md or branch tip must not
    reopen a plan already under way. Neither is one the human approved: `plan adopt` checked it.
    """
    checks: dict[str, list[dict[str, Any]]] = {}
    for position, order in enumerate(orders):
        if order.step != "plan" or order.state != "completed":
            continue
        if order.approved or any(
            later.step == "plan-review" and later.state == "completed"
            for later in orders[position + 1 :]
        ):
            checks[order.id] = []
            continue
        try:
            plan = load_plan(
                root, slug, data,
                ref=order.done_head, merged=merged, rendered=rendered, runner=runner,
            )  # fmt: skip
        except PlanError as exc:
            if not str(exc).startswith("no_plan:"):
                raise
            checks[order.id] = [{"kind": "no_plan", "line": 0, "message": str(exc)}]
            continue
        checks[order.id] = [finding.as_json() for finding in plan.errors]
    return checks


def next_answer(
    root: Path,
    slug: str,
    data: dict[str, Any],
    orders: list[Order],
    *,
    rendered: bool = False,
    runner: Any = subprocess.run,
) -> tuple[dict[str, Any], Plan | None]:
    """What `plan next` answers for these orders, oldest first, and the plan it was read from.

    The board asks here too: a card and the orchestrator see the same state of a run. It leaves out
    `rendered`, the one check that takes seconds: lean-md needs up to half a second for a phase of a
    long plan. Until the next order, a card may then say plan review where the plan goes back.
    """
    orders = counted(orders)
    target = of_run(orders, land_settings(root.name))
    head, merged = {"ok": True, "target": target.branch}, target.merged_in
    # Origin counts as well: a human may have merged there, or pushed from another checkout.
    carriers = (*merged, f"refs/remotes/origin/{target.branch}")
    try:
        if any(read_at(root, ref, plan_path(slug), runner=runner) is not None for ref in carriers):
            return {**head, **next_step(None, orders, checks={}, merged=True)}, None
        checks = _checks(root, slug, data, orders, merged=merged, rendered=rendered, runner=runner)
        changed = plan_changed(root, slug, orders, runner=runner)
    except PlanError as exc:
        return {"ok": False, "error": str(exc)}, None
    plan: Plan | None
    try:
        plan = load_plan(root, slug, data, merged=merged, runner=runner)
    except PlanError as exc:
        if not str(exc).startswith("no_plan:"):
            return {"ok": False, "error": str(exc)}, None
        plan = None
    step = next_step(plan, orders, checks=checks, merged=False, changed=changed)
    return {**head, **step}, plan


def next_result(
    root: Path,
    slug: str,
    data: dict[str, Any],
    *,
    orders_dir: str | Path,
    runner: Any = subprocess.run,
    cfg: LandSettings | None = None,
) -> dict[str, Any]:
    """`plan next`: one step for the orchestrator (spec section 6.4).

    A merged run is done for the board. Here it is not while `plan land` has a step left.
    """
    orders = plan_orders(slug, orders_dir=orders_dir)
    answer = next_answer(root, slug, data, orders, rendered=True, runner=runner)[0]
    if answer.get("done") and cfg is not None:
        # On the call: land imports this module.
        from lean_herdr.plan.land import pending

        if pending(root, slug, cfg, orders_dir):
            return {"ok": True, "target": answer["target"], "step": LAND}
    return answer


def show_result(
    root: Path,
    slug: str,
    data: dict[str, Any],
    *,
    orders_dir: str | Path,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """`plan show`: the plan's tasks with state, rounds and orders -- for the orchestrator and a human."""
    orders = plan_orders(slug, orders_dir=orders_dir)
    target = of_run(orders, land_settings(root.name))
    try:
        plan = load_plan(root, slug, data, merged=target.merged_in, runner=runner)
    except PlanError as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "slug": slug,
        "target": target.branch,
        "ref": plan.ref,
        "planning": [
            {"task_id": order.id, "step": order.step, "state": order.state}
            for order in orders
            if order.step in ("plan", "plan-review")
        ],
        "tasks": task_summary(plan, orders),
        **_findings(plan),
    }


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="lean-herdr plan", description="Check a plan and steer its run.")
    p.add_argument("command", choices=SUBCOMMANDS)
    p.add_argument(
        "slug",
        nargs="?",
        default=None,
        help="the plan: docs/lean-md/plans/<slug>.lmd.md on plan/<slug>",
    )
    p.add_argument("--task", default=None, help="brief: the order id")
    p.add_argument("--approve", default=None, help="land, the human alone: the approved commit")
    p.add_argument("--spec", default=None, help="adopt: the spec of the plan")
    return p


def missing_flags(args: argparse.Namespace) -> str | None:
    if args.spec is not None and args.command != "adopt":
        return f"{args.command} does not take --spec"
    if args.approve is not None and args.command != "land":
        return f"{args.command} does not take --approve"
    if args.command == "brief":
        if args.slug is not None:
            return "brief takes --task, not a slug"
        return None if args.task else "brief needs --task"
    if args.task is not None:
        return f"{args.command} does not take --task"
    if args.slug is None:
        return f"{args.command} needs a slug"
    if not PLAN_SLUG_RE.fullmatch(args.slug):
        return f"{args.slug!r} is no plan slug ({PLAN_SLUG_RE.pattern})"
    if args.command == "adopt" and not args.spec:
        return "adopt needs --spec"
    return None


def _settings(root: Path) -> dict[str, Any]:
    """config.toml with `[routing]` validated: a broken table is `config_error`, not `unknown_work`."""
    data = project_settings(root)
    work_roles(data)
    return data


def _merged_of(slug: str) -> Callable[[], dict[str, Any]]:
    """What an answer of `plan land` that broke off can still say: `merged`, or nothing.

    Nothing when the repository or its order log cannot be read: then nobody knows the run. The
    import comes first, because the merge may take the installed package away.
    """
    from lean_herdr.plan.land import is_merged

    def ask() -> dict[str, Any]:
        try:
            root = canonical_root()
            return {"merged": is_merged(root, slug, state_dir(root))}
        except Exception:  # noqa: BLE001 -- the answer has its error already
            return {}

    return ask


def _run(args: argparse.Namespace) -> dict[str, Any]:
    root = canonical_root()
    data = _settings(root)
    if args.command == "check":
        orders = plan_orders(args.slug, orders_dir=state_dir(root))
        merged = of_run(orders, land_settings(root.name)).merged_in
        return check_result(root, args.slug, data, merged=merged)
    if args.command == "next":
        cfg = land_settings(root.name)
        result = next_result(root, args.slug, data, orders_dir=state_dir(root), cfg=cfg)
        return refreshed(result, root=root, only=args.slug)
    if args.command == "land":
        from lean_herdr.plan.land import land

        cfg, orders_dir = land_settings(root.name), state_dir(root)
        result = land(root, args.slug, cfg, data, approve=args.approve, orders_dir=orders_dir)
        return refreshed(result, root=root, only=args.slug)
    if args.command == "adopt":
        # Before the log: resolving its directory already creates files.
        if for_an_agent():
            why = "only the human or their planning session approves a plan"
            return {"ok": False, "error": f"human_only: {why}"}
        orders_dir = state_dir(root)
        orders = plan_orders(args.slug, orders_dir=orders_dir)
        result = adopt(root, args.slug, args.spec, data, orders, orders_dir=orders_dir)
        return written(result, root=root)
    return show_result(root, args.slug, data, orders_dir=state_dir(root))


def main(argv: list[str] | None = None) -> int:
    """`check`, `next`, `show`, `adopt`, `land`: one JSON line on stdout, exit ALWAYS 0. `brief`: see brief_main."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["brief"]:
        return brief_main(arguments)
    result: dict[str, Any]
    merged: Callable[[], dict[str, Any]] = dict
    try:
        args = build_parser().parse_args(arguments)
        if args.command == "brief":
            raise UsageError("brief comes first: lean-herdr plan brief --task o-…")
        complaint = missing_flags(args)
        if args.command == "land" and not complaint:
            merged = _merged_of(args.slug)
            if landcopy.BIN is None:
                return landcopy.rerun(arguments)
        result = {"ok": False, "error": f"usage_error: {complaint}"} if complaint else _run(args)
    except UsageError as exc:
        result = {"ok": False, "error": f"usage_error: {exc}"}
    except SettingsError as exc:
        result = {"ok": False, "error": f"config_error: {exc}"}
    except (OrderLogError, BusError) as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 -- never abort the caller
        result = {"ok": False, "error": f"plan_crashed: {exc}"}
    if "merged" not in result:
        result |= merged()
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


#: Spec section 3 in a few lines, for the plan-mode judge.
PLAN_RULES_SUMMARY = """Plan rules:
- phases `constraints` and `lanes` exist; tasks are `task-1` ... `task-N`, gapless, in document order
- the first `@call` of every task is `route(work, lane, files)`, and `files` is not empty
- `work` is routed in [routing] and is none of the stages plan, plan-review, review, integrate
- every lane is declared with `@call lane(name, deps)`; deps name declared lanes and form no cycle
- no task comes before a task of a lane its own lane depends on"""


@dataclass(frozen=True)
class PrereviewInput:
    """What the judge gets for one plan order (spec section 6.6) -- or why it gets nothing."""

    #: The text the judge reads as the order.
    order: str = ""
    #: The commit or branch the diff starts at; None diffs since the default branch.
    base: str | None = None
    #: PLAN_PREREVIEW_PROMPT instead of PREREVIEW_PROMPT.
    plan: bool = False
    #: Set when this order gets no pre-review: the note beside `prereview: skipped`.
    skip: str | None = None


def _worktree_path(worktree_list: Any, branch: str | None) -> Path | None:
    """Where `branch` is checked out -- None unless the list names a non-empty text path."""
    try:
        entry = find_worktree(worktree_list or {}, branch or "")
    except AttributeError, TypeError:
        return None
    path = entry.get("path") if isinstance(entry, dict) else None
    return Path(path) if isinstance(path, str) and path else None


def prereview_input(
    order: Order,
    *,
    root: Path,
    branch: str | None,
    worktree_list: Any,
    runner: Any = subprocess.run,
) -> PrereviewInput:
    """The judge's order, diff base and prompt for a plan order. Never raises.

    `plan`: the spec of the run, plus the plan rules; the diff since its target is the plan. `implement` on a task: the rendered constraints and task, diffed from the order's
    own `report start` head. Every other step gets no pre-review.
    """
    if order.plan is None:
        return PrereviewInput(skip="no_plan_order")
    if order.step == "plan":
        try:
            refs = of_run([order], land_settings(root.name)).spec_in
        except SettingsError:
            return PrereviewInput(skip="config_error")
        spec = read_spec(root, order.spec, refs, runner=runner) if order.spec else None
        if not spec:
            return PrereviewInput(skip="spec_unreadable")
        return PrereviewInput(
            order=f"{spec.strip()}\n\n{PLAN_RULES_SUMMARY}", base=order.target, plan=True
        )
    if order.step != "implement" or order.plan_task == "branch":
        return PrereviewInput(skip="no_prereview_for_step")
    if not order.start_head:
        return PrereviewInput(skip="no_start_head")
    path = _worktree_path(worktree_list, branch)
    if path is None:
        return PrereviewInput(skip="worktree_unresolved")
    try:
        text = "\n\n".join(
            render(path, plan_path(order.plan), phase=phase, runner=runner)
            for phase in ("constraints", f"task-{order.plan_task}")
        )
    except BriefError:
        return PrereviewInput(skip="render_failed")
    return PrereviewInput(order=text, base=order.start_head)
