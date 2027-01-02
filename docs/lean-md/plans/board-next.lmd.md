@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# The next card of the board: ready as the release, `board next`, `board take` — lean-herdr plan

Spec: `docs/specs/2026-12-31-board-abarbeiten-design.md`

## Goal

The human releases a whole chain of cards at once by putting them on `ready`. `lean-herdr board next` says which
of them a run takes next, with what, and why not another. `lean-herdr board take` records that run in the order
log, so that no second call gets one of its cards. Starting a run stays with the human.

This is part 1 of section 10 of the spec, "Auswählen": its sections 2, 3 and 5, and decision A of section 8.
**The card `b-14` is not finished by it.** Nobody treats it as done: no task, no report and no commit message.

## Architecture

- Task 1 (spec 2): `board/columns.py` lets `ready` ask for the done-when line alone, `board/board.py` refuses
  an agent's `board move <id> ready`.
- Task 2 (spec 3.3, the record): a new order step `take` in `orders/orders.py` holds the cards of a run. The run
  (`plan/planrun.py`, `plan/adopt.py`) and the board (`board/runs.py`) know what it means; the run's own orders
  end it (`orders/ordercmd.py`).
- Task 3 (spec 2.4, 3.1, 3.2, 5, decision A): the new `board/choosing.py` holds `Desk`, one look at the board with
  every rule about what may start and what may go along, and the command `board next`.
- Task 4 (spec 3.3, 3.4, 5.4): the new `board/taking.py` holds the command `board take`. It asks the same `Desk`
  under the lock of the vault and writes the order of task 2.
- Task 5 (spec 2.2, 3.4): the orchestrator's prompt and its permissions.

The code below was built and tested as a whole on the commit this branch starts from, each task on the
state the task before left. All of it stands here as diffs, new files too.

This run changes protected paths: `lean_herdr/templates/**` (tasks 1, 3 and 5), `.lean-ctx/**` and
`opencode.jsonc` (task 5). `plan land` asks for the human's approval before it lands it.

Left out, for a later run with a plan of its own (part 2 of section 10, "Abarbeiten"):

- Section 4: the short spec lean-herdr writes from the text of a small card, what counts as small, the check for
  "Zu klären", giving a card back with `Spec fehlt: <reason>`, and the scan before the first order.
- Section 6: the instruction "Arbeite das Board ab", a fresh session of `orch` per run, the limit of runs per
  instruction and its key in the vault's `config.toml`, the report at the end, `board pause` and `board resume`.
- Section 7: going on beside a run that waits for the human, without the cards that hang on it or share an area
  with it; stopping after a second one; stopping without the permission to merge. Decisions B and C of section 8.
- The acceptance after the merge in section 9. The planning session does it, no worker.

What the plan decides beyond the spec stands in the task it belongs to under "Decisions".

@phase "constraints"
## Global Constraints

For the whole run, for every builder and every reviewer:

- Work is based on `dev` and merged into `dev`, never `main`. Nobody pushes, nobody merges, nobody uses `--force`.
- The repository is public. Write Noo-Kugel / noo-kugel for the project whose name the scan
  (`lean-herdr scan`) calls private, in files and in commit messages.
- Nobody sets `LEAN_HERDR_AGENT` or `LEAN_HERDR_ROLE` by hand. Tests set and delete them through `monkeypatch`
  alone.
- Done on the board means that `origin/main` carries the run. Every predecessor of `b-14` is in `dev`, so the
  "Wartet auf" behind its title does not hold this run up.
- This run does not finish the card `b-14`: part 2 of the spec is missing. No report and no commit says it does.
- Every task reports its test counts, every minor with file and line, and every change to a protected file, with
  its path.
- Anything odd or broken in the workflow itself is reported in the order at once, with
  `lean-herdr report note` or `ask`, and not worked around silently.

Safety:

- Nobody skips a git hook: no `--no-verify`, no `--no-hooks`, no `SKIP=`, no other `core.hooksPath`.
- Nobody runs `lean-herdr workspace up` by hand.
- Workers do not open the real vault. Do not run `lean-herdr board …` or `lean-herdr dispatch …` to try something
  out, neither the installed one nor through `uv run`: they work on the real board and the real order log, and
  `board take` would begin a run there. Every trial is a test.
- The installed lean-herdr runs this run. Do not reinstall it to try the change: the tests call the code of
  your worktree through `uv run`.
- Tests use only a vault and a local repository in a temporary directory. They start neither Herdr nor `claude`
  and use no network.
- A test gate of the project Noo-Kugel can block test runs on this machine for up to an hour. Waiting for
  it is fine, bypassing it is not. While you wait, write a progress note that names the gate and repeat it
  every 10 minutes.

From the spec:

- `ready` is the human's release. `orch` takes only cards from there and moves none there.
- What done means does not change: merged and pushed. Only for the start of another card a merge into the same
  target is enough, and not for a card with the line `[todo].by_hand` of `de.toml`.
- `board next` changes nothing: not the todo, not the memory, not the log.
- Every point has a test that fails without the change, except pure texts.
- No file under `lean_herdr/` goes above 800 production lines, 600 is the target (blank, comment and docstring
  lines do not count). Measured with the code below: `board/board.py` 419, `plan/plan.py` 384,
  `orders/report.py` 335, `board/choosing.py` 299; every other file it touches is below 220. Nobody has to measure
  again unless the code differs from the one below.
- German words of the notes stand in `lean_herdr/templates/notes/de.toml` and nowhere else outside `docs/`;
  tests take them from `texts()`.

How to work:

- lean-ctx blacks out example keys when it shows a text. So the plan file itself counts, never what the
  brief shows: take every block of code from `docs/lean-md/plans/board-next.lmd.md` in your worktree.
- Take the code over exactly, all of it; do not retype it. This script applies the diffs of one step out
  of this file. Save it as `take_over.py` in a directory outside the repository and call it in the root of
  your worktree: `python3 <dir>/take_over.py docs/lean-md/plans/board-next.lmd.md <task> <step>`.

      import re, subprocess, sys
      from pathlib import Path

      plan, task, step = sys.argv[1:]
      text = Path(plan).read_text(encoding="utf-8")
      body = text.split(f'\n@phase "task-{task}"\n')[1].split("\n@phase-end")[0]
      body = re.split(r"(?m)^### Step \d.*\n", body)[int(step)]
      for block in re.findall(r"(?m)^    diff --git .*\n(?:    .*\n)+", body):
          diff = "".join(line[4:] for line in block.splitlines(keepends=True))
          subprocess.run(["git", "apply", "-"], input=diff, text=True, check=True)
          print("changed", diff.split()[3][2:])

- By hand: every diff stands here indented by four spaces, take these four off every line. The lines
  around a change are the anchor, the line numbers are only a hint.
- Apply step 1, run the tests it names and see them fail. Then apply step 2.
- If a block does not fit or a test contradicts it, do not work around it: fix an obvious slip and name it
  in your report, otherwise `lean-herdr report ask`.
- The checked-in copies of the templates and `templates.lock.json` stand here as diffs like everything else.
  Whoever fixes a template carries the fix to its copy and to the lock entry as well;
  `tests/test_templates.py` tells when they differ.
- Do not touch `.lean-ctx/lean-md/`, `.lean-ctx/lean-herdr/briefs/` or `lean_herdr/templates/briefs/`:
  `plan check` refuses a branch that changes what it is checked with.
- `uv run ty check` and `uv run ruff format --check` belong to the gate of every task, beside the commands
  its last lines name.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/templates/notes/de.toml tests/test_blockers.py tests/test_board.py tests/test_board_columns.py")
## Task 1: `ready` is the human's release (spec section 2)

**Interfaces — Produces:**

- `lean_herdr.board.columns.missing(card, mark, run) -> str | None`: the argument `cards` is gone, and with it the
  key `[missing].depends` of `de.toml`.
- `lean_herdr.board.columns.tell(todo, memory, runs, *, unknown, doubled, half_moved)`: `changes` is gone.
- `board move <id> ready` answers `human_only: …` to an agent.

Decisions:

- What a card waits for stays behind its title and in `waits_for`, in every column as before.
- An agent is whoever has `LEAN_HERDR_AGENT` or `LEAN_HERDR_ROLE` in its environment, as for `plan adopt`
  (`for_an_agent`). The spec says that `orch` moves no card there, so the command says no, not the prompt
  alone. In the human's own terminal the command works as before.
- No column asks for a dependency now, so nothing a pass does can settle the reason it gave for sending a card
  back. The list in the memory that kept such a reason until the next move has no use any more. One an older
  version left there is read as settled, and its line goes.
- Tests that asserted the old rule are rewritten for what stays true: the note behind the title. Each of them names
  the same blockers as before.

### Step 1 — tests

After this step `uv run pytest -q tests/test_blockers.py tests/test_board.py tests/test_board_columns.py` fails.

