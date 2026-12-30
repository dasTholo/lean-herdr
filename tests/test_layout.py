"""The run's layout: three columns in one workspace (spec A 2), checked on geometry."""

import errno
import fcntl
import shutil
from pathlib import Path

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.orderlog import OrderLogError, state_dir
from lean_herdr.settings import ROUTING_BUILTIN, WorkspaceSettings, work_roles
from lean_herdr.workers import layout
from lean_herdr.workers.layout import (
    LABELS,
    LOCK_FILE,
    MIDDLE,
    ORCH_LABEL,
    RIGHT,
    LayoutError,
    PlaceResult,
    ReleaseResult,
    RunWorkspace,
    SkeletonResult,
    anchor_pane,
    build_skeleton,
    column_for,
    locked,
    place,
    place_worker,
    release,
    run_workspace,
)
from tests.doubles import Clock, Completed, FakeLayout, FakeProc, which_stub


def world(monkeypatch, fake: FakeLayout | None = None) -> tuple[Herdr, FakeProc, FakeLayout]:
    """A herdr whose layout commands a FakeLayout answers."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = fake if fake is not None else FakeLayout()
    proc = FakeProc(layout=fake)
    return Herdr(runner=proc), proc, fake


def run_of(fake: FakeLayout) -> tuple[RunWorkspace, str, str, str]:
    """`three_columns` in /repo, as the run with `orch` in its left pane: (run, orch, middle, right)."""
    workspace, orch, middle, right = fake.three_columns("/repo")
    return RunWorkspace(workspace, anchor=orch, left=orch), orch, middle, right


# -- columns --------------------------------------------------------------------------


def test_a_review_work_goes_right_every_other_work_in_the_middle():
    works = {**ROUTING_BUILTIN, "review-final": "final-reviewer", "implement-plus": "refactorer"}
    for role in ("reviewer", "plan-reviewer", "final-reviewer"):
        assert column_for(role, works) == RIGHT, role
    for role in ("builder", "plan-writer", "refactorer", "a-role-no-work-names"):
        assert column_for(role, works) == MIDDLE, role


def test_the_projects_routing_decides_the_column():
    works = work_roles({"routing": {"review": "auditor"}})
    assert column_for("auditor", works) == RIGHT
    assert column_for("reviewer", works) == MIDDLE, "no review work names it any more"


# -- place ----------------------------------------------------------------------------


def test_the_first_agent_of_a_column_takes_its_placeholders_place(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, _, middle, _ = run_of(fake)
    env = {"LEAN_HERDR_AGENT": "builder-feat-x"}
    placed = place(herdr, run, MIDDLE, cwd="/repo.feat-x", env=env)
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    assert middle not in fake.panes, "the placeholder is closed"
    assert fake.rects_of(placed.pane)[placed.pane] == (97, 0, 65, 81), "the whole middle column"
    assert fake.panes[placed.pane]["cwd"] == "/repo.feat-x"
    assert fake.panes[placed.pane]["env"] == env


def test_further_agents_split_the_tallest_pane_of_their_column_in_half(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    first = place(herdr, run, MIDDLE, cwd="/repo", env={}).pane
    second = place(herdr, run, MIDDLE, cwd="/repo", env={}).pane
    assert first is not None and second is not None and first != second
    split = [c for c in proc.calls if c[1:3] == ["pane", "split"]][-1]
    assert split[split.index("--pane") + 1] == first
    assert split[split.index("--direction") + 1] == "down"
    assert split[split.index("--ratio") + 1] == "0.5"
    rects = fake.rects_of(first)
    assert rects[first][0] == rects[second][0] == 97


def test_three_reviewers_stack_a_quarter_a_quarter_and_a_half(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    panes = [str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane) for _ in range(3)]
    rects = fake.rects_of(panes[0])
    stack = sorted((rects[p][1], rects[p][3]) for p in panes)
    assert [height for _y, height in stack] == [21, 20, 40]
    assert {rects[p][0] for p in panes} == {162}


def test_on_an_even_height_the_upper_of_two_equal_panes_is_split(monkeypatch):
    """80 rows split 40/40, a tie: the upper one goes, so it stays a quarter, a quarter and
    a half from the top whatever the terminal's height (the probe measured 25/13/12 at 50)."""
    herdr, _, fake = world(monkeypatch, FakeLayout(height=80))
    run, *_ = run_of(fake)
    panes = [str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane) for _ in range(3)]
    rects = fake.rects_of(panes[0])
    stack = sorted((rects[p][1], rects[p][3]) for p in panes)
    assert [height for _y, height in stack] == [20, 20, 40]


