"""The run's layout: three columns in one workspace (spec A 2), checked on geometry."""

import fcntl

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.orderlog import OrderLogError, state_dir
from lean_herdr.settings import ROUTING_BUILTIN, work_roles
from lean_herdr.workers import layout
from lean_herdr.workers.layout import (
    LABELS,
    LOCK_FILE,
    MIDDLE,
    RIGHT,
    LayoutError,
    PlaceResult,
    ReleaseResult,
    RunWorkspace,
    column_for,
    locked,
    place,
    release,
)
from tests.doubles import Completed, FakeLayout, FakeProc, which_stub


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


def test_a_pane_herdr_no_longer_knows_counts_as_closed(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run_of(fake)
    assert release(herdr, ["w9:p9"], cwd="/repo") == ReleaseResult(closed=["w9:p9"], failed=[])
    assert not proc.called_with("pane", "close")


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


def test_a_state_dir_that_cannot_resolve_is_layout_lock_failed(monkeypatch, tmp_path):
    def mismatch(_root):
        raise OrderLogError("state_root_mismatch: /data belongs to /elsewhere")

    monkeypatch.setattr(layout, "state_dir", mismatch)
    with (
        pytest.raises(LayoutError, match="^layout_lock_failed: state_root_mismatch"),
        locked(tmp_path),
    ):
        pass


def test_the_lock_is_free_again_after_its_block(tmp_path):
    with locked(tmp_path):
        pass
    with locked(tmp_path):
        pass
