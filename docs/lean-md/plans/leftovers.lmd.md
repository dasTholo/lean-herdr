@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# Repair the layout, leftovers of the mirror — lean-herdr plan

Spec: `docs/specs/2026-12-30-layout-und-restpunkte-design.md`

## Goal

Panes closed by hand no longer stop a run: with only `orch` left, `dispatch` opens the two missing
columns again, and an `orch` started after its pane was closed stands left again. The mirror keeps a
note's frontmatter intact around blank lines and a BOM, `lean-herdr overview` writes nothing at all, and
the orchestrator's right to call it has a test under opencode.

## Architecture

- `lean_herdr/workers/layout.py` (tasks 1 and 2) holds the whole layout. `place` puts a worker into its
  column, `build_skeleton` and `_into_slot` find the pane for `orch`. `workspace up` and the keystroke
  both reach them through `workspace.start_orchestrator`, `dispatch` through `place_worker`; all of them
  already hold `locked`. None of these callers changes.
- `lean_herdr/mirror/notes.py` and `lean_herdr/mirror/overview.py` (task 3).
- `tests/doubles.py` has `FakeLayout`, a Herdr double that computes real rectangles. It needs no change.

Existing files are shown as diffs: change them with your editing tool, the line numbers may have moved.
The code of this plan ran as a prototype: after every task the whole suite, `ruff` and `ty` passed. If a
step fails for you, look for a typing error before you change the design.

The two checks by hand in section 5 of the spec belong to the human, after the merge. No task runs them.

@phase "constraints"
## Global Constraints

- No worker tries the layout change on the live Herdr. Only tests with the Herdr double (`FakeLayout`,
  `FakeProc`) run it; `pytest -m integration` counts as the live Herdr and stays off.
- Nobody runs `lean-herdr workspace up` or `lean-herdr mirror sync` by hand.
- Nobody pushes. Nobody uses `--force`.
- `orch` is never closed, restarted or renamed by `dispatch`.
- A foreign layout is not rebuilt. With only one of the two worker columns missing, `dispatch` answers
  `degraded` as before.
- `no_anchor_pane` from `place` means only that Herdr gives no layout for the anchor pane.
- `state_dir` and every command that writes behave as before; the permission files do not change.
- Existing tests of the foreign layout stay unchanged and green.
- Not built here: input from notes (`b-5`), OpenRouter (`d-4`), running finished plans (`e-5`), new
  settings in `config.toml`.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "lean_herdr/workers/layout.py README.md tests/test_layout.py tests/test_dispatch.py")
## Task 1: `dispatch` with only `orch` left

**Files:** Modify `lean_herdr/workers/layout.py`, `README.md`, `tests/test_layout.py`, `tests/test_dispatch.py`.

Never run `lean-herdr workspace up`, `lean-herdr mirror sync` or `pytest -m integration`, and never try this
on the live Herdr: the tests with the double are the only check. Do not push, do not use `--force`.

When the tab holds nothing but `run.left`, `place` splits it right twice, 0.5 and then 0.6 as in
`build_skeleton`. `orch` keeps its place on the left, so nothing swaps. Both new panes get their label, then
the worker takes its column's placeholder over as in a full layout.

**Interfaces — Produces** (`lean_herdr/workers/layout.py`):
- `place(herdr, run, column, *, cwd, env, focus=False, root: str | Path | None = None) -> PlaceResult`;
  `root` is where new placeholders open, `cwd` without it. `place_worker` passes the repository, because the
  worker's `cwd` may be a worktree that is removed later.
- `_take_over(herdr, holder, *, cwd, env, focus) -> PlaceResult`, the code `place` already had, moved
- `_rebuild_columns(herdr, left, *, cwd) -> dict[Column, str] | None`

### Step 1 — failing tests