`tests/test_blockers.py`:

    diff --git a/tests/test_blockers.py b/tests/test_blockers.py
    index 35bf78a..8379e1f 100644
    --- a/tests/test_blockers.py
    +++ b/tests/test_blockers.py
    @@ -8,7 +8,7 @@ from lean_herdr.board.texts import texts
     from lean_herdr.board.todo import Todo
     from tests.doubles import write_vault
     from tests.test_board import OTHER, TABLE, root, say, todo  # noqa: F401 -- fixtures
    -from tests.test_board_columns import Board, back, card, run
    +from tests.test_board_columns import Board, card, run
     
     WORDS = texts()["waits"]
     GONE, DONE_WHEN = WORDS["missing"], texts()["todo"]["done_when"]
    @@ -62,9 +62,7 @@ def test_a_second_pass_changes_nothing_whatever_moved_in_the_first():
         board.settle()
         board.drag(READY)
         board.settle({"a-1": run(WORKING)})
    -    asked = texts()["missing"]["depends"]
    -    lack = asked.format(ids=WORDS["blocker"].format(id="a-1", column=title(WORKING)))
    -    assert waits(0, 1, "a-1 /") in line(board) and back(OPEN, lack) in board.text
    +    assert waits(0, 1, "a-1 /") in line(board) and board.mark() == READY
         before = board.text
         assert board.settle({"a-1": run(WORKING)}) == [] and board.text == before
     
    @@ -148,11 +146,8 @@ WAITING = f"""\
     
     def test_an_id_no_note_has_is_open_everywhere(todo, say):  # noqa: F811
         todo.write_text(WAITING, encoding="utf-8")
    -    refused = say("move", "b-2", "ready", "--reason", "x")
    +    say("sync")
         named = waits(1, 3, "b-1  ", "x-9")
    -    asked = texts()["missing"]["depends"]
    -    ids = f"b-1 ({title(OPEN)}), x-9 ({GONE})"
    -    assert refused["error"] == f"not_yet: {asked.format(ids=ids)}"
         assert f"- [ ] After it{named} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
         answer = say("list")
         assert answer["tasks"][0]["waits_for"] == answer["tasks"][0]["waits_for_all"] == ["b-1", "x-9"]
    @@ -186,9 +181,7 @@ def noo(monkeypatch, tmp_path, root, todo):  # noqa: F811
     def test_an_open_task_in_another_todo_holds_a_card_back(noo, todo, say, mark):  # noqa: F811
         (noo / "Todo.md").write_text(f"- [{mark}] theirs  [id:: x-9]\n", encoding="utf-8")
         todo.write_text(WAITING, encoding="utf-8")
    -    refused = say("move", "b-2", "ready", "--reason", "x")
    -    ids = f"b-1 ({title(OPEN)}), x-9 ({title(mark)})"
    -    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
    +    say("sync")
         assert waits(1, 3, "b-1  ", f"x-9 {mark}") in todo.read_text(encoding="utf-8")
         answer = say("list")
         assert answer["tasks"][0]["waits_for"] == answer["tasks"][0]["waits_for_all"] == ["b-1", "x-9"]
    @@ -237,10 +230,8 @@ def test_an_unread_todo_leaves_open_what_the_own_archive_lacks(unread, todo, say
         """b-7 stands in the own archive, x-9 nowhere else, b-1 in the own todo."""
         unread()
         todo.write_text(WAITING, encoding="utf-8")
    -    refused = say("move", "b-2", "ready", "--reason", "x")
    +    say("sync")
         unclear = WORDS["unclear"]
    -    ids = f"b-1 ({title(OPEN)}), x-9 ({unclear})"
    -    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
         noted = waits(1, 3, "b-1  ", "x-9").replace(GONE, unclear)
         assert f"- [ ] After it{noted} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
         answer = say("list")
    @@ -252,17 +243,17 @@ def test_an_unread_todo_leaves_open_what_the_own_archive_lacks(unread, todo, say
         assert f"- [ ] After it{named} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
         unread()
         todo.write_text(WAITING.replace("b-1, b-7, x-9", "b-7"), encoding="utf-8")
    -    assert say("move", "b-2", "ready", "--reason", "x")["ok"] is True, "what is archived is done"
    +    say("sync")
    +    assert "- [ ] After it #lh  [id:: b-2]" in todo.read_text(encoding="utf-8"), "archived is done"
     
     
     def test_beside_an_unread_own_archive_everything_missing_is_open(unread, todo, say):  # noqa: F811
         unread()
         todo.with_name("Archive.md").unlink()
         todo.write_text(WAITING, encoding="utf-8")
    -    refused = say("move", "b-2", "ready", "--reason", "x")
    -    unclear = WORDS["unclear"]
    -    ids = f"b-1 ({title(OPEN)}), b-7 ({unclear}), x-9 ({unclear})"
    -    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
    +    say("sync")
    +    noted = waits(0, 3, "b-1  ", "b-7", "x-9").replace(GONE, WORDS["unclear"])
    +    assert f"- [ ] After it{noted} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
         assert say("list")["tasks"][0]["waits_for"] == ["b-1", "b-7", "x-9"]
     
     
    @@ -280,10 +271,9 @@ def test_an_unread_todo_pushes_no_card_back(unread, noo, todo, say):  # noqa: F8
         assert say("sync")["moved"] == []
         text = todo.read_text(encoding="utf-8")
         assert all(f"- [{mark}] Task (" in text for mark in (OPEN, READY, WORKING))
    -    assert text.count(WORDS["unclear"]) == 3, "and each says why it would not get there now"
    +    assert text.count(WORDS["unclear"]) == 3, "and each says what nobody can tell"
         todo.write_text(text.replace(f"- [{OPEN}]", f"- [{READY}]"), encoding="utf-8")
    -    back = [(m["from"], m["to"]) for m in say("sync")["moved"]]
    -    assert back == [(title(OPEN), title(READY)), (title(READY), title(OPEN))]
    +    assert [(m["from"], m["to"]) for m in say("sync")["moved"]] == [(title(OPEN), title(READY))]
     
     
     def test_the_mark_in_the_own_todo_counts_before_one_elsewhere():

`tests/test_board.py`:

    diff --git a/tests/test_board.py b/tests/test_board.py
    index 21fd9c4..0ecf02c 100644
    --- a/tests/test_board.py
    +++ b/tests/test_board.py
    @@ -29,6 +29,7 @@ from tests.gitrepo import GitRepo
     from tests.test_plancmd import CLEAN, PLAN_FILE, Repo, order
     
     SPEC = "docs/specs/shop-design.md"
    +AGENT_NAMES = ("LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE")
     WORDS = texts()
     #: How a refusal names the open b-1.
     B_1 = f"b-1 ({title(OPEN)})"
    @@ -57,6 +58,9 @@ solo = "Lean/Solo.md"
     def root(tmp_path, monkeypatch):
         """A repository with a board in a vault under tmp_path, and a herdr that is silent."""
         monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    +    # A worker's pane sets them, and only the human releases a card.
    +    for name in AGENT_NAMES:
    +        monkeypatch.delenv(name, raising=False)
         monkeypatch.setattr("shutil.which", which_stub(False))
         lean = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
         lean.mkdir()
    @@ -86,6 +90,11 @@ def say(root, capsys):
         return run
     
     
    +def waits_for(blocker):
    +    """The note behind the title of a card with this one dependency."""
    +    return WORDS["waits"]["note"].format(blockers=blocker, settled=0, total=1)
    +
    +
     def git(tasks="[b-1, b-9]", **files):
         text = f"---\ntasks: {tasks}\n---\n"
         plan = {f"plan/shop:{PLAN_FILE}": "clean", f"main:{SPEC}": text}
    @@ -283,7 +292,7 @@ def test_a_refused_move_names_what_is_missing_and_moves_nothing(todo, say):
         before = say("sync") and todo.read_text(encoding="utf-8")
         lack = WORDS["missing"]
         for argv, error in (
    -        (("b-2", "ready"), f"not_yet: {lack['done_when']}, {lack['depends'].format(ids=B_1)}"),
    +        (("b-2", "ready"), f"not_yet: {lack['done_when']}"),
             (("b-1", "acceptance"), f"not_yet: {lack['run']}"),
             (("ent-4", "done"), "decision: ent-4 is the human's to move"),
             (("b-9", "done"), "unknown_task: b-9"),
    @@ -313,19 +322,34 @@ def test_a_command_takes_the_send_back_line_away(root, todo, say):
         assert line not in todo.read_text(encoding="utf-8")
     
     
    -def test_a_blocker_a_command_finishes_leaves_the_reason_of_the_same_pass(todo, say):
    -    done_when = f"\t- {WORDS['todo']['done_when']} it runs\n"
    -    waits = f"- [ ] Next  [id:: b-2]  [dependsOn:: b-1]\n{done_when}"
    -    todo.write_text(f"- [ ] First  [id:: b-1]\n{waits}", encoding="utf-8")
    +def test_a_whole_chain_is_released_at_once_and_says_what_it_waits_for(todo, say):
    +    done_when = f"\t- {DONE_WHEN} it runs\n"
    +    last = f"- [>] Last  [id:: b-3]  [dependsOn:: b-2]\n{done_when}"
    +    todo.write_text(
    +        f"- [>] First  [id:: b-1]\n{done_when}"
    +        f"- [ ] Next  [id:: b-2]  [dependsOn:: b-1]\n{done_when}{last}",
    +        encoding="utf-8",
    +    )
         say("sync")
    -    text = todo.read_text(encoding="utf-8")
    -    todo.write_text(text.replace("- [ ] Next", "- [>] Next"), encoding="utf-8")
    -    assert say("move", "b-1", "done", "--reason", "x")["ok"] is True
    -    lack = WORDS["missing"]["depends"].format(ids=f"b-1 ({title(OPEN)})")
    -    line = WORDS["line"]["back"].format(column=title(OPEN), missing=lack)
    -    assert cards(todo)["b-2"].mark == OPEN and line in todo.read_text(encoding="utf-8")
         assert say("move", "b-2", "ready", "--reason", "x")["ok"] is True
    -    assert line not in todo.read_text(encoding="utf-8")
    +    assert say("sync")["moved"] == [] and {c.mark for c in cards(todo).values()} == {READY}
    +    text = todo.read_text(encoding="utf-8")
    +    for name, other in (("Next", "b-1"), ("Last", "b-2")):
    +        assert f"- [>] {name} {waits_for(f'{other} ({title(READY)})')} #lh" in text
    +
    +
    +@pytest.mark.parametrize("name", AGENT_NAMES)
    +def test_only_the_human_releases_a_card(monkeypatch, todo, say, name):
    +    say("sync")
    +    monkeypatch.setenv(name, "orchestrator")
    +    before = todo.read_text(encoding="utf-8")
    +    for column in ("ready", title(READY)):
    +        refused = say("move", "b-1", column, "--reason", "x")
    +        assert (refused["ok"], refused["error"].partition(":")[0]) == (False, "human_only")
    +    assert todo.read_text(encoding="utf-8") == before
    +    assert say("move", "b-1", "working", "--reason", "x")["ok"] is True, "the rest stays allowed"
    +    monkeypatch.delenv(name)
    +    assert say("move", "b-1", "ready", "--reason", "x")["ok"] is True
     
     
     def test_a_card_that_went_to_the_archive_meanwhile_holds_nobody_back(
    @@ -348,6 +372,7 @@ def test_a_card_that_went_to_the_archive_meanwhile_holds_nobody_back(
         assert answer is not None and answer["moved"] == [
             {"id": "b-2", "from": title(OPEN), "to": title(READY)}
         ]
    +    assert WORDS["waits"]["missing"] not in todo.read_text(encoding="utf-8")
     
     
     def test_show_names_the_run_and_writes_nothing(monkeypatch, root, todo, say):
    @@ -407,8 +432,7 @@ def test_an_id_with_text_behind_it_is_told_and_left_alone(root, todo, say, tail)
         for argv in (("show", "b-1"), ("move", "b-1", "done", "--reason", "x")):
             refused = say(*argv)
             assert (refused["ok"], refused["error"]) == (False, reason)
    -    lack = say("move", "b-2", "ready", "--reason", "x")["error"]
    -    assert WORDS["missing"]["depends"].format(ids=B_1) in lack
    +    assert f"- [ ] After it {waits_for(B_1)} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
         assert line in todo.read_text(encoding="utf-8")
     
     

`tests/test_board_columns.py`:

    diff --git a/tests/test_board_columns.py b/tests/test_board_columns.py
    index 12f3ce8..aa14877 100644
    --- a/tests/test_board_columns.py
    +++ b/tests/test_board_columns.py
    @@ -1,7 +1,5 @@
     """What a column asks, how a card follows its run, and what a move by hand meets."""
     
    -import json
    -
     import pytest
     
     from lean_herdr.board.columns import (
    @@ -158,60 +156,46 @@ def test_without_origin_main_the_merge_is_enough_and_the_human_moves():
         assert board.settle(merged) == [("b-1", ACCEPTANCE, DONE, HAND)]
     
     
    -def test_ready_asks_for_done_when_and_every_dependency():
    -    fields = "  [dependsOn:: a-1, a-2, a-9]"
    -    others = card(DONE, "a-1") + card(OPEN, "a-2")
    -    board = Board(others + card(OPEN, "b-1", fields=fields))
    +def waits_for(task, mark):
    +    """What stands behind the title of a card about this dependency."""
    +    return WORDS["waits"]["blocker"].format(id=task, column=title(mark))
    +
    +
    +def test_ready_asks_for_done_when_and_for_no_dependency():
    +    board = Board(card(OPEN, "a-2") + card(OPEN, "b-1", fields="  [dependsOn:: a-2, a-9]"))
         board.settle()
         board.drag(READY)
         board.settle()
    -    asked = WORDS["missing"]
    -    lack = f"{asked['done_when']}, {asked['depends'].format(ids=f'a-2 ({title(OPEN)})')}"
    +    lack = WORDS["missing"]["done_when"]
         assert board.mark() == OPEN and back(OPEN, lack) in board.text
    -    board.drag(DONE, "a-2")
    -    board.settle()
    -    assert back(OPEN, asked["done_when"]) in board.text, "only what is still missing"
         board.text += f"\t- {WORDS['todo']['done_when']} it runs\n"
         board.settle()
         assert back(OPEN, "").rstrip() not in board.text
         board.drag(READY)
         assert board.settle() == [("b-1", OPEN, READY, HAND)]
    +    assert board.settle() == [] and board.mark() == READY
    +    assert waits_for("a-2", OPEN) in board.text, "what it waits for still stands on it"
     
     
    -def test_the_reason_stays_when_the_blocker_is_done_in_the_same_pass():
    -    """Gone at once, it would leave a card that jumped back without a word."""
    +@pytest.mark.parametrize("kept", [READY, [READY, "x"]])
    +def test_a_card_an_older_version_sent_back_for_a_dependency_says_it_no_longer(kept):
         done_when = f"{WORDS['todo']['done_when']} it runs"
    -    waits = card(OPEN, "b-1", done_when, fields="  [dependsOn:: a-1]")
    -    board = Board(waits + card(PREPUSH, "a-1"))
    -    board.settle({"a-1": run(PREPUSH)})
    -    board.drag(READY)
    -    board.settle({"a-1": run(DONE)})
    -    lack = WORDS["missing"]["depends"].format(ids=f"a-1 ({title(PREPUSH)})")
    -    assert (board.mark(), board.mark("a-1")) == (OPEN, DONE)
    -    assert back(OPEN, lack) in board.text
    -    board.memory = json.loads(json.dumps(board.memory))
    -    board.settle({"a-1": run(DONE)})
    -    assert back(OPEN, lack) in board.text, "until the card moves again"
    -    board.drag(READY)
    -    assert board.settle({"a-1": run(DONE)}) == [("b-1", OPEN, READY, HAND)]
    -    assert back(OPEN, lack) not in board.text
    +    told = WORDS["line"]["back"].format(column=title(OPEN), missing="x")
    +    board = Board(card(OPEN, "a-1") + card(OPEN, "b-1", told, done_when))
    +    board.memory = {"b-1": {"mark": OPEN, "run": None, "lines": [told], "back": kept}}
    +    assert board.settle() == []
    +    assert told not in board.text and board.memory["b-1"]["back"] is None
     
     
     def test_a_dependency_on_an_open_subtask_still_waits():
         """A subtask is no card, but its id is in the todo: not settled before its box is ticked."""
         parent = "- [ ] Parent #lh  [id:: a-1]\n\t- [ ] part  [id:: a-2]\n"
    -    done_when = f"{WORDS['todo']['done_when']} it runs"
    -    board = Board(parent + card(OPEN, "b-1", done_when, fields="  [dependsOn:: a-2]"))
    -    board.settle()
    -    board.drag(READY)
    +    board = Board(parent + card(OPEN, "b-1", fields="  [dependsOn:: a-2]"))
         board.settle()
    -    lack = WORDS["missing"]["depends"].format(ids=f"a-2 ({title(OPEN)})")
    -    assert board.mark() == OPEN and back(OPEN, lack) in board.text
    +    assert waits_for("a-2", OPEN) in board.text
         board.text = board.text.replace("[ ] part", "[x] part")
         board.settle()
    -    assert back(OPEN, lack) not in board.text
    -    board.drag(READY)
    -    assert board.settle() == [("b-1", OPEN, READY, HAND)]
    +    assert waits_for("a-2", OPEN) not in board.text
     
     
     @pytest.mark.parametrize(

### Step 2 — implementation

After this step the same command passes, and the whole suite as well: 3741 passed when
this plan was written.

`README.md`:

    diff --git a/README.md b/README.md
    index 9ba3297..69ab8b8 100644
    --- a/README.md
    +++ b/README.md
    @@ -563,13 +563,17 @@ out, the branch tag too.
     | Column | Mark | Asks for | Moved by |
     |---|---|---|---|
     | `open` | `[ ]` | nothing | you |
    -| `ready` | `[>]` | a done-when line below the task, no open `dependsOn` | you |
    +| `ready` | `[>]` | a done-when line below the task | you alone: it releases the task |
     | `working` | `[/]` | nothing | lean-herdr, or you without a run |
     | `prepush` | `[p]` | `plan next` answers `merge` | lean-herdr |
     | `acceptance` | `[a]` | the run's target carries the plan, `origin/main` does not | lean-herdr |
     | `done` | `[x]` | `origin/main` carries the plan; without a run nothing | lean-herdr, or you without a run |
     | `dropped` | `[-]` | a line with the reason below the task | you |
     
    +`ready` is your release. It does not ask for the dependencies, so you can release a whole chain at once;
    +what a task still waits for stands behind its title. `board move <id> ready` is yours as well: an agent
    +gets `human_only`.
    +
     `lean_herdr/templates/notes/de.toml` holds the German words of all this: the titles of the columns,
     which `board move` takes as well (`[columns]`), and how the done-when line and the line with the
     reason start (`[todo]`).
    @@ -584,8 +588,7 @@ yourself.
     A pass runs after each write into the order log, with `plan next`, `dispatch close` and `workspace
     up`, and when a wait ends with `agent_gone`. A card you moved stays if its column asks for nothing
     more. Otherwise it comes back, and a line below it says what is missing. The line goes once nothing is
    -missing any more; if that happened in the pass that sent the card back, it stays until the card's next
    -move. Behind the title of a task that
    +missing any more. Behind the title of a task that
     waits for others stands which ones, each with its column, and how many of all are done (`[waits]` in
     `de.toml`): the first five in the order of `dependsOn`, the rest as a number. The pass keeps it current and takes it away with
     the last open one; a task on `done` or `dropped` has none, and one with a doubled id keeps its line as it
    @@ -633,10 +636,10 @@ of the todo. `--archive` adds `archived`, the id, title and date of the tasks in
     goes with no other option.
     Beside the warnings of a pass it tells of tasks that wait for each other (`dependency_cycle`, one shortest
     cycle per group) and of a dependency on an id no note of the vault has (`unknown_dependency`). Such a
    -dependency is open: it stands in `waits_for`, and `ready` refuses the task. While an archive cannot be
    +dependency is open: it stands in `waits_for`. While an archive cannot be
     read it counts as done, because it may stand there. While the todo of another project cannot be read,
     a dependency the own todo lacks counts as open, because it may stand open there, unless the project's own
    -archive has its id: `ready` refuses the task and says so, and a task that is further along stays where it is.
    +archive has its id.
     
     An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
     archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the

`lean_herdr/board/board.py`:

    diff --git a/lean_herdr/board/board.py b/lean_herdr/board/board.py
    index ddebab7..29dc2d2 100644
    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -26,6 +26,7 @@ from lean_herdr.board.columns import (
         DECISION,
         DROPPED,
         OPEN,
    +    READY,
         Change,
         Run,
         entry_of,
    @@ -46,6 +47,7 @@ from lean_herdr.board.texts import clean, texts
     from lean_herdr.board.todo import Todo, TodoError, tag_names
     from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
     from lean_herdr.orders.orderlog import OrderLogError, state_dir
    +from lean_herdr.plan.adopt import for_an_agent
     from lean_herdr.plan.landcfg import land_settings
     from lean_herdr.plan.target import tagged
     from lean_herdr.settings import SettingsError, project_settings
    @@ -236,7 +238,6 @@ def update_todo(
                     state.todo,
                     state.memory,
                     state.runs.by_task,
    -                state.changes,
                     unknown=unread,
                     doubled=state.doubled,
                     half_moved=half_moved,
    @@ -312,6 +313,9 @@ def move_card(task_id: str, column: str, reason: str) -> Act:
                 return {"ok": False, "error": no_column(column)}
             if task_id.startswith(DECISION):
                 return {"ok": False, "error": f"decision: {task_id} is the human's to move"}
    +        if mark == READY and for_an_agent():
    +            why = f"only the human releases a card: {task_id} is theirs to drag there"
    +            return {"ok": False, "error": f"human_only: {why}"}
             card = state.todo.cards.get(task_id)
             if card is None and (why := _refusal(state.todo, task_id)):
                 return {"ok": False, "error": why}
    @@ -321,7 +325,7 @@ def move_card(task_id: str, column: str, reason: str) -> Act:
             if task_id in state.doubled:
                 return {"ok": False, "error": _double(state, task_id)}
             run = state.runs.by_task.get(task_id)
    -        lack = None if mark == DROPPED else missing(card, mark, state.todo.cards, run)
    +        lack = None if mark == DROPPED else missing(card, mark, run)
             if lack is not None:
                 return {
                     "ok": False,

`lean_herdr/board/columns.py`:

    diff --git a/lean_herdr/board/columns.py b/lean_herdr/board/columns.py
    index 225ab04..c3a4c9f 100644
    --- a/lean_herdr/board/columns.py
    +++ b/lean_herdr/board/columns.py
    @@ -5,11 +5,11 @@ Pure: a todo, the memory of the last pass and the runs in, the changes out. No f
     
     from __future__ import annotations
     
    -from collections.abc import Collection, Iterable, Mapping, Sequence
    +from collections.abc import Collection, Mapping, Sequence
     from dataclasses import dataclass
     from typing import Any
     
    -from lean_herdr.board.blockers import blocker_list, note
    +from lean_herdr.board.blockers import note
     from lean_herdr.board.texts import texts
     from lean_herdr.board.todo import TAG, Card, Cards, Todo
     
    @@ -95,19 +95,17 @@ def _blockers(card: Card, cards: Cards) -> list[tuple[str, str]]:
         return [(d, column(d)) for d in waiting(card, cards)]
     
     
    -def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
    +def missing(card: Card, mark: str, run: Run | None) -> str | None:
         """What the column behind `mark` still asks of this card -- None when it may stand there.
     
    -    A task without a run may go to `working` and `done` by hand.
    +    `ready` does not ask for the dependencies: the human releases a whole chain at once. A task
    +    without a run may go to `working` and `done` by hand.
         """
         words = texts()["missing"]
         if mark not in COLUMNS.values():
             return words["mark"]
         if mark == READY:
    -        open_ones = _blockers(card, cards)
    -        lacks = [] if card.done_when else [words["done_when"]]
    -        lacks += [words["depends"].format(ids=blocker_list(open_ones))] if open_ones else []
    -        return ", ".join(lacks) or None
    +        return None if card.done_when else words["done_when"]
         if mark == DROPPED:
             return None if card.dropped else words["dropped"]
         if run is None:
    @@ -157,9 +155,6 @@ def move(todo: Todo, task_id: str, mark: str, *, today: str) -> None:
     def entry_of(mark: str | None) -> dict[str, Any]:
         """What the memory keeps of a card: its column, its run's last state, the lines we wrote
         below it, and the column it was sent back from. No column: nobody has judged it yet.
    -
    -    `back` is a list of that column and the reason once the reason was settled in the very pass that
    -    sent the card back: the line then stays until the card moves again.
         """
         return {"mark": mark, "run": None, "lines": [], "back": None}
     
    @@ -169,7 +164,7 @@ def _by_hand(
     ) -> list[Change]:
         """Rule 1: somebody moved the card. It stays, or it comes back with the reason."""
         trigger, before = texts()["trigger"], entry["mark"]
    -    lack = missing(card, card.mark, todo.cards, run)
    +    lack = missing(card, card.mark, run)
         moved = Change(card.id, before, card.mark, trigger["hand"], "")
         if lack is None:
             entry.update(mark=card.mark, back=None)
    @@ -209,18 +204,8 @@ def _retell(
             memory.setdefault(task_id, entry_of(None))["lines"] = lines
     
     
    -def _lines(
    -    todo: Todo,
    -    card: Card,
    -    entry: dict[str, Any],
    -    run: Run | None,
    -    others: Sequence[str],
    -    sent_for: str | None,
    -) -> list[str]:
    -    """What we have to say below the card, at most these four lines (spec 5.3).
    -
    -    `sent_for`: why this very pass sent the card back, None when it did not.
    -    """
    +def _lines(card: Card, entry: dict[str, Any], run: Run | None, others: Sequence[str]) -> list[str]:
    +    """What we have to say below the card, at most these four lines (spec 5.3)."""
         words, lines = texts()["line"], []
         # One line of trouble for both kinds of it.
         troubles = [] if run is None or run.trouble is None else [run.trouble]
    @@ -232,19 +217,13 @@ def _lines(
                 lines.append(words["question"].format(text=run.question))
         if troubles:
             lines.append(words["trouble"].format(text="; ".join(troubles)))
    -    if entry["back"] is None:
    -        return lines
    -    if isinstance(entry["back"], str):
    -        lack = missing(card, entry["back"], todo.cards, run)
    -        if lack is None and sent_for:
    -            entry["back"] = [entry["back"], sent_for]
    -        elif lack is None:
    -            entry["back"] = None
    +    # A list is from a version that sent cards back for a dependency. No column asks for one now.
    +    back = entry["back"] if isinstance(entry["back"], str) else None
    +    lack = None if back is None else missing(card, back, run)
    +    if lack is None:
    +        entry["back"] = None
         else:
    -        lack = None
    -    if entry["back"] is not None:
    -        why = lack or entry["back"][1]
    -        lines.append(words["back"].format(column=title(entry["mark"]), missing=why))
    +        lines.append(words["back"].format(column=title(entry["mark"]), missing=lack))
         return lines
     
     
    @@ -304,7 +283,7 @@ def settle(
                 continue
             entry = memory.setdefault(task_id, entry_of(None))
             changes += _moves(todo, todo.cards[task_id], entry, runs.get(task_id), today=today)
    -    tell(todo, memory, runs, changes, unknown=unknown, doubled=doubled, half_moved=half_moved)
    +    tell(todo, memory, runs, unknown=unknown, doubled=doubled, half_moved=half_moved)
         return changes
     
     
    @@ -312,7 +291,6 @@ def tell(
         todo: Todo,
         memory: dict[str, dict[str, Any]],
         runs: Mapping[str, Run],
    -    changes: Iterable[Change],
         *,
         unknown: Collection[str] = (),
         doubled: Mapping[str, Sequence[str]] | None = None,
    @@ -320,11 +298,9 @@ def tell(
     ) -> None:
         """Bring what lean-herdr says on and below every card up to date. Moves nothing.
     
    -    The arguments are those of `settle`, which ends with this, and the `changes` of this pass. A
    -    command that moves a card afterwards calls it again.
    +    The arguments are those of `settle`, which ends with this. A command that moves a card
    +    afterwards calls it again.
         """
    -    # Of a card still marked as sent back, the last change is the one that sent it.
    -    sent = {change.task: change.reason for change in changes}
         for task_id in list(todo.cards):
             if task_id in half_moved:
                 continue
    @@ -336,7 +312,7 @@ def tell(
                 run = None if decision else runs.get(task_id)
                 entry = memory.setdefault(task_id, entry_of(None))
                 card = todo.cards[task_id]
    -            lines = _lines(todo, card, entry, run, others, sent.get(task_id))
    +            lines = _lines(card, entry, run, others)
                 todo.put_lines(task_id, entry["lines"], lines)
                 entry["lines"] = lines
                 if decision and not lines:

`lean_herdr/templates/notes/de.toml`:

    diff --git a/lean_herdr/templates/notes/de.toml b/lean_herdr/templates/notes/de.toml
    index dcb34b8..4c53de7 100644
    --- a/lean_herdr/templates/notes/de.toml
    +++ b/lean_herdr/templates/notes/de.toml
    @@ -43,7 +43,7 @@ failed = "Auftrag fehlgeschlagen: {text}"
     escalate = "Eskalation: {reason}"
     double = "ID doppelt, auch in {notes}"
     
    -# What a card waits for: behind its title, and as `{ids}` in the refusal of a move below.
    +# What a card waits for, behind its title.
     # A note is found again by this form: after a change the old ones stay on the cards.
     [waits]
     note = "(Wartet auf: {blockers}, {settled} von {total} gelöst)"
    @@ -56,7 +56,6 @@ unclear = "ungeklärt, eine andere Todo ist nicht lesbar"
     [missing]
     mark = "unbekanntes Zeichen"
     done_when = "„Fertig, wenn“ fehlt"
    -depends = "nicht erledigt: {ids}"
     dropped = "eine Unterzeile „Verworfen:“ mit dem Grund fehlt"
     run = "kein Lauf für diese Aufgabe"
     prepush = "Lauf `{run}` ist nicht bereit zum Merge ({phase})"

@call verify(README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/templates/notes/de.toml)
@call gate(lean_herdr/board/board.py lean_herdr/board/columns.py tests/test_blockers.py tests/test_board.py tests/test_board_columns.py)
@call commit("README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/templates/notes/de.toml tests/test_blockers.py tests/test_board.py tests/test_board_columns.py", "feat(board): let ready ask for the done-when line alone")
@phase-end

@phase "task-2"
@call route(implement, core, "README.md lean_herdr/board/runs.py lean_herdr/orders/ordercmd.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/plan/adopt.py lean_herdr/plan/planrun.py tests/test_take_order.py")
## Task 2: the order log keeps the cards a run takes (spec 3.3)

**Interfaces — Produces:**

- `lean_herdr.orders.orders`: the step `TAKE = "take"`, `TakenCard(id, title, text)`, and `Order.cards`.
- `lean_herdr.board.runs.Runs.tasks`: the taken cards first, then those the spec names, each once.

A `take` order is one `created` event: `plan` is the slug, `step` is `take`, and it holds `target`, `cards`
(`[{"id", "title", "text"}]`) and `spec` if there is one. Task 4 writes it; the tests here write it by hand.

Decisions:

- It is an order of the run and not a store of its own: the log already says which run a card belongs to, which
  target holds, and what counts when something is canceled. `TAKE` stands beside `LAND` and `RELEASE` and not in
  `PLAN_STEPS`, so `dispatch order` cannot write it.
- It stays open until the run has begun. Until then `dispatch cancel` gives the cards back, and `counted` drops
  the order like every other one canceled before its start. It ends with the first order written after one of
  the run's orders was begun: before that the human can still take all of it back.
- `plan next` does not wait for it, and `plan adopt` does not count it as an order that stands in the way: the
  human may approve a plan for cards that were taken.
- Its addressee is `orch`. An orchestrator that is gone is no trouble of the run, as with a landing.
- The target it records holds for the run: `target.py` reads it from the run's first order that counts, and that
  file stays as it is.
- A `cards` field nobody can read counts as no cards. The log is hash-chained, so this only meets another version.

### Step 1 — tests

After this step `uv run pytest -q tests/test_take_order.py` fails.

`tests/test_take_order.py`:

    diff --git a/tests/test_take_order.py b/tests/test_take_order.py
    new file mode 100644
    index 0000000..8926aef
    --- /dev/null
    +++ b/tests/test_take_order.py
    @@ -0,0 +1,107 @@
    +"""The order that takes a run's cards: what it means to the run, the board, and the other orders."""
    +
    +import pytest
    +
    +from lean_herdr.board.columns import WORKING
    +from lean_herdr.board.overview import view_of
    +from lean_herdr.board.runs import read_runs
    +from lean_herdr.orders.ordercmd import cancel_order
    +from lean_herdr.orders.orderlog import append, read_events
    +from lean_herdr.orders.orders import TAKE, TakenCard, fold
    +from lean_herdr.orders.report import order_text
    +from lean_herdr.plan.adopt import adopt
    +from lean_herdr.plan.plancmd import next_result
    +from lean_herdr.plan.target import for_worktree, plan_orders
    +from tests.gitrepo import SPEC
    +from tests.test_target import world  # noqa: F401 -- a fixture
    +
    +TAKEN = TakenCard("b-2", "Two", "- mine\n  - deeper")
    +
    +
    +def take(world, task_id="o-0", cards=(TAKEN,), **more):  # noqa: F811
    +    """The order as `board take` writes it."""
    +    rows = [{"id": card.id, "title": card.title, "text": card.text} for card in cards]
    +    given = {"to_agent": "orch", "description": "take", "plan": "shop", "step": TAKE}
    +    created = {**given, "target": "dev", "cards": rows, **more}
    +    append(task_id, "created", "orch", created, orders=world.log)
    +    return task_id
    +
    +
    +def state(world, task_id="o-0"):  # noqa: F811
    +    return fold(read_events(task_id, orders=world.log)).state
    +
    +
    +def step(world):  # noqa: F811
    +    return next_result(world.root, "shop", {}, orders_dir=world.log, runner=world.repo)
    +
    +
    +def test_it_keeps_the_cards_and_shows_their_text(world):  # noqa: F811
    +    order = fold(read_events(take(world), orders=world.log))
    +    assert order.cards == (TAKEN,)
    +    text = order_text(order, orders_dir=world.log, cwd=world.root)
    +    assert "b-2: Two\n- mine\n  - deeper\n" in text
    +
    +
    +@pytest.mark.parametrize("cards", [None, "b-2", ["b-2"], [{"title": "x"}]])
    +def test_cards_nobody_can_read_are_none(world, cards):  # noqa: F811
    +    append("o-0", "created", "orch", {"step": TAKE, "cards": cards}, orders=world.log)
    +    assert fold(read_events("o-0", orders=world.log)).cards == ()
    +
    +
    +def test_the_run_begins_with_its_plan_and_its_cards_are_at_work(world):  # noqa: F811
    +    take(world)
    +    assert step(world) == {"ok": True, "target": "dev", "step": "plan", "work": "plan", "round": 1}
    +    runs = world.runs()
    +    run = runs.by_task["b-2"]
    +    assert (run.slug, run.target, run.trouble) == ("shop", WORKING, None)
    +    assert list(runs.by_task) == ["b-2"] and runs.no_tasks == {}, "no spec is named yet"
    +
    +
    +def test_an_orchestrator_that_is_gone_is_no_trouble_of_the_run(world):  # noqa: F811
    +    view = view_of(take(world), orders_dir=world.log, agents=frozenset())
    +    assert view.row["agent_alive"] is False
    +    runs = read_runs([view], {}, root=world.root, runner=world.repo)
    +    assert runs.by_task["b-2"].trouble is None
    +
    +
    +def test_the_cards_of_the_spec_join_the_ones_it_took(world):  # noqa: F811
    +    take(world)
    +    world.order()
    +    assert world.runs().tasks == {"shop": ("b-2", "b-1")}
    +
    +
    +def test_the_target_it_recorded_holds_for_the_run(world):  # noqa: F811
    +    world.repo.git("branch", "feat/big")
    +    take(world, target="feat/big")
    +    assert for_worktree(world.root, "plan/shop", None, runner=world.repo) == ("feat/big",) * 2
    +    assert world.order()["target"] == "feat/big"
    +
    +
    +def test_it_ends_once_the_run_has_begun(world):  # noqa: F811
    +    take(world)
    +    first = world.order()["task_id"]
    +    assert state(world) == "created", "nobody has begun the first order yet"
    +    append(first, "working", "w", orders=world.log)
    +    world.order("plan-review", spec=None)
    +    assert state(world) == "completed"
    +    refused = cancel_order("o-0", "x", root=world.root, orders_dir=world.log)
    +    assert refused["ok"] is False and "already completed" in refused["error"]
    +
    +
    +def test_canceled_before_the_run_began_it_gives_the_cards_back(world):  # noqa: F811
    +    take(world)
    +    first = world.order()["task_id"]
    +    for task_id in (first, "o-0"):
    +        assert cancel_order(task_id, "x", root=world.root, orders_dir=world.log)["ok"] is True
    +    runs = world.runs()
    +    assert runs.by_task == runs.tasks == {}
    +
    +
    +def test_the_human_may_approve_a_plan_for_cards_that_were_taken(world):  # noqa: F811
    +    take(world)
    +    orders = plan_orders("shop", orders_dir=world.log)
    +    answer = adopt(world.root, "shop", SPEC, {}, orders, orders_dir=world.log, runner=world.repo)
    +    assert answer["ok"] is True, answer
    +    assert step(world)["step"] == "implement"
    +    world.order("implement", spec=None, plan_task="1")
    +    assert state(world) == "completed", "the approval began the run"

