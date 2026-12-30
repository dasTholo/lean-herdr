"""One workspace per run: `orch` left, the other agents in the middle, the reviewers right.

The operator's layout (spec A, 2026-09-24). A pane's column comes out of its geometry,
never out of a name: a split down changes heights only (M4), so a column is a group of
equal `x` in `herdr pane layout`. Only the placeholders carry a label anybody reads, and
`pane layout` reports none -- the labels come out of `pane list` (M8). Reading and
splitting runs under one lock per repository (`locked`), so two dispatches never split
the same pane.

`build_skeleton` lays the columns out before `orch` starts, `run_workspace` finds the
run's workspace, `place_worker` is `dispatch`'s one entry.
"""

from __future__ import annotations

import contextlib
import fcntl
import time
from collections.abc import Callable, Generator, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.orderlog import OrderLogError, state_dir
from lean_herdr.settings import ORCHESTRATOR_AGENT, WorkspaceSettings

#: The label of the pane `orch` runs in, and of the slot a skeleton without `orch` keeps.
ORCH_LABEL = "lean-herdr: orch"
#: The two columns an agent lands in; `orch` alone stands left.
Column = Literal["middle", "right"]
MIDDLE: Column = "middle"
RIGHT: Column = "right"
#: A placeholder holds its column open while no agent runs in it (A4).
LABELS: dict[Column, str] = {MIDDLE: "lean-herdr: agents", RIGHT: "lean-herdr: reviewers"}
#: An agent's name -> every column a role of that name belongs to; empty for a foreign name.
ColumnsOf = Callable[[str], set[Column]]

#: A column's tallest pane is split in half (A4).
HALF = 0.5

#: `pane split --ratio` is the share the split pane keeps (M2): R keeps 0.5, then 0.6 of
#: that -- `orch` 30 %, the middle 20 %, the right 50 % of the width.
SKELETON_RATIOS = (0.5, 0.6)

#: Beside the `orders` directory `state_dir()` names -- the repository's own state.
LOCK_FILE = "layout.lock"
#: Read on every call, so a test can shorten it.
LOCK_TIMEOUT_S = 10.0
LOCK_INTERVAL_S = 0.1


class LayoutError(RuntimeError):
    """`layout_busy` or `layout_lock_failed: <why>`: nothing was read or split."""


@dataclass(frozen=True)
class RunWorkspace:
    """Where a run's panes go.

    `anchor` is the pane the tab is read through (`pane layout` knows only `--pane`);
    `left` the pane of `orch` or its slot, None when there is neither -- the layout then
    counts as foreign (spec A 2.3).
    """

    workspace_id: str | None
    anchor: str | None
    left: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class PlaceResult:
    """The new pane, or the error; `degraded` in a foreign layout, `note` for a placeholder
    that would not close and for a focus that did not come back."""

    pane: str | None
    error: str | None = None
    degraded: bool = False
    note: str | None = None


@dataclass(frozen=True)
class ReleaseResult:
    """The panes closed and those that would not close; `note` for a placeholder that would
    not open or take its label."""

    closed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    note: str | None = None


@dataclass(frozen=True)
class SkeletonResult:
    """The pane `orch` starts in, or the error; `degraded` when `orch` does not end up left."""

    pane: str | None
    error: str | None = None
    degraded: bool = False


@dataclass(frozen=True)
class _Pane:
    id: str
    x: int
    y: int
    width: int
    height: int
    label: str


def column_for(role: str, works: Mapping[str, str]) -> Column:
    """RIGHT for a role behind a work that has `review` as one of its dash-separated parts --
    `review`, `plan-review`, `review-final` (A3) -- MIDDLE for every other role."""
    parts = [work.split("-") for work, owner in works.items() if owner == role]
    return RIGHT if any("review" in part for part in parts) else MIDDLE


