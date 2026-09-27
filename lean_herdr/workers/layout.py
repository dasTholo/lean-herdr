"""One workspace per run: `orch` left, the other agents in the middle, the reviewers right.

The operator's layout (spec A, 2026-09-24). A pane's column comes out of its geometry,
never out of a name: a split down changes heights only (M4), so a column is a group of
equal `x` in `herdr pane layout`. Only the placeholders carry a label anybody reads, and
`pane layout` reports none -- the labels come out of `pane list` (M8). Reading and
splitting runs under one lock per repository (`locked`), so two dispatches never split
the same pane.
"""

from __future__ import annotations

import contextlib
import fcntl
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.orderlog import OrderLogError, state_dir

#: The label of the pane `orch` runs in, and of the slot a skeleton without `orch` keeps.
ORCH_LABEL = "lean-herdr: orch"
MIDDLE = "middle"
RIGHT = "right"
#: A placeholder holds its column open while no agent runs in it (A4).
LABELS = {MIDDLE: "lean-herdr: agents", RIGHT: "lean-herdr: reviewers"}

#: A column's tallest pane is split in half (A4).
HALF = 0.5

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
    that would not close."""

    pane: str | None
    error: str | None = None
    degraded: bool = False
    note: str | None = None


@dataclass(frozen=True)
class ReleaseResult:
    closed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Pane:
    id: str
    x: int
    y: int
    width: int
    height: int
    label: str


def column_for(role: str, works: Mapping[str, str]) -> str:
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
) -> Iterator[None]:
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


def place(
    herdr: Herdr,
    run: RunWorkspace,
    column: str,
    *,
    cwd: str | Path,
    env: dict[str, str],
    focus: bool = False,
) -> PlaceResult:
    """A new pane with `cwd` and `env` in `column` of the run's tab (A4, A5). Under `locked`.

    Three groups with `run.left` in the left one: a column that holds only its placeholder
    has it split down and closed; any other column has its tallest pane split down in
    half, the lower one on a tie. Anything else is a foreign layout: its largest pane is
    split -- never the pane of `orch` -- to the right when it is more than twice as wide
    as high, else down, and the result is `degraded`.
    """
    panes = _read(herdr, run.anchor) if run.anchor else []
    groups = _columns(panes)
    if len(groups) == 3 and any(p.id == run.left for p in groups[0]):
        members = groups[1] if column == MIDDLE else groups[2]
        if len(members) == 1 and members[0].label == LABELS[column]:
            holder = members[0].id
            pane = herdr.pane_split(cwd, pane=holder, direction="down", env=env, focus=focus)
            if not pane:
                return PlaceResult(None, error="pane_split_failed")
            if herdr.pane_close(holder):
                return PlaceResult(pane)
            return PlaceResult(pane, note=f"placeholder {holder} could not be closed")
        top = max(members, key=lambda p: (p.height, p.y))
        pane = herdr.pane_split(
            cwd, pane=top.id, direction="down", ratio=HALF, env=env, focus=focus
        )
        return PlaceResult(pane) if pane else PlaceResult(None, error="pane_split_failed")
    others = [p for p in panes if p.id != run.left]
    if not others:
        return PlaceResult(None, error="no_anchor_pane")
    big = max(others, key=lambda p: p.width * p.height)
    direction = "right" if big.width > 2 * big.height else "down"
    pane = herdr.pane_split(cwd, pane=big.id, direction=direction, env=env, focus=focus)
    return (
        PlaceResult(pane, degraded=True) if pane else PlaceResult(None, error="pane_split_failed")
    )


def release(herdr: Herdr, panes: Iterable[str], *, cwd: str | Path) -> ReleaseResult:
    """Close `panes` (A4). Under `locked`.

    The last pane of the middle or the right column is first split down into a new
    placeholder with that column's label, in `cwd` -- the repository root, never the
    worktree about to go. A pane herdr no longer knows counts as closed. Without three
    groups nothing is held open.
    """
    result = ReleaseResult()
    for pane in panes:
        groups = _columns(_read(herdr, pane))
        index = next(
            (i for i, group in enumerate(groups) if any(p.id == pane for p in group)), None
        )
        if index is None:
            result.closed.append(pane)
            continue
        if len(groups) == 3 and index > 0 and len(groups[index]) == 1:
            holder = herdr.pane_split(cwd, pane=pane, direction="down")
            if holder:
                herdr.pane_rename(holder, LABELS[(MIDDLE, RIGHT)[index - 1]])
        (result.closed if herdr.pane_close(pane) else result.failed).append(pane)
    return result
