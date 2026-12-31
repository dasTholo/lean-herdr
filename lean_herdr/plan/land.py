"""`lean-herdr plan land <slug>`: a finished run to its target and to GitHub, or the reasons why not.

Every condition is checked before the merge, and all that fail stand in one answer. After it
each step is asked for its own trace in git, so a second call goes on at the first open step
and never merges twice. A landing is an order in the log: `created` with its commits right
before the merge, `completed` behind the last step.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property, partial
from pathlib import Path, PurePosixPath
from typing import Any

from lean_herdr.orders.orderlog import append, new_task_id, read_events, task_ids
from lean_herdr.orders.orders import (
    COMMIT_RE,
    LAND,
    RELEASE,
    Order,
    counted,
    fold,
    message_from,
)
from lean_herdr.plan import landcopy
from lean_herdr.plan.adopt import HUMAN, for_an_agent
from lean_herdr.plan.landcfg import LandSettings
from lean_herdr.plan.landlock import LandError, alone, mark
from lean_herdr.plan.plan import (
    PlanError,
    object_at,
    one_line,
    plan_branch,
    plan_path,
    show,
)
from lean_herdr.plan.plancmd import next_answer
from lean_herdr.plan.target import of_run, plan_orders
from lean_herdr.safety.scan import (
    HEADS,
    Scan,
    ScanError,
    commit_of,
    git,
    is_ancestor,
    masked,
    scan_range,
    shown,
)
from lean_herdr.workers.awaiting import verdict

#: Who writes and who receives a landing's order. No agent runs under this name.
LANDER = "plan-land"
#: The merge runs the project's gate, the push git's own hook with the tests.
STEP_TIMEOUT_S = 1800.0
SAID_LEN = 2000
ORIGIN = "refs/remotes/origin/"
#: Every branch: the target may be missing there, and asking for it by name would fail.
FETCH = ("fetch", "--quiet", "--no-tags", "--prune", "origin", f"+{HEADS}*:{ORIGIN}*")

#: Nobody sits at a terminal: a missing login is an error, no question.
NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0"}

#: Checks, rights and role prompts: a run that changes them changes what holds it.
PROTECTED = (
    ".config/wt.toml",
    ".pre-commit-config.yaml",
    "pyproject.toml",
    ".claude/**",
    ".opencode/**",
    "opencode.jsonc",
    ".lean-ctx/**",
    "lean_herdr/templates/**",
    ".github/**",
    "lean_herdr/plan/land*.py",
    "lean_herdr/plan/release.py",
    "lean_herdr/plan/target.py",
    "lean_herdr/safety/**",
)
#: What may reach origin without a run, outside the protected paths and not while a landing was
#: running.
DOCS = ("docs/**", "**/*.md")

_HOOK_LINE = re.compile(r"^[^#\n]*\blean-herdr scan --push\b", re.MULTILINE)
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass(frozen=True)
class Landing:
    """One `land` order: a landing, or -- `approved` -- the human's word on one."""

    id: str
    slug: str
    state: str
    approved: bool
    tip: str
    target: str
    #: Where the target stood when it was written.
    base: str
    commits: tuple[str, ...]
    #: Up to this commit of the target the human vouched for what came through no landing.
    waived: str
    #: Where the target stood when the order ended. Empty: it is open, or older than this field.
    end: str


def landings(orders_dir: str | Path) -> list[Landing]:
    """Every `land` order of the repository, newest first."""
    found = []
    for task_id in task_ids(orders=orders_dir):
        events = read_events(task_id, orders=orders_dir)
        given = events[0].payload if events else {}
        if given.get("step") == LAND:
            found.append(
                Landing(
                    task_id,
                    str(given.get("plan")),
                    fold(events).state,
                    given.get("approved") is True,
                    str(given.get("tip")),
                    str(given.get("target")),
                    str(given.get("base")),
                    tuple(given.get("commits") or ()),
                    str(given.get("waived") or ""),
                    str(events[-1].payload.get("end") or ""),
                )
            )
    return found