def test_a_placeholder_that_will_not_close_stays_and_is_noted(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, _, middle, _ = run_of(fake)
    proc.replies[("pane", "close")] = Completed(returncode=1, stderr="refused")
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.pane is not None and middle in fake.panes
    assert placed.note == f"placeholder {middle} could not be closed"


def test_a_failed_split_is_pane_split_failed(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    proc.replies[("pane", "split")] = {}
    assert place(herdr, run, RIGHT, cwd="/repo", env={}) == PlaceResult(
        None, error="pane_split_failed"
    )


def test_a_failed_split_of_a_columns_tallest_pane_is_pane_split_failed(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    assert place(herdr, run, MIDDLE, cwd="/repo", env={}).pane is not None
    proc.replies[("pane", "split")] = {}
    assert place(herdr, run, MIDDLE, cwd="/repo", env={}) == PlaceResult(
        None, error="pane_split_failed"
    )


# -- `orch` alone in its tab ----------------------------------------------------------


def orch_alone(fake: FakeLayout) -> tuple[RunWorkspace, str]:
    """The run after the human closed every pane but the one of `orch`: (run, orch)."""
    run, orch, middle, right = run_of(fake)
    assert fake.close(middle) and fake.close(right)
    return run, orch


@pytest.mark.parametrize(
    ("column", "other", "rect"),
    [(MIDDLE, RIGHT, (97, 0, 65, 81)), (RIGHT, MIDDLE, (162, 0, 161, 81))],
)
def test_orch_alone_gets_both_columns_back(monkeypatch, column, other, rect):
    herdr, proc, fake = world(monkeypatch)
    run, orch = orch_alone(fake)
    env = {"LEAN_HERDR_AGENT": "builder-feat-x"}
    placed = place(herdr, run, column, cwd="/repo.feat-x", env=env, root="/repo")
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    rects = fake.rects_of(orch)
    assert len(rects) == 3
    assert rects[orch] == (0, 0, 97, 81), "as wide as in a fresh skeleton"
    assert rects[placed.pane] == rect
    assert fake.panes[placed.pane]["cwd"] == "/repo.feat-x"
    assert fake.panes[placed.pane]["env"] == env
    (holder,) = set(rects) - {orch, placed.pane}
    assert fake.panes[holder]["label"] == LABELS[other]
    assert fake.panes[holder]["cwd"] == "/repo", "never the worktree about to go"
    assert fake.panes[orch]["label"] == ORCH_LABEL
    assert not proc.called_with("pane", "rename", orch)
    assert not proc.called_with("pane", "swap")


def fail_split(monkeypatch, fake: FakeLayout, number: int) -> None:
    """The split with this number, counted from 1, is refused; every other one works."""
    split, seen = fake.split, []

    def refusing(*args):
        seen.append(args)
        return None if len(seen) == number else split(*args)

    monkeypatch.setattr(fake, "split", refusing)


@pytest.mark.parametrize("number", [1, 2, 3])
def test_a_failed_rebuild_leaves_a_layout_the_next_call_can_use(monkeypatch, number):
    herdr, _, fake = world(monkeypatch)
    run, orch = orch_alone(fake)
    fail_split(monkeypatch, fake, number)
    assert place(herdr, run, MIDDLE, cwd="/repo", env={}) == PlaceResult(
        None, error="pane_split_failed"
    )
    assert orch in fake.panes
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    assert len(fake.rects_of(orch)) == 3


def test_a_leftover_that_will_not_close_is_split_degraded_next_time(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, orch = orch_alone(fake)
    fail_split(monkeypatch, fake, 2)
    proc.replies[("pane", "close")] = Completed(returncode=1, stderr="refused")
    assert place(herdr, run, MIDDLE, cwd="/repo", env={}).error == "pane_split_failed"
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.pane is not None and placed.degraded is True
    assert orch in fake.panes


def test_a_tab_herdr_gives_no_layout_for_is_no_anchor_pane(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, _ = orch_alone(fake)
    proc.replies[("pane", "layout")] = {}
    assert place(herdr, run, MIDDLE, cwd="/repo", env={}) == PlaceResult(
        None, error="no_anchor_pane"
    )
    assert not proc.called_with("pane", "split")


# -- one column missing ---------------------------------------------------------------


def columns_of(name: str) -> set[layout.Column]:
    """Agents of this test: `builder-*` stand in the middle, `reviewer-*` on the right."""
    known: dict[str, layout.Column] = {"builder": MIDDLE, "reviewer": RIGHT}
    role = name.partition("-")[0]
    return {known[role]} if role in known else set()


def columns(fake: FakeLayout, pane: str) -> list[list[str]]:
    """The panes of the tab of `pane`, column by column, each from the top."""
    by_x: dict[int, list[tuple[int, str]]] = {}
    for p, (x, y, _w, _h) in fake.rects_of(pane).items():
        by_x.setdefault(x, []).append((y, p))
    return [[p for _y, p in sorted(by_x[x])] for x in sorted(by_x)]


def with_agents(fake: FakeLayout, holder: str, *names: str) -> list[str]:
    """The column of the placeholder `holder` with one agent per name, from the top."""
    fake.rename(holder, "")
    panes = [holder]
    for _ in names[1:]:
        panes.append(str(fake.split(panes[-1], "down", 0.5, "/repo.feat-x", {})))
    fake.agents = [{"name": name, "pane_id": pane} for name, pane in zip(names, panes, strict=True)]
    return panes


@pytest.mark.parametrize("column", [MIDDLE, RIGHT])
@pytest.mark.parametrize("gone", [MIDDLE, RIGHT])
def test_a_missing_column_beside_a_placeholder_comes_back(monkeypatch, gone, column):
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    fake.close(middle if gone == MIDDLE else right)
    placed = place(herdr, run, column, cwd="/repo.feat-x", env={"A": "b"}, root="/repo")
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    left, *others = columns(fake, orch)
    assert left == [orch] and [len(c) for c in others] == [1, 1]
    mine, other = others if column == MIDDLE else reversed(others)
    assert mine == [placed.pane] and fake.panes[placed.pane]["env"] == {"A": "b"}
    (holder,) = other
    assert fake.panes[holder]["label"] == LABELS[RIGHT if column == MIDDLE else MIDDLE]
    assert fake.panes[holder]["cwd"] == "/repo", "never the worktree about to go"


@pytest.mark.parametrize("count", [1, 2, 3])
def test_a_missing_right_column_comes_back_beside_running_agents(monkeypatch, count):
    herdr, proc, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    agents = with_agents(fake, middle, *(f"builder-{n}" for n in range(count)))
    fake.close(right)
    before = {pane: dict(fake.panes[pane]) for pane in agents}
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, root="/repo", columns_of=columns_of)
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    assert columns(fake, orch) == [[orch], agents, [placed.pane]], "the same order as before"
    assert {pane: fake.panes[pane] for pane in agents} == before
    for pane in agents:
        assert not proc.called_with("pane", "close", pane)
        assert not proc.called_with("pane", "rename", pane)


def test_a_missing_middle_column_comes_back_beside_running_agents(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    agents = with_agents(fake, right, "reviewer-a", "stray")
    fake.close(middle)
    placed = place(herdr, run, MIDDLE, cwd="/wt", env={}, columns_of=columns_of)
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    assert columns(fake, orch) == [[orch], [placed.pane], agents]
    assert not proc.called_with("pane", "swap")


@pytest.mark.parametrize("names", [("stray",), ("builder-a", "reviewer-a")])
def test_a_column_nobody_can_name_stays_degraded(monkeypatch, names):
    herdr, proc, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    agents = with_agents(fake, middle, *names)
    fake.close(right)
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    assert placed.pane is not None and placed.degraded is True
    assert not proc.called_with("pane", "swap")
    assert orch in fake.panes and all(pane in fake.panes for pane in agents)


def test_a_left_column_of_two_panes_is_not_repaired(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, orch, _middle, right = run_of(fake)
    fake.split(orch, "down", 0.5, "/repo", {})
    fake.close(right)
    assert place(herdr, run, RIGHT, cwd="/wt", env={}).degraded is True
    assert not proc.called_with("pane", "swap")


def fail_nth(monkeypatch, fake: FakeLayout, verb: str, number: int) -> None:
    """The call of `verb` with this number, counted from 1, is refused; every other one works."""
    real, seen = getattr(fake, verb), []

    def refusing(*args):
        seen.append(args)
        if len(seen) == number:
            return None if verb == "split" else False
        return real(*args)

    monkeypatch.setattr(fake, verb, refusing)


@pytest.mark.parametrize(
    ("verb", "number"), [("split", 1), ("split", 2), ("rename", 1), ("swap", 1), ("swap", 2)]
)
def test_a_failed_repair_leaves_no_new_pane_and_still_places(monkeypatch, verb, number):
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    agents = with_agents(fake, middle, "builder-a", "builder-b")
    fake.close(right)
    fail_nth(monkeypatch, fake, verb, number)
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    assert placed.pane is not None and placed.degraded is True and placed.error is None
    assert set(fake.panes) == {orch, *agents, placed.pane}
    assert [p for column in columns(fake, orch) for p in column if p in agents] == agents


def test_a_new_pane_that_will_not_close_is_degraded_but_lands_right(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    agents = with_agents(fake, middle, "builder-a", "builder-b")
    fake.close(right)
    fail_nth(monkeypatch, fake, "close", 1)
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    assert placed.pane is not None and placed.degraded is True
    left, middle_column, right_column = columns(fake, orch)
    assert (left, middle_column) == ([orch], agents) and placed.pane in right_column


@pytest.mark.parametrize("name", ["orch", "slot", "builder-a", "shell"])
def test_the_focus_stays_where_the_human_types(monkeypatch, name):
    """`pane swap` moves it. Two of these panes run an agent, a slot and a shell do not."""
    herdr, proc, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    agent, shell = with_agents(fake, middle, "builder-a", "shell")
    fake.agents = [{"name": "builder-a", "pane_id": agent}]
    if name == "orch":
        fake.agents.append({"name": "orch", "pane_id": orch})
    fake.close(right)
    fake.focused = {"builder-a": agent, "shell": shell}.get(name, orch)
    before = fake.focused
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    assert placed == PlaceResult(placed.pane) and fake.focused == before
    verb = "agent" if name in ("orch", "builder-a") else "pane"
    assert [c[1] for c in proc.calls if c[2] == "focus"] == [verb]


def test_a_lone_shell_beside_orch_gets_its_focus_back(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, _orch, middle, right = run_of(fake)
    fake.close(right)
    fake.focused = middle
    placed = place(herdr, run, RIGHT, cwd="/wt", env={})
    assert placed == PlaceResult(placed.pane) and fake.focused == middle


def test_a_failed_repair_gives_the_focus_back_too(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    with_agents(fake, middle, "builder-a", "builder-b")
    fake.close(right)
    fake.focused = orch
    fail_nth(monkeypatch, fake, "swap", 2)
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    assert placed.degraded is True and placed.note is None and fake.focused == orch


def test_a_focus_that_does_not_come_back_is_a_note_and_not_degraded(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    with_agents(fake, middle, "builder-a")
    fake.close(right)
    fake.focused = orch
    monkeypatch.setattr(fake, "focus", lambda pane: True)
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    note = f"the focus could not be given back to {orch}"
    assert placed == PlaceResult(placed.pane, note=note) and placed.pane is not None


def test_a_tab_that_cannot_be_read_afterwards_is_a_note(monkeypatch):
    """Without `pane layout` nobody knows where the focus went."""
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    with_agents(fake, middle, "builder-a")
    fake.close(right)
    fake.focused = orch
    real, seen = herdr.pane_layout, []

    def once_unreadable(pane):
        seen.append(pane)
        return None if len(seen) == 2 else real(pane)

    monkeypatch.setattr(herdr, "pane_layout", once_unreadable)
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    note = f"the focus could not be given back to {orch}"
    assert placed == PlaceResult(placed.pane, note=note) and placed.pane is not None


def test_a_focus_in_another_tab_is_left_there(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, _orch, middle, right = run_of(fake)
    with_agents(fake, middle, "builder-a")
    fake.close(right)
    fake.focused = elsewhere = fake.add_workspace("/other")[1]
    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    assert placed == PlaceResult(placed.pane) and fake.focused == elsewhere
    assert not any(c[2] == "focus" for c in proc.calls)


# -- a foreign layout -----------------------------------------------------------------


def test_a_foreign_layout_splits_its_largest_pane_to_the_right_when_wide(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, root = fake.add_workspace("/repo")
    placed = place(herdr, RunWorkspace(workspace, anchor=root), MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True and placed.pane is not None
    rects = fake.rects_of(root)
    assert rects[root][1] == rects[placed.pane][1] == 0, "323 x 81 is wide: split to the right"


def test_a_foreign_layout_splits_a_narrow_largest_pane_down(monkeypatch):
    herdr, _, fake = world(monkeypatch, FakeLayout(width=100, height=81))
    workspace, root = fake.add_workspace("/repo")
    placed = place(herdr, RunWorkspace(workspace, anchor=root), MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True and placed.pane is not None
    rects = fake.rects_of(root)
    assert rects[root][0] == rects[placed.pane][0] == 0, "100 x 81 is not wide: split down"


def test_three_groups_without_orch_on_the_left_count_as_foreign(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    fake.swap(orch, right)
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True
    assert middle in fake.panes, "no placeholder is replaced in a foreign layout"


def test_a_failed_split_in_a_foreign_layout_is_pane_split_failed(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    workspace, root = fake.add_workspace("/repo")
    proc.replies[("pane", "split")] = {}
    placed = place(herdr, RunWorkspace(workspace, anchor=root), MIDDLE, cwd="/repo", env={})
    assert placed == PlaceResult(None, error="pane_split_failed")


def test_degraded_never_splits_the_pane_of_orch(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    workspace, orch = fake.add_workspace("/repo")
    other = fake.split(orch, "right", 0.7, "/repo", {})
    run = RunWorkspace(workspace, anchor=orch, left=orch)
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True
    split = next(c for c in proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--pane") + 1] == other


def test_the_layout_is_read_in_the_tab_of_orch_and_a_second_tab_stays_untouched(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, orch, _, _ = run_of(fake)
    other = fake.add_tab(str(run.workspace_id), "/elsewhere")
    place(herdr, run, MIDDLE, cwd="/repo", env={})
    reads = [c for c in proc.calls if c[1:3] == ["pane", "layout"]]
    assert reads and all(c[c.index("--pane") + 1] == orch for c in reads)
    assert fake.rects_of(other) == {other: (0, 0, 323, 81)}


# -- release --------------------------------------------------------------------------


def test_releasing_the_last_pane_of_a_column_leaves_a_placeholder(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    pane = str(place(herdr, run, RIGHT, cwd="/repo.feat-x", env={}).pane)
    assert release(herdr, [pane], cwd="/repo") == ReleaseResult(closed=[pane], failed=[])
    holders = [p for p, info in fake.panes.items() if info["label"] == LABELS[RIGHT]]
    assert len(holders) == 1 and pane not in fake.panes
    assert fake.rects_of(holders[0])[holders[0]] == (162, 0, 161, 81)
    assert fake.panes[holders[0]]["cwd"] == "/repo", "never the worktree about to go"


def test_releasing_one_of_two_leaves_no_placeholder(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    first = str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane)
    second = str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane)
    release(herdr, [first], cwd="/repo")
    assert second in fake.panes
    assert not any(info["label"] == LABELS[RIGHT] for info in fake.panes.values())


def test_a_pane_missing_from_the_layout_is_still_closed_via_pane_close(monkeypatch):
    """`pane layout` answering `{}` -- herdr timeout, OSError or a non-zero exit, not only a
    vanished pane -- must not book the pane as closed on faith; `pane close` decides."""
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    pane = str(place(herdr, run, RIGHT, cwd="/repo.feat-x", env={}).pane)
    proc.replies[("pane", "layout")] = {}
    assert release(herdr, [pane], cwd="/repo") == ReleaseResult(closed=[pane], failed=[])
    assert proc.called_with("pane", "close", pane)


def test_a_pane_not_found_in_the_layout_that_wont_close_is_failed(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run_of(fake)
    assert release(herdr, ["w9:p9"], cwd="/repo") == ReleaseResult(closed=[], failed=["w9:p9"])
    assert proc.called_with("pane", "close", "w9:p9")


def test_a_placeholder_split_that_fails_on_release_is_noted(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    pane = str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane)
    proc.replies[("pane", "split")] = {}
    released = release(herdr, [pane], cwd="/repo")
    assert released.closed == [pane]
    assert released.note == f"no placeholder could be opened for the right column of {pane}"


def test_a_placeholder_that_will_not_take_its_label_on_release_is_noted(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    pane = str(place(herdr, run, MIDDLE, cwd="/repo", env={}).pane)
    proc.replies[("pane", "rename")] = Completed(returncode=1, stderr="refused")
    released = release(herdr, [pane], cwd="/repo")
    holder = next(p for p in fake.panes if fake.rects_of(p)[p][0] == 97)
    assert released.closed == [pane]
    assert released.note == f"placeholder {holder} could not be labelled"


def test_a_clean_release_carries_no_note(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    pane = str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane)
    assert release(herdr, [pane], cwd="/repo").note is None


def test_without_three_groups_release_leaves_no_placeholder(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    _workspace, root = fake.add_workspace("/repo")
    other = str(fake.split(root, "right", 0.5, "/repo", {}))
    assert release(herdr, [other], cwd="/repo") == ReleaseResult(closed=[other], failed=[])
    assert list(fake.panes) == [root]


# -- the lock -------------------------------------------------------------------------


def test_a_held_lock_is_layout_busy(monkeypatch, tmp_path):
    monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 0.0)
    with (state_dir(tmp_path).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        with pytest.raises(LayoutError, match="^layout_busy$"), locked(tmp_path):
            pass


def test_a_holder_that_keeps_the_lock_to_the_deadline_is_layout_busy(monkeypatch, tmp_path):
    monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 1.0)
    clock = Clock()
    with (state_dir(tmp_path).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        with (
            pytest.raises(LayoutError, match="^layout_busy$"),
            locked(tmp_path, sleep=clock.sleep, now=clock.now),
        ):
            pass
    assert clock.t >= layout.LOCK_TIMEOUT_S, "it waited out the whole deadline"


def test_a_holder_that_lets_go_before_the_deadline_hands_the_lock_on(monkeypatch, tmp_path):
    monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 1.0)
    clock = Clock()
    holder = (state_dir(tmp_path).parent / LOCK_FILE).open("a")
    fcntl.flock(holder, fcntl.LOCK_EX)

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        if clock.t >= 0.3:
            holder.close()

    entered = False
    try:
        with locked(tmp_path, sleep=sleep, now=clock.now):
            entered = True
    finally:
        holder.close()
    assert entered and clock.t < layout.LOCK_TIMEOUT_S


def test_a_state_dir_that_cannot_resolve_is_layout_lock_failed(monkeypatch, tmp_path):
    def mismatch(_root):
        raise OrderLogError("state_root_mismatch: /data belongs to /elsewhere")

    monkeypatch.setattr(layout, "state_dir", mismatch)
    with (
        pytest.raises(LayoutError, match="^layout_lock_failed: state_root_mismatch"),
        locked(tmp_path),
    ):
        pass


def test_a_flock_that_fails_otherwise_is_layout_lock_failed(monkeypatch, tmp_path):
    def no_locks(_handle, _op):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(layout.fcntl, "flock", no_locks)
    with (
        pytest.raises(LayoutError, match="^layout_lock_failed: .*No locks available"),
        locked(tmp_path),
    ):
        pass


def test_the_lock_is_free_again_after_its_block(tmp_path):
    with locked(tmp_path):
        pass
    with locked(tmp_path):
        pass


# -- the skeleton ---------------------------------------------------------------------


def test_the_skeleton_is_three_columns_with_orch_left(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, root = fake.add_workspace("/repo")
    env = {"LEAN_HERDR_ROLE": "orchestrator"}
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env=env, own_root=True)
    assert built.pane is not None and built == SkeletonResult(built.pane)
    by_label = {fake.panes[p]["label"]: rect for p, rect in fake.rects_of(root).items()}
    assert by_label == {
        ORCH_LABEL: (0, 0, 97, 81),
        LABELS[MIDDLE]: (97, 0, 65, 81),
        LABELS[RIGHT]: (162, 0, 161, 81),
    }
    assert fake.panes[built.pane]["label"] == ORCH_LABEL
    assert fake.panes[built.pane]["env"] == env
    assert fake.panes[root]["label"] == LABELS[MIDDLE], "lean-herdr's own root shell"


def test_a_foreign_root_pane_gets_no_label_and_is_never_closed(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, root = fake.add_workspace("/repo")
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    assert fake.panes[root]["label"] == ""
    run = RunWorkspace(workspace, anchor=built.pane, left=built.pane)
    agent = str(place(herdr, run, MIDDLE, cwd="/repo", env={}).pane)
    release(herdr, [agent], cwd="/repo")
    assert root in fake.panes
    assert not any(info["label"] == LABELS[MIDDLE] for info in fake.panes.values())


def test_a_free_slot_takes_orch_split_with_its_env_and_closed(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, slot, _middle, _right = fake.three_columns("/repo")
    env = {"LEAN_HERDR_ROLE": "orchestrator"}
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env=env, own_root=False)
    assert built.pane is not None and built.degraded is False
    assert slot not in fake.panes
    assert fake.panes[built.pane]["label"] == ORCH_LABEL
    assert fake.panes[built.pane]["env"] == env
    assert fake.rects_of(built.pane)[built.pane] == (0, 0, 97, 81)


def test_a_slot_with_an_agent_in_it_is_no_free_slot(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    workspace, slot, _middle, _right = fake.three_columns("/repo")
    proc.replies[("agent", "list")] = {"result": {"agents": [{"name": "stray", "pane_id": slot}]}}
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    assert built.degraded is True and slot in fake.panes


def test_several_panes_without_a_slot_split_the_first_degraded(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    workspace, root = fake.add_workspace("/repo")
    fake.split(root, "right", 0.5, "/repo", {})
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    assert built.pane is not None and built.degraded is True
    split = next(c for c in proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--pane") + 1] == root


def without_orch(fake: FakeLayout) -> tuple[str, str, str]:
    """The skeleton after the human closed the pane of `orch`: (workspace, middle, right)."""
    workspace, orch, middle, right = fake.three_columns("/repo")
    assert fake.close(orch)
    return workspace, middle, right


def test_a_missing_left_column_is_opened_again_for_orch(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, middle, right = without_orch(fake)
    env = {"LEAN_HERDR_ROLE": "orchestrator"}
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env=env, own_root=False)
    assert built.pane is not None and built == SkeletonResult(built.pane)
    assert fake.rects_of(right) == {
        built.pane: (0, 0, 97, 81),
        middle: (97, 0, 65, 81),
        right: (162, 0, 161, 81),
    }
    assert fake.panes[built.pane]["label"] == ORCH_LABEL
    assert fake.panes[built.pane]["env"] == env
    assert fake.panes[built.pane]["cwd"] == "/repo"
    assert fake.panes[middle]["label"] == LABELS[MIDDLE]


def test_a_named_agent_alone_marks_the_tab_as_ours(monkeypatch):
    """Both columns hold an agent, so no placeholder and no label is left."""
    fake = FakeLayout()
    herdr, _, _ = world(monkeypatch, fake)
    workspace, middle, right = without_orch(fake)
    fake.rename(middle, "")
    fake.rename(right, "")
    fake.agents = [{"name": "builder-feat-x", "pane_id": middle}]
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    assert built.pane is not None and built.degraded is False
    rects = fake.rects_of(middle)
    assert rects[built.pane][0] == 0 and rects[middle][0] == 97
    assert fake.panes[middle]["label"] == "", "the agent's pane keeps its label"


def test_an_agent_without_a_name_does_not_mark_the_tab_as_ours(monkeypatch):
    fake = FakeLayout()
    herdr, proc, _ = world(monkeypatch, fake)
    workspace, root = fake.add_workspace("/repo")
    fake.split(root, "right", 0.5, "/repo", {})
    fake.agents = [{"name": None, "pane_id": root}]
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    assert built.pane is not None and built.degraded is True
    assert not proc.called_with("pane", "swap")


def test_a_left_column_of_two_panes_is_not_rebuilt(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    workspace, middle, _right = without_orch(fake)
    fake.split(middle, "down", 0.5, "/repo", {})
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    assert built.pane is not None and built.degraded is True
    assert not proc.called_with("pane", "swap")


def test_a_failed_swap_beside_two_columns_still_gives_orch_a_pane(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    workspace, middle, _right = without_orch(fake)
    proc.replies[("pane", "swap")] = Completed(returncode=1, stderr="refused")
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    assert built.pane is not None and built.degraded is True
    rects = fake.rects_of(middle)
    assert rects[middle][0] == 0 and rects[built.pane][0] == 97


def test_a_failed_swap_leaves_orch_in_the_middle_degraded(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    proc.replies[("pane", "swap")] = Completed(returncode=1, stderr="refused")
    workspace, _root = fake.add_workspace("/repo")
    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=True)
    assert built.pane is not None and built.degraded is True
    assert fake.rects_of(built.pane)[built.pane][0] == 97


def test_a_workspace_without_a_pane_is_no_anchor_pane(monkeypatch):
    herdr, proc, _ = world(monkeypatch)
    proc.replies[("pane", "list")] = {"result": {"panes": []}}
    built = build_skeleton(herdr, "w7", cwd=Path("/repo"), env={}, own_root=True)
    assert built == SkeletonResult(None, error="no_anchor_pane")


# -- the run's workspace --------------------------------------------------------------


def test_a_running_orch_decides_the_workspace(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    fake.add_workspace("/repo")
    workspace, orch, _middle, _right = fake.three_columns("/elsewhere")
    proc.replies[("agent", "list")] = {
        "result": {"agents": [{"name": "orch", "workspace_id": workspace, "pane_id": orch}]}
    }
    run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
    assert run == RunWorkspace(workspace, anchor=orch, left=orch)


def test_without_orch_the_workspace_of_the_root_through_its_slot(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, slot, _middle, _right = fake.three_columns("/repo")
    run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
    assert run == RunWorkspace(workspace, anchor=slot, left=slot)


def test_a_workspace_of_the_root_without_a_slot_is_read_through_its_first_pane(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, root = fake.add_workspace("/repo")
    run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
    assert run == RunWorkspace(workspace, anchor=root, left=None)


def test_with_no_workspace_a_new_one_gets_the_skeleton_and_an_empty_slot(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
    assert run.error is None and run.anchor is not None and run.anchor == run.left
    assert proc.called_with("workspace", "create", "--cwd", "/repo")
    labels = sorted(info["label"] for info in fake.panes.values())
    assert labels == sorted([ORCH_LABEL, *LABELS.values()])
    assert fake.panes[run.anchor]["label"] == ORCH_LABEL and fake.panes[run.anchor]["env"] == {}
    assert fake.rects_of(run.anchor)[run.anchor] == (0, 0, 97, 81)


def test_a_workspace_herdr_would_not_create_is_no_run_workspace(monkeypatch):
    herdr, proc, _ = world(monkeypatch)
    proc.replies[("workspace", "create")] = {}
    run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
    assert run == RunWorkspace(None, anchor=None, error="no_run_workspace")


def test_anchor_pane_takes_a_pane_from_the_target_workspace(monkeypatch):
    herdr, proc, _ = world(monkeypatch)
    proc.replies[("pane", "list")] = {
        "result": {"panes": [{"pane_id": "w2:p1", "workspace_id": "w2"}]}
    }
    assert anchor_pane(herdr, "w2") == "w2:p1"
    assert proc.called_with("--workspace", "w2")


def test_anchor_pane_is_none_when_the_workspace_is_empty(monkeypatch):
    herdr, proc, _ = world(monkeypatch)
    proc.replies[("pane", "list")] = {"result": {"panes": []}}
    assert anchor_pane(herdr, "w2") is None


def test_place_worker_places_in_the_run_workspace_under_the_lock(monkeypatch, tmp_path):
    herdr, _, fake = world(monkeypatch)
    _workspace, _slot, _middle, right = fake.three_columns(str(tmp_path))
    placed = place_worker(herdr, tmp_path, RIGHT, cwd="/wt", env={}, settings=WorkspaceSettings())
    assert placed.pane is not None and right not in fake.panes
    assert (state_dir(tmp_path).parent / LOCK_FILE).is_file()


def test_place_worker_opens_new_placeholders_in_the_repository(monkeypatch, tmp_path):
    herdr, _, fake = world(monkeypatch)
    _workspace, _slot, middle, right = fake.three_columns(str(tmp_path))
    fake.close(middle)
    fake.close(right)
    placed = place_worker(herdr, tmp_path, RIGHT, cwd="/wt", env={}, settings=WorkspaceSettings())
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    (holder,) = (p for p, info in fake.panes.items() if info["label"] == LABELS[MIDDLE])
    assert fake.panes[holder]["cwd"] == str(tmp_path)


def test_place_worker_under_a_held_lock_splits_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 0.0)
    herdr, proc, fake = world(monkeypatch)
    fake.three_columns(str(tmp_path))
    with (state_dir(tmp_path).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        placed = place_worker(
            herdr, tmp_path, MIDDLE, cwd="/wt", env={}, settings=WorkspaceSettings()
        )
    assert placed == PlaceResult(None, error="layout_busy")
    assert not proc.called_with("pane", "split")


# -- against a real herdr (-m integration) --------------------------------------------


@pytest.mark.integration
def test_skeleton_place_and_release_against_a_real_herdr(tmp_path):
    """Spec A 8: a throwaway workspace, two agents in the middle, three on the right, all released."""
    if shutil.which("herdr") is None:
        pytest.skip("herdr not installed")
    herdr = Herdr()
    if not herdr.run("workspace", "list"):
        pytest.skip("no herdr server")
    created = herdr.run(
        "workspace",
        "create",
        "--cwd",
        str(tmp_path),
        "--label",
        "lean-herdr layout probe",
        "--no-focus",
    )
    workspace = ((created.get("result") or {}).get("workspace") or {}).get("workspace_id")
    assert workspace, created
    try:
        built = build_skeleton(herdr, workspace, cwd=tmp_path, env={}, own_root=True)
        assert built.pane is not None and built == SkeletonResult(built.pane), built
        run = RunWorkspace(workspace, anchor=built.pane, left=built.pane)
        middle = [str(place(herdr, run, MIDDLE, cwd=tmp_path, env={}).pane) for _ in range(2)]
        right = [str(place(herdr, run, RIGHT, cwd=tmp_path, env={}).pane) for _ in range(3)]
        snapshot = herdr.pane_layout(built.pane)
        assert snapshot is not None
        rects = {entry["pane_id"]: entry["rect"] for entry in snapshot["panes"]}
        columns = sorted({rect["x"] for rect in rects.values()})
        assert len(columns) == 3, rects
        assert {rects[p]["x"] for p in middle} == {columns[1]}
        assert {rects[p]["x"] for p in right} == {columns[2]}
        heights = [rects[p]["height"] for p in sorted(right, key=lambda p: rects[p]["y"])]
        assert abs(heights[0] - heights[1]) <= 1, heights
        assert abs(heights[2] - heights[0] - heights[1]) <= 1, heights
        released = release(herdr, [*middle, *right], cwd=tmp_path)
        assert released.failed == [] and len(released.closed) == 5
        labels = sorted(str(p.get("label") or "") for p in herdr.pane_list(workspace))
        assert labels == sorted([ORCH_LABEL, *LABELS.values()])
    finally:
        herdr.workspace_close(workspace)