### Step 2 — implementation

After this step the same command passes, and the whole suite as well: 3753 passed when
this plan was written.

`README.md`:

    diff --git a/README.md b/README.md
    index 69ab8b8..8578a78 100644
    --- a/README.md
    +++ b/README.md
    @@ -538,7 +538,7 @@ add` refuses. A repository without a table has
     no board, and that is no error. A run names its tasks in the frontmatter of its spec:
     `tasks: [b-12, e-5]`. When it names none, or one the todo does not have, the answers about
     that run say so (`no_tasks`, `unknown_task`): a write to one of its orders, `plan next` and `dispatch
    -close`. A run that cannot be read is `run_unknown`: its cards keep their column and the lines below
    +close`. The tasks `board take` recorded for a run belong to it as well. A run that cannot be read is `run_unknown`: its cards keep their column and the lines below
     them until it can be read, and `board show` and `board move` refuse such a task. That includes every
     run a pass did not get to: it waits at most four seconds for git and lean-md, all runs together. An
     order whose log is damaged is left out, and every pass says so (`order_damaged`).

`lean_herdr/board/runs.py`:

    diff --git a/lean_herdr/board/runs.py b/lean_herdr/board/runs.py
    index 6f4bd36..4416a99 100644
    --- a/lean_herdr/board/runs.py
    +++ b/lean_herdr/board/runs.py
    @@ -1,7 +1,8 @@
     """The plan runs behind the cards: which tasks a run works on, and which column fits it.
     
    -A run names its tasks in the frontmatter of its spec, read from its target or from `work`. Its
    -state is what `plan next` answers, plus whether `origin/<main>` carries the plan. No network.
    +A run names its tasks in the frontmatter of its spec, read from its target or from `work`, and in
    +the order that took its cards. Its state is what `plan next` answers, plus whether `origin/<main>`
    +carries the plan. No network.
     """
     
     from __future__ import annotations
    @@ -16,7 +17,7 @@ from typing import Any
     from lean_herdr.board.columns import ACCEPTANCE, DONE, PREPUSH, WORKING, Run
     from lean_herdr.board.overview import OrderView
     from lean_herdr.board.texts import clean, texts
    -from lean_herdr.orders.orders import LAND, PLAN_SLUG_RE, counted
    +from lean_herdr.orders.orders import LAND, PLAN_SLUG_RE, TAKE, counted
     from lean_herdr.plan.landcfg import land_settings
     from lean_herdr.plan.plan import plan_path, run_git, show, spec_tasks
     from lean_herdr.plan.plancmd import next_answer
    @@ -37,7 +38,7 @@ class Runs:
         unsure: bool = False
         #: slug -> why its state could not be read.
         unread: dict[str, str] = field(default_factory=dict)
    -    #: slug -> the tasks its spec names, and the warning about a run whose spec names none.
    +    #: slug -> the tasks it took or its spec names, and the warning about a run without any.
         #: Both are news only to whoever asks about that run (spec 4).
         tasks: dict[str, tuple[str, ...]] = field(default_factory=dict)
         no_tasks: dict[str, str] = field(default_factory=dict)
    @@ -126,8 +127,9 @@ def read_run(
             pushed = remote and show(root, remote, plan_path(slug), runner=runner) is not None
             target, phase = (DONE, words["pushed"]) if pushed else (ACCEPTANCE, words["merged"])
             return Run(slug, target, phase, remote=remote is not None, into=answer["target"])
    -    # A landing has no agent that could be gone; `plan land` says itself what went wrong.
    -    views = [view for view in views if view.order.step != LAND]
    +    # Neither a landing nor a take has an agent that could be gone; `plan land` says itself what
    +    # went wrong.
    +    views = [view for view in views if view.order.step not in (LAND, TAKE)]
         question = next((q for q in map(question_of, reversed(views)) if q is not None), None)
         trouble = next((t for v in reversed(views) if v.order.is_open and (t := trouble_of(v))), None)
         if trouble is None and answer.get("escalate"):
    @@ -181,7 +183,9 @@ def read_runs(
                 found.unsure = True
                 found.unread[slug] = f"run_unknown: {slug}: {late}"
                 continue
    -        tasks = spec_tasks(text) if text is not None else ()
    +        taken = [card.id for view in mine for card in view.order.cards]
    +        named = spec_tasks(text) if text is not None else ()
    +        tasks = tuple(dict.fromkeys([*taken, *named]))
             found.tasks[slug] = tasks
             if not tasks:
                 found.no_tasks[slug] = f"no_tasks: {slug}: {_no_tasks(spec, text, target.spec_in)}"

`lean_herdr/orders/ordercmd.py`:

    diff --git a/lean_herdr/orders/ordercmd.py b/lean_herdr/orders/ordercmd.py
    index 23901ee..e9b6ca5 100644
    --- a/lean_herdr/orders/ordercmd.py
    +++ b/lean_herdr/orders/ordercmd.py
    @@ -25,7 +25,7 @@ a differently named pane.
     
     from __future__ import annotations
     
    -from collections.abc import Callable
    +from collections.abc import Callable, Sequence
     from dataclasses import dataclass
     from pathlib import Path
     from typing import Any
    @@ -38,7 +38,15 @@ from lean_herdr.orders.orderlog import (
         read_events,
         state_dir,
     )
    -from lean_herdr.orders.orders import PLAN_SLUG_RE, PLAN_STEPS, PLAN_TASK_RE, fold, is_terminal
    +from lean_herdr.orders.orders import (
    +    PLAN_SLUG_RE,
    +    PLAN_STEPS,
    +    PLAN_TASK_RE,
    +    TAKE,
    +    Order,
    +    fold,
    +    is_terminal,
    +)
     from lean_herdr.settings import ORCHESTRATOR_AGENT, SettingsError
     
     
    @@ -146,6 +154,28 @@ def plan_flag_problem(
         return None
     
     
    +def _end_take(earlier: Sequence[Order], *, orders_dir: str | Path) -> None:
    +    """End the open `take` order of a run that has begun: its cards cannot be given back any more.
    +
    +    `earlier`: the orders the run has. An order nobody began yet may still be canceled, and the
    +    cards with it. Whatever fails here leaves the take open, and the run's next order ends it.
    +    """
    +    began = next((order.id for order in earlier if order.begun and order.step != TAKE), None)
    +    if began is None:
    +        return
    +    for order in earlier:
    +        if order.step != TAKE or not order.is_open:
    +            continue
    +        said = {"message": f"the run began with {began}"}
    +        try:
    +            events = read_events(order.id, orders=orders_dir)
    +            if fold(events).is_open:
    +                actor = ORCHESTRATOR_AGENT
    +                append(order.id, "completed", actor, said, orders=orders_dir, behind=len(events))
    +        except OrderLogError:
    +            continue
    +
    +
     def create_order(
         req: OrderRequest,
         *,
    @@ -200,6 +230,7 @@ def create_order(
                 if value is not None:
                     payload[key] = value
             append(new_id, "created", req.actor, payload, orders=directory)
    +        _end_take(earlier, orders_dir=directory)
         except (OrderLogError, PlanError) as exc:
             return {"ok": False, "error": str(exc)}
         except SettingsError as exc:

`lean_herdr/orders/orders.py`:

    diff --git a/lean_herdr/orders/orders.py b/lean_herdr/orders/orders.py
    index 46f4ff4..c4e30af 100644
    --- a/lean_herdr/orders/orders.py
    +++ b/lean_herdr/orders/orders.py
    @@ -58,6 +58,9 @@ PLAN_STEPS = ("plan", "plan-review", "implement", "review")
     LAND = "land"
     #: And the one `release` writes. It belongs to no plan.
     RELEASE = "release"
    +#: And the one `board take` writes: the cards of a run, before anybody works on it. It stays open
    +#: until the run has begun, so `dispatch cancel` gives the cards back.
    +TAKE = "take"
     
     #: A plan slug. `plan/<slug>` is the branch, and the longest agent name built on it,
     #: `plan-reviewer-plan-<slug>`, has to stay within herdr's 32 characters -- hence the
    @@ -76,6 +79,16 @@ def is_terminal(state: str) -> bool:
         return state in TERMINAL_STATES
     
     
    +@dataclass(frozen=True)
    +class TakenCard:
    +    """A card as it stood when a run took it. What the human writes later is not in here."""
    +
    +    id: str
    +    title: str
    +    #: The lines below the card, without lean-herdr's own.
    +    text: str
    +
    +
     @dataclass(frozen=True)
     class Order:
         """One order, folded out of its events.
    @@ -116,6 +129,8 @@ class Order:
         approved: bool = False
         #: The branch this work is merged into. None: written before the log recorded it.
         target: str | None = None
    +    #: The cards of a `take` order, the one that leads the run first.
    +    cards: tuple[TakenCard, ...] = ()
     
         #: `head` of the first `working` event -- the one that moves the order out of
         #: `created` -- None when that event carried none (or no commit id). `head` and
    @@ -172,6 +187,16 @@ def _commit(value: Any) -> str | None:
         return value if isinstance(value, str) and COMMIT_RE.fullmatch(value) else None
     
     
    +def _cards(value: Any) -> tuple[TakenCard, ...]:
    +    """The cards in a payload, and none for anything `board take` does not write."""
    +    rows = value if isinstance(value, list) else []
    +    return tuple(
    +        TakenCard(str(row["id"]), str(row.get("title", "")), str(row.get("text", "")))
    +        for row in rows
    +        if isinstance(row, dict) and row.get("id")
    +    )
    +
    +
     def _apply(order: Order, event: Event) -> Order:
         if event.kind == ADDENDUM_KIND:
             added = (event.at, event.actor, event.message.strip())
    @@ -197,6 +222,7 @@ def _apply(order: Order, event: Event) -> Order:
                 spec=_text(event.payload.get("spec")),
                 approved=event.payload.get("approved") is True,
                 target=_text(event.payload.get("target")),
    +            cards=_cards(event.payload.get("cards")),
                 state=_STATE_OF["created"],
                 messages=messages,
             )

`lean_herdr/orders/report.py`:

    diff --git a/lean_herdr/orders/report.py b/lean_herdr/orders/report.py
    index 4e90469..9bcae9b 100644
    --- a/lean_herdr/orders/report.py
    +++ b/lean_herdr/orders/report.py
    @@ -183,6 +183,7 @@ def order_text(order: Order, *, orders_dir: str | Path, cwd: Path | None = None)
         lines = [
             f"{order.id}  [{order.state}]  <- {order.from_agent}",
             order.description,
    +        *(f"{card.id}: {card.title}\n{card.text}".rstrip() for card in order.cards),
             *addenda_lines(order),
         ]
         where = place(order, cwd or Path.cwd())

`lean_herdr/plan/adopt.py`:

    diff --git a/lean_herdr/plan/adopt.py b/lean_herdr/plan/adopt.py
    index cb49ff2..6458584 100644
    --- a/lean_herdr/plan/adopt.py
    +++ b/lean_herdr/plan/adopt.py
    @@ -13,7 +13,7 @@ from pathlib import Path
     from typing import Any
     
     from lean_herdr.orders.orderlog import append, new_task_id
    -from lean_herdr.orders.orders import Order, counted
    +from lean_herdr.orders.orders import TAKE, Order, counted
     from lean_herdr.plan.landcfg import land_settings
     from lean_herdr.plan.plan import (
         PlanError,
    @@ -55,7 +55,8 @@ def adopt(
     
         `orders` are this slug's orders. Approvals among them are no obstacle: until a task is
         ordered the human may approve a changed plan again, and the newest approval counts. Neither is
    -    an order that was canceled before its start: `plan next` does not count it either.
    +    an order that was canceled before its start: `plan next` does not count it either. Nor is the
    +    one that took the run's cards.
         Refusals: `plan_merged`, `orders_exist`, `no_branch`, `no_plan`, `no_spec`,
         `check_failed` with the errors of `plan check`, `spec_outside`, `branch_conflict` and
         `no_target_branch` from `target.recorded`, and `git_failed` when git gave no answer or
    @@ -85,7 +86,7 @@ def _adopt(
         for ref in target.merged_in:
             if object_at(root, f"{ref}:{path}", runner=runner) is not None:
                 return _refused("plan_merged", f"{ref} already carries {path}")
    -    ids = [order.id for order in counted(orders) if not order.approved]
    +    ids = [o.id for o in counted(orders) if not o.approved and o.step != TAKE]
         if ids:
             return _refused("orders_exist", f"plan {slug} already has orders", task_ids=ids)
         head = object_at(root, f"refs/heads/{branch}^{{commit}}", runner=runner)

`lean_herdr/plan/planrun.py`:

    diff --git a/lean_herdr/plan/planrun.py b/lean_herdr/plan/planrun.py
    index 7207d8b..a4b330c 100644
    --- a/lean_herdr/plan/planrun.py
    +++ b/lean_herdr/plan/planrun.py
    @@ -9,7 +9,7 @@ from __future__ import annotations
     from collections.abc import Mapping, Sequence
     from typing import Any
     
    -from lean_herdr.orders.orders import LAND, PLAN_TASK_RE, Order, counted, message_from
    +from lean_herdr.orders.orders import LAND, PLAN_TASK_RE, TAKE, Order, counted, message_from
     from lean_herdr.plan.plan import Plan
     from lean_herdr.workers.awaiting import verdict
     
    @@ -184,8 +184,9 @@ def next_step(
         """
         if merged:
             return {"done": True}
    -    # A landing that broke off waits for no worker: `plan land` itself goes on with it.
    -    waiting = [o for o in orders if o.is_open and o.step != LAND]
    +    # A landing that broke off waits for no worker: `plan land` itself goes on with it. Neither
    +    # does a run that has only taken its cards.
    +    waiting = [o for o in orders if o.is_open and o.step not in (LAND, TAKE)]
         if waiting:
             order = waiting[-1]
             answer = {

@call verify(README.md lean_herdr/board/runs.py lean_herdr/orders/ordercmd.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/plan/adopt.py lean_herdr/plan/planrun.py)
@call gate(lean_herdr/board/runs.py lean_herdr/orders/ordercmd.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/plan/adopt.py lean_herdr/plan/planrun.py tests/test_take_order.py)
@call commit("README.md lean_herdr/board/runs.py lean_herdr/orders/ordercmd.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/plan/adopt.py lean_herdr/plan/planrun.py tests/test_take_order.py", "feat(orders): record the cards a run takes")
@phase-end

@phase "task-3"
@call route(implement, core, "README.md lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/runs.py lean_herdr/plan/plan.py lean_herdr/templates/notes/de.toml tests/test_board_next.py")
## Task 3: `board next` names the next card (spec 2.4, 3.1, 3.2, 5 and decision A)

**Interfaces — Produces:**

- `lean_herdr.board.choosing`: `next_card(*, root, runner) -> dict`, `Bundle(cards, target, spec)`, and
  `Desk(paths, views, *, root, home, runner)` with `ready`, `held()`, `bundle(first, others=()) -> Bundle | str`,
  `companions(first)`, `card(id)`, `running()` and `warnings()`. A `str` is the refusal: a code and the card.
- The answer of `board next`: `{"ok", "next", "held"?, "running", "skipped", "warnings"?}`. The README text in the
  diff explains every field and every reason.
- Public now, because two modules need them: `read_note`, `waits_of`, `blocks_of`, `blocks_all_of`, `chain`,
  `way_round` in `board/listing.py`, `Budget` in `board/runs.py`, `no_card` and `doubled_id` in `board/board.py`,
  `column_of` in `board/columns.py`. `board/listing.py` answers as before.
- `lean_herdr.plan.plan.spec_status(text)`, and `[spec].approved` in `de.toml`.

Decisions:

- **Solved for the start** (decision A): the card stands on `acceptance`, does not carry the line for acceptance by
  hand, and its newest run is merged into the target of the card that waits. A card on `acceptance` without such
  a run solves nothing, nor does one the human pulled back. A dependency in the todo of another project is solved
  when it is done: its target is a branch of another repository. `waits_for` and the note behind the title stay as
  they are until done.
- **The missing card** (2.4): the whole chain is searched, so `not_released` names the card the human has to
  release, even when it is three steps away. `waits_for` is the reason when everything before it is under way.
  Circles are looked for among the cards that still wait; one is named even if all of it lies in one run,
  because no plan could order it.
- **The spec of a card**: the one note under `docs/specs/` that names it in `tasks` and has the approved status, on
  the `work` branch or on a branch a released card names, the first of them counting, as `target.resolve` does.
  Specs keep that status after they were carried out. So their cards on `acceptance`, on `done` and in the archive
  are left out, and a card with two approved specs is `spec_unclear`: the human takes the status from the old one.
- **Every other card of a spec has to be able to start as well**, a dropped one too: the spec still asks for it, so
  the human decides (`not_ready`).
- **Companions** (5.2): on `ready`, the same target, no spec of their own, direct neighbour of the first card or in
  one of its areas. `needs` names the other companion one waits for. Whether a card is small is not for
  lean-herdr to tell: `orch` and the human judge it by the text.
- **A begun run goes first** (3.4): while a run `board take` began is not merged, `next` is null and `held` says why.
  It holds nothing up while it waits for the human (a question or a trouble), nor once the human has pulled all its
  cards back to `open` or to `dropped`. Without that a run nobody continues would lock the board for good. Which
  cards may run beside one that waits is section 7 and part 2. Runs started by hand are named in `running` and hold
  nothing up: the human started them beside each other.
- `skipped` names every card on `ready` that cannot start, whatever its rank. One that only comes later is not in it.
- A git that fails or takes too long is an error and never a missing spec. The search has 2 seconds of its own after
  the 4 of the runs, because `board take` holds a lock others wait 7 seconds for.

### Step 1 — tests

After this step `uv run pytest -q tests/test_board_next.py` fails.

`tests/test_board_next.py`:

    diff --git a/tests/test_board_next.py b/tests/test_board_next.py
    new file mode 100644
    index 0000000..5822a33
    --- /dev/null
    +++ b/tests/test_board_next.py
    @@ -0,0 +1,442 @@
    +"""`lean-herdr board next`: which card comes next, what goes along with it, and why not another."""
    +
    +import json
    +
    +import pytest
    +
    +from lean_herdr.board import board as module
    +from lean_herdr.board import memory
    +from lean_herdr.board.board import NO_BOARD, run_board
    +from lean_herdr.board.choosing import Desk, next_card
    +from lean_herdr.board.columns import (
    +    ACCEPTANCE,
    +    DONE,
    +    DROPPED,
    +    OPEN,
    +    PREPUSH,
    +    READY,
    +    WORKING,
    +    title,
    +)
    +from lean_herdr.board.config import board_paths
    +from lean_herdr.board.overview import all_views
    +from lean_herdr.board.texts import texts
    +from lean_herdr.orders.orderlog import append
    +from lean_herdr.orders.orders import TAKE
    +from lean_herdr.plan.plan import PlanError
    +from tests.doubles import Completed, write_vault
    +from tests.gitrepo import SPEC
    +from tests.test_target import world  # noqa: F401 -- a fixture
    +
    +WORDS = texts()
    +DONE_WHEN = f"{WORDS['todo']['done_when']} it runs"
    +BY_HAND = WORDS["todo"]["by_hand"]
    +APPROVED = WORDS["spec"]["approved"]
    +
    +
    +def card(task_id, mark=READY, *below, line="", fields="", after=""):
    +    """A card. `below`: its lines, a done-when line unless the caller says what stands there."""
    +    wait = f"  [dependsOn:: {after}]" if after else ""
    +    rows = "".join(f"\t- {row}\n" for row in below or (DONE_WHEN,))
    +    return f"- [{mark}] Task {task_id}{line}  [id:: {task_id}]{fields}{wait}\n{rows}"
    +
    +
    +def put(world, *cards):  # noqa: F811
    +    (world.vault / "Todo.md").write_text("# Shop\n" + "".join(cards), encoding="utf-8")
    +
    +
    +def spec(world, path="docs/specs/x.md", tasks="[b-1]", status=APPROVED, branch="dev"):  # noqa: F811
    +    world.repo.git("switch", "-q", branch)
    +    world.repo.write(path, f"---\nstatus: {status}\ntasks: {tasks}\n---\n")
    +    world.repo.commit()
    +    world.repo.git("switch", "-q", "main")
    +
    +
    +def take(world, *ids, slug="run", target="dev"):  # noqa: F811
    +    """The order `board take` writes."""
    +    rows = [{"id": i, "title": i, "text": ""} for i in ids]
    +    given = {"to_agent": "orch", "description": "x", "plan": slug, "step": TAKE}
    +    append(
    +        f"t-{slug}", "created", "orch", {**given, "target": target, "cards": rows}, orders=world.log
    +    )
    +
    +
    +def merged(world, target="dev"):  # noqa: F811
    +    """The run `shop` took b-1, and `target` carries its plan."""
    +    take(world, "b-1", slug="shop", target=target)
    +    world.repo.git("branch", "-f", target, "plan/shop")
    +
    +
    +def ask(world):  # noqa: F811
    +    answer = next_card(root=world.root, runner=world.repo)
    +    assert answer["ok"] is True, answer
    +    return answer
    +
    +
    +def reasons(answer):
    +    return {row["id"]: row["reason"] for row in answer["skipped"]}
    +
    +
    +def waits(task_id, *others, code="waits_for"):
    +    named = ", ".join(f"{i} ({title(mark)})" for i, mark in others)
    +    return f"{code}: {task_id} waits for {named}"
    +
    +
    +def test_the_first_ranked_card_that_waits_for_nothing_comes_next(world):  # noqa: F811
    +    put(
    +        world,
    +        card("b-1"),
    +        card("b-2", after="b-1", fields="  [priority:: highest]"),
    +        card("b-3", OPEN, fields="  [priority:: highest]"),
    +        card("b-4"),
    +        card("b-5", READY, DONE_WHEN, "more\n\t\t- deeper", line=" #typ/bug #teil/ui #lh"),
    +    )
    +    before = (world.vault / "Todo.md").read_bytes()
    +    answer = ask(world)
    +    assert answer["next"] == {
    +        "id": "b-1",
    +        "title": "Task b-1",
    +        "text": f"- {DONE_WHEN}",
    +        "section": "Shop",
    +        "type": None,
    +        "priority": "normal",
    +        "priority_effective": "highest",
    +        "areas": [],
    +        "target": "dev",
    +        "spec": None,
    +        "with": [],
    +        "companions": [
    +            {
    +                "id": "b-2",
    +                "title": "Task b-2",
    +                "text": f"- {DONE_WHEN}",
    +                "why": "successor",
    +                "needs": [],
    +            }
    +        ],
    +    }
    +    assert reasons(answer) == {"b-2": waits("b-2", ("b-1", READY))}
    +    assert answer["running"] == [] and "held" not in answer
    +    assert (world.vault / "Todo.md").read_bytes() == before and not world.log.exists()
    +    put(world, card("b-5", READY, DONE_WHEN, "more\n\t\t- deeper", line=" #typ/bug #teil/ui #lh"))
    +    found = ask(world)["next"]
    +    assert found["text"] == f"- {DONE_WHEN}\n- more\n\t- deeper"
    +    assert (found["title"], found["type"], found["areas"]) == ("Task b-5", "bug", ["ui"])
    +
    +
    +def test_what_lean_herdr_wrote_below_a_card_is_not_its_text(world):  # noqa: F811
    +    line = WORDS["line"]["trouble"].format(text="x")
    +    put(world, card("b-1", READY, line, DONE_WHEN))
    +    home = world.log.parent
    +    memory.save(home, {"b-1": {"mark": READY, "run": None, "lines": [line], "back": None}})
    +    assert ask(world)["next"]["text"] == f"- {DONE_WHEN}"
    +
    +
    +@pytest.mark.parametrize(
    +    ("cards", "reason"),
    +    [
    +        (card("ent-1"), "decision: ent-1 is the human's"),
    +        (card("b-1") + card("b-1"), "duplicate_id: b-1: Todo"),
    +        (card("b-1", READY, "mine"), "no_done_when: b-1"),
    +        (card("b-1", line=" #branch/a #branch/b"), "branch_conflict: b-1 names a, b"),
    +        (card("b-1", line=" #branch/gone"), "no_target_branch: b-1 names gone"),
    +        (card("b-1", after="b-1"), "dependency_cycle: b-1 -> b-1"),
    +        (
    +            card("b-1", after="b-2") + card("b-2", OPEN, after="b-1"),
    +            "dependency_cycle: b-1 -> b-2 -> b-1",
    +        ),
    +        (card("b-1", after="b-2") + card("b-2", WORKING), waits("b-1", ("b-2", WORKING))),
    +        (
    +            card("b-1", after="b-2") + card("b-2", DROPPED),
    +            waits("b-1", ("b-2", DROPPED), code="not_released"),
    +        ),
    +        (
    +            card("b-1", after="b-2") + card("b-2", PREPUSH, after="b-3") + card("b-3", OPEN),
    +            waits("b-1", ("b-3", OPEN), code="not_released"),
    +        ),
    +        (
    +            card("b-1", after="b-9"),
    +            f"not_released: b-1 waits for b-9 ({WORDS['waits']['missing']})",
    +        ),
    +    ],
    +)
    +def test_a_released_card_that_cannot_start_says_why(world, cards, reason):  # noqa: F811
    +    put(world, cards)
    +    answer = ask(world)
    +    assert answer["next"] is None and reasons(answer)[answer["skipped"][0]["id"]] == reason
    +
    +
    +@pytest.mark.parametrize(
    +    ("mark", "below", "into", "line", "starts"),
    +    [
    +        (ACCEPTANCE, DONE_WHEN, "dev", "", True),
    +        (ACCEPTANCE, BY_HAND, "dev", "", False),
    +        (ACCEPTANCE, DONE_WHEN, "dev", " #branch/big", False),
    +        (ACCEPTANCE, DONE_WHEN, "big", " #branch/big", True),
    +        (WORKING, DONE_WHEN, "dev", "", False),
    +        (DONE, BY_HAND, "dev", " #branch/big", True),
    +    ],
    +)
    +def test_a_dependency_is_solved_once_it_is_merged_into_the_same_target(
    +    world,  # noqa: F811
    +    mark,
    +    below,
    +    into,
    +    line,
    +    starts,
    +):
    +    world.repo.git("branch", "big")
    +    merged(world, into)
    +    put(world, card("b-1", mark, below), card("b-2", after="b-1", line=line))
    +    answer = ask(world)
    +    if starts:
    +        assert answer["next"]["id"] == "b-2" and answer["skipped"] == []
    +    else:
    +        assert answer["next"] is None and reasons(answer) == {"b-2": waits("b-2", ("b-1", mark))}
    +
    +
    +def test_an_acceptance_no_run_vouches_for_solves_nothing(world):  # noqa: F811
    +    put(world, card("b-1", ACCEPTANCE), card("b-2", after="b-1"))
    +    assert reasons(ask(world)) == {"b-2": waits("b-2", ("b-1", ACCEPTANCE))}
    +
    +
    +def test_the_note_behind_the_title_still_waits_for_done(world):  # noqa: F811
    +    merged(world)
    +    put(world, card("b-1", ACCEPTANCE), card("b-2", after="b-1"))
    +    run_board(root=world.root, runner=world.repo)
    +    text = (world.vault / "Todo.md").read_text(encoding="utf-8")
    +    assert WORDS["waits"]["blocker"].format(id="b-1", column=title(ACCEPTANCE)) in text
    +    assert ask(world)["next"]["id"] == "b-2"
    +
    +
    +# -- with a spec
    +
    +
    +def test_every_card_of_an_approved_spec_runs_together(world):  # noqa: F811
    +    spec(world, tasks="[b-1, b-2, b-3, b-4, b-5, b-9]")
    +    (world.vault / "Archive.md").write_text("- [x] Old  [id:: b-9]\n", encoding="utf-8")
    +    put(
    +        world,
    +        card("b-1", after="b-2"),
    +        card("b-2", fields="  [priority:: high]"),
    +        card("b-3"),
    +        card("b-4"),
    +        card("b-5", DONE),
    +        card("b-6", line=" #teil/ui"),
    +    )
    +    found = ask(world)["next"]
    +    assert (found["id"], found["spec"], found["companions"]) == ("b-2", "docs/specs/x.md", [])
    +    assert [one["id"] for one in found["with"]] == ["b-1", "b-3", "b-4"]
    +
    +
    +@pytest.mark.parametrize(
    +    ("second", "reason"),
    +    [
    +        (card("b-2", OPEN), f"not_ready: b-2 ({title(OPEN)})"),
    +        (card("b-2", DROPPED), f"not_ready: b-2 ({title(DROPPED)})"),
    +        (card("b-2", line=" #branch/big"), "branch_conflict: b-1 names dev, b-2 big"),
    +        (card("b-2", after="b-3"), waits("b-2", ("b-3", OPEN), code="not_released")),
    +        ("", "unknown_task: b-2"),
    +    ],
    +)
    +def test_one_card_of_a_spec_that_cannot_start_holds_all_of_them(world, second, reason):  # noqa: F811
    +    world.repo.git("branch", "big")
    +    spec(world, tasks="[b-1, b-2]")
    +    put(world, card("b-1"), second, card("b-3", OPEN))
    +    answer = ask(world)
    +    assert answer["next"] is None and reasons(answer)["b-1"] == reason
    +
    +
    +def test_a_card_of_the_spec_that_is_merged_does_not_run_again(world):  # noqa: F811
    +    merged(world)
    +    spec(world, tasks="[b-1, b-2]")
    +    put(world, card("b-1", ACCEPTANCE, BY_HAND), card("b-2"))
    +    found = ask(world)["next"]
    +    assert (found["id"], found["spec"], found["with"]) == ("b-2", "docs/specs/x.md", [])
    +
    +
    +def test_a_draft_is_no_spec(world):  # noqa: F811
    +    spec(world, tasks="[b-1, b-2]", status="draft")
    +    put(world, card("b-1"), card("b-2", OPEN))
    +    assert ask(world)["next"]["spec"] is None
    +
    +
    +def test_two_approved_specs_for_one_card_are_the_humans_to_sort_out(world):  # noqa: F811
    +    spec(world)
    +    spec(world, "docs/specs/y.md", "[b-1, b-2]")
    +    put(world, card("b-1"), card("b-2", DONE))
    +    assert reasons(ask(world)) == {"b-1": "spec_unclear: b-1: docs/specs/x.md, docs/specs/y.md"}
    +
    +
    +def test_an_id_within_another_one_names_no_spec(world):  # noqa: F811
    +    spec(world, tasks="[b-14]")
    +    put(world, card("b-1"))
    +    assert ask(world)["next"]["spec"] is None
    +
    +
    +def test_a_spec_on_the_cards_own_branch_is_found(world):  # noqa: F811
    +    world.repo.git("branch", "big", "dev")
    +    spec(world, branch="big")
    +    put(world, card("b-1", line=" #branch/big"))
    +    found = ask(world)["next"]
    +    assert (found["spec"], found["target"]) == ("docs/specs/x.md", "big")
    +
    +
    +def test_one_spec_on_two_branches_is_one_spec(world):  # noqa: F811
    +    spec(world)
    +    world.repo.git("branch", "big", "dev")
    +    put(world, card("b-1", line=" #branch/big"))
    +    assert ask(world)["next"]["spec"] == "docs/specs/x.md"
    +
    +
    +# -- what may go along
    +
    +
    +def test_neighbours_and_cards_of_the_same_area_may_go_along(world):  # noqa: F811
    +    world.repo.git("branch", "big")
    +    spec(world, tasks="[b-9]")
    +    area = " #teil/ui"
    +    put(
    +        world,
    +        card("b-1", line=area, fields="  [priority:: highest]"),
    +        card("b-2", after="b-1"),
    +        card("b-3", line=area),
    +        card("b-4", line=area, after="b-3"),
    +        card("b-5", line=area, after="b-4"),
    +        card("b-6", line=area, after="b-7"),
    +        card("b-7", line=" #teil/log"),
    +        card("b-8", line=f"{area} #branch/big"),
    +        card("b-9", line=area),
    +        card("b-10", OPEN, line=area),
    +        card("b-11", after="b-2"),
    +    )
    +    found = ask(world)["next"]
    +    assert found["id"] == "b-1"
    +    along = {one["id"]: (one["why"], one["needs"]) for one in found["companions"]}
    +    # b-5 needs two others, b-6 and b-11 one that may not go along or is not released for it.
    +    assert along == {
    +        "b-2": ("successor", []),
    +        "b-3": ("area: ui", []),
    +        "b-4": ("area: ui", ["b-3"]),
    +    }
    +
    +
    +def desk(world):  # noqa: F811
    +    paths = board_paths("repo")
    +    assert paths is not None
    +    views = all_views(orders_dir=world.log)
    +    return Desk(paths, views, root=world.root, home=world.log.parent, runner=world.repo)
    +
    +
    +@pytest.mark.parametrize(
    +    ("first", "others", "found"),
    +    [
    +        ("b-1", ["b-2", "b-2", "b-1"], ("b-1", "b-2")),
    +        ("b-2", ["b-1"], ("b-2", "b-1")),
    +        ("b-2", [], waits("b-2", ("b-1", READY))),
    +        ("b-1", ["b-3"], waits("b-3", ("b-2", READY))),
    +        ("b-1", ["b-3", "b-2"], ("b-1", "b-3", "b-2")),
    +        ("b-1", ["b-2", "b-3", "b-4"], "too_many: 3 cards go along, 2 may"),
    +        ("b-1", ["b-4"], "not_a_companion: b-4 is no neighbour of b-1 and in no area of it"),
    +        ("b-1", ["b-5"], f"not_ready: b-5 ({title(OPEN)})"),
    +        ("b-1", ["b-6"], "has_spec: b-6 runs with docs/specs/x.md"),
    +        ("b-6", ["b-1"], "not_in_spec: b-1 is not in docs/specs/x.md"),
    +        ("b-1", ["b-8"], "unknown_task: b-8"),
    +    ],
    +)
    +def test_the_caller_chooses_among_the_cards_that_may_go_along(world, first, others, found):  # noqa: F811
    +    spec(world, tasks="[b-6]")
    +    area = " #teil/ui"
    +    put(
    +        world,
    +        card("b-1", line=area),
    +        card("b-2", after="b-1"),
    +        card("b-3", line=area, after="b-2"),
    +        card("b-4"),
    +        card("b-5", OPEN, line=area),
    +        card("b-6", line=area),
    +    )
    +    bundle = desk(world).bundle(first, others)
    +    assert (bundle if isinstance(bundle, str) else bundle.cards) == found
    +
    +
    +# -- the runs there are
    +
    +
    +def test_a_run_that_took_its_cards_goes_on_first(world):  # noqa: F811
    +    take(world, "b-1")
    +    put(world, card("b-1", WORKING), card("b-2"))
    +    answer = ask(world)
    +    assert answer["next"] is None and answer["held"].startswith("run_open: run: ")
    +    (run,) = answer["running"]
    +    assert (run["slug"], run["tasks"], run["taken"]) == ("run", ["b-1"], True)
    +
    +
    +@pytest.mark.parametrize("mark", [OPEN, DROPPED])
    +def test_a_run_whose_cards_the_human_pulled_back_holds_nobody_up(world, mark):  # noqa: F811
    +    take(world, "b-1")
    +    put(world, card("b-1", mark), card("b-2"))
    +    assert ask(world)["next"]["id"] == "b-2"
    +
    +
    +def test_a_run_that_waits_for_the_human_holds_nobody_up(world):  # noqa: F811
    +    take(world, "b-1")
    +    order = world.order(plan="run", spec=SPEC)["task_id"]
    +    for kind, said in (("working", {}), ("input-required", {"message": "which one?"})):
    +        append(order, kind, "w", said, orders=world.log)
    +    put(world, card("b-1", WORKING), card("b-3"))
    +    answer = ask(world)
    +    assert answer["next"]["id"] == "b-3" and answer["running"][0]["question"] == "which one?"
    +
    +
    +def test_a_run_started_by_hand_is_named_and_holds_nobody_up(world):  # noqa: F811
    +    world.order()
    +    put(world, card("b-1", WORKING), card("b-2"), card("b-3"))
    +    answer = ask(world)
    +    assert answer["next"]["id"] == "b-3" and answer["running"][0]["taken"] is False
    +    assert reasons(answer) == {"b-2": "run_open: b-2: shop"}
    +
    +
    +def test_an_order_nobody_can_read_holds_everything_up(world):  # noqa: F811
    +    take(world, "b-1")
    +    (event,) = (world.log / "t-run" / "events").glob("*.json")
    +    event.write_bytes(event.read_bytes() + b" ")
    +    put(world, card("b-1"))
    +    answer = ask(world)
    +    assert answer["next"] is None and answer["held"] == "order_damaged: t-run"
    +
    +
    +# -- the command
    +
    +
    +def test_the_command_answers_one_line(world, monkeypatch, capsys):  # noqa: F811
    +    monkeypatch.setattr(module, "canonical_root", lambda: world.root)
    +    put(world, card("b-1"))
    +    assert module.main(["next"]) == 0
    +    assert json.loads(capsys.readouterr().out)["next"]["id"] == "b-1"
    +
    +
    +def test_a_git_that_fails_is_an_error_and_no_missing_spec(world, monkeypatch, capsys):  # noqa: F811
    +    def runner(cmd, **kwargs):
    +        if cmd[1] == "grep":
    +            return Completed(returncode=128, stderr="fatal: bad")
    +        return world.repo(cmd, **kwargs)
    +
    +    put(world, card("b-1"))
    +    with pytest.raises(
    +        PlanError, match=r"^git_failed: cannot search docs/specs on dev: fatal: bad$"
    +    ):
    +        next_card(root=world.root, runner=runner)
    +
    +    def broken(**_):
    +        raise PlanError("git_failed: x")
    +
    +    monkeypatch.setattr(module, "canonical_root", lambda: world.root)
    +    monkeypatch.setattr("lean_herdr.board.choosing.next_card", broken)
    +    assert module.main(["next"]) == 0
    +    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": "git_failed: x"}
    +
    +
    +def test_without_a_board_there_is_no_next_card(world, monkeypatch, tmp_path):  # noqa: F811
    +    write_vault(monkeypatch, tmp_path, "")
    +    assert next_card(root=world.root, runner=world.repo) == {"ok": False, "error": NO_BOARD}

### Step 2 — implementation

After this step the same command passes, and the whole suite as well: 3807 passed when
this plan was written.

`README.md`:

    diff --git a/README.md b/README.md
    index 8578a78..ebf1fb1 100644
    --- a/README.md
    +++ b/README.md
    @@ -604,6 +604,7 @@ pass never writes the archive note, `board archive` alone does.
         lean-herdr board list [--column <column>] [--section "<heading>"] [--type <type>]
                               [--priority <priority>] [--ranked]
         lean-herdr board list --archive                     # the finished tasks as well
    +    lean-herdr board next                               # the released task a run takes next
         lean-herdr board show <id>                          # column, run and history
         lean-herdr board move <id> <column> --reason "…"    # refused when something is missing
         lean-herdr board add --section "<heading>" --title "…" --done-when "…" [--prefix <letters>]
    @@ -641,6 +642,33 @@ read it counts as done, because it may stand there. While the todo of another pr
     a dependency the own todo lacks counts as open, because it may stand open there, unless the project's own
     archive has its id.
     
    +`board next` changes nothing either. It goes through the tasks on `ready` in the order of `--ranked`, and
    +`next` is the first one that can start: with its `text` as it stands below it, its `target`, and its
    +`spec` if there is one. That is the one note under `docs/specs/` that names the task in its `tasks` and has
    +the `status` of `[spec].approved` in `de.toml`, on the `work` branch or on one a released task names. All tasks of a spec run
    +together, however many: those `with` the first one. Without a spec `companions` are the tasks that may go
    +along, two at most: on `ready`, with the same target, no spec of their own, and next to the first one in the
    +chain or in one of its areas (`why`). `needs` names the other one a companion waits for.
    +
    +To start, a dependency is solved once it is merged into the task's own target, so on `acceptance`. One with the
    +line `[todo].by_hand` counts on `done` alone. The words behind the title and `waits_for` in `board list` stay
    +until `done` all the same. `skipped` are the tasks on `ready` that cannot start, each with its `reason`:
    +
    +| Reason | Meaning |
    +|---|---|
    +| `waits_for` | what it waits for is released or under way |
    +| `not_released` | something in the chain before it is open, dropped or nowhere to be found |
    +| `dependency_cycle` | the tasks wait for each other |
    +| `not_ready`, `unknown_task` | another task of its spec is not on `ready`, or in no note |
    +| `spec_unclear` | several approved specs name it |
    +| `branch_conflict`, `no_target_branch` | two targets in one run, or one that does not exist |
    +| `no_done_when`, `decision`, `duplicate_id` | the card itself cannot run |
    +| `run_open`, `run_unknown` | it has a run that is not merged, or one that cannot be read |
    +
    +`running` are the runs that are not merged yet; `taken` says whether `board take` began them. Such a run goes
    +on first: until it is merged `next` is null, and `held` says why. It holds nothing up while it has a question or
    +a trouble, nor once you have moved all its cards back to `open` or to `dropped`.
    +
     An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
     archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
     next number that is free everywhere. A section without tasks, or with mixed letters, needs `--prefix`.

`lean_herdr/board/board.py`:

    diff --git a/lean_herdr/board/board.py b/lean_herdr/board/board.py
    index 29dc2d2..27fff33 100644
    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -1,4 +1,4 @@
    -"""`lean-herdr board sync | list | show | move | add | archive`: the vault's todo as a kanban board.
    +"""`lean-herdr board sync | list | next | show | move | add | archive`: the vault's todo as a board.
     
     One JSON line with `ok`, exit ALWAYS 0. `sync`, `move` and `add` are one pass over the whole todo, with
     the command's own change on top: read and written under one lock. `archive` is a module of its own.
    @@ -49,6 +49,7 @@ from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
     from lean_herdr.orders.orderlog import OrderLogError, state_dir
     from lean_herdr.plan.adopt import for_an_agent
     from lean_herdr.plan.landcfg import land_settings
    +from lean_herdr.plan.plan import PlanError
     from lean_herdr.plan.target import tagged
     from lean_herdr.settings import SettingsError, project_settings
     from lean_herdr.workers.dispatch import UsageError, _Parser
    @@ -111,11 +112,11 @@ def all_warnings(state: Pass, only: str | None) -> list[str]:
                 for t in runs.tasks.get(only, ())
                 if t not in state.todo.cards
                 and not state.ids.in_archive(t)
    -            and _refusal(state.todo, t) is None
    +            and no_card(state.todo, t) is None
             ]
         found += _redirected(state, only)
         # First of all what no run is to blame for: nothing else tells the human.
    -    twice = [_double(state, task_id) for task_id in state.doubled]
    +    twice = [doubled_id(state, task_id) for task_id in state.doubled]
         lines = [text for _, text in _refused_lines(state.todo)]
         damaged = [f"order_damaged: {task_id}" for task_id in state.damaged]
         return [*twice, *lines, *state.ids.problems, *damaged, *found]
    @@ -153,11 +154,11 @@ def _refused_lines(todo: Todo) -> list[tuple[tuple[str, ...], str]]:
         return several + early
     
     
    -def _refusal(todo: Todo, task_id: str) -> str | None:
    +def no_card(todo: Todo, task_id: str) -> str | None:
         return next((text for ids, text in _refused_lines(todo) if task_id in ids), None)
     
     
    -def _double(state: Pass, task_id: str) -> str:
    +def doubled_id(state: Pass, task_id: str) -> str:
         """The warning, and the refusal of a move: the id and every note it stands in."""
         notes = dict.fromkeys([state.ids.own, *state.doubled[task_id]])
         return f"duplicate_id: {task_id}: {', '.join(notes)}"
    @@ -317,13 +318,13 @@ def move_card(task_id: str, column: str, reason: str) -> Act:
                 why = f"only the human releases a card: {task_id} is theirs to drag there"
                 return {"ok": False, "error": f"human_only: {why}"}
             card = state.todo.cards.get(task_id)
    -        if card is None and (why := _refusal(state.todo, task_id)):
    +        if card is None and (why := no_card(state.todo, task_id)):
                 return {"ok": False, "error": why}
             if card is None or state.runs.is_unknown(task_id):
                 code = "unknown_task" if card is None else "run_unknown"
                 return {"ok": False, "error": f"{code}: {task_id}"}
             if task_id in state.doubled:
    -            return {"ok": False, "error": _double(state, task_id)}
    +            return {"ok": False, "error": doubled_id(state, task_id)}
             run = state.runs.by_task.get(task_id)
             lack = None if mark == DROPPED else missing(card, mark, run)
             if lack is not None:
    @@ -401,7 +402,7 @@ def show_card(task_id: str, *, root: Path, runner: Any = subprocess.run) -> dict
         except OSError as exc:
             return {"ok": False, "error": f"todo_unreadable: {exc}"}
         card = todo.cards.get(task_id)
    -    if card is None and (why := _refusal(todo, task_id)):
    +    if card is None and (why := no_card(todo, task_id)):
             return {"ok": False, "error": why}
         if card is None or task_id in todo.duplicates:
             code = "unknown_task" if card is None else "duplicate_id"
    @@ -434,6 +435,7 @@ def build_parser() -> argparse.ArgumentParser:
         every.add_argument("--type", help="only the tasks of this type")
         every.add_argument("--priority", help="only the tasks with this priority of their own")
         every.add_argument("--ranked", action="store_true", help="what comes next stands first")
    +    commands.add_parser("next", help="the released task a run takes next, and why not another")
         show = commands.add_parser("show", help="column, run and history of one task")
         show.add_argument("id")
         to = commands.add_parser("move", help="move a task, under the conditions of its column")
    @@ -481,6 +483,10 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
                 priority=args.priority,
                 ranked=args.ranked,
             )
    +    if args.command == "next":
    +        from lean_herdr.board.choosing import next_card
    +
    +        return next_card(root=root)
         if args.command == "archive":
             return archive_done(root=root, dry_run=args.dry_run)
         act: Act | None = None
    @@ -511,7 +517,7 @@ def main(argv: list[str] | None = None) -> int:
             result = {"ok": False, "error": f"usage_error: {exc}"}
         except SettingsError as exc:
             result = {"ok": False, "error": f"config_error: {exc}"}
    -    except (BusError, OrderLogError, VaultError) as exc:
    +    except (BusError, OrderLogError, PlanError, VaultError) as exc:
             result = {"ok": False, "error": str(exc)}
         except Exception as exc:  # noqa: BLE001 -- never abort the caller
             result = {"ok": False, "error": f"board_crashed: {exc}"}

`lean_herdr/board/choosing.py`:

    diff --git a/lean_herdr/board/choosing.py b/lean_herdr/board/choosing.py
    new file mode 100644
    index 0000000..51666b6
    --- /dev/null
    +++ b/lean_herdr/board/choosing.py
    @@ -0,0 +1,382 @@
    +"""`lean-herdr board next`: which released card a run takes next, and what may go along with it.
    +
    +Reads alone, so it takes no lock. `board take` judges by the same `Desk`, under the lock. To start,
    +a card needs less than the note behind its title says: a dependency that is merged into the card's
    +own target is solved, unless the human accepts it by hand.
    +"""
    +
    +from __future__ import annotations
    +
    +import subprocess
    +import time
    +from collections.abc import Collection, Sequence
    +from dataclasses import dataclass
    +from pathlib import Path
    +from textwrap import dedent
    +from typing import Any
    +
    +from lean_herdr.board import memory
    +from lean_herdr.board.board import NO_BOARD, Pass, all_warnings, doubled_id, look, no_card, told
    +from lean_herdr.board.columns import (
    +    ACCEPTANCE,
    +    DECISION,
    +    DONE,
    +    DROPPED,
    +    OPEN,
    +    PREPUSH,
    +    READY,
    +    WORKING,
    +    Run,
    +    column_of,
    +    title,
    +    waiting,
    +)
    +from lean_herdr.board.config import BoardPaths, board_paths
    +from lean_herdr.board.listing import blocks_all_of, blocks_of, chain, read_note, waits_of, way_round
    +from lean_herdr.board.overview import OrderView, all_views
    +from lean_herdr.board.ranking import order_key, read_ranks, read_traits
    +from lean_herdr.board.runs import Budget
    +from lean_herdr.board.texts import texts
    +from lean_herdr.orders.orderlog import state_dir
    +from lean_herdr.orders.orders import TAKE, counted
    +from lean_herdr.plan.landcfg import LandSettings
    +from lean_herdr.plan.plan import git_failed, object_at, read_at, run_git, spec_status, spec_tasks
    +
    +SPECS_DIR = "docs/specs"
    +#: How many cards go along with the first one when no spec says which belong together.
    +COMPANIONS_MAX = 2
    +#: How long the search for specs and branches may wait for git. `take` holds the vault's lock
    +#: meanwhile, after the runs have had their own share of it.
    +SPECS_TIMEOUT_S = 2.0
    +
    +
    +@dataclass(frozen=True)
    +class Spec:
    +    path: str
    +    tasks: tuple[str, ...]
    +
    +
    +@dataclass(frozen=True)
    +class Bundle:
    +    """The cards one run takes, the leading one first."""
    +
    +    cards: tuple[str, ...]
    +    target: str
    +    spec: str | None
    +
    +
    +class Desk:
    +    """One look at the board, and what a run may take from it.
    +
    +    A refusal is a code and the card it is about: `waits_for: b-2 waits for b-1 (…)`.
    +    """
    +
    +    def __init__(
    +        self, paths: BoardPaths, views: list[OrderView], *, root: Path, home: Path, runner: Any
    +    ) -> None:
    +        self.root = root
    +        self.state: Pass = look(paths, views, root=root, runner=runner)
    +        self.todo = self.state.todo = read_note("todo", paths.todo, paths, self.state.ids)
    +        self.state.doubled = self.state.ids.doubled(self.todo)
    +        self.cards = self.todo.cards
    +        self._memory = memory.load(home)
    +        self._git = Budget(runner, SPECS_TIMEOUT_S, time.monotonic)
    +        #: The runs whose cards `board take` recorded.
    +        self._taken = {v.order.plan for v in views if v.order.step == TAKE and counted([v.order])}
    +
    +        self.traits, self._unclear = read_traits(self.todo, paths)
    +        blocks_all = blocks_all_of(self.todo, blocks_of(waits_of(self.todo)))
    +        self.ranks = read_ranks(self.todo, self.traits, blocks_all)
    +        #: The released cards, the most important one first.
    +        self.ready = sorted(
    +            (card.id for card in self.cards.values() if card.mark == READY),
    +            key=lambda i: order_key(self.ranks[i], self.traits[i], paths.types),
    +        )
    +        self._tags = self.todo.branch_tags(paths.branch_tag)
    +        named = {name for i in self.ready for name in self._tags[i]}
    +        self._branches = [
    +            branch
    +            for branch in dict.fromkeys([self.state.work, *sorted(named)])
    +            if object_at(root, f"refs/heads/{branch}", runner=self._git)
    +        ]
    +        self._specs = self._read_specs()
    +        #: What keeps each card from starting. One that is merged or dropped waits for nothing.
    +        self.waits = {
    +            card.id: [d for d in waiting(card, self.cards) if not self._merged(d, card.id)]
    +            if card.mark in (OPEN, READY, WORKING, PREPUSH)
    +            else []
    +            for card in self.cards.values()
    +        }
    +
    +    # -- what the repository says --------------------------------------------------
    +
    +    def _read_specs(self) -> dict[str, list[Spec]]:
    +        """The approved specs that name a released card, by card. Of a spec on several branches the
    +        first one counts, as when the run's target is resolved."""
    +        found: dict[str, list[Spec]] = {}
    +        seen: set[str] = set()
    +        ids = [word for task_id in self.ready for word in ("-e", task_id)]
    +        for ref in self._branches if ids else ():
    +            tree = f"refs/heads/{ref}"
    +            asked = ("grep", "-l", "-z", "-F", "-w", *ids, tree, "--", SPECS_DIR)
    +            proc = run_git(self.root, *asked, runner=self._git)
    +            if proc is None or proc.returncode not in (0, 1):
    +                raise git_failed(f"cannot search {SPECS_DIR} on {ref}", proc)
    +            for name in filter(None, proc.stdout.split("\0")):
    +                path = name.removeprefix(f"{tree}:")
    +                if path in seen:
    +                    continue
    +                seen.add(path)
    +                text = read_at(self.root, tree, path, runner=self._git) or ""
    +                if spec_status(text).casefold() != texts()["spec"]["approved"].casefold():
    +                    continue
    +                spec = Spec(path, spec_tasks(text))
    +                for task_id in spec.tasks:
    +                    found.setdefault(task_id, []).append(spec)
    +        return found
    +
    +    def target(self, task_id: str) -> str | None:
    +        """The branch the card names. None: it names several."""
    +        names = self._tags.get(task_id) or (self.state.work,)
    +        return names[0] if len(names) == 1 else None
    +
    +    def spec(self, task_id: str) -> str | None:
    +        """The one approved spec that names the card."""
    +        found = self._specs.get(task_id, ())
    +        return found[0].path if len(found) == 1 else None
    +
    +    def _merged(self, task_id: str, waiter: str) -> bool:
    +        """Whether a dependency counts as solved for the start of `waiter` (spec 8 A)."""
    +        card, run = self.cards.get(task_id), self.state.runs.by_task.get(task_id)
    +        return (
    +            card is not None
    +            and card.mark == ACCEPTANCE
    +            and not card.by_hand
    +            and task_id not in self.state.doubled
    +            and run is not None
    +            and run.target in (ACCEPTANCE, DONE)
    +            and run.into == self.target(waiter)
    +        )
    +
    +    # -- the runs there are ----------------------------------------------------------
    +
    +    def open_runs(self) -> dict[str, Run]:
    +        """Every run that is not merged yet, by its slug."""
    +        runs = self.state.runs.by_task.values()
    +        return {run.slug: run for run in runs if run.target in (WORKING, PREPUSH)}
    +
    +    def running(self) -> list[dict[str, Any]]:
    +        return [
    +            {
    +                "slug": slug,
    +                "phase": run.phase,
    +                "question": run.question,
    +                "trouble": run.trouble,
    +                "target": run.into,
    +                "tasks": list(self.state.runs.tasks[slug]),
    +                "taken": slug in self._taken,
    +            }
    +            for slug, run in self.open_runs().items()
    +        ]
    +
    +    def held(self) -> str | None:
    +        """Why no run may begin now, whatever the cards say.
    +
    +        A run that took its cards goes on first. It holds nobody up while it waits for the human,
    +        nor once the human has pulled every card of it back.
    +        """
    +        if self.state.damaged:
    +            # Any of them may have taken a card.
    +            return f"order_damaged: {', '.join(self.state.damaged)}"
    +        unread = [text for slug, text in self.state.runs.unread.items() if slug in self._taken]
    +        if unread:
    +            return unread[0]
    +        for slug, run in self.open_runs().items():
    +            halted = run.question is not None or run.trouble is not None
    +            tasks = self.state.runs.tasks[slug]
    +            marks = {self.cards[i].mark for i in tasks if i in self.cards}
    +            if slug in self._taken and not halted and marks - {OPEN, DROPPED}:
    +                return f"run_open: {slug}: {run.phase}"
    +        return None
    +
    +    # -- one card ----------------------------------------------------------------------
    +
    +    def _unfit(self, task_id: str) -> str | None:
    +        """Why no run may take this card, whatever goes along with it."""
    +        state, card = self.state, self.cards.get(task_id)
    +        if task_id.startswith(DECISION):
    +            return f"decision: {task_id} is the human's"
    +        if card is None:
    +            return no_card(self.todo, task_id) or f"unknown_task: {task_id}"
    +        if task_id in state.doubled:
    +            return doubled_id(state, task_id)
    +        if card.mark != READY:
    +            return f"not_ready: {task_id} ({title(card.mark)})"
    +        if state.runs.is_unknown(task_id):
    +            return f"run_unknown: {task_id}"
    +        run = state.runs.by_task.get(task_id)
    +        if run is not None and run.target in (WORKING, PREPUSH):
    +            return f"run_open: {task_id}: {run.slug}"
    +        if not card.done_when:
    +            return f"no_done_when: {task_id}"
    +        branch = self.target(task_id)
    +        if branch is None:
    +            return f"branch_conflict: {task_id} names {', '.join(self._tags[task_id])}"
    +        if branch not in self._branches and branch != LandSettings.main:
    +            return f"no_target_branch: {task_id} names {branch}"
    +        specs = self._specs.get(task_id, ())
    +        if len(specs) > 1:
    +            return f"spec_unclear: {task_id}: {', '.join(spec.path for spec in specs)}"
    +        return None
    +
    +    def _waits(self, task_id: str, along: Collection[str]) -> str | None:
    +        """What the card waits for that is not in the same run. First of all what no run solves:
    +        a circle, and a card that is not released."""
    +        circle = way_round(task_id, self.waits)
    +        if circle is not None:
    +            return f"dependency_cycle: {' -> '.join(circle)}"
    +        direct = [i for i in self.waits[task_id] if i not in along]
    +        if not direct:
    +            return None
    +        every = dict.fromkeys(i for one in direct for i in (one, *chain(one, self.waits)))
    +        on_its_way = (READY, WORKING, PREPUSH, ACCEPTANCE)
    +        stuck = [i for i in every if self.cards.open_marks.get(i) not in on_its_way]
    +        names = ", ".join(f"{i} ({column_of(i, self.cards)})" for i in stuck or direct)
    +        return f"{'not_released' if stuck else 'waits_for'}: {task_id} waits for {names}"
    +
    +    def _kin(self, first: str, other: str) -> str | None:
    +        """How a card belongs to the first one of a run. None: it does not."""
    +        if first in self.cards[other].depends:
    +            return "successor"
    +        if other in self.cards[first].depends:
    +            return "predecessor"
    +        both = [area for area in self.traits[first].areas if area in self.traits[other].areas]
    +        return f"area: {', '.join(both)}" if both else None
    +
    +    # -- the cards of a run ------------------------------------------------------------
    +
    +    def _of_spec(self, first: str, spec: Spec, others: Sequence[str]) -> list[str] | str:
    +        """Every card of the spec that no run has merged yet."""
    +        for task_id in others:
    +            if task_id not in spec.tasks:
    +                return f"not_in_spec: {task_id} is not in {spec.path}"
    +        left = []
    +        for task_id in spec.tasks:
    +            card = self.cards.get(task_id)
    +            over = self.state.ids.in_archive(task_id) if card is None else False
    +            if not over and (card is None or card.mark not in (ACCEPTANCE, DONE)):
    +                left.append(task_id)
    +        return [first, *(task_id for task_id in left if task_id != first)]
    +
    +    def _chosen(self, first: str, others: Sequence[str]) -> list[str] | str:
    +        """The first card with those the caller names, as far as they belong to it."""
    +        if len(others) > COMPANIONS_MAX:
    +            return f"too_many: {len(others)} cards go along, {COMPANIONS_MAX} may"
    +        for task_id in others:
    +            why = self._unfit(task_id)
    +            if why is not None:
    +                return why
    +            path = self.spec(task_id)
    +            if path is not None:
    +                return f"has_spec: {task_id} runs with {path}"
    +            if self._kin(first, task_id) is None:
    +                return f"not_a_companion: {task_id} is no neighbour of {first} and in no area of it"
    +        return [first, *others]
    +
    +    def bundle(self, first: str, others: Sequence[str] = ()) -> Bundle | str:
    +        """What a run led by `first` takes, or why it cannot begin. `others`: what the caller wants
    +        to go along. With a spec its cards go along, and none else."""
    +        why = self._unfit(first)
    +        if why is not None:
    +            return why
    +        others = [i for i in dict.fromkeys(others) if i != first]
    +        specs = self._specs.get(first, ())
    +        found = self._of_spec(first, specs[0], others) if specs else self._chosen(first, others)
    +        if isinstance(found, str):
    +            return found
    +        target = self.target(first) or ""
    +        for task_id in found:
    +            why = self._unfit(task_id)
    +            if why is None and self.target(task_id) != target:
    +                why = f"branch_conflict: {first} names {target}, {task_id} {self.target(task_id)}"
    +            why = why or self._waits(task_id, found)
    +            if why is not None:
    +                return why
    +        return Bundle(tuple(found), target, specs[0].path if specs else None)
    +
    +    def companions(self, first: str) -> list[dict[str, Any]]:
    +        """Every card that may go along with `first`, which has no spec. `needs`: the other one it
    +        waits for, so it goes along only together with that one."""
    +        kin = {
    +            i: why
    +            for i in self.ready
    +            if i != first
    +            and self._unfit(i) is None
    +            and self.spec(i) is None
    +            and self.target(i) == self.target(first)
    +            and way_round(i, self.waits) is None
    +            and (why := self._kin(first, i))
    +        }
    +        needs = {i: [d for d in chain(i, self.waits) if d != first] for i in kin}
    +        return [
    +            {**self.card(i), "why": why, "needs": needs[i]}
    +            for i, why in kin.items()
    +            if len(needs[i]) < COMPANIONS_MAX and all(d in kin for d in needs[i])
    +        ]
    +
    +    def card(self, task_id: str) -> dict[str, str]:
    +        """The card's own words: what lean-herdr wrote below it is not among them."""
    +        entry = self._memory.get(task_id)
    +        ours = {f"- {line}" for line in entry["lines"]} if entry is not None else set()
    +        below = [line for line in self.todo.block(task_id)[1:] if line.strip() not in ours]
    +        text = dedent("\n".join(below)).strip("\n")
    +        return {"id": task_id, "title": self.cards[task_id].title, "text": text}
    +
    +    def warnings(self) -> list[str]:
    +        return told([*all_warnings(self.state, None), *self._unclear])
    +
    +
    +def next_card(*, root: Path, runner: Any = subprocess.run) -> dict[str, Any]:
    +    """`board next`. Writes nothing."""
    +    paths = board_paths(root.name)
    +    if paths is None:
    +        return {"ok": False, "error": NO_BOARD}
    +    orders_dir = state_dir(root)
    +    views = all_views(orders_dir=orders_dir)
    +    desk = Desk(paths, views, root=root, home=orders_dir.parent, runner=runner)
    +    found: Bundle | None = None
    +    skipped = []
    +    for task_id in desk.ready:
    +        bundle = desk.bundle(task_id)
    +        if isinstance(bundle, str):
    +            named = desk.cards[task_id].title
    +            skipped.append({"id": task_id, "title": named, "reason": bundle})
    +        elif found is None:
    +            found = bundle
    +    held = desk.held()
    +    answer: dict[str, Any] = {"ok": True, "next": None}
    +    if held is not None:
    +        answer["held"] = held
    +    elif found is not None:
    +        answer["next"] = _told(desk, found)
    +    answer |= {"running": desk.running(), "skipped": skipped}
    +    warnings = desk.warnings()
    +    return {**answer, **({"warnings": warnings} if warnings else {})}
    +
    +
    +def _told(desk: Desk, bundle: Bundle) -> dict[str, Any]:
    +    first, *others = bundle.cards
    +    traits = desk.traits[first]
    +    return {
    +        **desk.card(first),
    +        "section": desk.todo.heading(desk.cards[first]),
    +        "type": traits.type,
    +        "priority": traits.priority,
    +        "priority_effective": desk.ranks[first].priority,
    +        "areas": list(traits.areas),
    +        "target": bundle.target,
    +        "spec": bundle.spec,
    +        # With a spec nobody chooses: its cards run together.
    +        "with": [desk.card(task_id) for task_id in others],
    +        "companions": desk.companions(first) if bundle.spec is None else [],
    +    }

`lean_herdr/board/columns.py`:

    diff --git a/lean_herdr/board/columns.py b/lean_herdr/board/columns.py
    index c3a4c9f..2ce63da 100644
    --- a/lean_herdr/board/columns.py
    +++ b/lean_herdr/board/columns.py
    @@ -83,16 +83,16 @@ def waiting(card: Card, cards: Cards) -> list[str]:
         return [d for d in dict.fromkeys(card.depends) if d in open_ones]
     
     
    -def _blockers(card: Card, cards: Cards) -> list[tuple[str, str]]:
    -    """What the card waits for, each with its column."""
    -    words = texts()["waits"]
    +def column_of(task_id: str, cards: Cards) -> str:
    +    """Where a dependency that is not settled stands, in words."""
    +    if task_id in cards.open_marks:
    +        return title(cards.open_marks[task_id])
    +    return texts()["waits"]["unclear" if task_id in cards.unclear else "missing"]
     
    -    def column(task_id: str) -> str:
    -        if task_id in cards.open_marks:
    -            return title(cards.open_marks[task_id])
    -        return words["unclear" if task_id in cards.unclear else "missing"]
     
    -    return [(d, column(d)) for d in waiting(card, cards)]
    +def _blockers(card: Card, cards: Cards) -> list[tuple[str, str]]:
    +    """What the card waits for, each with its column."""
    +    return [(d, column_of(d, cards)) for d in waiting(card, cards)]
     
     
     def missing(card: Card, mark: str, run: Run | None) -> str | None:

`lean_herdr/board/listing.py`:

    diff --git a/lean_herdr/board/listing.py b/lean_herdr/board/listing.py
    index 8e00531..044532d 100644
    --- a/lean_herdr/board/listing.py
    +++ b/lean_herdr/board/listing.py
    @@ -25,7 +25,7 @@ from lean_herdr.orders.orderlog import state_dir
     Steps = Mapping[str, Sequence[str]]
     
     
    -def _note(name: str, path: Path, paths: BoardPaths, ids: VaultIds | None = None) -> Todo:
    +def read_note(name: str, path: Path, paths: BoardPaths, ids: VaultIds | None = None) -> Todo:
         """A note of the board. The error names no text of it: a decoding error would quote some."""
         others = ()
         if ids is not None:
    @@ -36,7 +36,7 @@ def _note(name: str, path: Path, paths: BoardPaths, ids: VaultIds | None = None)
             raise VaultError(f"{name}_unreadable: {type(exc).__name__}") from exc
     
     
    -def _waits(todo: Todo) -> dict[str, list[str]]:
    +def waits_of(todo: Todo) -> dict[str, list[str]]:
         """What each card still waits for, in the note's order, an id that is not in it at the end.
     
         A card on done waits for nothing, whatever another task with its id does.
    @@ -50,7 +50,7 @@ def _waits(todo: Todo) -> dict[str, list[str]]:
         }
     
     
    -def _blocks(waits: Steps) -> dict[str, list[str]]:
    +def blocks_of(waits: Steps) -> dict[str, list[str]]:
         """The other way round: the cards that wait for a task, in the note's order."""
         found: dict[str, list[str]] = {}
         for task_id, others in waits.items():
    @@ -59,7 +59,7 @@ def _blocks(waits: Steps) -> dict[str, list[str]]:
         return found
     
     
    -def _chain(start: str, steps: Steps) -> list[str]:
    +def chain(start: str, steps: Steps) -> list[str]:
         """Everything `start` leads to, each id once and `start` itself never.
     
         Every task is followed by its own chain before the next one comes.
    @@ -74,7 +74,7 @@ def _chain(start: str, steps: Steps) -> list[str]:
         return list(found)
     
     
    -def _round(start: str, waits: Steps) -> list[str] | None:
    +def way_round(start: str, waits: Steps) -> list[str] | None:
         """A shortest way from `start` back to it, both ends named. None: there is none."""
         came: dict[str, str] = {}
         queue = deque([start])
    @@ -93,6 +93,13 @@ def _round(start: str, waits: Steps) -> list[str] | None:
         return None
     
     
    +def blocks_all_of(todo: Todo, blocks: Steps) -> dict[str, list[str]]:
    +    """Every card that waits for a card, over every step. Nothing waits for one that is done."""
    +    return {
    +        card.id: chain(card.id, blocks) if card.mark != DONE else [] for card in todo.cards.values()
    +    }
    +
    +
     def _cycles(waits: Steps, blocks: Steps) -> list[list[str]]:
         """One shortest cycle of each group of tasks that all depend on each other.
     
    @@ -103,9 +110,9 @@ def _cycles(waits: Steps, blocks: Steps) -> list[list[str]]:
         for start in waits:
             if start in seen:
                 continue
    -        group = {start, *_chain(start, waits)} & {start, *_chain(start, blocks)}
    +        group = {start, *chain(start, waits)} & {start, *chain(start, blocks)}
             seen |= group
    -        rounds = [way for i in waits if i in group and (way := _round(i, waits))]
    +        rounds = [way for i in waits if i in group and (way := way_round(i, waits))]
             if rounds:
                 found.append(min(rounds, key=len))
         return found
    @@ -145,20 +152,17 @@ def list_tasks(
         if refused is not None:
             return {"ok": False, "error": refused}
         state = look(paths, all_views(orders_dir=state_dir(root)), root=root, runner=runner)
    -    todo = _note("todo", paths.todo, paths, state.ids)
    +    todo = read_note("todo", paths.todo, paths, state.ids)
         try:
             cards = list(todo.cards.values()) if section is None else todo.inside(section)
         except TodoError as exc:
             return {"ok": False, "error": str(exc)}
    -    archived = _note("archive", paths.archive, paths).cards.values() if archive else ()
    +    archived = read_note("archive", paths.archive, paths).cards.values() if archive else ()
     
         state.todo, state.doubled = todo, state.ids.doubled(todo)
    -    waits = _waits(todo)
    -    blocks = _blocks(waits)
    -    blocks_all = {
    -        card.id: _chain(card.id, blocks) if card.mark != DONE else []
    -        for card in todo.cards.values()
    -    }
    +    waits = waits_of(todo)
    +    blocks = blocks_of(waits)
    +    blocks_all = blocks_all_of(todo, blocks)
         traits, unclear = read_traits(todo, paths)
         ranks = read_ranks(todo, traits, blocks_all)
         if ranked:
    @@ -177,7 +181,7 @@ def list_tasks(
                 "priority_effective": ranks[card.id].priority,
                 "areas": list(traits[card.id].areas),
                 "waits_for": [i for i in waits[card.id] if i != card.id],
    -            "waits_for_all": _chain(card.id, waits),
    +            "waits_for_all": chain(card.id, waits),
                 "blocks_all": blocks_all[card.id],
                 **(
                     {"run_unknown": True}

`lean_herdr/board/runs.py`:

    diff --git a/lean_herdr/board/runs.py b/lean_herdr/board/runs.py
    index 4416a99..28950e1 100644
    --- a/lean_herdr/board/runs.py
    +++ b/lean_herdr/board/runs.py
    @@ -50,7 +50,7 @@ class Runs:
             return task_id in self.unknown or (self.unsure and task_id not in self.by_task)
     
     
    -class _Budget:
    +class Budget:
         """A runner that gives every call what is left of the `limit` they share.
     
         `expired` stays set from the first call that got no answer in time. Some callers take such a
    @@ -169,7 +169,7 @@ def read_runs(
             if view.events and PLAN_SLUG_RE.fullmatch(slug) and counted([view.order]):
                 grouped.setdefault(slug, []).insert(0, view)
         found = Runs()
    -    budget = _Budget(runner, RUNS_TIMEOUT_S, now)
    +    budget = Budget(runner, RUNS_TIMEOUT_S, now)
         late = f"git and lean-md took longer than {RUNS_TIMEOUT_S:g} s"
         cfg = land_settings(root.name)
         remote = f"refs/remotes/origin/{cfg.main}"

`lean_herdr/plan/plan.py`:

    diff --git a/lean_herdr/plan/plan.py b/lean_herdr/plan/plan.py
    index 3b2e00c..a6ed8eb 100644
    --- a/lean_herdr/plan/plan.py
    +++ b/lean_herdr/plan/plan.py
    @@ -169,23 +169,33 @@ def read_at(root: Path, ref: str, path: str, *, runner: Any = subprocess.run) ->
         return None
     
     
    -def spec_tasks(text: str) -> tuple[str, ...]:
    -    """`tasks` out of a spec's frontmatter: `[a-1, b-2]`, or one `- a-1` per line."""
    +def _frontmatter(text: str, key: str) -> tuple[str, list[str]]:
    +    """What stands behind `key:` in a spec's frontmatter, and the lines below it."""
         lines = text.removeprefix("\ufeff").splitlines()
         if not lines or lines[0].rstrip() != "---":
    -        return ()
    +        return "", []
         head = []
         for line in lines[1:]:
             if line.rstrip() == "---":
                 break
             head.append(line)
    -    at = next((n for n, line in enumerate(head) if line.startswith("tasks:")), None)
    +    at = next((n for n, line in enumerate(head) if line.startswith(f"{key}:")), None)
         if at is None:
    -        return ()
    -    value = head[at].removeprefix("tasks:").partition(" #")[0].strip()
    +        return "", []
    +    return head[at].removeprefix(f"{key}:").partition(" #")[0].strip(), head[at + 1 :]
    +
    +
    +def spec_status(text: str) -> str:
    +    """`status` out of a spec's frontmatter, empty without one."""
    +    return _frontmatter(text, "status")[0].strip("\"'")
    +
    +
    +def spec_tasks(text: str) -> tuple[str, ...]:
    +    """`tasks` out of a spec's frontmatter: `[a-1, b-2]`, or one `- a-1` per line."""
    +    value, below = _frontmatter(text, "tasks")
         found = value.strip("[]").split(",") if value else []
         if not value:
    -        for line in head[at + 1 :]:
    +        for line in below:
                 item = _ITEM.fullmatch(line)
                 if item is None:
                     break

`lean_herdr/templates/notes/de.toml`:

    diff --git a/lean_herdr/templates/notes/de.toml b/lean_herdr/templates/notes/de.toml
    index 4c53de7..47faf4e 100644
    --- a/lean_herdr/templates/notes/de.toml
    +++ b/lean_herdr/templates/notes/de.toml
    @@ -8,6 +8,10 @@ dropped = "Verworfen:"
     # A task with this line stays in acceptance after the push, until the human moves it.
     by_hand = "Abnahme: von Hand"
     
    +# The `status` of a spec the human has approved. Any other one is a draft.
    +[spec]
    +approved = "freigegeben"
    +
     # The board's columns. `board move` takes these names.
     [columns]
     open = "Offen"

@call verify(README.md lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/runs.py lean_herdr/plan/plan.py lean_herdr/templates/notes/de.toml)
@call gate(lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/runs.py lean_herdr/plan/plan.py tests/test_board_next.py)
@call commit("README.md lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/runs.py lean_herdr/plan/plan.py lean_herdr/templates/notes/de.toml tests/test_board_next.py", "feat(board): name the next released card with board next")
@phase-end

@phase "task-4"
@call route(implement, core, "README.md lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/taking.py lean_herdr/orders/orders.py tests/test_board_take.py")
## Task 4: `board take` begins a run with its cards (spec 3.3, 3.4, 5.4)

**Interfaces — Produces:**

- `lean_herdr.board.taking.take_cards(first, others=(), *, root, runner) -> dict`. The answer is
  `{"ok", "task_id", "slug", "target", "spec", "cards": [{"id", "title", "text"}], "warnings"?}`, or `{"ok": false,
  "error"}` with a reason of `board next`, or with `too_many`, `not_a_companion`, `has_spec`, `not_in_spec`, `no_slug`.
- `lean_herdr.orders.orders.PLAN_SLUG_MAX`.

Decisions:

- Everything is read and written under the lock of the vault, the one a pass holds: the second of two calls reads
  the order of the first. The pass that moves the cards to `working` takes the lock itself, so it runs afterwards,
  like the one after every other order.
- It takes any card that can start, and not only the first one: the human may name another one. That `orch` keeps
  to the order of `board next` is for its prompt (task 5).
- An order whose log is damaged refuses everything (`order_damaged`): it may have taken one of the cards.
- The slug is the id of the first card in lower case, cut to the 12 characters a slug may have, with `-2`, `-3` and
  so on behind it while a run, a branch `plan/<slug>` or a plan on the target, `work` or `main` has the name.
- The text is what stands below the card, without the lines lean-herdr wrote there.
- It starts no worker and writes no spec.
- A card that was pulled back to `open` after its run began and then released again still belongs to that run:
  `run_open` names it.

### Step 1 — tests

After this step `uv run pytest -q tests/test_board_take.py` fails.

`tests/test_board_take.py`:

    diff --git a/tests/test_board_take.py b/tests/test_board_take.py
    new file mode 100644
    index 0000000..16738fa
    --- /dev/null
    +++ b/tests/test_board_take.py
    @@ -0,0 +1,196 @@
    +"""`lean-herdr board take`: what a run records when it takes its cards, and that nobody else gets them."""
    +
    +import json
    +from threading import Barrier, Thread
    +
    +import pytest
    +
    +from lean_herdr.board import board as module
    +from lean_herdr.board import vaultfs
    +from lean_herdr.board.board import NO_BOARD
    +from lean_herdr.board.columns import OPEN, READY, WORKING, title
    +from lean_herdr.board.taking import take_cards
    +from lean_herdr.board.todo import Todo
    +from lean_herdr.board.vaultfs import VaultError, vault_lock
    +from lean_herdr.orders.ordercmd import cancel_order
    +from lean_herdr.orders.orderlog import read_events, task_ids
    +from lean_herdr.orders.orders import PLAN_SLUG_RE, TAKE, TakenCard, fold
    +from lean_herdr.plan.adopt import HUMAN
    +from lean_herdr.plan.plan import plan_path
    +from tests.doubles import write_vault
    +from tests.test_board_next import DONE_WHEN, ask, card, put, spec, waits
    +from tests.test_target import world  # noqa: F401 -- a fixture
    +
    +AGENT, ROLE = "LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE"
    +
    +
    +@pytest.fixture(autouse=True)
    +def nobody(monkeypatch):
    +    """A worker's pane names itself, and the tests may run in one."""
    +    for name in (AGENT, ROLE):
    +        monkeypatch.delenv(name, raising=False)
    +
    +
    +def take(world, first, *others):  # noqa: F811
    +    return take_cards(first, others, root=world.root, runner=world.repo)
    +
    +
    +def orders(world):  # noqa: F811
    +    return [fold(read_events(i, orders=world.log)) for i in task_ids(orders=world.log)]
    +
    +
    +def marks(world):  # noqa: F811
    +    text = (world.vault / "Todo.md").read_text(encoding="utf-8")
    +    return {card.id: card.mark for card in Todo(text).cards.values()}
    +
    +
    +def test_it_records_the_cards_their_text_and_the_slug(world):  # noqa: F811
    +    put(world, card("b-1", READY, DONE_WHEN, "mine"), card("b-2", after="b-1"), card("b-3"))
    +    answer = take(world, "b-1", "b-2")
    +    taken = [
    +        {"id": "b-1", "title": "Task b-1", "text": f"- {DONE_WHEN}\n- mine"},
    +        {"id": "b-2", "title": "Task b-2", "text": f"- {DONE_WHEN}"},
    +    ]
    +    (order,) = orders(world)
    +    said = {"ok": True, "task_id": order.id, "slug": "b-1", "target": "dev", "spec": None}
    +    assert answer == {**said, "cards": taken}
    +    assert (order.plan, order.step, order.target, order.spec) == ("b-1", TAKE, "dev", None)
    +    assert order.cards == tuple(TakenCard(**one) for one in taken) and order.is_open
    +    assert marks(world) == {"b-1": WORKING, "b-2": WORKING, "b-3": READY}
    +
    +
    +def test_a_later_word_of_the_human_does_not_reach_the_run(world):  # noqa: F811
    +    put(world, card("b-1"))
    +    take(world, "b-1")
    +    path = world.vault / "Todo.md"
    +    path.write_text(path.read_text(encoding="utf-8").replace(DONE_WHEN, "else"), encoding="utf-8")
    +    assert orders(world)[0].cards[0].text == f"- {DONE_WHEN}"
    +
    +
    +def test_a_spec_brings_its_cards_and_stands_in_the_order(world):  # noqa: F811
    +    spec(world, tasks="[b-1, b-2, b-3, b-4]")
    +    put(world, card("b-1"), card("b-2"), card("b-3", after="b-1"), card("b-4"))
    +    answer = take(world, "b-2")
    +    assert [one["id"] for one in answer["cards"]] == ["b-2", "b-1", "b-3", "b-4"]
    +    assert answer["spec"] == orders(world)[0].spec == "docs/specs/x.md"
    +
    +
    +@pytest.mark.parametrize(
    +    ("first", "others", "error"),
    +    [
    +        ("b-3", (), f"not_ready: b-3 ({title(OPEN)})"),
    +        ("b-2", (), waits("b-2", ("b-1", READY))),
    +        ("b-9", (), "unknown_task: b-9"),
    +        ("b-1", ("b-4",), "not_a_companion: b-4 is no neighbour of b-1 and in no area of it"),
    +    ],
    +)
    +def test_it_checks_everything_again_and_writes_nothing(world, first, others, error):  # noqa: F811
    +    put(world, card("b-1"), card("b-2", after="b-1"), card("b-3", OPEN), card("b-4"))
    +    before = (world.vault / "Todo.md").read_bytes()
    +    assert take(world, first, *others) == {"ok": False, "error": error}
    +    assert (world.vault / "Todo.md").read_bytes() == before and orders(world) == []
    +
    +
    +def test_a_card_pulled_out_after_the_look_is_not_taken(world):  # noqa: F811
    +    put(world, card("b-1"))
    +    assert ask(world)["next"]["id"] == "b-1"
    +    put(world, card("b-1", OPEN))
    +    assert take(world, "b-1")["error"] == f"not_ready: b-1 ({title(OPEN)})"
    +
    +
    +def test_two_calls_at_once_never_get_the_same_card(world):  # noqa: F811
    +    put(world, card("b-1"), card("b-2"))
    +    together, answers = Barrier(2), []
    +
    +    def call():
    +        together.wait()
    +        answers.append(take(world, "b-1"))
    +
    +    threads = [Thread(target=call) for _ in range(2)]
    +    for thread in threads:
    +        thread.start()
    +    for thread in threads:
    +        thread.join()
    +    assert sorted(answer["ok"] for answer in answers) == [False, True]
    +    assert len(orders(world)) == 1
    +
    +
    +def test_it_looks_and_writes_under_the_lock_of_the_vault(world, monkeypatch):  # noqa: F811
    +    put(world, card("b-1"))
    +    monkeypatch.setattr(vaultfs, "LOCK_TIMEOUT_S", 0.0)
    +    with vault_lock(world.log.parent.parent), pytest.raises(VaultError):
    +        take(world, "b-1")
    +    assert orders(world) == []
    +
    +
    +def test_the_run_goes_on_before_another_one_begins(world):  # noqa: F811
    +    put(world, card("b-1"), card("b-2"))
    +    slug = take(world, "b-1")["slug"]
    +    assert ask(world)["held"].startswith(f"run_open: {slug}: ")
    +    assert take(world, "b-2")["error"].startswith(f"run_open: {slug}: ")
    +
    +
    +def test_a_canceled_take_gives_its_cards_and_its_name_back(world):  # noqa: F811
    +    put(world, card("b-1"))
    +    first = take(world, "b-1")
    +    assert cancel_order(first["task_id"], "x", root=world.root)["ok"] is True
    +    put(world, card("b-1"))
    +    assert take(world, "b-1")["slug"] == first["slug"]
    +
    +
    +def test_the_first_order_of_the_run_finds_its_target(world):  # noqa: F811
    +    world.repo.git("branch", "big", "dev")
    +    put(world, card("b-1", line=" #branch/big"))
    +    slug = take(world, "b-1")["slug"]
    +    assert world.order(plan=slug)["target"] == "big"
    +
    +
    +@pytest.mark.parametrize(
    +    ("task_id", "slug"),
    +    [
    +        ("b-1", "b-1"),
    +        ("B-1", "b-1"),
    +        ("7-1", "c7-1"),
    +        ("-a--b-", "a-b"),
    +        ("abcdefghijk-12", "abcdefghijk"),
    +    ],
    +)
    +def test_the_id_of_the_first_card_names_the_run(world, task_id, slug):  # noqa: F811
    +    put(world, card(task_id))
    +    assert take(world, task_id)["slug"] == slug and PLAN_SLUG_RE.fullmatch(slug)
    +
    +
    +def test_a_name_a_run_had_before_is_not_used_again(world):  # noqa: F811
    +    world.repo.git("branch", "plan/b-5")
    +    world.repo.git("switch", "-q", "dev")
    +    world.repo.write(plan_path("b-5-2"), "clean")
    +    world.repo.commit()
    +    world.repo.git("switch", "-q", "main")
    +    world.order(plan="b-5-3")
    +    put(world, card("b-5"))
    +    assert take(world, "b-5")["slug"] == "b-5-4"
    +
    +
    +@pytest.mark.parametrize(
    +    ("env", "actor"),
    +    [({}, HUMAN), ({ROLE: "orchestrator"}, "orch"), ({AGENT: "orch-2", ROLE: "x"}, "orch-2")],
    +)
    +def test_the_log_says_who_took_the_cards(world, monkeypatch, env, actor):  # noqa: F811
    +    for name, value in env.items():
    +        monkeypatch.setenv(name, value)
    +    put(world, card("b-1"))
    +    answer = take(world, "b-1")
    +    assert read_events(answer["task_id"], orders=world.log)[0].actor == actor
    +
    +
    +def test_the_command_takes_a_card_and_its_companions(world, monkeypatch, capsys):  # noqa: F811
    +    monkeypatch.setattr(module, "canonical_root", lambda: world.root)
    +    put(world, card("b-1"), card("b-2", after="b-1"), card("b-3", after="b-1"))
    +    assert module.main(["take", "b-1", "--with", "b-2", "--with", "b-3"]) == 0
    +    answer = json.loads(capsys.readouterr().out)
    +    assert [one["id"] for one in answer["cards"]] == ["b-1", "b-2", "b-3"]
    +
    +
    +def test_without_a_board_nobody_takes_a_card(world, monkeypatch, tmp_path):  # noqa: F811
    +    write_vault(monkeypatch, tmp_path, "")
    +    assert take(world, "b-1") == {"ok": False, "error": NO_BOARD}

### Step 2 — implementation

After this step the same command passes, and the whole suite as well: 3831 passed when
this plan was written.

`README.md`:

    diff --git a/README.md b/README.md
    index ebf1fb1..67e1eb2 100644
    --- a/README.md
    +++ b/README.md
    @@ -605,6 +605,7 @@ pass never writes the archive note, `board archive` alone does.
                               [--priority <priority>] [--ranked]
         lean-herdr board list --archive                     # the finished tasks as well
         lean-herdr board next                               # the released task a run takes next
    +    lean-herdr board take <id> [--with <id>…]           # begin a run with it
         lean-herdr board show <id>                          # column, run and history
         lean-herdr board move <id> <column> --reason "…"    # refused when something is missing
         lean-herdr board add --section "<heading>" --title "…" --done-when "…" [--prefix <letters>]
    @@ -669,6 +670,17 @@ until `done` all the same. `skipped` are the tasks on `ready` that cannot start,
     on first: until it is merged `next` is null, and `held` says why. It holds nothing up while it has a question or
     a trouble, nor once you have moved all its cards back to `open` or to `dropped`.
     
    +`board take` begins a run with a released task and the companions you name; the tasks of its spec come
    +along by themselves. It judges by the rules of `board next` once more, under the lock of the vault, and
    +refuses with the same reasons, or with `too_many`, `not_a_companion`, `has_spec` and `not_in_spec` for a companion.
    +It takes any task that can start, not only the first one. What it writes is one order in the log, step `take`,
    +with the cards, their text as it stands, the `target` and the `slug` of the run: the id of the first task,
    +with `-2` behind it when a run had that name before. What you change in the todo afterwards does not reach
    +this run, and no second call gets one of its tasks. No worker starts: the run begins with its first order,
    +`dispatch order --plan <slug>`, and once a worker has begun that one, the next order ends the `take` order.
    +Until then `dispatch cancel` with the `task_id` of the answer gives the tasks back. They stand on `working` by
    +then, so move them yourself.
    +
     An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
     archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
     next number that is free everywhere. A section without tasks, or with mixed letters, needs `--prefix`.

`lean_herdr/board/board.py`:

    diff --git a/lean_herdr/board/board.py b/lean_herdr/board/board.py
    index 27fff33..8e09fee 100644
    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -1,4 +1,4 @@
    -"""`lean-herdr board sync | list | next | show | move | add | archive`: the vault's todo as a board.
    +"""`lean-herdr board sync | list | next | take | show | move | add | archive`: the todo as a board.
     
     One JSON line with `ok`, exit ALWAYS 0. `sync`, `move` and `add` are one pass over the whole todo, with
     the command's own change on top: read and written under one lock. `archive` is a module of its own.
    @@ -436,6 +436,12 @@ def build_parser() -> argparse.ArgumentParser:
         every.add_argument("--priority", help="only the tasks with this priority of their own")
         every.add_argument("--ranked", action="store_true", help="what comes next stands first")
         commands.add_parser("next", help="the released task a run takes next, and why not another")
    +    take = commands.add_parser("take", help="begin a run: record its cards in the order log")
    +    take.add_argument("id", help="the released task that leads the run")
    +    take.add_argument(
    +        "--with", dest="others", nargs="+", action="extend", default=[], metavar="ID",
    +        help="released tasks that go along",
    +    )  # fmt: skip
         show = commands.add_parser("show", help="column, run and history of one task")
         show.add_argument("id")
         to = commands.add_parser("move", help="move a task, under the conditions of its column")
    @@ -487,6 +493,10 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
             from lean_herdr.board.choosing import next_card
     
             return next_card(root=root)
    +    if args.command == "take":
    +        from lean_herdr.board.taking import take_cards
    +
    +        return take_cards(args.id, args.others, root=root)
         if args.command == "archive":
             return archive_done(root=root, dry_run=args.dry_run)
         act: Act | None = None

`lean_herdr/board/choosing.py`:

    diff --git a/lean_herdr/board/choosing.py b/lean_herdr/board/choosing.py
    index 51666b6..3900296 100644
    --- a/lean_herdr/board/choosing.py
    +++ b/lean_herdr/board/choosing.py
    @@ -80,7 +80,8 @@ class Desk:
             self.state.doubled = self.state.ids.doubled(self.todo)
             self.cards = self.todo.cards
             self._memory = memory.load(home)
    -        self._git = Budget(runner, SPECS_TIMEOUT_S, time.monotonic)
    +        #: git for this one look: all its calls share their time.
    +        self.git = Budget(runner, SPECS_TIMEOUT_S, time.monotonic)
             #: The runs whose cards `board take` recorded.
             self._taken = {v.order.plan for v in views if v.order.step == TAKE and counted([v.order])}
     
    @@ -97,7 +98,7 @@ class Desk:
             self._branches = [
                 branch
                 for branch in dict.fromkeys([self.state.work, *sorted(named)])
    -            if object_at(root, f"refs/heads/{branch}", runner=self._git)
    +            if object_at(root, f"refs/heads/{branch}", runner=self.git)
             ]
             self._specs = self._read_specs()
             #: What keeps each card from starting. One that is merged or dropped waits for nothing.
    @@ -119,7 +120,7 @@ class Desk:
             for ref in self._branches if ids else ():
                 tree = f"refs/heads/{ref}"
                 asked = ("grep", "-l", "-z", "-F", "-w", *ids, tree, "--", SPECS_DIR)
    -            proc = run_git(self.root, *asked, runner=self._git)
    +            proc = run_git(self.root, *asked, runner=self.git)
                 if proc is None or proc.returncode not in (0, 1):
                     raise git_failed(f"cannot search {SPECS_DIR} on {ref}", proc)
                 for name in filter(None, proc.stdout.split("\0")):
    @@ -127,7 +128,7 @@ class Desk:
                     if path in seen:
                         continue
                     seen.add(path)
    -                text = read_at(self.root, tree, path, runner=self._git) or ""
    +                text = read_at(self.root, tree, path, runner=self.git) or ""
                     if spec_status(text).casefold() != texts()["spec"]["approved"].casefold():
                         continue
                     spec = Spec(path, spec_tasks(text))

`lean_herdr/board/taking.py`:

    diff --git a/lean_herdr/board/taking.py b/lean_herdr/board/taking.py
    new file mode 100644
    index 0000000..06444b1
    --- /dev/null
    +++ b/lean_herdr/board/taking.py
    @@ -0,0 +1,95 @@
    +"""`lean-herdr board take`: a run takes its cards, and the order log keeps them as they stand.
    +
    +One `created` event is the whole record, written under the vault's lock: whoever comes second reads
    +it there. No worker gets this order, and the run's own orders follow it with the same slug.
    +"""
    +
    +from __future__ import annotations
    +
    +import os
    +import subprocess
    +from collections.abc import Sequence
    +from pathlib import Path
    +from typing import Any
    +
    +from lean_herdr.board.board import NO_BOARD
    +from lean_herdr.board.choosing import Desk
    +from lean_herdr.board.config import board_paths
    +from lean_herdr.board.overview import OrderView, all_views
    +from lean_herdr.board.vaultfs import vault_lock
    +from lean_herdr.orders.ordercmd import written
    +from lean_herdr.orders.orderlog import append, new_task_id, state_dir
    +from lean_herdr.orders.orders import PLAN_SLUG_MAX, TAKE, counted
    +from lean_herdr.plan.adopt import HUMAN, for_an_agent
    +from lean_herdr.plan.landcfg import land_settings
    +from lean_herdr.plan.plan import object_at, plan_branch, plan_path
    +from lean_herdr.settings import ORCHESTRATOR_AGENT
    +from lean_herdr.workers.dispatch import AGENT_ENV
    +
    +
    +def _slugs(task_id: str) -> Sequence[str]:
    +    """What a run led by this card may be called: the id itself, then `-2`, `-3` and so on."""
    +    name = "-".join(filter(None, task_id.lower().split("-")))
    +    name = name if name[:1].isalpha() else f"c{name}"
    +    ends = ["", *(f"-{n}" for n in range(2, 100))]
    +    return [name[: PLAN_SLUG_MAX - len(end)].rstrip("-") + end for end in ends]
    +
    +
    +def _free_slug(
    +    task_id: str, target: str, views: Sequence[OrderView], *, root: Path, runner: Any
    +) -> str | None:
    +    """The first of them no run has had: none in the log, no branch and no plan that was merged."""
    +    used = {view.order.plan for view in views if counted([view.order])}
    +    cfg = land_settings(root.name)
    +    branches = dict.fromkeys((target, cfg.work, cfg.main))
    +    for slug in _slugs(task_id):
    +        names = [
    +            f"refs/heads/{plan_branch(slug)}",
    +            *(f"refs/heads/{branch}:{plan_path(slug)}" for branch in branches),
    +        ]
    +        if slug not in used and not any(object_at(root, n, runner=runner) for n in names):
    +            return slug
    +    return None
    +
    +
    +def _actor() -> str:
    +    """Who takes the cards, for the log. The orchestrator's pane names its role alone."""
    +    return os.environ.get(AGENT_ENV) or (ORCHESTRATOR_AGENT if for_an_agent() else HUMAN)
    +
    +
    +def take_cards(
    +    first: str, others: Sequence[str] = (), *, root: Path, runner: Any = subprocess.run
    +) -> dict[str, Any]:
    +    """`board take`. Every check of `board next` once more, on what the lock lets nobody change."""
    +    paths = board_paths(root.name)
    +    if paths is None:
    +        return {"ok": False, "error": NO_BOARD}
    +    orders_dir = state_dir(root)
    +    home = orders_dir.parent
    +    with vault_lock(home.parent):
    +        views = all_views(orders_dir=orders_dir)
    +        desk = Desk(paths, views, root=root, home=home, runner=runner)
    +        held = desk.held()
    +        if held is not None:
    +            return {"ok": False, "error": held}
    +        bundle = desk.bundle(first, others)
    +        if isinstance(bundle, str):
    +            return {"ok": False, "error": bundle}
    +        slug = _free_slug(first, bundle.target, views, root=root, runner=desk.git)
    +        if slug is None:
    +            return {"ok": False, "error": f"no_slug: every name for a run of {first} is used"}
    +        cards = [desk.card(task_id) for task_id in bundle.cards]
    +        given = {
    +            "to_agent": ORCHESTRATOR_AGENT,
    +            "description": f"The run {slug} takes {', '.join(bundle.cards)}",
    +            "plan": slug,
    +            "step": TAKE,
    +            "target": bundle.target,
    +            "cards": cards,
    +            **({"spec": bundle.spec} if bundle.spec else {}),
    +        }
    +        task_id = new_task_id()
    +        append(task_id, "created", _actor(), given, orders=orders_dir)
    +    said = {"target": bundle.target, "spec": bundle.spec, "cards": cards}
    +    # Outside the lock: the pass that moves the cards takes it itself.
    +    return written({"ok": True, "task_id": task_id, "slug": slug, **said}, root=root)

`lean_herdr/orders/orders.py`:

    diff --git a/lean_herdr/orders/orders.py b/lean_herdr/orders/orders.py
    index c4e30af..cca9b6a 100644
    --- a/lean_herdr/orders/orders.py
    +++ b/lean_herdr/orders/orders.py
    @@ -68,7 +68,8 @@ TAKE = "take"
     #: end: `agent_name()` squashes runs of `-` and strips them at the ends, so `a--b`
     #: and `a-b` (or `shop-` and `shop`) would name the very same agent, and a dispatch
     #: for one plan would `/clear` and reuse the other plan's running agent.
    -PLAN_SLUG_RE = re.compile(r"(?=.{1,12}\Z)[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
    +PLAN_SLUG_MAX = 12
    +PLAN_SLUG_RE = re.compile(rf"(?=.{{1,{PLAN_SLUG_MAX}}}\Z)[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
     
     #: A task number on an order: decimal, no leading zero. `str.isdigit` lets "²" through,
     #: and `int("²")` raises.

@call verify(README.md lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/taking.py lean_herdr/orders/orders.py)
@call gate(lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/taking.py lean_herdr/orders/orders.py tests/test_board_take.py)
@call commit("README.md lean_herdr/board/board.py lean_herdr/board/choosing.py lean_herdr/board/taking.py lean_herdr/orders/orders.py tests/test_board_take.py", "feat(board): take released cards for a run with board take")
@phase-end

@phase "task-5"
@call route(implement, core, ".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc tests/test_roles.py tests/test_worker_permissions.py")
## Task 5: the orchestrator asks `board next` and takes on request (spec 2.2, 3.4)

Pure texts and permissions: the prompt, the two permission files, their checked-in copies, the lock and a line of
the README.

Decisions:

- Choosing and starting stay with the human: section 10 says that after part 1 a run is still started by hand. So
  the prompt lets `orch` call `board take` only when the human says so.
- `orch` takes no card without a spec. Nothing can plan such a card before part 2, and a run that has taken its
  cards and cannot go on would hold up every other one.
- The prompt says that `ready` is the human's. The refusal of task 1 stands behind it.
- No worker gets one of the two commands.

### Step 1 — tests

After this step `uv run pytest -q tests/test_roles.py tests/test_worker_permissions.py tests/test_templates.py` fails.

`tests/test_roles.py`:

    diff --git a/tests/test_roles.py b/tests/test_roles.py
    index e07839c..7e6784e 100644
    --- a/tests/test_roles.py
    +++ b/tests/test_roles.py
    @@ -256,12 +256,23 @@ def test_orchestrator_answers_about_tasks_from_board_list():
         for part in (
             "answer from this command and not from the todo: lean-herdr board list",
             "only when the human explicitly asks for finished tasks",
    -        "Asked what comes next, answer from lean-herdr board list --ranked",
    +        "Asked what comes next, answer from lean-herdr board next",
             "Choosing and starting a task stays with the human.",
         ):
             assert part in text, part
     
     
    +def test_orchestrator_takes_a_task_on_the_humans_word_alone_and_releases_none():
    +    text = _text("orchestrator")
    +    for part in (
    +        "When they say that you begin the next one, or name one: lean-herdr board take <id>",
    +        "A task without a `spec` you do not take",
    +        "take no other task in its place",
    +        "`ready` is the human's release: you move no task there",
    +    ):
    +        assert part in text, part
    +
    +
     def test_orchestrator_archives_what_is_done_once_before_a_run_and_never_waits_for_it():
         text = _text("orchestrator")
         assert text.count("board archive") == 1, "named at one place"

`tests/test_worker_permissions.py`:

    diff --git a/tests/test_worker_permissions.py b/tests/test_worker_permissions.py
    index 6a41833..a21ac46 100644
    --- a/tests/test_worker_permissions.py
    +++ b/tests/test_worker_permissions.py
    @@ -248,6 +248,7 @@ def test_no_worker_may_touch_the_board(gate_root):
         orchestrator."""
         for role in WORKERS:
             commands = ("sync", "show b-1", "move b-1 done --reason x", "add --title x", "archive")
    +        commands += ("next", "take b-1")
             for command in commands:
                 assert not may(role, f"lean-herdr board {command}", gate_root), f"{role}: {command}"
             named = [rule for rule in claude_rules(role, "allow", gate_root) if "board" in rule]
    @@ -628,6 +629,8 @@ def test_the_orchestrator_steers_a_plan_and_fetches_no_brief(gate_root):
             "lean-herdr plan check *",
             "lean-herdr overview *",
             "lean-herdr board list *",
    +        "lean-herdr board next *",
    +        "lean-herdr board take *",
             "lean-herdr board show *",
             "lean-herdr board move *",
             "lean-herdr board add *",
    @@ -722,6 +725,8 @@ CLAUDE_ORCHESTRATOR_ALLOW = [
         "Bash(lean-herdr release:*)",
         "Bash(lean-herdr overview:*)",
         "Bash(lean-herdr board list:*)",
    +    "Bash(lean-herdr board next:*)",
    +    "Bash(lean-herdr board take:*)",
         "Bash(lean-herdr board show:*)",
         "Bash(lean-herdr board move:*)",
         "Bash(lean-herdr board add:*)",

### Step 2 — implementation

After this step the same command passes, and the whole suite as well: 3832 passed when
this plan was written.

`.lean-ctx/lean-herdr/claude/orchestrator.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/orchestrator.json b/.lean-ctx/lean-herdr/claude/orchestrator.json
    index 27b147a..dc58d8c 100644
    --- a/.lean-ctx/lean-herdr/claude/orchestrator.json
    +++ b/.lean-ctx/lean-herdr/claude/orchestrator.json
    @@ -24,6 +24,8 @@
           "Bash(lean-herdr release:*)",
           "Bash(lean-herdr overview:*)",
           "Bash(lean-herdr board list:*)",
    +      "Bash(lean-herdr board next:*)",
    +      "Bash(lean-herdr board take:*)",
           "Bash(lean-herdr board show:*)",
           "Bash(lean-herdr board move:*)",
           "Bash(lean-herdr board add:*)",

`.lean-ctx/lean-herdr/roles/orchestrator.md`:

    diff --git a/.lean-ctx/lean-herdr/roles/orchestrator.md b/.lean-ctx/lean-herdr/roles/orchestrator.md
    index 57c3cda..8d5c11a 100644
    --- a/.lean-ctx/lean-herdr/roles/orchestrator.md
    +++ b/.lean-ctx/lean-herdr/roles/orchestrator.md
    @@ -487,11 +487,21 @@ only when the human explicitly asks for finished tasks.
     
     Asked what comes next, answer from
     
    -    lean-herdr board list --ranked [--column <column>] [--type <type>] [--priority <priority>]
    +    lean-herdr board next
     
    -It lists every column: leave out what is done, dropped or under way. The first entry left comes next,
    -unless its `waits_for` names something: then that has to be done before. Choosing and starting a task
    -stays with the human.
    +`running` are the runs that are not merged yet. One with `taken: true` goes on before a new one begins,
    +and `held` says why nothing can begin now. `next` is the released task a run takes next: name its `spec`,
    +the tasks `with` it and the `companions` that may go along, and every task in `skipped` with its `reason`.
    +Asked for the order of all tasks, released or not, answer from `lean-herdr board list --ranked`.
    +
    +Choosing and starting a task stays with the human. When they say that you begin the next one, or name one:
    +
    +    lean-herdr board take <id> [--with <id>…]
    +
    +`--with` only for companions the human names: a spec brings its tasks along by itself. Then go on as for
    +"Plan spec `<path>` as `<slug>`", with the `spec` and the `slug` of the answer. A task without a `spec` you
    +do not take: tell the human that it needs an approved spec first. On `ok: false` tell them the `error`, and
    +take no other task in its place.
     
     Never change the mark of a task in the note. For a task without a run you have:
     
    @@ -503,7 +513,8 @@ Never change the mark of a task in the note. For a task without a run you have:
     them from the human. Never give a task another id. On `duplicate_id` the human decides which of the two
     tasks gets a new one.
     
    -The columns are `open`, `ready`, `working`, `prepush`, `acceptance`, `done` and `dropped`. Move a
    +The columns are `open`, `ready`, `working`, `prepush`, `acceptance`, `done` and `dropped`. `ready` is
    +the human's release: you move no task there, and `board move` refuses it. Move a
     task to `done` only when the human says so in as many words. `ent-` tasks are the human's
     decisions.
     

`.lean-ctx/lean-herdr/templates.lock.json`:

    diff --git a/.lean-ctx/lean-herdr/templates.lock.json b/.lean-ctx/lean-herdr/templates.lock.json
    index 57ee911..d340546 100644
    --- a/.lean-ctx/lean-herdr/templates.lock.json
    +++ b/.lean-ctx/lean-herdr/templates.lock.json
    @@ -7,13 +7,13 @@
         ".lean-ctx/lean-herdr/briefs/plan.lmd.md": "7b54e3b07a67cd35750b19ec49b2a80e10c3deb7da66cacee617819749c541aa",
         ".lean-ctx/lean-herdr/briefs/review.lmd.md": "7258375e7ad9e5c2ef7cd7953d2b74425a7a0f958c72c0ff4725658f5fc1ca8b",
         ".lean-ctx/lean-herdr/claude/builder.json": "2d212196bb56e012ae49ccbf0d76a54e2d36f5adfe335ddb4da49ed182cb9aa7",
    -    ".lean-ctx/lean-herdr/claude/orchestrator.json": "dbb0ea0133e3f3b13eb24c4891c9f2963b5fce3ba615c73ee7a1f884a9fcb376",
    +    ".lean-ctx/lean-herdr/claude/orchestrator.json": "1c585b1a00470939efbd474b125a36ab2eb5e733bbbf4ad912e1e1df3234da6c",
         ".lean-ctx/lean-herdr/claude/plan-reviewer.json": "61c07aaef704be0496233d75c8465ce2a7f5d557034669a484c5ed07594d1864",
         ".lean-ctx/lean-herdr/claude/plan-writer.json": "ea4879484fc5634241470d3439c55aba9428ba4077d185439fbc3c6e90a1349d",
         ".lean-ctx/lean-herdr/claude/reviewer.json": "c472b17749a3a7ec202083238d56e35fec2349c05b692178bc4ea3adda837694",
         ".lean-ctx/lean-herdr/config.toml": "a00248aeb4239da213ce7a7fa78d3dc60f1119f59e690b6878d2037d49b9bbc3",
         ".lean-ctx/lean-herdr/roles/builder.md": "3f47e9a15fcf061e4d57bf28e22103c691aed9e0ab710f71bf0487d8c21c51c0",
    -    ".lean-ctx/lean-herdr/roles/orchestrator.md": "7d157b5671fcb697820b5816659425be4d614177820926d243ed87518c5b0ec0",
    +    ".lean-ctx/lean-herdr/roles/orchestrator.md": "3e38fd7774289d36be923966370b62fdb55e24fcc29e36ce66d05091f6dd90d7",
         ".lean-ctx/lean-herdr/roles/plan-reviewer.md": "a3899a73c8869ce1400a3bb08854795eba1839b131291eb52223bd9d23795018",
         ".lean-ctx/lean-herdr/roles/plan-writer.md": "1c44210f847759257c70f9df006e2f080ea4c9ecf68c0ec82a23673030539be3",
         ".lean-ctx/lean-herdr/roles/reviewer.md": "aa85fd2a917a36600dba6f0a5eda2f9764135b177c19b07da2606f46fe9f3dcc",
    @@ -22,7 +22,7 @@
         ".lean-ctx/lean-md/herdr-recipes.lmd.md": "275a17c6012462b2046a6baff7d4276515971f550c90f3d9067ec37ad4ed6013",
         ".lean-ctx/lean-md/lang/python.lmd.md": "f5e1a2ca72e61abfa4a62d7915ddc5e7b92bf72c90007d9ae18603e1ac57ca88",
         ".opencode/plugins/lean-ctx-policy/index.js": "0cf7f68a31acc2012b7d6b5f23cf510f6d130a65031a6773c5e5b3c8b65606e9",
    -    "opencode.jsonc": "786bad702d66584263ff0e0eed61c98748945050e65f952372c67d4727f5fcfc"
    +    "opencode.jsonc": "8e799ba7db6fe2e3b861cd67eb20336010aefdb98a750b0178649195fd7c29a9"
       },
       "values": {
         "lint": "uv run ruff check",

`README.md`:

    diff --git a/README.md b/README.md
    index 67e1eb2..4398697 100644
    --- a/README.md
    +++ b/README.md
    @@ -954,7 +954,7 @@ its `ctx_execute`, which runs arbitrary code, and denies `herdr agent`,
     pane, and it pushes through `lean-herdr plan land` alone. It grants the commands of its job:
     `lean-herdr dispatch`, `lean-herdr plan next`, `show`, `check` and `land`, `lean-herdr release` (the
     look alone: `--approve` is yours), `lean-herdr overview`,
    -`lean-herdr board list`, `show`, `move`, `add` and `archive`,
    +`lean-herdr board list`, `next`, `take`, `show`, `move`, `add` and `archive`,
     `herdr worktree list`, `herdr workspace report-metadata`, `wt`, `git status`,
     `git log` and lean-ctx's other tools.
     

`lean_herdr/templates/claude/orchestrator.json`:

    diff --git a/lean_herdr/templates/claude/orchestrator.json b/lean_herdr/templates/claude/orchestrator.json
    index 27b147a..dc58d8c 100644
    --- a/lean_herdr/templates/claude/orchestrator.json
    +++ b/lean_herdr/templates/claude/orchestrator.json
    @@ -24,6 +24,8 @@
           "Bash(lean-herdr release:*)",
           "Bash(lean-herdr overview:*)",
           "Bash(lean-herdr board list:*)",
    +      "Bash(lean-herdr board next:*)",
    +      "Bash(lean-herdr board take:*)",
           "Bash(lean-herdr board show:*)",
           "Bash(lean-herdr board move:*)",
           "Bash(lean-herdr board add:*)",

`lean_herdr/templates/opencode.jsonc`:

    diff --git a/lean_herdr/templates/opencode.jsonc b/lean_herdr/templates/opencode.jsonc
    index 75c8550..7465f83 100644
    --- a/lean_herdr/templates/opencode.jsonc
    +++ b/lean_herdr/templates/opencode.jsonc
    @@ -69,6 +69,8 @@
             {"action": "shell", "resource": "lean-herdr release *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr overview *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board list *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board next *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board take *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board show *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board move *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board add *", "effect": "allow"},

`lean_herdr/templates/roles/orchestrator.md`:

    diff --git a/lean_herdr/templates/roles/orchestrator.md b/lean_herdr/templates/roles/orchestrator.md
    index 57c3cda..8d5c11a 100644
    --- a/lean_herdr/templates/roles/orchestrator.md
    +++ b/lean_herdr/templates/roles/orchestrator.md
    @@ -487,11 +487,21 @@ only when the human explicitly asks for finished tasks.
     
     Asked what comes next, answer from
     
    -    lean-herdr board list --ranked [--column <column>] [--type <type>] [--priority <priority>]
    +    lean-herdr board next
     
    -It lists every column: leave out what is done, dropped or under way. The first entry left comes next,
    -unless its `waits_for` names something: then that has to be done before. Choosing and starting a task
    -stays with the human.
    +`running` are the runs that are not merged yet. One with `taken: true` goes on before a new one begins,
    +and `held` says why nothing can begin now. `next` is the released task a run takes next: name its `spec`,
    +the tasks `with` it and the `companions` that may go along, and every task in `skipped` with its `reason`.
    +Asked for the order of all tasks, released or not, answer from `lean-herdr board list --ranked`.
    +
    +Choosing and starting a task stays with the human. When they say that you begin the next one, or name one:
    +
    +    lean-herdr board take <id> [--with <id>…]
    +
    +`--with` only for companions the human names: a spec brings its tasks along by itself. Then go on as for
    +"Plan spec `<path>` as `<slug>`", with the `spec` and the `slug` of the answer. A task without a `spec` you
    +do not take: tell the human that it needs an approved spec first. On `ok: false` tell them the `error`, and
    +take no other task in its place.
     
     Never change the mark of a task in the note. For a task without a run you have:
     
    @@ -503,7 +513,8 @@ Never change the mark of a task in the note. For a task without a run you have:
     them from the human. Never give a task another id. On `duplicate_id` the human decides which of the two
     tasks gets a new one.
     
    -The columns are `open`, `ready`, `working`, `prepush`, `acceptance`, `done` and `dropped`. Move a
    +The columns are `open`, `ready`, `working`, `prepush`, `acceptance`, `done` and `dropped`. `ready` is
    +the human's release: you move no task there, and `board move` refuses it. Move a
     task to `done` only when the human says so in as many words. `ent-` tasks are the human's
     decisions.
     

`opencode.jsonc`:

    diff --git a/opencode.jsonc b/opencode.jsonc
    index 510cad5..596e27e 100644
    --- a/opencode.jsonc
    +++ b/opencode.jsonc
    @@ -69,6 +69,8 @@
             {"action": "shell", "resource": "lean-herdr release *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr overview *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board list *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board next *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board take *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board show *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board move *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board add *", "effect": "allow"},

@call verify(.lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc)
@call gate(tests/test_roles.py tests/test_worker_permissions.py)
@call commit(".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc tests/test_roles.py tests/test_worker_permissions.py", "feat(roles): let the orchestrator ask board next and take on request")
@phase-end