`tests/test_layout.py`:

    @@ -144,4 +144,84 @@ def test_a_failed_split_of_a_columns_tallest_pane_is_pane_split_failed(monkeypat
     
     
    +# -- `orch` alone in its tab ----------------------------------------------------------
    +
    +
    +def orch_alone(fake: FakeLayout) -> tuple[RunWorkspace, str]:
    +    """The run after the human closed every pane but the one of `orch`: (run, orch)."""
    +    run, orch, middle, right = run_of(fake)
    +    assert fake.close(middle) and fake.close(right)
    +    return run, orch
    +
    +
    +@pytest.mark.parametrize(
    +    ("column", "other", "rect"),
    +    [(MIDDLE, RIGHT, (97, 0, 65, 81)), (RIGHT, MIDDLE, (162, 0, 161, 81))],
    +)
    +def test_orch_alone_gets_both_columns_back(monkeypatch, column, other, rect):
    +    herdr, proc, fake = world(monkeypatch)
    +    run, orch = orch_alone(fake)
    +    env = {"LEAN_HERDR_AGENT": "builder-feat-x"}
    +    placed = place(herdr, run, column, cwd="/repo.feat-x", env=env, root="/repo")
    +    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    +    rects = fake.rects_of(orch)
    +    assert len(rects) == 3
    +    assert rects[orch] == (0, 0, 97, 81), "as wide as in a fresh skeleton"
    +    assert rects[placed.pane] == rect
    +    assert fake.panes[placed.pane]["cwd"] == "/repo.feat-x"
    +    assert fake.panes[placed.pane]["env"] == env
    +    (holder,) = set(rects) - {orch, placed.pane}
    +    assert fake.panes[holder]["label"] == LABELS[other]
    +    assert fake.panes[holder]["cwd"] == "/repo", "never the worktree about to go"
    +    assert fake.panes[orch]["label"] == ORCH_LABEL
    +    assert not proc.called_with("pane", "rename", orch)
    +    assert not proc.called_with("pane", "swap")
    +
    +
    +def fail_split(monkeypatch, fake: FakeLayout, number: int) -> None:
    +    """The split with this number, counted from 1, is refused; every other one works."""
    +    split, seen = fake.split, []
    +
    +    def refusing(*args):
    +        seen.append(args)
    +        return None if len(seen) == number else split(*args)
    +
    +    monkeypatch.setattr(fake, "split", refusing)
    +
    +
    +@pytest.mark.parametrize("number", [1, 2, 3])
    +def test_a_failed_rebuild_leaves_a_layout_the_next_call_can_use(monkeypatch, number):
    +    herdr, _, fake = world(monkeypatch)
    +    run, orch = orch_alone(fake)
    +    fail_split(monkeypatch, fake, number)
    +    assert place(herdr, run, MIDDLE, cwd="/repo", env={}) == PlaceResult(
    +        None, error="pane_split_failed"
    +    )
    +    assert orch in fake.panes
    +    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    +    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    +    assert len(fake.rects_of(orch)) == 3
    +
    +
    +def test_a_leftover_that_will_not_close_is_split_degraded_next_time(monkeypatch):
    +    herdr, proc, fake = world(monkeypatch)
    +    run, orch = orch_alone(fake)
    +    fail_split(monkeypatch, fake, 2)
    +    proc.replies[("pane", "close")] = Completed(returncode=1, stderr="refused")
    +    assert place(herdr, run, MIDDLE, cwd="/repo", env={}).error == "pane_split_failed"
    +    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    +    assert placed.pane is not None and placed.degraded is True
    +    assert orch in fake.panes
    +
    +
    +def test_a_tab_herdr_gives_no_layout_for_is_no_anchor_pane(monkeypatch):
    +    herdr, proc, fake = world(monkeypatch)
    +    run, _ = orch_alone(fake)
    +    proc.replies[("pane", "layout")] = {}
    +    assert place(herdr, run, MIDDLE, cwd="/repo", env={}) == PlaceResult(
    +        None, error="no_anchor_pane"
    +    )
    +    assert not proc.called_with("pane", "split")
    +
    +
     # -- a foreign layout -----------------------------------------------------------------
     
    @@ -503,4 +583,15 @@ def test_place_worker_places_in_the_run_workspace_under_the_lock(monkeypatch, tm
     
     
    +def test_place_worker_opens_new_placeholders_in_the_repository(monkeypatch, tmp_path):
    +    herdr, _, fake = world(monkeypatch)
    +    _workspace, _slot, middle, right = fake.three_columns(str(tmp_path))
    +    fake.close(middle)
    +    fake.close(right)
    +    placed = place_worker(herdr, tmp_path, RIGHT, cwd="/wt", env={}, settings=WorkspaceSettings())
    +    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    +    (holder,) = (p for p, info in fake.panes.items() if info["label"] == LABELS[MIDDLE])
    +    assert fake.panes[holder]["cwd"] == str(tmp_path)
    +
    +
     def test_place_worker_under_a_held_lock_splits_nothing(monkeypatch, tmp_path):
         monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 0.0)

`tests/test_dispatch.py`:

    @@ -1471,4 +1471,16 @@ def test_a_foreign_layout_is_named_degraded_in_the_answer(monkeypatch, tmp_path)
     
     
    +def test_a_dispatch_beside_a_lone_orch_is_not_degraded(monkeypatch, tmp_path):
    +    """Every pane but `orch`'s was closed by hand; this ended with `no_anchor_pane`."""
    +    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    +    fake = run_layout(str(ROOT))
    +    fake.close("w1:p2")
    +    fake.close("w1:p3")
    +    h_proc = FakeProc(replies={**STARTED}, layout=fake)
    +    result = run_dispatch((h_proc, tmp_path / "registry.json"), reg=registry())
    +    assert result["ok"] is True and "layout" not in result, result
    +    assert len(fake.rects_of("w1:p4")) == 3
    +
    +
     def test_main_hands_dispatch_the_routing_and_the_workspace_table(monkeypatch, tmp_path, capsys):
         root = tmp_path / "repo"

Run: `uv run pytest -q tests/test_layout.py tests/test_dispatch.py` — Expected: 8 failed, with
`no_anchor_pane` or `unexpected keyword argument 'root'`. `test_a_tab_herdr_gives_no_layout_for_is_no_anchor_pane`
passes already: it pins what must stay.

### Step 2 — implementation

`lean_herdr/workers/layout.py`:

    @@ -183,4 +183,36 @@ def _columns(panes: Iterable[_Pane]) -> list[list[_Pane]]:
     
     
    +def _take_over(
    +    herdr: Herdr, holder: str, *, cwd: str | Path, env: dict[str, str], focus: bool
    +) -> PlaceResult:
    +    """A new pane in the place of the placeholder `holder`: split down, then close it."""
    +    pane = herdr.pane_split(cwd, pane=holder, direction="down", env=env, focus=focus)
    +    if not pane:
    +        return PlaceResult(None, error="pane_split_failed")
    +    if herdr.pane_close(holder):
    +        return PlaceResult(pane)
    +    return PlaceResult(pane, note=f"placeholder {holder} could not be closed")
    +
    +
    +def _rebuild_columns(herdr: Herdr, left: str, *, cwd: str | Path) -> dict[Column, str] | None:
    +    """Both placeholders anew, right of the lone pane `left`; None when a split failed.
    +
    +    `left` keeps its place, so nothing swaps. When the second split fails the first pane is
    +    closed again: the next call finds `left` alone once more, or, if it would not close, a
    +    foreign layout with a pane to split.
    +    """
    +    right = herdr.pane_split(cwd, pane=left, direction="right", ratio=SKELETON_RATIOS[0])
    +    if not right:
    +        return None
    +    middle = herdr.pane_split(cwd, pane=left, direction="right", ratio=SKELETON_RATIOS[1])
    +    if not middle:
    +        herdr.pane_close(right)
    +        return None
    +    holders: dict[Column, str] = {MIDDLE: middle, RIGHT: right}
    +    for column, holder in holders.items():
    +        herdr.pane_rename(holder, LABELS[column])
    +    return holders
    +
    +
     def place(
         herdr: Herdr,
    @@ -191,4 +223,5 @@ def place(
         env: dict[str, str],
         focus: bool = False,
    +    root: str | Path | None = None,
     ) -> PlaceResult:
         """A new pane with `cwd` and `env` in `column` of the run's tab (A4, A5). Under `locked`.
    @@ -197,5 +230,7 @@ def place(
         has it split down and closed; any other column has its tallest pane split down in
         half, the upper one on a tie: a quarter, a quarter and a half from the top, whatever
    -    the height. Anything else is a foreign layout: its largest pane is split -- never the
    +    the height. `run.left` alone in its tab gets both columns back first; their
    +    placeholders open in `root`, the repository, never in a worktree about to go (`cwd`
    +    without one). Anything else is a foreign layout: its largest pane is split -- never the
         pane of `orch` -- to the right when it is more than twice as wide as high, else down,
         and the result is `degraded`.
    @@ -206,11 +241,5 @@ def place(
             members = groups[1] if column == MIDDLE else groups[2]
             if len(members) == 1 and members[0].label == LABELS[column]:
    -            holder = members[0].id
    -            pane = herdr.pane_split(cwd, pane=holder, direction="down", env=env, focus=focus)
    -            if not pane:
    -                return PlaceResult(None, error="pane_split_failed")
    -            if herdr.pane_close(holder):
    -                return PlaceResult(pane)
    -            return PlaceResult(pane, note=f"placeholder {holder} could not be closed")
    +            return _take_over(herdr, members[0].id, cwd=cwd, env=env, focus=focus)
             top = max(members, key=lambda p: (p.height, -p.y))
             pane = herdr.pane_split(
    @@ -218,7 +247,12 @@ def place(
             )
             return PlaceResult(pane) if pane else PlaceResult(None, error="pane_split_failed")
    +    if not panes:
    +        return PlaceResult(None, error="no_anchor_pane")
         others = [p for p in panes if p.id != run.left]
         if not others:
    -        return PlaceResult(None, error="no_anchor_pane")
    +        holders = _rebuild_columns(herdr, panes[0].id, cwd=cwd if root is None else root)
    +        if holders is None:
    +            return PlaceResult(None, error="pane_split_failed")
    +        return _take_over(herdr, holders[column], cwd=cwd, env=env, focus=focus)
         big = max(others, key=lambda p: p.width * p.height)
         direction = "right" if big.width > 2 * big.height else "down"
    @@ -449,5 +483,5 @@ def place_worker(
                 if run.error is not None:
                     return PlaceResult(None, error=run.error)
    -            return place(herdr, run, column, cwd=cwd, env=env, focus=focus)
    +            return place(herdr, run, column, cwd=cwd, env=env, focus=focus, root=root)
         except LayoutError as exc:
             return PlaceResult(None, error=str(exc))

Run: `uv run pytest -q tests/test_layout.py tests/test_dispatch.py` — Expected: PASS.

### Step 3 — README

`README.md`:

    @@ -116,8 +116,13 @@ as its directory -- `dispatch` opens no workspace per branch any more.
     `dispatch` finds the run's workspace in this order: the one `orch` runs in, else the one of the
     repository, else a new one with the skeleton and an empty slot `lean-herdr: orch` that a later
    -`workspace up` fills. A layout rebuilt by hand is not repaired: `dispatch` then splits the largest
    -pane and answers `"layout": "degraded"`, and `workspace up` in a workspace of several panes and no
    -free slot does the same. `direction` and `ratio` in the config have no effect any more; `focus`
    -still does.
    +`workspace up` fills.
    +
    +Panes closed by hand come back: when only the pane of `orch` is left in its tab, `dispatch` opens the
    +middle and the right column again and places the worker as usual.
    +
    +Any other layout is not repaired: `dispatch` splits the largest pane that is not `orch`'s and answers
    +`"layout": "degraded"`, and `workspace up` in a workspace of several panes and no free slot splits
    +the first one and answers the same. `direction` and `ratio` in the config have no effect any more;
    +`focus` still does.
     
     Worker panes stay until the teardown and take the next order after `/clear`.

@call verify(lean_herdr/workers/layout.py README.md tests/test_layout.py tests/test_dispatch.py)
@call gate(lean_herdr/workers/layout.py tests/test_layout.py tests/test_dispatch.py)

Then run `uv run ruff format --check` and `uv run ty check` — Expected: both clean.

@call commit("lean_herdr/workers/layout.py README.md tests/test_layout.py tests/test_dispatch.py", "fix(layout): reopen both columns when only orch is left")
@phase-end

@phase "task-2"
@call route(implement, core, "lean_herdr/workers/layout.py README.md tests/test_layout.py tests/test_workspace.py")
## Task 2: `orch` left again after a restart

**Files:** Modify `lean_herdr/workers/layout.py`, `README.md`, `tests/test_layout.py`, `tests/test_workspace.py`.

Never run `lean-herdr workspace up`, `lean-herdr mirror sync` or `pytest -m integration`, and never try this
on the live Herdr: the tests with the double are the only check. Do not push, do not use `--force`.

Without a free slot, `_into_slot` opens the left column again when all three hold for the tab of the
workspace's first pane, the one it splits today:

1. it has exactly two columns,
2. the left column is a single pane,
3. any pane of the tab, in either column, carries a label from `LABELS` or runs an agent that has a
   name in `herdr agent list`.

Otherwise it does what it does today. The split and the swap are those of `build_skeleton`, moved into
`_left_of`, which both now call.

**Interfaces — Produces** (`lean_herdr/workers/layout.py`):
- `_left_of(herdr, pane, *, cwd, env) -> SkeletonResult`; `degraded` when the swap failed
- `_without_left(herdr, anchor, agents) -> str | None`, the pane to split, None for any other layout

### Step 1 — failing tests

`tests/test_layout.py`:

    @@ -498,4 +498,73 @@ def test_several_panes_without_a_slot_split_the_first_degraded(monkeypatch):
     
     
    +def without_orch(fake: FakeLayout) -> tuple[str, str, str]:
    +    """The skeleton after the human closed the pane of `orch`: (workspace, middle, right)."""
    +    workspace, orch, middle, right = fake.three_columns("/repo")
    +    assert fake.close(orch)
    +    return workspace, middle, right
    +
    +
    +def test_a_missing_left_column_is_opened_again_for_orch(monkeypatch):
    +    herdr, _, fake = world(monkeypatch)
    +    workspace, middle, right = without_orch(fake)
    +    env = {"LEAN_HERDR_ROLE": "orchestrator"}
    +    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env=env, own_root=False)
    +    assert built.pane is not None and built == SkeletonResult(built.pane)
    +    assert fake.rects_of(right) == {
    +        built.pane: (0, 0, 97, 81),
    +        middle: (97, 0, 65, 81),
    +        right: (162, 0, 161, 81),
    +    }
    +    assert fake.panes[built.pane]["label"] == ORCH_LABEL
    +    assert fake.panes[built.pane]["env"] == env
    +    assert fake.panes[built.pane]["cwd"] == "/repo"
    +    assert fake.panes[middle]["label"] == LABELS[MIDDLE]
    +
    +
    +def test_a_named_agent_alone_marks_the_tab_as_ours(monkeypatch):
    +    """Both columns hold an agent, so no placeholder and no label is left."""
    +    fake = FakeLayout()
    +    herdr, _, _ = world(monkeypatch, fake)
    +    workspace, middle, right = without_orch(fake)
    +    fake.rename(middle, "")
    +    fake.rename(right, "")
    +    fake.agents = [{"name": "builder-feat-x", "pane_id": middle}]
    +    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    +    assert built.pane is not None and built.degraded is False
    +    rects = fake.rects_of(middle)
    +    assert rects[built.pane][0] == 0 and rects[middle][0] == 97
    +    assert fake.panes[middle]["label"] == "", "the agent's pane keeps its label"
    +
    +
    +def test_an_agent_without_a_name_does_not_mark_the_tab_as_ours(monkeypatch):
    +    fake = FakeLayout()
    +    herdr, proc, _ = world(monkeypatch, fake)
    +    workspace, root = fake.add_workspace("/repo")
    +    fake.split(root, "right", 0.5, "/repo", {})
    +    fake.agents = [{"name": None, "pane_id": root}]
    +    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    +    assert built.pane is not None and built.degraded is True
    +    assert not proc.called_with("pane", "swap")
    +
    +
    +def test_a_left_column_of_two_panes_is_not_rebuilt(monkeypatch):
    +    herdr, proc, fake = world(monkeypatch)
    +    workspace, middle, _right = without_orch(fake)
    +    fake.split(middle, "down", 0.5, "/repo", {})
    +    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    +    assert built.pane is not None and built.degraded is True
    +    assert not proc.called_with("pane", "swap")
    +
    +
    +def test_a_failed_swap_beside_two_columns_still_gives_orch_a_pane(monkeypatch):
    +    herdr, proc, fake = world(monkeypatch)
    +    workspace, middle, _right = without_orch(fake)
    +    proc.replies[("pane", "swap")] = Completed(returncode=1, stderr="refused")
    +    built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
    +    assert built.pane is not None and built.degraded is True
    +    rects = fake.rects_of(middle)
    +    assert rects[middle][0] == 0 and rects[built.pane][0] == 97
    +
    +
     def test_a_failed_swap_leaves_orch_in_the_middle_degraded(monkeypatch):
         herdr, proc, fake = world(monkeypatch)

`tests/test_workspace.py`:

    @@ -280,4 +280,18 @@ def test_up_into_a_skeleton_without_orch_takes_its_slot(monkeypatch):
     
     
    +@pytest.mark.parametrize("keystroke", [False, True])
    +def test_a_restarted_orch_stands_left_again(monkeypatch, keystroke):
    +    """The pane of `orch` was closed by hand: `up` and the keystroke open its column again."""
    +    fake = FakeLayout()
    +    workspace, slot, middle, _right = fake.three_columns(str(ROOT))
    +    fake.close(slot)
    +    herdr, _ = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    +    rest = {"workspace_id": workspace, "retry_on_hang": False} if keystroke else {}
    +    answer = core(herdr, **rest)
    +    assert answer["ok"] is True and "layout" not in answer, answer
    +    rects = fake.rects_of(middle)
    +    assert rects[answer["pane"]] == (0, 0, 97, 81) and rects[middle] == (97, 0, 65, 81)
    +
    +
     def test_the_keystroke_builds_the_same_skeleton_in_its_own_workspace(monkeypatch):
         fake = FakeLayout()

Run: `uv run pytest -q tests/test_layout.py tests/test_workspace.py` — Expected: 5 failed. The two tests
`test_an_agent_without_a_name_does_not_mark_the_tab_as_ours` and `test_a_left_column_of_two_panes_is_not_rebuilt`
pass already: they pin what must stay.

### Step 2 — implementation

`lean_herdr/workers/layout.py`:

    @@ -380,5 +380,6 @@ def build_skeleton(
         More than one pane: a slot labelled ORCH_LABEL with no agent in it is split down with
         `orch`'s env and closed -- `pane split --env` is the only way into a pane's
    -    environment -- else the first pane is split, `degraded`. Call it under `locked`.
    +    environment. Without a slot the left column is opened again where `_without_left` says
    +    it is gone, else the first pane is split, `degraded`. Call it under `locked`.
         """
         panes = [p for p in herdr.pane_list(workspace_id) if p.get("pane_id")]
    @@ -391,20 +392,46 @@ def build_skeleton(
         if not right:
             return SkeletonResult(None, error="pane_split_failed")
    -    orch = herdr.pane_split(cwd, pane=root, direction="right", ratio=SKELETON_RATIOS[1], env=env)
    -    if not orch:
    -        return SkeletonResult(None, error="pane_split_failed")
    -    swapped = herdr.pane_swap(orch, root)
    -    herdr.pane_rename(orch, ORCH_LABEL)
    +    built = _left_of(herdr, root, cwd=cwd, env=env)
    +    if built.pane is None:
    +        return built
         herdr.pane_rename(right, LABELS[RIGHT])
         if own_root:
             herdr.pane_rename(root, LABELS[MIDDLE])
    +    return built
    +
    +
    +def _left_of(herdr: Herdr, pane: str, *, cwd: str | Path, env: dict[str, str]) -> SkeletonResult:
    +    """`orch`'s pane left of `pane`: split right, then the two swap (M3). A failed swap
    +    leaves `orch` on the right of it, `degraded`."""
    +    orch = herdr.pane_split(cwd, pane=pane, direction="right", ratio=SKELETON_RATIOS[1], env=env)
    +    if not orch:
    +        return SkeletonResult(None, error="pane_split_failed")
    +    swapped = herdr.pane_swap(orch, pane)
    +    herdr.pane_rename(orch, ORCH_LABEL)
         return SkeletonResult(orch, degraded=not swapped)
     
     
    +def _without_left(herdr: Herdr, anchor: str, agents: Iterable[Mapping[str, Any]]) -> str | None:
    +    """The pane left in the tab of `anchor` when only the column of `orch` is missing there.
    +
    +    Two columns, the left one a single pane, and the tab is lean-herdr's: a pane carries a
    +    placeholder's label or runs a named agent. None for every other layout -- a foreign one
    +    is not rebuilt.
    +    """
    +    groups = _columns(_read(herdr, anchor))
    +    if len(groups) != 2 or len(groups[0]) != 1:
    +        return None
    +    named = {str(a.get("pane_id")) for a in agents if a.get("name")}
    +    ours = any(p.label in LABELS.values() or p.id in named for group in groups for p in group)
    +    return groups[0][0].id if ours else None
    +
    +
     def _into_slot(
         herdr: Herdr, panes: list[dict[str, Any]], *, cwd: str | Path, env: dict[str, str]
     ) -> SkeletonResult:
    -    """`orch` into a free slot, else beside the first pane, `degraded` (spec A 2.2)."""
    -    busy = {str(a.get("pane_id")) for a in herdr.agent_list()}
    +    """`orch` into a free slot, else left of the two columns that remain, else beside the
    +    first pane, `degraded` (spec A 2.2)."""
    +    agents = herdr.agent_list()
    +    busy = {str(a.get("pane_id")) for a in agents}
         slot = next(
             (
    @@ -416,5 +443,9 @@ def _into_slot(
         )
         if slot is None:
    -        pane = herdr.pane_split(cwd, pane=str(panes[0]["pane_id"]), env=env)
    +        first = str(panes[0]["pane_id"])
    +        remaining = _without_left(herdr, first, agents)
    +        if remaining is not None:
    +            return _left_of(herdr, remaining, cwd=cwd, env=env)
    +        pane = herdr.pane_split(cwd, pane=first, env=env)
             if not pane:
                 return SkeletonResult(None, error="pane_split_failed")

Run: `uv run pytest -q tests/test_layout.py tests/test_workspace.py tests/test_handlers.py` — Expected: PASS.

### Step 3 — README

`README.md`:

    @@ -118,11 +118,15 @@ repository, else a new one with the skeleton and an empty slot `lean-herdr: orch
     `workspace up` fills.
     
    -Panes closed by hand come back: when only the pane of `orch` is left in its tab, `dispatch` opens the
    -middle and the right column again and places the worker as usual.
    -
    -Any other layout is not repaired: `dispatch` splits the largest pane that is not `orch`'s and answers
    -`"layout": "degraded"`, and `workspace up` in a workspace of several panes and no free slot splits
    -the first one and answers the same. `direction` and `ratio` in the config have no effect any more;
    -`focus` still does.
    +Panes closed by hand come back in two cases. When only the pane of `orch` is left in its tab,
    +`dispatch` opens the middle and the right column again and places the worker as usual. When the pane
    +of `orch` is gone, `workspace up` -- and the keystroke -- opens the left column again and starts
    +`orch` there, provided that the tab has exactly two columns, the left one is a single pane, and any
    +pane of the tab carries a placeholder's label or runs a named agent. The left pane keeps its label,
    +its content and its agent and moves to the middle.
    +
    +Any other layout is not repaired: `dispatch` splits the largest pane that is not `orch`'s,
    +`workspace up` the first pane, and both answer `"layout": "degraded"`. So does `workspace up` when
    +herdr refuses to swap the two panes; `orch` then runs to the right of the other one. `direction` and
    +`ratio` in the config have no effect any more; `focus` still does.
     
     Worker panes stay until the teardown and take the next order after `/clear`.
    @@ -650,7 +654,7 @@ One workspace per run: after `workspace init --update` the orchestrator's prompt
     `lean-herdr dispatch close --worktree <branch>` instead of `herdr workspace close`. Close the
     project's old workspace and every branch workspace, then run `lean-herdr workspace up`: the
    -skeleton is only built in a workspace with exactly one pane, and in any other the layout runs
    -`degraded`. `direction` and `ratio` in `config.toml` have no effect any more; `workspace check`
    -names every place they are set.
    +skeleton is only built in a workspace with exactly one pane, and a layout lean-herdr does not
    +recognise as its own runs `degraded`. `direction` and `ratio` in `config.toml` have no effect any
    +more; `workspace check` names every place they are set.
     
     ## Bootstrap

@call verify(lean_herdr/workers/layout.py README.md tests/test_layout.py tests/test_workspace.py)
@call gate(lean_herdr/workers/layout.py tests/test_layout.py tests/test_workspace.py)

Then run `uv run ruff format --check` and `uv run ty check` — Expected: both clean.

@call commit("lean_herdr/workers/layout.py README.md tests/test_layout.py tests/test_workspace.py", "fix(layout): open the left column again for a restarted orch")
@phase-end

@phase "task-3"
@call route(implement, core, "lean_herdr/mirror/notes.py lean_herdr/mirror/overview.py tests/test_mirror_notes.py tests/test_overview.py tests/test_worker_permissions.py")
## Task 3: leftovers of the mirror

**Files:** Modify `lean_herdr/mirror/notes.py`, `lean_herdr/mirror/overview.py`, `tests/test_mirror_notes.py`,
`tests/test_overview.py`, `tests/test_worker_permissions.py`.

Never run `lean-herdr workspace up` or `lean-herdr mirror sync`: they work on the live Herdr and the real
vault. Do not push, do not use `--force`.

Four points, no signature changes:

- `_merge_values`: blank lines inside the value of an owned key go with it. Blank lines before the next key
  or the end of the frontmatter stay. Values under foreign keys stay as they are.
- `merge`: a BOM at the start is removed, so the frontmatter behind it is found. A note of only a BOM is empty.
- `_orders_dir`: an empty marker file `root` no longer reaches `state_dir`, which would fill it. A marker that
  names another repository still ends in `state_root_mismatch`.
- `tests/test_worker_permissions.py`: the test for `lean-herdr overview *`. The right itself exists.

### Step 1 — failing tests

`tests/test_mirror_notes.py`:

    @@ -144,4 +144,34 @@ after
     
     
    +def test_a_blank_line_inside_an_owned_value_goes_with_it():
    +    old = "---\nagent: |\n  first\n\n  second\n \n\n  third\ntags: x\n---\nmine"
    +    text, _ = merge(old, {"agent": ME}, "fresh")
    +    assert text == f'---\nagent: "{ME}"\ntags: x\n---\nmine'
    +
    +
    +def test_a_blank_line_behind_an_owned_value_stays():
    +    old = "---\nagent:\n  - a\n\ntags: x\nstatus: old\n\n---\nmine"
    +    text, _ = merge(old, {"agent": ME, "status": "working"}, "fresh")
    +    assert text == f'---\nagent: "{ME}"\n\ntags: x\nstatus: "working"\n\n---\nmine'
    +
    +
    +def test_a_foreign_value_keeps_its_blank_lines():
    +    foreign = "notes: |\n  first\n\n  status: not a key\n\ntags:\n\n  - x"
    +    text, _ = merge(f"---\n{foreign}\nstatus: old\n---\nmine", {"status": "working"}, "fresh")
    +    assert text == f'---\n{foreign}\nstatus: "working"\n---\nmine'
    +
    +
    +def test_a_bom_does_not_hide_the_frontmatter():
    +    old = f"\ufeff---\ntags: x\nstatus: old\n---\nmine\n{START}\nstale\n{END}\n"
    +    text, whole = merge(old, {"status": "working"}, "fresh")
    +    assert whole
    +    assert text == f'---\ntags: x\nstatus: "working"\n---\nmine\n{START}\nfresh\n{END}\n'
    +
    +
    +def test_a_note_of_nothing_but_a_bom_is_empty():
    +    values = {"status": "working"}
    +    assert merge("\ufeff", values, "fresh") == merge(None, values, "fresh")
    +
    +
     @pytest.mark.parametrize(
         "body",

`tests/test_overview.py`:

    @@ -8,5 +8,5 @@ from lean_herdr.adapters.herdr import Herdr
     from lean_herdr.mirror import overview as module
     from lean_herdr.mirror.overview import overview
    -from lean_herdr.orders.orderlog import append, state_dir
    +from lean_herdr.orders.orderlog import OrderLogError, append, state_dir
     from tests.doubles import FakeProc, which_stub
     
    @@ -125,4 +125,25 @@ def test_it_writes_nothing(monkeypatch, tmp_path, root):
     
     
    +@pytest.mark.parametrize("content", [None, "", "\n"])
    +def test_a_missing_or_empty_marker_stays_as_it_is(monkeypatch, root, content):
    +    created(root, "o-1")
    +    home = state_dir(root).parent
    +    marker = home / "root"
    +    marker.unlink()
    +    if content is not None:
    +        marker.write_text(content, encoding="utf-8")
    +    listed = sorted(home.rglob("*"))
    +    rows = overview(root=root, herdr=silent_herdr(monkeypatch))["orders"]
    +    assert [row["task_id"] for row in rows] == ["o-1"]
    +    assert sorted(home.rglob("*")) == listed
    +    assert content is None or marker.read_text(encoding="utf-8") == content
    +
    +
    +def test_a_marker_of_another_repository_is_still_a_mismatch(monkeypatch, root):
    +    (state_dir(root).parent / "root").write_text("/elsewhere/repo\n", encoding="utf-8")
    +    with pytest.raises(OrderLogError, match="^state_root_mismatch"):
    +        overview(root=root, herdr=silent_herdr(monkeypatch))
    +
    +
     def test_main_prints_one_line_and_takes_no_arguments(monkeypatch, capsys, root):
         monkeypatch.setattr("shutil.which", which_stub(False))

`tests/test_worker_permissions.py`:

    @@ -582,5 +582,10 @@ def test_the_diff_is_open_to_whoever_writes_or_judges_a_task(role, gate_root):
     
     def test_the_orchestrator_steers_a_plan_and_fetches_no_brief(gate_root):
    -    for pattern in ("lean-herdr plan next *", "lean-herdr plan show *", "lean-herdr plan check *"):
    +    for pattern in (
    +        "lean-herdr plan next *",
    +        "lean-herdr plan show *",
    +        "lean-herdr plan check *",
    +        "lean-herdr overview *",
    +    ):
             for command in samples(pattern):
                 assert may("orchestrator", command, gate_root), (

Run: `uv run pytest -q tests/test_mirror_notes.py tests/test_overview.py tests/test_worker_permissions.py` —
Expected: 5 failed: the blank line inside a value, both BOM tests, and the marker test for `""` and `"\n"`.
The other new tests and the permission test pass already: they pin what must stay.

### Step 2 — implementation

`lean_herdr/mirror/notes.py`:

    @@ -182,9 +182,17 @@ def _merge_values(lines: Sequence[str], values: Mapping[str, Any]) -> list[str]:
         left = dict(values)
         merged: list[str] = []
    +    #: Blank lines behind a dropped value: its own if it goes on after them, else they stay.
    +    blanks: list[str] = []
         dropping = False
         for line in lines:
    +        if dropping and not line.strip():
    +            blanks.append(line)
    +            continue
             # A value over several lines goes on indented or as a list.
             if dropping and line[:1] in (" ", "\t", "-"):
    +            blanks.clear()
                 continue
    +        merged += blanks
    +        blanks.clear()
             key = line.partition(":")[0].strip() if ":" in line and not line[:1].isspace() else ""
             dropping = key in values
    @@ -193,5 +201,5 @@ def _merge_values(lines: Sequence[str], values: Mapping[str, Any]) -> list[str]:
             elif key in left:
                 merged.append(_yaml(key, left.pop(key)))
    -    return merged + [_yaml(key, value) for key, value in left.items()]
    +    return [*merged, *blanks, *(_yaml(key, value) for key, value in left.items())]
     
     
    @@ -200,6 +208,8 @@ def merge(old: str | None, values: Mapping[str, Any], block: str) -> tuple[str,
     
         False: `old` does not carry each marker exactly once, in order. Then only the
    -    frontmatter is ours, and the caller says so.
    +    frontmatter is ours, and the caller says so. A BOM at the start goes: before the
    +    opening `---` it would hide the frontmatter.
         """
    +    old = None if old is None else old.removeprefix("\ufeff")
         own = [START, *block.split("\n"), END]
         if old is None or not old.strip():

`lean_herdr/mirror/overview.py`:

    @@ -112,7 +112,13 @@ def all_views(*, orders_dir: Path, herdr: Herdr | None = None) -> list[OrderView
     
     def _orders_dir(root: Path) -> Path:
    -    """`state_dir`, without the directory and the marker it creates on first use."""
    +    """`state_dir`, without what it writes on first use: the directory, and a marker that is
    +    missing or empty. A marker with a path in it goes to `state_dir`, which checks it."""
         home = lean_ctx_data_dir() / "lean-herdr" / root.name
    -    return state_dir(root) if (home / "root").is_file() else home / "orders"
    +    marker = home / "root"
    +    try:
    +        named = marker.is_file() and marker.read_text(encoding="utf-8").strip()
    +    except OSError as exc:
    +        raise OrderLogError(f"log_unreadable: {marker}: {exc}") from exc
    +    return state_dir(root) if named else home / "orders"
     
     

Run: `uv run pytest -q tests/test_mirror_notes.py tests/test_overview.py tests/test_worker_permissions.py` —
Expected: PASS.

@call verify(lean_herdr/mirror/notes.py lean_herdr/mirror/overview.py tests/test_mirror_notes.py tests/test_overview.py tests/test_worker_permissions.py)
@call gate(lean_herdr/mirror/notes.py lean_herdr/mirror/overview.py tests/test_mirror_notes.py tests/test_overview.py tests/test_worker_permissions.py)

Then run `uv run ruff format --check` and `uv run ty check` — Expected: both clean.

@call commit("lean_herdr/mirror/notes.py lean_herdr/mirror/overview.py tests/test_mirror_notes.py tests/test_overview.py tests/test_worker_permissions.py", "fix(mirror): keep the frontmatter whole and overview read-only")
@phase-end