@contextlib.contextmanager
def locked(
    root: Path,
    *,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.monotonic,
) -> Generator[None]:
    """Hold `<repository state>/layout.lock` for one read-and-split (A6) -- or LayoutError.

    `flock`: the kernel frees it when its holder dies. No longer than LOCK_TIMEOUT_S.
    """
    try:
        handle = (state_dir(root).parent / LOCK_FILE).open("a")
    except (OrderLogError, OSError) as exc:
        raise LayoutError(f"layout_lock_failed: {exc}") from exc
    with handle:
        deadline = now() + LOCK_TIMEOUT_S
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if now() >= deadline:
                    raise LayoutError("layout_busy") from None
                sleep(LOCK_INTERVAL_S)
            except OSError as exc:
                raise LayoutError(f"layout_lock_failed: {exc}") from exc
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _read(herdr: Herdr, anchor: str) -> list[_Pane]:
    """The panes of the tab `anchor` stands in: rectangles from `pane layout`, labels from
    `pane list`. Empty when herdr knows no such pane."""
    snapshot = herdr.pane_layout(anchor)
    if snapshot is None:
        return []
    workspace = str(snapshot.get("workspace_id") or "") or None
    labels = {str(p.get("pane_id")): str(p.get("label") or "") for p in herdr.pane_list(workspace)}
    panes: list[_Pane] = []
    for entry in snapshot.get("panes") or ():
        rect = entry.get("rect") if isinstance(entry, dict) else None
        if not isinstance(rect, dict) or not entry.get("pane_id"):
            continue
        pane = str(entry["pane_id"])
        panes.append(
            _Pane(
                pane,
                int(rect.get("x") or 0),
                int(rect.get("y") or 0),
                int(rect.get("width") or 0),
                int(rect.get("height") or 0),
                labels.get(pane, ""),
            )
        )
    return panes


def _columns(panes: Iterable[_Pane]) -> list[list[_Pane]]:
    """Groups of equal `x`, left to right."""
    by_x: dict[int, list[_Pane]] = {}
    for pane in panes:
        by_x.setdefault(pane.x, []).append(pane)
    return [by_x[x] for x in sorted(by_x)]


def _take_over(
    herdr: Herdr, holder: str, *, cwd: str | Path, env: dict[str, str], focus: bool
) -> PlaceResult:
    """A new pane in the place of the placeholder `holder`: split down, then close it."""
    pane = herdr.pane_split(cwd, pane=holder, direction="down", env=env, focus=focus)
    if not pane:
        return PlaceResult(None, error="pane_split_failed")
    if herdr.pane_close(holder):
        return PlaceResult(pane)
    return PlaceResult(pane, note=f"placeholder {holder} could not be closed")


def _rebuild_columns(herdr: Herdr, left: str, *, cwd: str | Path) -> dict[Column, str] | None:
    """Both placeholders anew, right of the lone pane `left`; None when a split failed.

    `left` keeps its place, so nothing swaps. When the second split fails the first pane is
    closed again: the next call finds `left` alone once more, or, if it would not close, a
    foreign layout with a pane to split.
    """
    right = herdr.pane_split(cwd, pane=left, direction="right", ratio=SKELETON_RATIOS[0])
    if not right:
        return None
    middle = herdr.pane_split(cwd, pane=left, direction="right", ratio=SKELETON_RATIOS[1])
    if not middle:
        herdr.pane_close(right)
        return None
    holders: dict[Column, str] = {MIDDLE: middle, RIGHT: right}
    for column, holder in holders.items():
        herdr.pane_rename(holder, LABELS[column])
    return holders


def _missing_column(
    herdr: Herdr, groups: list[list[_Pane]], left: str | None, columns_of: ColumnsOf | None
) -> Column | None:
    """The one column that is gone beside `left`, or None when that is not certain.

    Two columns, the left one `left` alone. The other one tells which it is through the label
    of a placeholder and the names of its agents: at least one pane has to, and all that do
    have to agree.
    """
    if len(groups) != 2 or [p.id for p in groups[0]] != [left]:
        return None
    names = {str(a.get("pane_id")): str(a.get("name") or "") for a in herdr.agent_list()}
    found: set[Column] = set()
    for pane in groups[1]:
        found |= {column for column, label in LABELS.items() if label == pane.label}
        if columns_of is not None and names.get(pane.id):
            found |= columns_of(names[pane.id])
    if len(found) != 1:
        return None
    return MIDDLE if found == {RIGHT} else RIGHT


