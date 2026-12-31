"""Worktree resolution: worktrunk creates, Herdr lists.

No registry of its own -- `herdr worktree list` names every tree, and `wt switch
--format json` returns the path directly. A worktree is only a pane's directory
(spec A 1): it gets no workspace of its own.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.orders import PLAN_SLUG_RE

WT_TIMEOUT_S = 120.0
GIT_TIMEOUT_S = 5.0

#: Per role, the files a worker needs from the main checkout that git does not carry into a
#: worktree (spec B). `workspace init` writes it from templates/worktree-files.toml.
WORKTREE_FILES = Path(".lean-ctx") / "lean-herdr" / "worktree-files.toml"


class WorktrunkMissing(RuntimeError):
    """`wt` is not installed — everything still works without --worktree."""


class ProvisionError(RuntimeError):
    """The role's list is broken, or names a file the main checkout lacks or that lies outside it."""


def repo_root_from(worktree_list: dict[str, Any]) -> Path | None:
    """`.result.source.repo_root` — never assume $PWD (H8)."""
    root = ((worktree_list.get("result") or {}).get("source") or {}).get("repo_root")
    return Path(root) if root else None


def find_worktree(worktree_list: dict[str, Any], branch: str) -> dict[str, Any] | None:
    for entry in (worktree_list.get("result") or {}).get("worktrees") or ():
        if isinstance(entry, dict) and entry.get("branch") == branch:
            return entry
    return None


def wt_switch(
    branch: str,
    *,
    cwd: str | Path,
    runner: Any = subprocess.run,
    base: str = "@",
    create: bool = True,
) -> Path | None:
    """`wt switch --create <branch> --base <base> --no-cd --format json --yes` → .path.

    `create=False` leaves `--create` and `--base` out: a worktree for a branch that is there.
    `wt` refuses `--create` for such a branch (measured 2026-12-30: exit 1, no output).

    `--no-cd` because the script doesn't change directory; `--yes` because no
    human is sitting at the approval prompt. `base` defaults to `@` (the
    currently checked-out branch) rather than `wt`'s own default (the repo's
    default branch): the order-log path is self-referential -- a worker reads
    its role prompt from `.lean-ctx/lean-herdr/roles/`, which is introduced by
    the orchestrator's own branch. A worktree branched off `main` structurally
    lacks those files, so the worker starts without a prompt, never reports,
    and the orchestrator runs into the wait-mode timeout with `no_reply`.

    The report CLI itself is no longer part of this argument: `lean-herdr`
    lives on the PATH, not in the tree. Measured before that move: `wt switch
    --create feat/probe` with no `--base` produced a worktree at `main`'s HEAD,
    missing `bin/herdr-report`, `.claude/settings.json` and
    `lean_herdr/orders/orderlog.py` alike -- the second and third of those still
    travel in the branch today.

    Honest subtlety: this runs with `cwd=repo_root` (H8). So `@` resolves to
    whatever is checked out at the MAIN checkout — not necessarily the
    orchestrator's own branch, if the orchestrator itself is running inside a
    linked worktree.

    Also unchanged by this fix, and worth writing down so nobody "fixes" it
    back by accident: per `wt switch --help`, a branch created with an
    explicit `--base` gets no upstream unless its name matches an existing
    remote branch. That was already true of the old, defaulted `--base` — not
    a regression.
    """
    if shutil.which("wt") is None:
        raise WorktrunkMissing("wt is not installed")
    target = ["--create", branch, "--base", base] if create else [branch]
    try:
        proc = runner(
            ["wt", "switch", *target, "--no-cd", "--format", "json", "--yes"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=WT_TIMEOUT_S,
        )
    except OSError, subprocess.SubprocessError:
        return None
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    path = data.get("path") if isinstance(data, dict) else None
    return Path(path) if path else None


def branch_exists(branch: str, *, cwd: str | Path, runner: Any = subprocess.run) -> bool:
    """Whether the repository has a local branch of this name. False when git gives no answer."""
    try:
        proc = runner(
            ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
        )
    except OSError, subprocess.SubprocessError:
        return False
    return proc.returncode == 0


def ensure_worktree(
    branch: str,
    *,
    herdr: Herdr,
    cwd: str | Path,
    base: str = "@",
    runner: Any = subprocess.run,
) -> Path:
    """The branch's worktree path -- reuse an existing one, otherwise create it.

    Herdr first: `worktree list` names a tree `wt switch` made too (M6), then worktrunk
    creates one. A branch `plan/<slug>` that is there, an approved plan's, is opened as it is.
    Every other branch that is there stays refused by `wt switch --create`: old commits must
    not become the base of a new task unseen. No workspace: the pane lands in the run's
    workspace (spec A 1), and the worktree is only its cwd. `base` is what a new branch starts from.
    """
    listing = herdr.worktree_list(cwd)
    repo_root = repo_root_from(listing) or Path(cwd)
    existing = find_worktree(listing, branch)
    if existing and existing.get("path"):
        return Path(existing["path"])
    prefix, _, slug = branch.partition("/")
    of_plan = prefix == "plan" and PLAN_SLUG_RE.fullmatch(slug) is not None
    there = of_plan and branch_exists(branch, cwd=repo_root, runner=runner)
    path = wt_switch(branch, cwd=repo_root, runner=runner, base=base, create=not there)
    if path is None:
        raise WorktrunkMissing(f"wt switch returned no path for {branch}")
    return path


def role_files(root: Path, role: str) -> list[str]:
    """The paths `worktree-files.toml` lists for `role` -- none without the file or the table.

    A file that is there but broken is an error, never an empty list: a worker would
    otherwise start without the skills the list exists for.
    """
    path = root / WORKTREE_FILES
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ProvisionError(f"worktree_files_unreadable: {path}: {exc}") from exc
    table = data.get(role)
    if table is None:
        return []
    files = table.get("files", []) if isinstance(table, dict) else None
    if not isinstance(files, list) or not all(isinstance(rel, str) for rel in files):
        raise ProvisionError(
            f"worktree_files_unreadable: {path}: [{role}].files is no list of paths"
        )
    return files


def provision(root: Path, worktree: Path, files: list[str]) -> list[str]:
    """Copy every listed file the worktree lacks out of the main checkout. Never overwrites.

    Every path is checked before anything is copied: one outside the repository, or one
    the main checkout lacks, raises and leaves the worktree untouched -- a worker never
    starts without its skill. Returns the paths it copied.
    """
    outside = [rel for rel in files if Path(rel).is_absolute() or ".." in Path(rel).parts]
    if outside:
        raise ProvisionError(f"worktree_file_outside: {', '.join(outside)}")
    missing = [rel for rel in files if not (root / rel).is_file()]
    if missing:
        raise ProvisionError(f"worktree_file_missing: {', '.join(missing)}")
    copied: list[str] = []
    for rel in files:
        target = worktree / rel
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, target)
        copied.append(rel)
    return copied