def merged_back(orders_dir: str | Path) -> set[str]:
    """The commits with which a release brought the main branch back into others."""
    found = set()
    for task_id in task_ids(orders=orders_dir):
        events = read_events(task_id, orders=orders_dir)
        if events and events[0].payload.get("step") == RELEASE:
            found |= {commit for event in events for commit in event.payload.get("commits") or ()}
    return found


def _merged(root: Path, slug: str, orders_dir: str | Path) -> Landing | None:
    """The landing whose merge its target carries."""
    for landing in landings(orders_dir):
        if landing.slug == slug and not landing.approved and landing.state != "failed":
            tip, target = commit_of(root, landing.tip), commit_of(root, HEADS + landing.target)
            if tip and target and is_ancestor(root, tip, target):
                return landing
    return None


def is_merged(
    root: Path, slug: str, orders_dir: str | Path, cfg: LandSettings | None = None
) -> bool | None:
    """Whether the run's target carries it, whoever merged it. None: git gave no answer, or no
    order names the target and the one it is taken for lacks the run."""
    try:
        if _merged(root, slug, orders_dir) is not None:
            return True
        orders = plan_orders(slug, orders_dir=orders_dir)
        plan = f"{HEADS}{of_run(orders, cfg or LandSettings()).branch}:{plan_path(slug)}"
        if object_at(root, plan, runner=subprocess.run) is not None:
            return True
        return False if any(order.target for order in counted(orders)) else None
    except ScanError, PlanError:
        return None


def pending(root: Path, slug: str, cfg: LandSettings, orders_dir: str | Path) -> bool:
    """Whether a run `plan land` merged still has a step ahead of it.

    One merged by hand has none, and neither has one that origin carries, whoever pushed it.
    """
    landing = _merged(root, slug, orders_dir) if cfg.merge else None
    if landing is None:
        return False
    pushed = any(show(root, ORIGIN + name, plan_path(slug)) for name in (landing.target, cfg.main))
    return not pushed and (cfg.push or landing.state != "completed")


def matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(PurePosixPath(path).full_match(pattern) for pattern in patterns)


def _names(root: Path, commit: str) -> list[str]:
    """Every file a commit touches, against each of its parents."""
    out = git(
        root, "diff-tree", "-r", "-m", "--root", "--no-commit-id", "--name-only", "--no-renames",
        "-z", commit,
    )  # fmt: skip
    return sorted({name.decode("utf-8", "replace") for name in out.split(b"\0") if name})


def _commits(root: Path, base: str, tip: str) -> list[str]:
    return git(root, "rev-list", "--reverse", f"{base}..{tip}").decode("ascii").split()


def _changes(root: Path, onto: str, tip: str) -> list[str] | None:
    """One id per commit `onto` lacks, over its change alone. None: one of them has none."""
    base = git(root, "merge-base", onto, tip).decode("ascii").strip()
    patches = git(
        root, "log", "-p", "--reverse", "--format=commit %H", "--full-index", "--binary",
        "--no-color", "--no-renames", "--no-ext-diff", "--no-textconv", f"{base}..{tip}",
    )  # fmt: skip
    ids = [
        line.split()[0]
        for line in git(root, "patch-id", "--verbatim", stdin=patches).decode("ascii").splitlines()
    ]
    return ids if len(ids) == len(_commits(root, base, tip)) else None


def same_changes(root: Path, onto: str, old: str, new: str) -> bool:
    """Whether a rebase alone lies between them: the same changes, commit by commit."""
    if old == new:
        return True
    changes = _changes(root, onto, old)
    return changes is not None and changes == _changes(root, onto, new)


def worktree_of(root: Path, branch: str) -> Path | None:
    """Where the branch is checked out."""
    path = None
    for line in git(root, "worktree", "list", "--porcelain", "-z").decode().split("\0"):
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line == f"branch refs/heads/{branch}":
            return path
    return None