def _reopen(
    herdr: Herdr, left: str, column: Column, standing: list[_Pane], *, cwd: str | Path
) -> bool:
    """Open the missing `column` again beside `left`; `standing` is the column still there.

    A split of `left` only ever makes a middle column. So for the right one that new column
    gets as many panes as `standing` has, and the two trade places pane by pane (`pane move`
    changes nothing within a tab). The topmost new pane stays as the placeholder. No pane of
    `standing` is closed, renamed or started anew.

    False when a step failed: the swaps are undone and the new panes closed, as far as herdr
    lets them.
    """
    old = [p.id for p in sorted(standing, key=lambda p: p.y)] if column == RIGHT else []
    fresh: list[str] = []
    swapped: list[tuple[str, str]] = []

    def build() -> bool:
        for number in range(max(len(old), 1)):
            # Equal shares, top to bottom: the lowest new pane keeps one of those left.
            pane = (
                herdr.pane_split(
                    cwd, pane=fresh[-1], direction="down", ratio=1 / (len(old) - number + 1)
                )
                if fresh
                else herdr.pane_split(cwd, pane=left, direction="right", ratio=SKELETON_RATIOS[1])
            )
            if not pane:
                return False
            fresh.append(pane)
        if not herdr.pane_rename(fresh[0], LABELS[column]):
            return False
        # The placeholder last: herdr moves the focus onto the first pane of a swap.
        for pair in reversed(list(zip(fresh, old, strict=False))):
            if not herdr.pane_swap(*pair):
                return False
            swapped.append(pair)
        return True

    if build():
        # A new pane that will not close stays an empty shell in the right column.
        closed = [herdr.pane_close(pane) for pane in fresh[1:]]
        return all(closed)
    for pair in reversed(swapped):
        herdr.pane_swap(*pair)
    for pane in reversed(fresh):
        herdr.pane_close(pane)
    return False


def _focused(herdr: Herdr, panes: Iterable[_Pane]) -> str | None:
    """The one of `panes` the human types into, None when that is elsewhere.

    `pane list` marks one pane in the whole session (measured 2026-12-30), `pane layout` one
    in every tab, also in a tab nobody looks at.
    """
    here = {p.id for p in panes}
    marked = (str(p.get("pane_id")) for p in herdr.pane_list() if p.get("focused") is True)
    return next((pane for pane in marked if pane in here), None)


def _beside(groups: list[list[_Pane]], pane: str) -> tuple[str, str] | None:
    """A pane next to `pane`, and the direction that leads from there to `pane`."""
    for index, group in enumerate(groups):
        ids = [p.id for p in sorted(group, key=lambda p: p.y)]
        if pane not in ids:
            continue
        at = ids.index(pane)
        if at > 0:
            return ids[at - 1], "down"
        if len(ids) > 1:
            return ids[1], "up"
        if index > 0:
            return groups[index - 1][0].id, "right"
        return (groups[1][0].id, "left") if len(groups) > 1 else None
    return None


def _refocus(herdr: Herdr, pane: str) -> bool:
    """The focus back onto `pane` after a rebuild of its tab. False when it did not get there.

    An agent's pane gets it as that agent, any other as the neighbour of a pane beside it.
    What `pane list` says afterwards counts, not the exit code. A human who went to another
    tab meanwhile is left there. False as well when the tab cannot be read: nobody knows then.
    """
    panes = _read(herdr, pane)
    if not panes:
        return False
    if _focused(herdr, panes) in (pane, None):
        return True
    beside = _beside(_columns(panes), pane)
    if any(str(a.get("pane_id")) == pane for a in herdr.agent_list()):
        herdr.agent_focus(pane)
    elif beside is not None:
        herdr.pane_focus(*beside)
    return _focused(herdr, panes) == pane


def _into_column(
    herdr: Herdr,
    members: list[_Pane],
    column: Column,
    *,
    cwd: str | Path,
    env: dict[str, str],
    focus: bool,
) -> PlaceResult:
    """A new pane in a column that stands: in its placeholder's place, else below its tallest."""
    if len(members) == 1 and members[0].label == LABELS[column]:
        return _take_over(herdr, members[0].id, cwd=cwd, env=env, focus=focus)
    top = max(members, key=lambda p: (p.height, -p.y))
    pane = herdr.pane_split(cwd, pane=top.id, direction="down", ratio=HALF, env=env, focus=focus)
    return PlaceResult(pane) if pane else PlaceResult(None, error="pane_split_failed")


