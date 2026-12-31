"""`lean-herdr release <branch> --title "…" [--approve <commit>]`: a finished state to the main branch.

It arrives there as one commit with the content of the branch and the old main branch as its only
parent. Without `--approve` no branch changes: the answer names the commit, what it contains and
every obstacle. With it the same checks run again, and then every step is asked for its trace in
git, so a second call goes on at the first open one. A release that was killed before the main branch
moved is ended by the next call, with or without `--approve`: `broken_off` names its order. One JSON
line with `ok`, exit always 0.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from lean_herdr.adapters.bus import BusError, canonical_root
from lean_herdr.orders.ordercmd import refreshed
from lean_herdr.orders.orderlog import (
    OrderLogError,
    append,
    new_task_id,
    read_events,
    state_dir,
    task_ids,
)
from lean_herdr.orders.orders import COMMIT_RE, NOTE_KIND, RELEASE, counted, fold
from lean_herdr.plan.adopt import HUMAN
from lean_herdr.plan.land import (
    LANDER,
    ORIGIN,
    Lander,
    failure,
    fetch,
    for_an_agent,
    landings,
    merged_back,
    problem,
    push,
    refusal,
    unclean,
    worktree_of,
)
from lean_herdr.plan.landcfg import LandSettings, land_settings
from lean_herdr.plan.landlock import LandError, alone
from lean_herdr.plan.plan import one_line, plan_branch, plan_path, show, spec_tasks
from lean_herdr.safety.scan import (
    HEADS,
    ScanError,
    _run,
    commit_of,
    git,
    is_ancestor,
    scan_range,
    shown,
)
from lean_herdr.settings import SettingsError, project_settings
from lean_herdr.workers.dispatch import UsageError, _Parser


@dataclass(frozen=True)
class Released:
    """One `release` order."""

    id: str
    state: str
    branch: str
    tip: str
    commit: str


def _line(root: Path, *args: str) -> str:
    return git(root, *args).decode("utf-8", "replace").strip()


def _advance(root: Path, branch: str, old: str, new: str) -> None:
    """Move a branch from `old` to its child `new`. ScanError when it stands elsewhere by now."""
    path = worktree_of(root, branch)
    if path is None:
        git(root, "update-ref", HEADS + branch, new, old)
    else:
        git(path, "merge", "--quiet", "--ff-only", new)


class Release:
    """One call of `release`."""

    def __init__(
        self,
        root: Path,
        branch: str,
        title: str,
        cfg: LandSettings,
        data: dict[str, Any],
        *,
        orders_dir: str | Path,
        runner: Any = subprocess.run,
    ) -> None:
        self.root, self.branch, self.title, self.cfg = root, branch, title, cfg
        self.orders_dir, self.runner = orders_dir, runner
        #: The orders of the releases this call ended.
        self.broken_off: list[str] = []
        slug = branch.removeprefix(plan_branch(""))
        self.run = None
        if slug != branch:
            # `close` is a step of `plan land` alone.
            self.run = Lander(
                root, slug, cfg, data, orders_dir=orders_dir, close=lambda _: {}, runner=runner
            )

    # -- what stands where

    def _tip(self, branch: str) -> str:
        tip = commit_of(self.root, HEADS + branch)
        if tip is None:
            raise LandError("no_branch", f"there is no branch {branch}")
        return tip

    @cached_property
    def tip(self) -> str:
        return self._tip(self.branch)

    @cached_property
    def base(self) -> str:
        return self._tip(self.cfg.main)

    def _on(self, commit: str, tip: str | None) -> bool:
        return bool(tip and commit_of(self.root, commit) and is_ancestor(self.root, commit, tip))

    @cached_property
    def _orders(self) -> list[Released]:
        """Every release in the log, newest first."""
        found = []
        for task_id in task_ids(orders=self.orders_dir):
            events = read_events(task_id, orders=self.orders_dir)
            given = events[0].payload if events else {}
            if given.get("step") != RELEASE:
                continue
            (commit,) = given["commits"]
            state = fold(events).state
            found.append(Released(task_id, state, given["branch"], given["tip"], commit))
        return found

    @cached_property
    def released(self) -> list[Released]:
        """Every release the main branch carries, newest first."""
        return [one for one in self._orders if self._on(one.commit, self.base)]

    def end_broken_off(self) -> None:
        """End every release that was killed before the main branch moved, and keep its order's id.

        Under the lock of `alone`: nobody is at work on one of them.
        """
        there = commit_of(self.root, ORIGIN + self.cfg.main)
        gone = [
            one.id
            for one in self._orders
            if one.state == "created"
            and not self._on(one.commit, self.base)
            and not self._on(one.commit, there)
        ]
        for task_id in gone:
            why = {"message": f"broken off before {self.cfg.main} moved"}
            append(task_id, "failed", LANDER, why, orders=self.orders_dir)
            self.broken_off.append(task_id)

    @cached_property
    def known(self) -> list[str]:
        """What earlier releases and the main branch hold. The rest is new."""
        old = [one.tip for one in self.released if commit_of(self.root, one.tip)]
        return sorted({self.base, *old})

    @cached_property
    def commits(self) -> list[str]:
        known = (f"^{commit}" for commit in self.known)
        return _line(self.root, "rev-list", "--reverse", self.tip, *known).split()

    @cached_property
    def commit(self) -> str:
        """The release. Until a branch points at it, git alone knows this object."""
        tree = f"{self.tip}^{{tree}}"
        return _line(self.root, "commit-tree", tree, "-p", self.base, "-m", self.title)

    def contents(self) -> dict[str, Any]:
        """The runs and cards that are new on the main branch, and the commits of no run."""
        specs: dict[str, str] = {}
        every = reversed(task_ids(orders=self.orders_dir))
        for order in counted(fold(read_events(one, orders=self.orders_dir)) for one in every):
            if order.plan:
                specs[order.plan] = specs.get(order.plan) or order.spec or ""
        runs = [
            slug
            for slug in sorted(specs)
            if show(self.root, self.tip, plan_path(slug)) is not None
            and show(self.root, self.base, plan_path(slug)) is None
        ]
        texts = [show(self.root, self.tip, specs[slug]) or "" for slug in runs if specs[slug]]
        of_runs = set(self.commits if self.run else ())
        of_runs |= {commit for one in landings(self.orders_dir) for commit in one.commits}
        of_runs |= merged_back(self.orders_dir)
        return {
            "runs": runs,
            "cards": sorted({task for text in texts for task in spec_tasks(text)}),
            "without_run": [
                _line(self.root, "log", "-1", "--format=%H %s", commit)
                for commit in self.commits
                if commit not in of_runs
            ],
        }

    # -- the conditions

    def _of_run(self, approved: bool) -> list[dict[str, Any]]:
        """Conditions 1 to 5 of `plan land`, for the branch of a run. The word lifts the last."""
        if self.run is None:
            return []
        if self.run.target != self.cfg.main:
            why = f"{self.branch} goes to {self.run.target}, through `lean-herdr plan land`"
            return [problem("other_target", why)]
        found = [*self.run._ready(), *self.run._reviewed()]
        return found if approved else [*found, *self.run._protected()]

    def _main(self) -> list[dict[str, Any]]:
        main, found = self.cfg.main, []
        fetch(self.root)
        if not is_ancestor(self.root, self.base, self.tip):
            found.append(problem("behind_main", f"{self.branch} lacks commits of {main}"))
        if commit_of(self.root, ORIGIN + main) != self.base:
            found.append(problem("main_differs", f"{main} and origin/{main} differ"))
        if not _line(self.root, "diff-tree", "-r", "--name-only", self.base, self.tip):
            found.append(problem("nothing_new", f"{main} has the content of {self.branch}"))
        return found

    def _scanned(self) -> list[dict[str, Any]]:
        """Every commit of its own, and the one that is pushed, with its title and its author."""
        scans = (
            scan_range(self.root, self.tip, *self.known),
            scan_range(self.root, self.commit, self.base),
        )
        found = next((scan.findings for scan in scans if scan.findings), [])
        why, places = f"the scan finds {len(found)} places", [one.as_dict() for one in found]
        return [problem("scan_findings", why, findings=places)] if found else []

    def _tested(self) -> list[dict[str, Any]]:
        """The checks before a merge, on a clean checkout of exactly this commit."""
        found = unclean(self.root, self.branch)
        if found:
            return found
        path = str(worktree_of(self.root, self.branch))
        code, failed = failure(
            self.runner, self.root, "checks_failed", "wt", "-C", path, "hook", "pre-merge", "--yes"
        )
        if code != 0:
            return [problem("checks_failed", str(failed))]
        if self._tip(self.branch) != self.tip or unclean(self.root, self.branch):
            return [problem("branch_moved", f"{self.branch} changed while its checks ran")]
        return []

    def problems(self, *, approved: bool) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for check in (lambda: self._of_run(approved), self._main, self._scanned, self._tested):
            try:
                found += check()
            except ScanError as exc:
                broken = problem("check_broken", str(exc))
                found += [] if broken in found else [broken]
        return found

    # -- the steps

    def _move_main(self) -> Released:
        task_id = new_task_id()
        given = {
            "to_agent": LANDER,
            "description": f"Release of {self.branch}: {self.title}",
            "step": RELEASE,
            "branch": self.branch,
            "tip": self.tip,
            "base": self.base,
            "commits": [self.commit],
        }
        append(task_id, "created", HUMAN, given, orders=self.orders_dir)
        try:
            _advance(self.root, self.cfg.main, self.base, self.commit)
        except ScanError as exc:
            # git may fail behind the move, a timeout for one: then the release goes on.
            if not self._on(self.commit, HEADS + self.cfg.main):
                append(task_id, "failed", LANDER, {"message": str(exc)}, orders=self.orders_dir)
                raise LandError("main_moved", str(exc)) from exc
        return Released(task_id, "created", self.branch, self.tip, self.commit)

    def _merge_back(self, one: Released, branch: str) -> None:
        """The release into `branch`, computed beside every checkout: a conflict changes nothing."""
        old = self._tip(branch)
        if is_ancestor(self.root, one.commit, old):
            return
        try:
            done = _run(
                self.root, "merge-tree", "--write-tree", "-z", "--name-only", "--no-messages",
                old, one.commit, codes=(0, 1),
            )  # fmt: skip
        except ScanError as exc:
            raise LandError("merge_back_failed", f"{branch}: {exc}") from exc
        # git names the files of a conflict on stdout, behind the tree.
        tree, *files = done.stdout.decode("utf-8", "replace").rstrip("\0").split("\0")
        if done.returncode != 0:
            why = f"{self.cfg.main} does not merge into {branch}; {branch} stays as it was"
            raise LandError("merge_back_conflict", f"{why}: {', '.join(shown(files))}")
        why = f"Merge branch '{self.cfg.main}' into {branch}"
        new = _line(self.root, "commit-tree", tree, "-p", old, "-p", one.commit, "-m", why)
        # In the log first: `plan land` must know this commit whenever the branch has it.
        given = {"message": why, "commits": [new]}
        append(one.id, NOTE_KIND, LANDER, given, orders=self.orders_dir)
        try:
            _advance(self.root, branch, old, new)
        except ScanError as exc:
            raise LandError("merge_back_failed", f"{branch}: {exc}") from exc

    def _finish(self, one: Released) -> dict[str, Any]:
        """Everything behind the move of the main branch, from the first open step on."""
        main = self.cfg.main
        answer = {
            "branch": self.branch,
            "tip": one.tip,
            "commit": one.commit,
            "released": True,
            "pushed": False,
            "merged_back": [],
        }
        try:
            fetch(self.root)
            there = commit_of(self.root, ORIGIN + main)
            if there is None or not is_ancestor(self.root, one.commit, there):
                push(self.root, main, one.commit)
            answer["pushed"] = True
            branches = dict.fromkeys([self.cfg.work, *([] if self.run else [self.branch])])
            errors = []
            for branch in branches:
                if branch == main:
                    continue
                try:
                    self._merge_back(one, branch)
                    answer["merged_back"].append(branch)
                except LandError as exc:
                    errors.append(str(exc))
                except ScanError as exc:
                    # Beside the conflict of another branch, not in its place.
                    errors.append(f"git_failed: {branch}: {one_line(str(exc))}")
        except LandError as exc:
            return {"ok": False, "error": str(exc), **answer}
        except ScanError as exc:
            return {"ok": False, "error": f"git_failed: {one_line(str(exc))}", **answer}
        if errors:
            return {"ok": False, "error": "; ".join(errors), **answer}
        if one.state != "completed":
            append(one.id, "completed", LANDER, {"message": "released"}, orders=self.orders_dir)
        if self.run:
            # Its panes and its worktree stay; whoever approved the release ends them.
            answer["cleanup"] = [
                f"lean-herdr dispatch close --worktree {self.branch}",
                f"wt remove {self.branch}",
            ]
        return {"ok": True, **answer}

    def report(self) -> dict[str, Any]:
        """The state for the human's decision."""
        for one in self.released:
            if one.branch == self.branch and one.state != "completed":
                why = "an approved release is not finished; the same call goes on"
                return {"ok": False, "error": f"release_open: {why}", "approve": one.tip}
        found = self.problems(approved=False)
        answer = {"branch": self.branch, "commit": self.tip, "title": self.title}
        verdict = (
            {"ok": False, "error": refusal(found, "release_refused")} if found else {"ok": True}
        )
        return {**verdict, **answer, **self.contents(), "problems": found}

    def release(self, approve: str) -> dict[str, Any]:
        wanted = commit_of(self.root, approve)
        for one in self.released:
            if (one.branch, one.tip) == (self.branch, wanted):
                return self._finish(one)
        if wanted != self.tip:
            raise LandError("approve_mismatch", f"{self.branch} is on {self.tip}, not on {approve}")
        found = self.problems(approved=True)
        if found:
            return {
                "ok": False,
                "error": refusal(found, "release_refused"),
                "released": False,
                "problems": found,
            }
        return self._finish(self._move_main())