def hook_problem(root: Path) -> str | None:
    """Why no push of this repository runs into `lean-herdr scan --push`."""
    named = git(root, "rev-parse", "--git-path", "hooks").decode().strip()
    hooks = root / named

    def text(name: str) -> str:
        path = hooks / name
        if not path.is_file() or not os.access(path, os.X_OK):
            return ""
        return path.read_text(encoding="utf-8", errors="replace")

    own = text("pre-push")
    # pre-commit owns `pre-push` and runs an executable `pre-push.legacy` beside it.
    if _HOOK_LINE.search(own) or (
        "pre-commit" in own and _HOOK_LINE.search(text("pre-push.legacy"))
    ):
        return None
    return f"no hook in {hooks} runs `lean-herdr scan --push`; see INSTALL.md"


def _approves(review: Order) -> bool:
    return review.state == "completed" and (
        verdict(message_from(review, review.to_agent)) == "result"
    )


def problem(code: str, why: str, **rest: Any) -> dict[str, Any]:
    return {"code": code, "message": why, **rest}


def unclean(root: Path, branch: str) -> list[dict[str, Any]]:
    """Why the checkout of a branch is not exactly its tip."""
    path = worktree_of(root, branch)
    if path is None:
        return [problem("no_worktree", f"{branch} is checked out nowhere")]
    # `--no-renames`: every row is two letters, a space and one name.
    out = git(path, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames")
    rows = [row.decode("utf-8", "replace") for row in out.split(b"\0") if row]
    if not rows:
        return []
    names = shown(row[3:] for row in rows)
    files = [row[:3] + name for row, name in zip(rows, names, strict=True)]
    return [problem("dirty_worktree", f"{path} is not clean", files=files)]


def failure(runner: Any, root: Path, code: str, *cmd: str) -> tuple[int | None, LandError]:
    """Run one command of worktrunk: its exit code, None without one, and the error it would be.

    The error goes into answers and into the log, so what the scan would find is not in it.
    """
    try:
        done = runner(
            list(cmd),
            cwd=str(root),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=STEP_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, LandError(code, masked(f"{cmd[0]}: {exc}"))
    # Before the cut: half a key is one that no rule finds.
    said = masked(_ANSI.sub("", f"{done.stdout}\n{done.stderr}")).strip()[-SAID_LEN:]
    return done.returncode, LandError(code, said or f"{cmd[0]} exited {done.returncode}")


def fetch(root: Path) -> None:
    git(root, *FETCH, env=NO_PROMPT)


def origin_tips(root: Path) -> list[str]:
    """Every commit a branch of origin stands on."""
    out = git(root, "for-each-ref", "--format=%(objectname)", ORIGIN)
    return sorted(set(out.decode("ascii").split()))


def push(root: Path, branch: str, commit: str) -> None:
    """Exactly this commit to origin, in a plain step forward and with git's own hook."""
    env = dict(NO_PROMPT)
    if landcopy.BIN is not None:
        env["PATH"] = f"{landcopy.BIN}{os.pathsep}{os.environ.get('PATH', '')}"
    try:
        git(
            root, "push", "--no-follow-tags", "origin", f"{commit}:{HEADS}{branch}",
            env=env, timeout=STEP_TIMEOUT_S,
        )  # fmt: skip
    except ScanError as exc:
        raise LandError("push_failed", str(exc)[-SAID_LEN:]) from exc
    fetch(root)
    if commit_of(root, ORIGIN + branch) != commit:
        raise LandError("push_unconfirmed", f"origin/{branch} does not stand on {commit}")


def refusal(found: list[dict[str, Any]], word: str) -> str:
    codes = ", ".join(dict.fromkeys(one["code"] for one in found))
    return f"{word}: {codes}"


class Lander:
    """One call of `plan land`. `close` ends the branch's panes and answers like `dispatch close`."""

    def __init__(
        self,
        root: Path,
        slug: str,
        cfg: LandSettings,
        data: dict[str, Any],
        *,
        orders_dir: str | Path,
        close: Callable[[str], dict[str, Any]],
        runner: Any = subprocess.run,
    ) -> None:
        self.root, self.slug, self.cfg, self.data = root, slug, cfg, data
        self.orders_dir, self.close, self.runner = orders_dir, close, runner
        self.branch = plan_branch(slug)
        self.protected = (*PROTECTED, *cfg.protect)
        self._run = partial(failure, runner, root)
        self.target = of_run(plan_orders(slug, orders_dir=orders_dir), cfg).branch

    # -- what stands where

    @cached_property
    def tip(self) -> str:
        tip = commit_of(self.root, f"refs/heads/{self.branch}")
        if tip is None:
            raise LandError("no_branch", f"there is no branch {self.branch}")
        return tip

    @cached_property
    def base(self) -> str:
        base = commit_of(self.root, HEADS + self.target)
        if base is None:
            raise LandError("no_target_branch", f"there is no branch {self.target}")
        return base

    @cached_property
    def commits(self) -> list[str]:
        return _commits(self.root, self.base, self.tip)

    @cached_property
    def scan(self) -> Scan:
        return scan_range(self.root, self.tip, self.base)

    def approval(self, tip: str) -> Landing | None:
        """The human's newest word on exactly this state of the branch."""
        return next(
            (
                one
                for one in landings(self.orders_dir)
                if one.approved and one.slug == self.slug and one.tip == tip
            ),
            None,
        )

    # -- the conditions

    def _released(self) -> list[dict[str, Any]]:
        """The main branch is the human's: beside a work branch, and for every push of an agent."""
        if self.target != self.cfg.main or not (
            self.cfg.main != self.cfg.work or (self.cfg.push and for_an_agent())
        ):
            return []
        why = f"the human brings it to {self.target}: `lean-herdr release {self.branch}`"
        return [problem("needs_release", why)]

    def _ready(self) -> list[dict[str, Any]]:
        orders = plan_orders(self.slug, orders_dir=self.orders_dir)
        answer, _plan = next_answer(self.root, self.slug, self.data, orders, runner=self.runner)
        if answer.get("step") == "merge":
            return []
        return [problem("not_ready", "`plan next` does not answer merge", next=answer)]

    def _same(self, old: str) -> bool:
        return same_changes(self.root, self.base, old, self.tip)

    def _reviewed(self) -> list[dict[str, Any]]:
        """The review of the branch began and ended on this tip, or on what a rebase made of it."""
        reviews = [
            order
            for order in counted(plan_orders(self.slug, orders_dir=self.orders_dir))
            if order.step == "review" and order.plan_task == "branch"
        ]
        last = reviews[-1] if reviews else None
        if last is not None and _approves(last):
            done = commit_of(self.root, last.done_head) if last.done_head else None
            start = commit_of(self.root, last.start_head) if last.start_head else done
            if done is not None and done == start and self._same(done):
                return []
        why = f"no review of the whole branch ruled `result` on {self.tip}"
        return [problem("unreviewed_commits", why)]

    def _scanned(self) -> list[dict[str, Any]]:
        found = [finding.as_dict() for finding in self.scan.findings]
        why = f"the scan finds {len(found)} places"
        return [problem("scan_findings", why, findings=found)] if found else []

    def _protected(self) -> list[dict[str, Any]]:
        touched = {name for commit in self.commits for name in _names(self.root, commit)}
        files = sorted(name for name in touched if matches(name, self.protected))
        exempt = [one.as_dict() for one in self.scan.exemptions]
        if self.approval(self.tip) or not (files or exempt):
            return []
        why = "the run changes what checks it; the human approves this commit or lands it"
        rest = {"exemptions": exempt} if exempt else {}
        return [problem("protected_paths", why, files=shown(files), approve=self.tip, **rest)]

    def _hook(self) -> list[dict[str, Any]]:
        why = hook_problem(self.root)
        return [problem("hook_missing", why)] if why else []

    def _during_landings(self, there: str) -> set[str]:
        """What came to the target while a landing was running, that is behind its checks.

        Nobody saw it, so not even a document goes along. A landing that merged is counted from its
        merge, any other from where the target stood before, both until their order ended. An order
        that does not say where the target stood then counts as running until origin has the landing.
        """
        onto, found = HEADS + self.target, set()
        for one in landings(self.orders_dir):
            if one.approved or one.target != self.target:
                continue
            since = commit_of(self.root, one.tip) if one.state != "failed" else None
            if since is None or not is_ancestor(self.root, since, onto):
                since = commit_of(self.root, one.base)
            until = commit_of(self.root, one.end) if one.end else None
            if since and (until or not is_ancestor(self.root, since, there)):
                found |= set(_commits(self.root, since, until or onto))
        return found

    def _origin(self, landing: Landing | None = None) -> list[dict[str, Any]]:
        """What a push of the target would take along beside this run."""
        fetch(self.root)
        self._end_broken_off(landing)
        there = commit_of(self.root, ORIGIN + self.target)
        if there and not is_ancestor(self.root, there, HEADS + self.target):
            why = f"origin/{self.target} has commits that {self.target} lacks"
            return [problem("remote_ahead", why)]
        main = commit_of(self.root, ORIGIN + self.cfg.main)
        there = there or main
        if there is None:
            why = f"origin has neither {self.target} nor {self.cfg.main}"
            raise ScanError(why)
        landed = {
            commit
            for one in landings(self.orders_dir)
            if not one.approved and one.state != "failed"
            for commit in one.commits
        }
        landed |= merged_back(self.orders_dir)
        tip = landing.tip if landing else self.tip
        approval = self.approval(tip)
        vouched = [approval.base] if approval else []
        vouched += [landing.waived] if landing and landing.waived else []
        # A release brought what origin's main branch has.
        vouched += [main] if main else []
        for commit in vouched:
            landed |= set(_commits(self.root, there, commit))
        unseen = self._during_landings(there)
        loose = [
            commit
            for commit in _commits(self.root, there, HEADS + self.target)
            if commit not in landed
            and (
                commit in unseen
                or not all(
                    matches(name, DOCS) and not matches(name, self.protected)
                    for name in _names(self.root, commit)
                )
            )
        ]
        if not loose:
            return []
        why = f"{len(loose)} commits on {self.target} came through no `plan land`"
        return [problem("unchecked_commits", why, commits=loose, approve=tip)]

    def problems(self) -> list[dict[str, Any]]:
        """Every condition of the merge that does not hold."""
        checks: list[Callable[[], list[dict[str, Any]]]]
        checks = [self._released, self._ready, self._reviewed]
        checks += [partial(unclean, self.root, self.branch), self._scanned, self._protected]
        if self.cfg.push:
            checks += [self._hook, self._origin]
        found: list[dict[str, Any]] = []
        for check in checks:
            try:
                found += check()
            except ScanError as exc:
                broken = problem("check_broken", str(exc))
                found += [] if broken in found else [broken]
        return found

    # -- the steps

    def approve(self, commit: str, tip: str) -> None:
        """Write the human's word into the log. It counts for this commit alone."""
        if commit_of(self.root, commit) != tip:
            raise LandError("approve_mismatch", f"{self.branch} stands on {tip}, not on {commit}")
        task_id = new_task_id()
        given = {
            "to_agent": HUMAN,
            "description": f"Landing of {self.slug} approved by the human",
            "plan": self.slug,
            "step": LAND,
            "approved": True,
            "target": self.target,
            "tip": tip,
            "base": self.base,
        }
        append(task_id, "created", HUMAN, given, orders=self.orders_dir)
        done = {"message": f"approved at {tip}"}
        append(task_id, "completed", HUMAN, done, orders=self.orders_dir)

    def _rebase(self) -> None:
        """Bring the branch onto its target before the merge, so that what is merged was compared."""
        if is_ancestor(self.root, self.base, self.tip):
            return
        path, old = worktree_of(self.root, self.branch), self.tip
        _, failed = self._run("rebase_failed", "wt", "-C", str(path), "step", "rebase", self.target)
        for name in ("tip", "commits", "scan"):
            self.__dict__.pop(name, None)
        if worktree_of(self.root, self.branch) is None:
            # Stopped in the middle: the worktree goes back to where it stood.
            git(Path(str(path)), "rebase", "--abort")
        if not is_ancestor(self.root, self.base, self.tip):
            raise failed
        if not self._same(old):
            why = f"the rebase onto {self.target} changed the changes of {old}; {self.tip} needs a review"
            raise LandError("unreviewed_commits", why)
        if self.scan.findings:
            raise LandError("scan_findings", "the scan finds something in the rebased commits")

    def _end(self, task_id: str, kind: str, message: str, target: str = "") -> None:
        """End a landing's order, and keep where its target stood then."""
        said = {"message": message, "end": commit_of(self.root, HEADS + (target or self.target))}
        append(task_id, kind, LANDER, said, orders=self.orders_dir)

    def _end_broken_off(self, mine: Landing | None = None) -> None:
        """End every landing that was killed before its merge or behind its push, of any run.

        Under the lock of `alone`: nobody is at work on one of them but on `mine`. One that merged
        and that origin lacks stays open: its own run goes on with it. The cleanup comes before the
        push: where the worktree still stands, somebody else's push brought the run to origin.
        """
        for one in landings(self.orders_dir):
            if one.state != "created" or (mine and one.id == mine.id):
                continue
            tip = commit_of(self.root, one.tip)

            def on(ref: str, tip: str | None = tip) -> bool:
                there = commit_of(self.root, ref)
                return bool(tip and there and is_ancestor(self.root, tip, there))

            if not on(HEADS + one.target):
                self._end(one.id, "failed", "broken off before the merge", one.target)
            elif on(ORIGIN + one.target):
                left = worktree_of(self.root, plan_branch(one.slug)) is not None
                why = "at the cleanup, pushed by somebody else" if left else "behind the push"
                self._end(one.id, "completed", f"broken off {why}", one.target)

    def _merge(self) -> Landing:
        approval = self.approval(self.tip)
        self._rebase()
        task_id = new_task_id()
        given = {
            "to_agent": LANDER,
            "description": f"Landing of {self.slug}",
            "plan": self.slug,
            "step": LAND,
            "target": self.target,
            "tip": self.tip,
            "base": self.base,
            "commits": self.commits,
            "waived": approval.base if approval else "",
        }
        append(task_id, "created", LANDER, given, orders=self.orders_dir)
        path = worktree_of(self.root, self.branch)
        now = commit_of(self.root, HEADS + self.branch)
        if now != self.tip:
            moved = LandError("branch_moved", f"{self.branch} is on {now}, checked was {self.tip}")
            self._end(task_id, "failed", str(moved))
            raise moved
        # `--no-rebase`: exactly these commits, or none when the target moved again.
        marked = partial(self.runner, preexec_fn=partial(mark, self.orders_dir))
        _, failed = failure(
            marked, self.root, "merge_failed", "wt", "-C", str(path), "merge", self.target, "--yes",
            "--no-commit", "--no-remove", "--no-rebase",
        )  # fmt: skip
        if not is_ancestor(self.root, self.tip, HEADS + self.target):
            self._end(task_id, "failed", str(failed))
            raise failed
        return next(one for one in landings(self.orders_dir) if one.id == task_id)

    def _remove(self) -> None:
        _, failed = self._run("remove_failed", "wt", "remove", self.branch, "--yes", "--foreground")
        if worktree_of(self.root, self.branch) is not None:
            raise failed

    def _push(self, landing: Landing) -> None:
        """The target to origin, in a plain step forward and with git's own hook."""
        # Before the checks: what comes to the target behind them is not pushed.
        new = commit_of(self.root, HEADS + self.target) or ""
        found = [*self._origin(landing), *self._hook()]
        there = commit_of(self.root, ORIGIN + self.target)
        if there and is_ancestor(self.root, landing.tip, there):
            return
        if self.target == self.cfg.main and for_an_agent():
            # Merged while `push` was off, or under other branches: `_released` did not hold it.
            why = f"no agent pushes {self.target}: the human runs `plan land {self.slug}`"
            raise LandError("needs_release", why, problems=[problem("needs_release", why)])
        if found:
            raise LandError(found[0]["code"], found[0]["message"], problems=found)
        scan = scan_range(self.root, new, *origin_tips(self.root))
        if scan.findings:
            rest = [finding.as_dict() for finding in scan.findings]
            why = f"what origin lacks of {self.target} is not clean"
            raise LandError("scan_findings", why, findings=rest)
        push(self.root, self.target, new)

    def _branch_state(self) -> dict[str, Any]:
        """The branch beside the worktree. `plan land` deletes none; `wt remove` does once the
        default branch has it. None: git gave no answer."""
        try:
            ref = f"refs/heads/{self.branch}"
            removed = not git(self.root, "for-each-ref", "--format=%(refname)", ref)
        except ScanError:
            removed = None
        return {"branch": self.branch, "branch_removed": removed}

    def _finish(self, landing: Landing) -> dict[str, Any]:
        """Everything behind the merge, from the first open step on."""
        done = {"merged": True, "closed": False, "removed": False, "pushed": False}
        rest = {
            "slug": self.slug,
            "target": self.target,
            "tip": landing.tip,
            "commits": len(landing.commits),
        }
        try:
            if worktree_of(self.root, self.branch) is not None:
                answer = self.close(self.branch)
                if not answer.get("ok"):
                    raise LandError("close_failed", str(answer.get("error")), close=answer)
                done["closed"] = True
                self._remove()
            done["closed"] = done["removed"] = True
            if self.cfg.push:
                self._push(landing)
                done["pushed"] = True
        except LandError as exc:
            failed = {"ok": False, "error": str(exc), **rest, **done, **exc.rest}
            return {**failed, **self._branch_state()}
        except ScanError as exc:
            failed = {"ok": False, "error": f"git_failed: {one_line(str(exc))}", **rest, **done}
            return {**failed, **self._branch_state()}
        if landing.state != "completed":
            said = "landed" + (" and pushed" if done["pushed"] else "")
            self._end(landing.id, "completed", said)
        return {"ok": True, **rest, **done, **self._branch_state()}

    def land(self, approve: str | None = None) -> dict[str, Any]:
        self._end_broken_off()
        landing = _merged(self.root, self.slug, self.orders_dir)
        if approve is not None:
            self.approve(approve, landing.tip if landing else self.tip)
        if landing is None:
            _ = self.tip  # no branch: nothing to check
            found = self.problems()
            if found:
                return {"ok": False, "error": refusal(found, "land_refused"), "problems": found}
            landing = self._merge()
        return self._finish(landing)


def _close(root: Path, data: dict[str, Any]) -> Callable[[str], dict[str, Any]]:
    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.workers.dispatch import close_worktree

    return lambda branch: close_worktree(branch, herdr=Herdr(), root=root, raw=data)


def land(
    root: Path,
    slug: str,
    cfg: LandSettings,
    data: dict[str, Any],
    *,
    approve: str | None = None,
    orders_dir: str | Path,
    close: Callable[[str], dict[str, Any]] | None = None,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """`plan land`: one landing at a time per repository. Every answer says `merged`."""
    if not cfg.merge:
        why = f"land_off: the vault's config.toml has no [land.{root.name}] with merge = true"
    elif approve is not None and not COMMIT_RE.fullmatch(approve):
        why = f"usage_error: --approve {approve!r} is no commit id"
    elif approve is not None and for_an_agent():
        why = "human_only: --approve belongs to the human; report what needs the approval"
    else:
        why = ""
    answer: dict[str, Any] = {"ok": False, "error": why}
    if not why:
        lander = Lander(
            root, slug, cfg, data,
            orders_dir=orders_dir, close=close or _close(root, data), runner=runner,
        )  # fmt: skip
        try:
            with alone(orders_dir):
                answer = lander.land(approve)
        except LandError as exc:
            answer = {"ok": False, "error": str(exc), **exc.rest}
        except ScanError as exc:
            answer = {"ok": False, "error": f"git_failed: {one_line(str(exc))}"}
    if "merged" not in answer:
        answer["merged"] = is_merged(root, slug, orders_dir, cfg)
    return answer