def place(
    herdr: Herdr,
    run: RunWorkspace,
    column: Column,
    *,
    cwd: str | Path,
    env: dict[str, str],
    focus: bool = False,
    root: str | Path | None = None,
    columns_of: ColumnsOf | None = None,
) -> PlaceResult:
    """A new pane with `cwd` and `env` in `column` of the run's tab (A4, A5). Under `locked`.

    Three groups with `run.left` in the left one: a column that holds only its placeholder
    has it split down and closed; any other column has its tallest pane split down in
    half, the upper one on a tie: a quarter, a quarter and a half from the top, whatever
    the height. `run.left` alone in its tab gets both columns back first; their
    placeholders open in `root`, the repository, never in a worktree about to go (`cwd`
    without one). With one column missing it is opened again first, where `_missing_column`
    can tell which; the result is `degraded` when that failed. The pane of this tab that had
    the focus keeps it, or `note` says so. Anything else is a foreign layout: its largest pane
    is split -- never the pane of `orch` -- to the right when it is more than twice as wide as
    high, else down, and the result is `degraded`.
    """
    home = cwd if root is None else root
    panes = _read(herdr, run.anchor) if run.anchor else []
    groups = _columns(panes)
    failed, lost = False, None
    gone = _missing_column(herdr, groups, run.left, columns_of)
    if gone is not None:
        focused = _focused(herdr, panes)
        failed = not _reopen(herdr, groups[0][0].id, gone, groups[1], cwd=home)
        if focused is not None and not _refocus(herdr, focused):
            lost = f"the focus could not be given back to {focused}"
        panes = _read(herdr, groups[0][0].id) or panes
        groups = _columns(panes)
    if len(groups) == 3 and any(p.id == run.left for p in groups[0]):
        members = groups[1] if column == MIDDLE else groups[2]
        placed = _into_column(herdr, members, column, cwd=cwd, env=env, focus=focus)
        note = "; ".join(filter(None, (lost, placed.note))) or None
        return replace(placed, degraded=failed and placed.pane is not None, note=note)
    if not panes:
        return PlaceResult(None, error="no_anchor_pane")
    others = [p for p in panes if p.id != run.left]
    if not others:
        holders = _rebuild_columns(herdr, panes[0].id, cwd=home)
        if holders is None:
            return PlaceResult(None, error="pane_split_failed")
        return _take_over(herdr, holders[column], cwd=cwd, env=env, focus=focus)
    big = max(others, key=lambda p: p.width * p.height)
    direction = "right" if big.width > 2 * big.height else "down"
    pane = herdr.pane_split(cwd, pane=big.id, direction=direction, env=env, focus=focus)
    if not pane:
        return PlaceResult(None, error="pane_split_failed")
    return PlaceResult(pane, degraded=True, note=lost)


def release(herdr: Herdr, panes: Iterable[str], *, cwd: str | Path) -> ReleaseResult:
    """Close `panes` (A4). Under `locked`.

    The last pane of the middle or the right column is first split down into a new
    placeholder with that column's label, in `cwd` -- the repository root, never the
    worktree about to go. A pane not found in the layout is still closed by calling
    `pane close` directly and sorted by its result -- without a layout we cannot know
    its column, so no placeholder opens for it. Without three groups nothing is held
    open. A placeholder that would not open or take its label is named in `note`.
    """
    closed: list[str] = []
    failed: list[str] = []
    notes: list[str] = []
    for pane in panes:
        groups = _columns(_read(herdr, pane))
        index = next(
            (i for i, group in enumerate(groups) if any(p.id == pane for p in group)), None
        )
        if index is None:
            (closed if herdr.pane_close(pane) else failed).append(pane)
            continue
        if len(groups) == 3 and index > 0 and len(groups[index]) == 1:
            column = (MIDDLE, RIGHT)[index - 1]
            holder = herdr.pane_split(cwd, pane=pane, direction="down")
            if not holder:
                notes.append(f"no placeholder could be opened for the {column} column of {pane}")
            elif not herdr.pane_rename(holder, LABELS[column]):
                notes.append(f"placeholder {holder} could not be labelled")
        (closed if herdr.pane_close(pane) else failed).append(pane)
    return ReleaseResult(closed, failed, note="; ".join(notes) or None)


def anchor_pane(herdr: Herdr, workspace_id: str) -> str | None:
    """The first pane of this workspace -- the one a foreign layout is split beside
    (spec A 2.2), and the anchor of a workspace found without `orch` or its slot (2.6)."""
    for pane in herdr.pane_list(workspace_id):
        pane_id = pane.get("pane_id")
        if pane_id:
            return str(pane_id)
    return None