def _failed(exc: Exception) -> dict[str, Any]:
    """The answer of a call that broke off."""
    if isinstance(exc, LandError):
        return {"ok": False, "error": str(exc), "released": False, **exc.rest}
    if isinstance(exc, ScanError):
        return {"ok": False, "error": f"git_failed: {one_line(str(exc))}", "released": False}
    if isinstance(exc, UsageError):
        return {"ok": False, "error": f"usage_error: {exc}"}
    if isinstance(exc, SettingsError):
        return {"ok": False, "error": f"config_error: {exc}"}
    if isinstance(exc, (OrderLogError, BusError)):
        return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": f"release_crashed: {exc}"}


def release(
    root: Path,
    branch: str,
    title: str,
    cfg: LandSettings,
    data: dict[str, Any],
    *,
    approve: str | None = None,
    orders_dir: str | Path,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    if branch == cfg.main or branch.startswith("-"):
        return {"ok": False, "error": f"usage_error: {branch} is no branch to release"}
    if not title.strip() or title.splitlines() != [title]:
        return {"ok": False, "error": "usage_error: --title is one line and not empty"}
    if approve is not None and not COMMIT_RE.fullmatch(approve):
        return {"ok": False, "error": f"usage_error: --approve {approve!r} is no commit id"}
    if approve is not None and for_an_agent():
        why = "--approve belongs to the human; end with the answer without it"
        return {"ok": False, "error": f"human_only: {why}"}
    ended: list[str] = []
    try:
        with alone(orders_dir):
            one = Release(root, branch, title, cfg, data, orders_dir=orders_dir, runner=runner)
            ended = one.broken_off
            one.end_broken_off()
            answer = one.report() if approve is None else one.release(approve)
    except Exception as exc:  # noqa: BLE001 -- whatever happens, the answer names what it ended
        answer = _failed(exc)
    return {**answer, "broken_off": ended} if ended else answer


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="lean-herdr release", description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("branch", help="the work branch, a feature's, or that of a run for main")
    p.add_argument("--title", required=True, help="the message of the one commit")
    p.add_argument("--approve", default=None, help="the human alone: the approved commit")
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        root = canonical_root()
        data, cfg, orders_dir = project_settings(root), land_settings(root.name), state_dir(root)
        result = release(
            root, args.branch, args.title, cfg, data, approve=args.approve, orders_dir=orders_dir
        )
        if args.approve is not None:
            result = refreshed(result, root=root)
    except Exception as exc:  # noqa: BLE001 -- one JSON line, whatever happens
        result = _failed(exc)
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0