def find_workspace(herdr: Herdr, root: Path, listing: dict[str, Any]) -> str | None:
    """The workspace for `root` -- by worktree first, by pane cwd second.

    `worktree` is optional AND nullable in WorkspaceInfo
    (herdr-api.schema.json:1113-1133): a workspace that `workspace create
    --cwd` made itself can carry `worktree: null`. Searching
    `checkout_path` alone would never find that one again and would create
    a second workspace on the next call -- as soon as the orchestrator
    pane is closed and the duplicate check no longer bites.

    The pane fallback is deliberately SECOND, not equal. Measured against
    0.8.2, a workspace carries panes with foreign `cwd` too: `w1` of this
    repo held a pane sitting in another repository entirely. The mapping
    is fuzzy, so it only runs when the exact rule found nothing.
    """
    for entry in (listing.get("result") or {}).get("workspaces") or ():
        if not isinstance(entry, dict):
            continue
        worktree = entry.get("worktree")
        if isinstance(worktree, dict) and worktree.get("checkout_path") == str(root):
            return str(entry.get("workspace_id") or "") or None
    for pane in herdr.pane_list():
        if pane.get("cwd") == str(root) and pane.get("workspace_id"):
            return str(pane["workspace_id"])
    return None


def create_workspace(
    herdr: Herdr, root: Path, *, settings: WorkspaceSettings, env: dict[str, str]
) -> str | None:
    """`herdr workspace create` for this root. Returns the id, or None.

    Measured against 0.8.2, `workspace create` takes --cwd, --label, --env
    and --focus/--no-focus, and nothing else. The id ladder: a nested
    `result.workspace.workspace_id` first, the flat key as a fallback, so a
    shape shift does not read as success.
    """
    args = [
        "workspace",
        "create",
        "--cwd",
        str(root),
        "--label",
        settings.label.format(repo=root.name),
        "--focus",
    ]
    for key, value in env.items():
        args += ["--env", f"{key}={value}"]
    result = herdr.run(*args).get("result") or {}
    nested = result.get("workspace")
    nested = nested if isinstance(nested, dict) else {}
    workspace = nested.get("workspace_id") or result.get("workspace_id")
    return str(workspace) if workspace else None


def build_skeleton(
    herdr: Herdr,
    workspace_id: str,
    *,
    cwd: str | Path,
    env: dict[str, str],
    own_root: bool,
) -> SkeletonResult:
    """`[orch | agents | reviewers]`, about 30/20/50, and the pane `orch` starts in (spec A 2.2).

    Only in a workspace with exactly one pane, R: R is split right twice -- 0.5, then 0.6
    of what it kept (M2) -- the second split carrying `orch`'s cwd and env, and the two
    shells swap (M3), so `orch` stands left. R becomes the middle placeholder only with
    `own_root`, when lean-herdr just created the workspace and R is its empty root shell;
    a foreign R -- the shell `up` was typed in, the pane the key was pressed in -- stays
    unlabelled in the middle and is never closed. A failed swap leaves `orch` in the
    middle, `degraded`.

    More than one pane: a slot labelled ORCH_LABEL with no agent in it is split down with
    `orch`'s env and closed -- `pane split --env` is the only way into a pane's
    environment. Without a slot the left column is opened again where `_without_left` says
    it is gone, else the first pane is split, `degraded`. Call it under `locked`.
    """
    panes = [p for p in herdr.pane_list(workspace_id) if p.get("pane_id")]
    if not panes:
        return SkeletonResult(None, error="no_anchor_pane")
    if len(panes) > 1:
        return _into_slot(herdr, panes, cwd=cwd, env=env)
    root = str(panes[0]["pane_id"])
    right = herdr.pane_split(cwd, pane=root, direction="right", ratio=SKELETON_RATIOS[0])
    if not right:
        return SkeletonResult(None, error="pane_split_failed")
    built = _left_of(herdr, root, cwd=cwd, env=env)
    if built.pane is None:
        return built
    herdr.pane_rename(right, LABELS[RIGHT])
    if own_root:
        herdr.pane_rename(root, LABELS[MIDDLE])
    return built


def _left_of(herdr: Herdr, pane: str, *, cwd: str | Path, env: dict[str, str]) -> SkeletonResult:
    """`orch`'s pane left of `pane`: split right, then the two swap (M3). A failed swap
    leaves `orch` on the right of it, `degraded`."""
    orch = herdr.pane_split(cwd, pane=pane, direction="right", ratio=SKELETON_RATIOS[1], env=env)
    if not orch:
        return SkeletonResult(None, error="pane_split_failed")
    swapped = herdr.pane_swap(orch, pane)
    herdr.pane_rename(orch, ORCH_LABEL)
    return SkeletonResult(orch, degraded=not swapped)


def _without_left(herdr: Herdr, anchor: str, agents: Iterable[Mapping[str, Any]]) -> str | None:
    """The pane left in the tab of `anchor` when only the column of `orch` is missing there.

    Two columns, the left one a single pane, and the tab is lean-herdr's: a pane carries a
    placeholder's label or runs a named agent. None for every other layout -- a foreign one
    is not rebuilt.
    """
    groups = _columns(_read(herdr, anchor))
    if len(groups) != 2 or len(groups[0]) != 1:
        return None
    named = {str(a.get("pane_id")) for a in agents if a.get("name")}
    ours = any(p.label in LABELS.values() or p.id in named for group in groups for p in group)
    return groups[0][0].id if ours else None


def _into_slot(
    herdr: Herdr, panes: list[dict[str, Any]], *, cwd: str | Path, env: dict[str, str]
) -> SkeletonResult:
    """`orch` into a free slot, else left of the two columns that remain, else beside the
    first pane, `degraded` (spec A 2.2)."""
    agents = herdr.agent_list()
    busy = {str(a.get("pane_id")) for a in agents}
    slot = next(
        (
            str(p["pane_id"])
            for p in panes
            if p.get("label") == ORCH_LABEL and str(p["pane_id"]) not in busy
        ),
        None,
    )
    if slot is None:
        first = str(panes[0]["pane_id"])
        remaining = _without_left(herdr, first, agents)
        if remaining is not None:
            return _left_of(herdr, remaining, cwd=cwd, env=env)
        pane = herdr.pane_split(cwd, pane=first, env=env)
        if not pane:
            return SkeletonResult(None, error="pane_split_failed")
        return SkeletonResult(pane, degraded=True)
    pane = herdr.pane_split(cwd, pane=slot, direction="down", env=env)
    if not pane:
        return SkeletonResult(None, error="pane_split_failed")
    herdr.pane_rename(pane, ORCH_LABEL)
    herdr.pane_close(slot)
    return SkeletonResult(pane)


def run_workspace(herdr: Herdr, root: Path, *, settings: WorkspaceSettings) -> RunWorkspace:
    """The workspace of this run (spec A 2.6), in this order. Call it under `locked`.

    1. `orch` runs: its workspace, read through its pane -- wherever the key was pressed.
    2. A workspace for `root` (`find_workspace`): read through the slot ORCH_LABEL, else
       through its first pane -- a layout nobody built for this run.
    3. Neither: a new workspace with the skeleton and no `orch`; the slot stays a shell a
       later `workspace up` splits (2.2). `no_run_workspace` when herdr made none.
    """
    orch = next((a for a in herdr.agent_list() if a.get("name") == ORCHESTRATOR_AGENT), None)
    if orch is not None and orch.get("workspace_id") and orch.get("pane_id"):
        pane = str(orch["pane_id"])
        return RunWorkspace(str(orch["workspace_id"]), anchor=pane, left=pane)
    found = find_workspace(herdr, root, herdr.run("workspace", "list"))
    if found is not None:
        slot = next(
            (
                str(p["pane_id"])
                for p in herdr.pane_list(found)
                if p.get("label") == ORCH_LABEL and p.get("pane_id")
            ),
            None,
        )
        if slot is not None:
            return RunWorkspace(found, anchor=slot, left=slot)
        first = anchor_pane(herdr, found)
        if first is None:
            return RunWorkspace(found, anchor=None, error="no_anchor_pane")
        return RunWorkspace(found, anchor=first)
    created = create_workspace(herdr, root, settings=settings, env={})
    if created is None:
        return RunWorkspace(None, anchor=None, error="no_run_workspace")
    skeleton = build_skeleton(herdr, created, cwd=root, env={}, own_root=True)
    if skeleton.pane is None:
        return RunWorkspace(created, anchor=None, error=skeleton.error)
    return RunWorkspace(created, anchor=skeleton.pane, left=skeleton.pane)


def place_worker(
    herdr: Herdr,
    root: Path,
    column: Column,
    *,
    cwd: str | Path,
    env: dict[str, str],
    settings: WorkspaceSettings,
    focus: bool = False,
    columns_of: ColumnsOf | None = None,
) -> PlaceResult:
    """`dispatch`'s one call: the run's workspace, then a pane in `column` -- one lock for
    both, so two dispatches into a repository without a workspace create one, not two.

    `columns_of` reads the names of running agents; without it only a placeholder's label
    tells which of two columns is missing."""
    try:
        with locked(root):
            run = run_workspace(herdr, root, settings=settings)
            if run.error is not None:
                return PlaceResult(None, error=run.error)
            return place(
                herdr,
                run,
                column,
                cwd=cwd,
                env=env,
                focus=focus,
                root=root,
                columns_of=columns_of,
            )
    except LayoutError as exc:
        return PlaceResult(None, error=str(exc))
