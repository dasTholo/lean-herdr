@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# Finished work goes into the archive, hook template, loose ends — lean-herdr plan

Spec: `docs/specs/2026-12-31-archiv-design.md`

## Goal

The notes of the board show what is open or was just finished. One command moves done cards into the archive
note, finished single orders get a note of their own, and nothing is lost or doubled on the way. No other
project gets a hook that installs lean-herdr. The loose ends of the plan `claude-judge` are gone.

## Architecture

- Task 1 (`c-14`): the new `board/archive.py` holds the command `board archive`. `board/todo.py` learns to cut
  a card out of one note and to put it into another, `board/ids.py` knows which cards the archive has already.
- Task 2 (`c-10`): `board/config.py` reads `solo_archive`, `board/solo.py` writes the second note.
- Task 3 (`a-9`): `templates/wt.toml` loses the hook, the lock entry of this repository's own copy follows.
- Task 4 (`e-21`): five points in `safety/scan.py`, `plan/land.py`, `plan/plan.py`, `board/`, `adapters/bus.py`,
  `llm/llm.py`, `workers/awaiting.py`, the README and INSTALL.

The code below was built and tested as a whole on the commit this branch starts from, each task on the
state the task before left. All of it stands here as diffs, new files too.

This run changes protected paths (`lean_herdr/templates/**`, `.lean-ctx/**`, `opencode.jsonc`,
`lean_herdr/safety/**`, `lean_herdr/plan/land.py`): `plan land` asks for the human's approval before it lands it.

What the plan leaves out or decides stands in the task it belongs to under "Decisions".

@phase "constraints"
## Global Constraints

Safety, for every builder and every reviewer:

- This run builds a command that rewrites notes of a human. Nobody but the installed lean-herdr writes into
  the real vault. Workers do not open the real vault, and nobody runs the new `board archive` there, not even
  with `--dry-run`. Every trial uses a vault in a temporary directory, as the tests do.
- The archive notes of the real vault are for the human alone: no worker reads one.
- The target branch is `dev`. `main` is not touched. Nobody pushes to GitHub, nobody merges, nobody uses
  `--force`.
- Nobody skips a git hook: no `--no-verify`, no `--no-hooks`, no `SKIP=`, no other `core.hooksPath`.
- Nobody runs `lean-herdr workspace up` by hand.
- Tests push only to a local repository in a temporary directory. They start no real `claude`, use no
  network, and write neither into the real vault nor into `~/.config`.
- Do not run `lean-herdr board …` or `lean-herdr dispatch …` to try something out, neither the installed one
  nor through `uv run`: they work on the real board and the real order log.
- The installed lean-herdr runs this run. Do not reinstall it to try the change: the tests call the code of
  your worktree through `uv run`.
- A test gate of the project Noo-Kugel can block test runs on this machine for up to an hour. Waiting for
  it is fine, bypassing it is not. While you wait, write a progress note that names the gate and repeat it
  every 10 minutes.
- lean-ctx blacks out example keys when it shows a text. So the plan file itself counts, never what the
  brief shows: take every block of code from `docs/lean-md/plans/archive.lmd.md` in your worktree.

From the spec:

- Not part of this plan: choosing cards (`b-14`), steering the load (`e-11`), entering the new key in the
  vault (`c-11`), old notes in the trash.
- Every point has a test that fails without the change, except pure texts and points that only add a test.
- No file under `lean_herdr/` goes above 800 production lines, 600 is the target (blank, comment and
  docstring lines do not count). Measured with the code below: `plan/land.py` 585, `llm/llm.py` 539,
  `board/board.py` 401, `plan/plan.py` 380, `board/todo.py` 368; every other file it touches is below 300. Nobody has to measure
  again unless the code differs from the one below.

How to work:

- Take the code over exactly, all of it; do not retype it. This script applies the diffs of one step out
  of this file. Save it as `take_over.py` in a directory outside the repository and call it in the root of
  your worktree: `python3 <dir>/take_over.py docs/lean-md/plans/archive.lmd.md <task> <step>`.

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
- If a block does not fit or a test contradicts it, do not work around it: fix an obvious slip and name it
  in your report, otherwise `lean-herdr report ask`.
- The checked-in copies of the templates (`.lean-ctx/lean-herdr/roles/orchestrator.md`,
  `.lean-ctx/lean-herdr/claude/orchestrator.json`, `opencode.jsonc`) and `templates.lock.json` stand here as
  diffs like everything else. Whoever fixes a template carries the fix to its copy and to the lock entry as
  well; `tests/test_templates.py` tells when they differ.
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
@call route(implement, core, ".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/archive.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/todo.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc tests/test_board_archive.py tests/test_board_todo.py tests/test_roles.py tests/test_worker_permissions.py")
## Task 1: `board archive` moves done cards into the archive note (spec section 2)

**Interfaces — Produces:**

- `lean_herdr.board.archive`: `archive_done(*, root, dry_run=False) -> dict`. The answer is
  `{"ok", "archived": [{"id", "section"}], "kept": [{"id", "section", "reason"}], "dry_run"}`; the reasons are
  `decision`, `duplicate_id`, `open_subtask`, `other_text`. Errors: `archive_missing`, `todo_missing`,
  `archive_unclear`, `archive_failed`, `ids_unreadable`.
- `lean_herdr.board.todo.Todo`: `block(id)`, `has_open_subtask(id)`, `cut(id)`, `take_over(other, card)`.
- `lean_herdr.board.ids.VaultIds`: `archive`, `archived`, `in_archive(id)`, `strangers(id)`, `half_moved(todo)`.
- `lean_herdr.board.columns`: `settle` and `tell` take `half_moved`, the cards they must not touch.

Decisions:

- "Done" is the mark on the card. A card the human just dragged there, which no pass has judged yet, goes
  too.
- `ent-` cards and cards with a doubled id on done stand in `kept` as well, with their reason. Tasks without an
  id and dropped cards are not named: nobody asked for them.
- A subtask is open unless it is done or dropped. One without an id counts as well.
- While any todo or archive of the vault cannot be read, nothing moves: the unread one could have the id.
- A missing archive note is an error. The command does not create it.
- "At the end" for a new heading is before a comment `%% … %%` that ends the note: there a plugin keeps its
  settings, and they stay last. A heading of the same name counts whatever its level, one on the same level
  first.
- Killed between the two writes, a card stands in both notes, and the next call finds it again by its text. So
  a pass in between leaves such a card alone, character for character, and only warns of `duplicate_id`. If
  the human changes it meanwhile, it is `other_text` and waits for the human.
- After the first write the todo is judged anew: only what the archive has on disk leaves it.
- A pass does not warn of an archived card (`unknown_task`), nor of a run whose cards are all archived
  (`run_unknown`). The memory and the history of the board stay as they are.
- A dry run takes no lock, since it writes nothing at all. It fills the archive in memory and so refuses what
  the real call would refuse (`archive_unclear`).

### Step 1 — tests

`tests/test_board_archive.py`:

    diff --git a/tests/test_board_archive.py b/tests/test_board_archive.py
    new file mode 100644
    index 0000000..b13889d
    --- /dev/null
    +++ b/tests/test_board_archive.py
    @@ -0,0 +1,386 @@
    +"""`lean-herdr board archive`: what is done goes into the archive note, and nothing gets lost."""
    +
    +import json
    +
    +import pytest
    +
    +from lean_herdr.board import archive as archive_module
    +from lean_herdr.board import board as module
    +from lean_herdr.board.board import run_board
    +from lean_herdr.board.texts import texts
    +from lean_herdr.board.todo import Todo
    +from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
    +from lean_herdr.orders.orderlog import state_dir
    +from tests.doubles import which_stub, write_vault
    +from tests.test_board import OTHER, SPEC, TABLE, git
    +from tests.test_plancmd import CLEAN, PLAN_FILE, Repo, order
    +
    +A_1 = "- [x] One [[Note]] #lh  [id:: a-1]  [completion:: 2026-12-30]\n\t- why\n\n\t\t> quoted  \n"
    +A_2 = "* [x] Two  [id:: a-2]\n    - [X] below\n    - [-] not needed\n"
    +B_1 = "- [x] Three  [id:: b-1]\n"
    +TODO = f"""\
    +---
    +kind: board
    +---
    +
    +![[Head]]
    +
    +## A Runtime
    +
    +{A_1}- [ ] Stays  [id:: a-3]  [dependsOn:: a-1]
    +{A_2}
    +### Deeper
    +
    +{B_1}
    +%% settings
    +{{"x": 1}}
    +%%
    +"""
    +ARCHIVE = """\
    +# Finished
    +
    +## a runtime
    +
    +- [x] secret  [id:: a-9]
    +
    +### Below
    +
    +- [x] secret  [id:: a-8]
    +
    +%% settings
    +{"y": 2}
    +%%
    +"""
    +
    +
    +@pytest.fixture
    +def lean(tmp_path, monkeypatch):
    +    """The board's folder in a vault under tmp_path, of the repository `tmp_path / "repo"`."""
    +    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    +    monkeypatch.setattr("shutil.which", which_stub(False))
    +    folder = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
    +    folder.mkdir()
    +    (tmp_path / "repo").mkdir()
    +    monkeypatch.setattr(module, "canonical_root", lambda: tmp_path / "repo")
    +    write(folder, TODO, ARCHIVE)
    +    return folder
    +
    +
    +@pytest.fixture
    +def root(lean, tmp_path):
    +    return tmp_path / "repo"
    +
    +
    +@pytest.fixture
    +def say(lean, capsys):
    +    """One command, its one JSON line."""
    +
    +    def run(*argv):
    +        assert module.main(list(argv)) == 0
    +        out = capsys.readouterr().out
    +        assert out.count("\n") == 1, out
    +        assert "secret" not in out, "a text of the archive"
    +        return json.loads(out)
    +
    +    return run
    +
    +
    +def write(lean, todo=None, archive=None):
    +    for name, text in (("Todo", todo), ("Archive", archive)):
    +        if text is not None:
    +            (lean / f"{name}.md").write_bytes(text.encode("utf-8"))
    +
    +
    +def notes(lean):
    +    """The todo and the archive, as they stand on disk."""
    +    return tuple((lean / f"{name}.md").read_bytes().decode("utf-8") for name in ("Todo", "Archive"))
    +
    +
    +def ids(answer):
    +    return [entry["id"] for entry in answer["archived"]]
    +
    +
    +def reasons(answer):
    +    return {entry["id"]: entry["reason"] for entry in answer["kept"]}
    +
    +
    +def test_done_cards_go_under_their_heading_and_no_other_line_changes(lean, say):
    +    answer = say("archive")
    +    assert answer == {
    +        "ok": True,
    +        "archived": [
    +            {"id": "a-1", "section": "A Runtime"},
    +            {"id": "a-2", "section": "A Runtime"},
    +            {"id": "b-1", "section": "Deeper"},
    +        ],
    +        "kept": [],
    +        "dry_run": False,
    +    }
    +    todo, archive = notes(lean)
    +    assert todo == TODO.replace(A_1, "").replace(A_2, "").replace(B_1, "")
    +    old = "- [x] secret  [id:: a-9]\n"
    +    expected = ARCHIVE.replace(old, old + A_1 + A_2)
    +    assert archive == expected.replace("\n%% settings", f"\n### Deeper\n\n{B_1}\n%% settings")
    +    assert ids(say("archive")) == [] and notes(lean) == (todo, archive), "nothing is left to move"
    +
    +
    +def test_a_dry_run_names_the_same_cards_and_writes_nothing(lean, say, tmp_path):
    +    before = notes(lean)
    +    planned = say("archive", "--dry-run")
    +    assert planned.pop("dry_run") is True and notes(lean) == before
    +    assert not (tmp_path / "data").exists(), "not even the lock"
    +    done = say("archive")
    +    assert done.pop("dry_run") is False and done == planned
    +
    +
    +def test_what_stays_is_named_with_the_reason(lean, say):
    +    todo = """\
    +- [x] Decided  [id:: ent-1]
    +- [x] Half done  [id:: a-1]
    +\t- [x] below
    +\t\t1. [ ] further below
    +- [x] Twin  [id:: a-2]
    +- [x] Twin  [id:: a-2]
    +- [x] No id
    +- [-] Dropped  [id:: a-3]
    +- [x] Changed  [id:: a-9]
    +- [ ] Open  [id:: a-4]
    +"""
    +    write(lean, todo)
    +    answer = say("archive")
    +    assert answer["ok"] is True and answer["archived"] == []
    +    assert reasons(answer) == {
    +        "ent-1": "decision",
    +        "a-1": "open_subtask",
    +        "a-2": "duplicate_id",
    +        "a-9": "other_text",
    +    }
    +    assert notes(lean) == (todo, ARCHIVE)
    +
    +
    +def test_an_id_another_project_has_too_stays(monkeypatch, tmp_path, lean, say):
    +    write_vault(monkeypatch, tmp_path, TABLE + OTHER)
    +    other = tmp_path / "vault" / "Noo"
    +    other.mkdir()
    +    write(other, "- [ ] theirs  [id:: b-1]\n", "- [x] secret  [id:: a-2]\n")
    +    answer = say("archive")
    +    assert ids(answer) == ["a-1"]
    +    assert reasons(answer) == {"a-2": "duplicate_id", "b-1": "duplicate_id"}
    +
    +
    +def test_while_another_projects_note_is_unread_nothing_moves(monkeypatch, tmp_path, lean, say):
    +    write_vault(monkeypatch, tmp_path, TABLE + OTHER)
    +    unread = [f"ids_unreadable: Noo/{name}: FileNotFoundError" for name in ("Todo", "Archive")]
    +    for argv in (("archive",), ("archive", "--dry-run")):
    +        answer = say(*argv)
    +        assert (answer["ok"], answer["error"]) == (False, "; ".join(unread))
    +    assert notes(lean) == (TODO, ARCHIVE)
    +
    +
    +@pytest.fixture
    +def killed(monkeypatch, say):
    +    """`board archive` breaks off between the two notes."""
    +    calls = []
    +
    +    def once(path, build):
    +        calls.append(path)
    +        if len(calls) == 2:
    +            raise KeyboardInterrupt
    +        return write_note(path, build)
    +
    +    with monkeypatch.context() as patch:
    +        patch.setattr(archive_module, "write_note", once)
    +        with pytest.raises(KeyboardInterrupt):
    +            module.main(["archive"])
    +
    +
    +def test_a_call_killed_between_the_notes_is_ended_by_the_next_one(lean, say, killed):
    +    todo, archive = notes(lean)
    +    assert todo == TODO, "no card is missing"
    +    assert {"a-1", "a-2", "b-1"} <= Todo(archive).cards.keys()
    +    assert ids(say("archive", "--dry-run")) == ["a-1", "a-2", "b-1"]
    +    assert ids(say("archive")) == ["a-1", "a-2", "b-1"]
    +    left, after = Todo(notes(lean)[0]), Todo(notes(lean)[1])
    +    assert after.text == archive and not after.duplicates, "no card stands there twice"
    +    assert set(left.cards) == {"a-3"}
    +
    +
    +def test_a_pass_after_the_kill_leaves_the_half_moved_cards_alone(root, lean, say, killed):
    +    """It would write its own lines below them, and nobody could tell them from other cards."""
    +    answer = run_board(root=root, runner=git())
    +    assert answer is not None and answer["warnings"] == [
    +        f"duplicate_id: {task_id}: Lean/Todo, Lean/Archive" for task_id in ("a-1", "a-2", "b-1")
    +    ]
    +    todo = Todo(notes(lean)[0])
    +    assert all("".join(f"{line}\n" for line in todo.block(i)) == text for i, text in CARDS.items())
    +    assert say("move", "a-1", "open", "--reason", "x")["error"].startswith("duplicate_id: a-1: ")
    +    assert ids(say("archive")) == ["a-1", "a-2", "b-1"]
    +
    +
    +CARDS = {"a-1": A_1, "a-2": A_2, "b-1": B_1}
    +
    +
    +def test_an_open_card_somebody_copied_into_the_archive_is_a_doubled_one(root, lean):
    +    card = "- [ ] Open #lh  [id:: a-1]\n"
    +    write(lean, card, card)
    +    run_board(root=root)
    +    text = texts()["trouble"]["double"].format(notes="Lean/Archive")
    +    assert text in notes(lean)[0], "only a done card can be on its way"
    +
    +
    +def test_a_card_changed_after_the_kill_stays_and_is_named(lean, say, killed):
    +    archive = notes(lean)[1]
    +    write(lean, TODO.replace("\t- why", "\t- why not"))
    +    answer = say("archive")
    +    assert ids(answer) == ["a-2", "b-1"] and reasons(answer) == {"a-1": "other_text"}
    +    assert "\t- why not\n" in notes(lean)[0] and notes(lean)[1] == archive
    +
    +
    +@pytest.mark.parametrize("at", ["Archive", "Todo"])
    +def test_what_the_human_types_meanwhile_survives_in_both_notes(monkeypatch, lean, say, at):
    +    typed = []
    +
    +    def slow(path, build):
    +        def meanwhile(old):
    +            new = build(old)
    +            if path.stem == at and not typed:
    +                typed.append(path.write_bytes(path.read_bytes().replace(b"%%\n", b"%%\nmine\n")))
    +            return new
    +
    +        return write_note(path, meanwhile)
    +
    +    monkeypatch.setattr(archive_module, "write_note", slow)
    +    assert ids(say("archive")) == ["a-1", "a-2", "b-1"] and typed
    +    todo, archive = notes(lean)
    +    assert "mine\n" in (todo if at == "Todo" else archive)
    +    assert set(Todo(todo).cards) == {"a-3"} and set(CARDS) <= Todo(archive).cards.keys()
    +
    +
    +def test_a_card_changed_between_the_two_writes_is_not_lost(monkeypatch, lean, say):
    +    def slow(path, build):
    +        if path.stem == "Todo":
    +            write(lean, TODO.replace("\t- why", "\t- new thought"))
    +        return write_note(path, build)
    +
    +    monkeypatch.setattr(archive_module, "write_note", slow)
    +    answer = say("archive")
    +    assert ids(answer) == ["a-2", "b-1"] and reasons(answer) == {"a-1": "other_text"}
    +    assert "\t- new thought\n" in notes(lean)[0]
    +
    +
    +def test_line_ends_and_the_missing_last_one_stay(lean, say):
    +    write(lean, "## A\r\n\r\n- [ ] Stays  [id:: a-3]\r\n- [x] Goes  [id:: a-1]", "## A\n\nmine")
    +    assert ids(say("archive")) == ["a-1"]
    +    assert notes(lean) == (
    +        "## A\r\n\r\n- [ ] Stays  [id:: a-3]\r\n",
    +        "## A\n\nmine\n\n- [x] Goes  [id:: a-1]",
    +    )
    +    write(lean, "- [x] Goes  [id:: a-2]\r\n\t- below\r\n", "")
    +    assert ids(say("archive")) == ["a-2"]
    +    assert notes(lean) == ("", "- [x] Goes  [id:: a-2]\r\n\t- below\r\n")
    +
    +
    +@pytest.mark.parametrize(
    +    ("archive", "expected"),
    +    [
    +        ("", "### A\n\n{card}"),
    +        ("## A\n", "## A\n\n{card}"),
    +        ("## A\n\nx\n\n### a\n\n- y\n\n## B\n", "## A\n\nx\n\n### a\n\n- y\n{card}\n## B\n"),
    +        ("## A\n## B\n", "## A\n\n{card}\n## B\n"),
    +        ("text\n\n\n", "text\n\n### A\n\n{card}\n\n"),
    +        ("%% one line %%\n", "### A\n\n{card}\n%% one line %%\n"),
    +        ("50 %%\n", "50 %%\n\n### A\n\n{card}"),
    +    ],
    +)
    +def test_where_a_card_goes(lean, say, archive, expected):
    +    card = "- [x] Goes  [id:: a-1]\n"
    +    write(lean, f"### A\n\n{card}", archive)
    +    assert ids(say("archive")) == ["a-1"]
    +    assert notes(lean) == ("### A\n\n", expected.format(card=card))
    +
    +
    +@pytest.mark.parametrize(
    +    ("archive", "expected"),
    +    [
    +        ("---\nx: 1\n---\n## A\n", "---\nx: 1\n---\n\n{card}\n## A\n"),
    +        ("## A\n\n- y\n\n## B\n", "{card}\n## A\n\n- y\n\n## B\n"),
    +    ],
    +    ids=["below the frontmatter", "above the first line"],
    +)
    +def test_a_card_without_a_heading_goes_before_the_first_one(lean, say, archive, expected):
    +    write(lean, B_1, archive)
    +    assert say("archive")["archived"] == [{"id": "b-1", "section": None}]
    +    assert notes(lean) == ("", expected.format(card=B_1))
    +
    +
    +def test_a_card_that_would_be_no_task_in_the_archive_stays(lean, say):
    +    write(lean, archive="```\nsecret, and nobody closed this\n")
    +    before = notes(lean)
    +    error = "archive_unclear: a-1, a-2, b-1 would be no task there"
    +    for argv in (("archive", "--dry-run"), ("archive",)):
    +        answer = say(*argv)
    +        assert (answer["ok"], answer["error"]) == (False, error) and notes(lean) == before
    +
    +
    +@pytest.mark.parametrize("name", ["Todo", "Archive"])
    +def test_a_note_that_is_missing_or_unreadable_stops_it_without_a_word_of_it(lean, say, name):
    +    path = lean / f"{name}.md"
    +    others = [note for note in lean.iterdir() if note != path]
    +    before = [note.read_bytes() for note in others]
    +    for text in (None, b"- [x] secret \xff  [id:: a-1]\n"):
    +        path.unlink()
    +        if text is not None:
    +            path.write_bytes(text)
    +        for argv in (("archive",), ("archive", "--dry-run")):
    +            answer = say(*argv)
    +            assert answer["ok"] is False and "a-1" not in answer["error"]
    +        assert path.exists() is (text is not None)
    +        path.write_bytes(b"")
    +    assert [note.read_bytes() for note in others] == before
    +
    +
    +def test_it_waits_for_the_lock_of_the_board(monkeypatch, root, say, lean):
    +    monkeypatch.setattr("lean_herdr.board.vaultfs.LOCK_TIMEOUT_S", 0.0)
    +    with vault_lock(state_dir(root).parent.parent):
    +        assert say("archive")["error"].startswith("vault_busy: ")
    +        assert notes(lean) == (TODO, ARCHIVE)
    +        assert say("archive", "--dry-run")["ok"] is True
    +
    +
    +def test_without_a_board_there_is_nothing_to_move(monkeypatch, tmp_path, say):
    +    write_vault(monkeypatch, tmp_path, "")
    +    assert say("archive") == {"ok": True, "archived": [], "kept": [], "dry_run": False}
    +
    +
    +def test_an_archived_card_settles_a_dependency_and_comes_back_through_no_pass(root, lean, say):
    +    order(state_dir(root), "o-1", "plan", spec=SPEC)
    +    runner = git("[a-1, b-1]")
    +    say("archive")
    +    for only in (None, "shop"):
    +        answer = run_board(root=root, only=only, runner=runner)
    +        assert answer == {"ok": True, "moved": []}, only
    +    todo = Todo(notes(lean)[0], elsewhere={"a-1"})
    +    assert set(todo.cards) == {"a-3"} and not todo.cards.lost and "(" not in todo.block("a-3")[0]
    +
    +
    +def test_a_run_nobody_can_read_any_more_is_told_until_its_last_card_is_archived(root, lean, say):
    +    """Its cards are out of the way: nobody has to look after that run."""
    +    order(state_dir(root), "o-1", "plan", spec=SPEC)
    +    broken = Repo(
    +        {f"plan/shop:{PLAN_FILE}": "x", f"main:{SPEC}": "---\ntasks: [a-1, a-3]\n---\n"},
    +        {"clean": CLEAN},
    +    )
    +    say("archive")
    +    for tasks, count in (("a-1, a-3", 1), ("a-1, b-1", 0)):
    +        broken.files[f"main:{SPEC}"] = f"---\ntasks: [{tasks}]\n---\n"
    +        answer = run_board(root=root, runner=broken)
    +        assert answer is not None and len(answer.get("warnings", [])) == count, tasks
    +
    +
    +def test_an_error_of_the_file_system_names_its_kind_alone(monkeypatch, lean):
    +    def full(*_a):
    +        raise OSError("secret")
    +
    +    monkeypatch.setattr(archive_module, "write_note", full)
    +    with pytest.raises(VaultError, match=r"^archive_failed: OSError$"):
    +        archive_module.archive_done(root=lean.parents[1] / "repo")

`tests/test_board_todo.py`:

    diff --git a/tests/test_board_todo.py b/tests/test_board_todo.py
    index 78f1e41..e8e507a 100644
    --- a/tests/test_board_todo.py
    +++ b/tests/test_board_todo.py
    @@ -313,3 +313,11 @@ def test_an_agents_text_is_one_plain_line():
         assert clean(text) == ("a ((Note)) !((x)) '= 1' '''js (id: a-1) (k: v) ‹b› %c% https: //x.y")
         assert len(clean("x" * 500)) == TEXT_MAX and clean("x" * 500).endswith("…")
         assert clean("x" * TEXT_MAX) == "x" * TEXT_MAX
    +
    +
    +def test_a_note_that_lost_its_last_card_keeps_the_end_of_the_line_before():
    +    todo = Todo("- [ ] stays  [id:: a-1]\n- [x] goes  [id:: a-2]")
    +    todo.cut("a-2")
    +    assert todo.text == "- [ ] stays  [id:: a-1]\n"
    +    todo.add_line("a-1", "more")
    +    assert todo.text == "- [ ] stays  [id:: a-1]\n\t- more\n"

`tests/test_roles.py`:

    diff --git a/tests/test_roles.py b/tests/test_roles.py
    index baf583d..e07839c 100644
    --- a/tests/test_roles.py
    +++ b/tests/test_roles.py
    @@ -262,6 +262,14 @@ def test_orchestrator_answers_about_tasks_from_board_list():
             assert part in text, part
     
     
    +def test_orchestrator_archives_what_is_done_once_before_a_run_and_never_waits_for_it():
    +    text = _text("orchestrator")
    +    assert text.count("board archive") == 1, "named at one place"
    +    before = "Once per run, before the first order of a new one, clear the board of what is done: "
    +    assert f"{before}lean-herdr board archive" in text
    +    assert "Whatever it answers, an error too, the run goes on" in text
    +
    +
     def test_orchestrator_knows_a_plan_the_human_approved():
         text = _text("orchestrator")
         for part in (

`tests/test_worker_permissions.py`:

    diff --git a/tests/test_worker_permissions.py b/tests/test_worker_permissions.py
    index 65e70ce..6a41833 100644
    --- a/tests/test_worker_permissions.py
    +++ b/tests/test_worker_permissions.py
    @@ -247,7 +247,8 @@ def test_no_worker_may_touch_the_board(gate_root):
         """lean-herdr moves a run's cards itself; everything else about the todo goes through the
         orchestrator."""
         for role in WORKERS:
    -        for command in ("sync", "show b-1", "move b-1 done --reason x", "add --title x"):
    +        commands = ("sync", "show b-1", "move b-1 done --reason x", "add --title x", "archive")
    +        for command in commands:
                 assert not may(role, f"lean-herdr board {command}", gate_root), f"{role}: {command}"
             named = [rule for rule in claude_rules(role, "allow", gate_root) if "board" in rule]
             assert not named, f"claude/{role}.json: {named}"
    @@ -630,6 +631,7 @@ def test_the_orchestrator_steers_a_plan_and_fetches_no_brief(gate_root):
             "lean-herdr board show *",
             "lean-herdr board move *",
             "lean-herdr board add *",
    +        "lean-herdr board archive *",
         ):
             for command in samples(pattern):
                 assert may("orchestrator", command, gate_root), (
    @@ -723,6 +725,7 @@ CLAUDE_ORCHESTRATOR_ALLOW = [
         "Bash(lean-herdr board show:*)",
         "Bash(lean-herdr board move:*)",
         "Bash(lean-herdr board add:*)",
    +    "Bash(lean-herdr board archive:*)",
         "Bash(herdr worktree list:*)",
         "Bash(herdr workspace report-metadata:*)",
         "Bash(wt:*)",

Run `uv run pytest --continue-on-collection-errors tests/test_board_archive.py tests/test_board_todo.py tests/test_roles.py tests/test_worker_permissions.py`.
Expected: 6 failed, 284 passed, 1 error. The error is `tests/test_board_archive.py`, which imports the new module and holds the tests of points 1 to 7.

### Step 2 — implementation

`.lean-ctx/lean-herdr/claude/orchestrator.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/orchestrator.json b/.lean-ctx/lean-herdr/claude/orchestrator.json
    index 215325b..27b147a 100644
    --- a/.lean-ctx/lean-herdr/claude/orchestrator.json
    +++ b/.lean-ctx/lean-herdr/claude/orchestrator.json
    @@ -27,6 +27,7 @@
           "Bash(lean-herdr board show:*)",
           "Bash(lean-herdr board move:*)",
           "Bash(lean-herdr board add:*)",
    +      "Bash(lean-herdr board archive:*)",
           "Bash(herdr worktree list:*)",
           "Bash(herdr workspace report-metadata:*)",
           "Bash(wt:*)",

`.lean-ctx/lean-herdr/roles/orchestrator.md`:

    diff --git a/.lean-ctx/lean-herdr/roles/orchestrator.md b/.lean-ctx/lean-herdr/roles/orchestrator.md
    index 3a7afe9..57c3cda 100644
    --- a/.lean-ctx/lean-herdr/roles/orchestrator.md
    +++ b/.lean-ctx/lean-herdr/roles/orchestrator.md
    @@ -316,6 +316,13 @@ order and without a plan review. `reason: plan_changed` means the plan on the br
     the approved one: escalate, and order no new plan. You never run `lean-herdr plan adopt`: only the
     human or their planning session approves a plan.
     
    +Once per run, before the first order of a new one, clear the board of what is done:
    +
    +    lean-herdr board archive
    +
    +It moves every task on `done` into the archive note. Whatever it answers, an error too, the run goes on:
    +tell the human the `error`, or the ids in `kept` with their `reason`, and start.
    +
     You count nothing yourself: the order log is the state, and one call names the next step.
     The loop is not polling — every turn of it waits inside `dispatch --await`.
     

`.lean-ctx/lean-herdr/templates.lock.json`:

    diff --git a/.lean-ctx/lean-herdr/templates.lock.json b/.lean-ctx/lean-herdr/templates.lock.json
    index 1b06b77..698b272 100644
    --- a/.lean-ctx/lean-herdr/templates.lock.json
    +++ b/.lean-ctx/lean-herdr/templates.lock.json
    @@ -7,13 +7,13 @@
         ".lean-ctx/lean-herdr/briefs/plan.lmd.md": "7b54e3b07a67cd35750b19ec49b2a80e10c3deb7da66cacee617819749c541aa",
         ".lean-ctx/lean-herdr/briefs/review.lmd.md": "7258375e7ad9e5c2ef7cd7953d2b74425a7a0f958c72c0ff4725658f5fc1ca8b",
         ".lean-ctx/lean-herdr/claude/builder.json": "2d212196bb56e012ae49ccbf0d76a54e2d36f5adfe335ddb4da49ed182cb9aa7",
    -    ".lean-ctx/lean-herdr/claude/orchestrator.json": "074e874b62b23c4b26c235fc96dd43783ec4dc466ca935561d5d781f58147c3d",
    +    ".lean-ctx/lean-herdr/claude/orchestrator.json": "dbb0ea0133e3f3b13eb24c4891c9f2963b5fce3ba615c73ee7a1f884a9fcb376",
         ".lean-ctx/lean-herdr/claude/plan-reviewer.json": "61c07aaef704be0496233d75c8465ce2a7f5d557034669a484c5ed07594d1864",
         ".lean-ctx/lean-herdr/claude/plan-writer.json": "ea4879484fc5634241470d3439c55aba9428ba4077d185439fbc3c6e90a1349d",
         ".lean-ctx/lean-herdr/claude/reviewer.json": "c472b17749a3a7ec202083238d56e35fec2349c05b692178bc4ea3adda837694",
         ".lean-ctx/lean-herdr/config.toml": "a00248aeb4239da213ce7a7fa78d3dc60f1119f59e690b6878d2037d49b9bbc3",
         ".lean-ctx/lean-herdr/roles/builder.md": "3f47e9a15fcf061e4d57bf28e22103c691aed9e0ab710f71bf0487d8c21c51c0",
    -    ".lean-ctx/lean-herdr/roles/orchestrator.md": "1234518de24648bc2758523baca5a66fabb8cc70b4efe4c603e834d5b6557813",
    +    ".lean-ctx/lean-herdr/roles/orchestrator.md": "7d157b5671fcb697820b5816659425be4d614177820926d243ed87518c5b0ec0",
         ".lean-ctx/lean-herdr/roles/plan-reviewer.md": "a3899a73c8869ce1400a3bb08854795eba1839b131291eb52223bd9d23795018",
         ".lean-ctx/lean-herdr/roles/plan-writer.md": "1c44210f847759257c70f9df006e2f080ea4c9ecf68c0ec82a23673030539be3",
         ".lean-ctx/lean-herdr/roles/reviewer.md": "aa85fd2a917a36600dba6f0a5eda2f9764135b177c19b07da2606f46fe9f3dcc",
    @@ -22,7 +22,7 @@
         ".lean-ctx/lean-md/herdr-recipes.lmd.md": "275a17c6012462b2046a6baff7d4276515971f550c90f3d9067ec37ad4ed6013",
         ".lean-ctx/lean-md/lang/python.lmd.md": "f5e1a2ca72e61abfa4a62d7915ddc5e7b92bf72c90007d9ae18603e1ac57ca88",
         ".opencode/plugins/lean-ctx-policy/index.js": "0cf7f68a31acc2012b7d6b5f23cf510f6d130a65031a6773c5e5b3c8b65606e9",
    -    "opencode.jsonc": "2ef46da22659af9e2e712abab394c9a6b97dcb117cd3d2d14f5ec79e5c63d541"
    +    "opencode.jsonc": "786bad702d66584263ff0e0eed61c98748945050e65f952372c67d4727f5fcfc"
       },
       "values": {
         "lint": "uv run ruff check",

`README.md`:

    diff --git a/README.md b/README.md
    index a88e5e8..76d39c8 100644
    --- a/README.md
    +++ b/README.md
    @@ -520,7 +520,7 @@ repository, by the name of its directory:
         # <vault>/.lean-ctx/lean-herdr/config.toml
         [board.<repo>]
         todo = "Project/Todo.md"            # the board
    -    archive = "Project/Archive.md"      # read for its ids alone
    +    archive = "Project/Archive.md"      # where `board archive` puts what is done
         solo = "Project/Single orders.md"   # written whole by lean-herdr
         tag = "#lh/<name>"                  # optional; without it `#lh`
         branch_tag = "#branch"              # optional; see The work branch
    @@ -593,8 +593,8 @@ here with this project's next pass. Archives are not asked whether a task is don
     at most four lines of its own: the run, a question, a trouble and that reason. Every other line is
     yours, and so are tasks without an id, subtasks and `ent-` tasks. It also sets the board's
     `tag`, on `ent-` tasks too. A tag `#lh` or one below `#lh/` that stands there already is replaced in its
    -place, and several of them become one; every other tag is yours, and so is what a code span quotes. The
    -archive note is never rewritten.
    +place, and several of them become one; every other tag is yours, and so is what a code span quotes. A
    +pass never writes the archive note, `board archive` alone does.
     
         lean-herdr board sync                               # one pass by hand
         lean-herdr board list [--column <column>] [--section "<heading>"] [--type <type>]
    @@ -604,6 +604,20 @@ archive note is never rewritten.
         lean-herdr board move <id> <column> --reason "…"    # refused when something is missing
         lean-herdr board add --section "<heading>" --title "…" --done-when "…" [--prefix <letters>]
                              [--type <type>] [--priority <priority>]
    +    lean-herdr board archive [--dry-run]                # what is done goes into the archive note
    +
    +`board archive` moves every task on `done`, with everything indented below it, out of the todo into the
    +archive note: under the heading of the same name, which it adds at the end if there is none, and
    +character for character. No other line of the two notes changes, in either of them. Dropped tasks, tasks without an id
    +and `ent-` tasks stay. `archived` names the tasks that went and their headings, `kept` those on `done` that
    +stay, each with its `reason`: `decision` (an `ent-` task), `duplicate_id`, `open_subtask` (a task below it
    +is not done), `other_text` (the archive has this id with another text: compare the two, and delete
    +one). It writes the archive first and the todo second. Killed in between, the next call takes out of the
    +todo what the archive already has; until then a pass leaves these tasks as they are and warns of
    +`duplicate_id`. While a note of the vault cannot be read (`ids_unreadable`), nothing moves. No answer
    +holds a text of a note. `--dry-run` answers the same and writes nothing. A dependency on an archived task
    +stays settled. The orchestrator calls it once before the first order of a new run, and goes on whatever it
    +answers.
     
     `board list` changes nothing. `counts` has the number of tasks per column, `tasks` one entry per task in
     the order of the todo: its heading (`section`), its run, the dependencies that are not done (`waits_for`),
    @@ -888,7 +902,7 @@ its `ctx_execute`, which runs arbitrary code, and denies `herdr agent`,
     pane, and it pushes through `lean-herdr plan land` alone. It grants the commands of its job:
     `lean-herdr dispatch`, `lean-herdr plan next`, `show`, `check` and `land`, `lean-herdr release` (the
     look alone: `--approve` is yours), `lean-herdr overview`,
    -`lean-herdr board list`, `show`, `move` and `add`,
    +`lean-herdr board list`, `show`, `move`, `add` and `archive`,
     `herdr worktree list`, `herdr workspace report-metadata`, `wt`, `git status`,
     `git log` and lean-ctx's other tools.
     

`lean_herdr/board/archive.py`:

    diff --git a/lean_herdr/board/archive.py b/lean_herdr/board/archive.py
    new file mode 100644
    index 0000000..1c8497a
    --- /dev/null
    +++ b/lean_herdr/board/archive.py
    @@ -0,0 +1,157 @@
    +"""`lean-herdr board archive`: the done cards go from the todo into the board's archive note.
    +
    +First the archive, then the todo. Killed in between, a card stands in both, and the next call takes
    +it out of the todo; at no time does it stand in neither. This is no pass over the board: every
    +line but the ones that move stays as it is. Ids, headings and reasons are all that leaves here, never
    +a text of a note, not even in an error.
    +"""
    +
    +from __future__ import annotations
    +
    +from dataclasses import dataclass, field
    +from pathlib import Path
    +from typing import Any
    +
    +from lean_herdr.board.columns import DECISION, DONE
    +from lean_herdr.board.config import BoardPaths, board_paths
    +from lean_herdr.board.ids import VaultIds, vault_ids
    +from lean_herdr.board.todo import Card, Todo, task_ids
    +from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
    +from lean_herdr.orders.orderlog import state_dir
    +from lean_herdr.settings import SettingsError
    +
    +
    +@dataclass
    +class _Sorted:
    +    """The done cards of the todo, by what is to happen to them."""
    +
    +    #: Not in the archive yet.
    +    new: list[Card] = field(default_factory=list)
    +    #: In the archive already, char for char: a call was killed before it wrote the todo.
    +    there: list[Card] = field(default_factory=list)
    +    #: They stay, each with the reason.
    +    kept: list[tuple[Card, str]] = field(default_factory=list)
    +
    +
    +def _note(path: Path) -> Todo:
    +    """A note with its own line ends, which `read_text` would lose."""
    +    return Todo(path.read_bytes().decode("utf-8"))
    +
    +
    +def _sort(todo: Todo, archive: Todo, ids: VaultIds) -> _Sorted:
    +    found, taken = _Sorted(), set(task_ids(archive.text))
    +    for card in todo.cards.values():
    +        if card.mark != DONE:
    +            continue
    +        if card.id.startswith(DECISION):
    +            found.kept.append((card, "decision"))
    +        elif card.id in todo.duplicates or ids.strangers(card.id):
    +            found.kept.append((card, "duplicate_id"))
    +        elif todo.has_open_subtask(card.id):
    +            found.kept.append((card, "open_subtask"))
    +        elif card.id not in taken:
    +            found.new.append(card)
    +        elif _same(card.id, todo, archive):
    +            found.there.append(card)
    +        else:
    +            found.kept.append((card, "other_text"))
    +    return found
    +
    +
    +def _same(task_id: str, todo: Todo, archive: Todo) -> bool:
    +    """Whether the archive has exactly this card, and once."""
    +    return (
    +        task_id in archive.cards
    +        and task_id not in archive.duplicates
    +        and archive.block(task_id) == todo.block(task_id)
    +    )
    +
    +
    +def _fill(archive: Todo, todo: Todo, ids: VaultIds) -> None:
    +    """Put every card that goes into the archive in memory, or fail if one would be none there."""
    +    new = _sort(todo, archive, ids).new
    +    for card in new:
    +        archive.take_over(todo, card)
    +    # Behind a code block nobody closed, for one, a task is only text.
    +    lost = [card.id for card in new if not _same(card.id, todo, archive)]
    +    if lost:
    +        raise VaultError(f"archive_unclear: {', '.join(lost)} would be no task there")
    +
    +
    +def _into_archive(paths: BoardPaths, ids: VaultIds) -> None:
    +    def build(old: str | None) -> str:
    +        if old is None:
    +            raise VaultError(f"archive_missing: {paths.archive.name}")
    +        archive = Todo(old)
    +        _fill(archive, _note(paths.todo), ids)
    +        return archive.text
    +
    +    write_note(paths.archive, build)
    +
    +
    +def _out_of_todo(paths: BoardPaths, ids: VaultIds) -> dict[str, Any]:
    +    """Only what the archive has on disk by now goes. A card somebody changed since then stays, and
    +    one that came to done since then waits for the next call."""
    +    answer: dict[str, Any] = {}
    +
    +    def build(old: str | None) -> str:
    +        nonlocal answer
    +        if old is None:
    +            raise VaultError(f"todo_missing: {paths.todo.name}")
    +        todo = Todo(old)
    +        found = _sort(todo, _note(paths.archive), ids)
    +        answer = _answer(todo, found.there, found.kept)
    +        for card in found.there:
    +            todo.cut(card.id)
    +        return todo.text
    +
    +    write_note(paths.todo, build)
    +    return answer
    +
    +
    +def _answer(todo: Todo, gone: list[Card], kept: list[tuple[Card, str]]) -> dict[str, Any]:
    +    def named(card: Card) -> dict[str, Any]:
    +        return {"id": card.id, "section": todo.heading(card)}
    +
    +    return {
    +        "ok": True,
    +        "archived": [named(card) for card in gone],
    +        "kept": [{**named(card), "reason": reason} for card, reason in kept],
    +    }
    +
    +
    +def _archive(root: Path, paths: BoardPaths, *, dry_run: bool) -> dict[str, Any]:
    +    ids = vault_ids(root.name, paths)
    +    if ids.problems:
    +        # An id in there could be one of these cards.
    +        return {"ok": False, "error": "; ".join(ids.problems)}
    +    if not dry_run:
    +        _into_archive(paths, ids)
    +        return _out_of_todo(paths, ids)
    +    # The same two steps in memory, so it refuses what the real call would refuse.
    +    todo, archive = _note(paths.todo), _note(paths.archive)
    +    _fill(archive, todo, ids)
    +    found = _sort(todo, archive, ids)
    +    return _answer(todo, found.there, found.kept)
    +
    +
    +def archive_done(*, root: Path, dry_run: bool = False) -> dict[str, Any]:
    +    """Move every done card into the archive, or name what would move and write nothing at all.
    +
    +    A repository without a board has nothing to move, which is no error.
    +    """
    +    paths = board_paths(root.name)
    +    answer: dict[str, Any] = {"ok": True, "archived": [], "kept": []}
    +    try:
    +        if paths is not None and dry_run:
    +            answer = _archive(root, paths, dry_run=True)
    +        elif paths is not None:
    +            # The one lock of all projects, as for a pass.
    +            with vault_lock(state_dir(root).parent.parent):
    +                answer = _archive(root, paths, dry_run=False)
    +    except VaultError, SettingsError:
    +        raise
    +    except Exception as exc:
    +        # A decoding error quotes the note.
    +        raise VaultError(f"archive_failed: {type(exc).__name__}") from exc
    +    return {**answer, "dry_run": dry_run}

`lean_herdr/board/board.py`:

    diff --git a/lean_herdr/board/board.py b/lean_herdr/board/board.py
    index d3cda86..518e5d4 100644
    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -1,7 +1,7 @@
    -"""`lean-herdr board sync | list | show | move | add`: the vault's todo as a kanban board.
    +"""`lean-herdr board sync | list | show | move | add | archive`: the vault's todo as a kanban board.
     
    -One JSON line with `ok`, exit ALWAYS 0. Every command but `list` and `show` is one pass over the whole
    -todo, with the command's own change on top: read and written under one lock.
    +One JSON line with `ok`, exit ALWAYS 0. `sync`, `move` and `add` are one pass over the whole todo, with
    +the command's own change on top: read and written under one lock. `archive` is a module of its own.
     """
     
     from __future__ import annotations
    @@ -20,6 +20,7 @@ from typing import Any
     from lean_herdr.adapters.bus import BusError, canonical_root
     from lean_herdr.adapters.herdr import Herdr
     from lean_herdr.board import memory
    +from lean_herdr.board.archive import archive_done
     from lean_herdr.board.columns import (
         COLUMNS,
         DECISION,
    @@ -93,15 +94,22 @@ def all_warnings(state: Pass, only: str | None) -> list[str]:
     
         That a spec names no task, or one that is not there, is told in an answer about that very
         run and nowhere else (spec 4). A run that cannot be read is told by a pass over all, too.
    +    A card in the board's archive is no concern of either.
         """
         runs = state.runs
    -    found = [text for slug, text in runs.unread.items() if only in (None, slug)]
    +    found = [
    +        text
    +        for slug, text in runs.unread.items()
    +        if only in (None, slug) and not _put_away(state, slug)
    +    ]
         if only is not None:
             found += [runs.no_tasks[only]] if only in runs.no_tasks else []
             found += [
                 f"unknown_task: {only}: {t}"
                 for t in runs.tasks.get(only, ())
    -            if t not in state.todo.cards and _refusal(state.todo, t) is None
    +            if t not in state.todo.cards
    +            and not state.ids.in_archive(t)
    +            and _refusal(state.todo, t) is None
             ]
         found += _redirected(state, only)
         # First of all what no run is to blame for: nothing else tells the human.
    @@ -111,6 +119,13 @@ def all_warnings(state: Pass, only: str | None) -> list[str]:
         return [*twice, *lines, *state.ids.problems, *damaged, *found]
     
     
    +def _put_away(state: Pass, slug: str) -> bool:
    +    """Whether every task of a run has left the todo for the board's archive."""
    +    tasks = state.runs.tasks.get(slug, ())
    +    gone = (t not in state.todo.cards and state.ids.in_archive(t) for t in tasks)
    +    return bool(tasks) and all(gone)
    +
    +
     def _redirected(state: Pass, only: str | None) -> list[str]:
         """Runs whose cards name another branch by now. The recorded target holds to the end."""
         tags = state.todo.branch_tags(state.paths.branch_tag)
    @@ -200,6 +215,7 @@ def update_todo(
                 state.todo = _read(old, state.ids)
             state.memory = memory.load(home)
             state.doubled = state.ids.doubled(state.todo)
    +        half_moved = state.ids.half_moved(state.todo)
             unread = set(filter(state.runs.is_unknown, state.todo.cards))
             state.changes = settle(
                 state.todo,
    @@ -207,6 +223,7 @@ def update_todo(
                 state.runs.by_task,
                 unknown=unread,
                 doubled=state.doubled,
    +            half_moved=half_moved,
                 tag=state.paths.tag,
                 today=state.today,
             )
    @@ -221,6 +238,7 @@ def update_todo(
                     state.changes,
                     unknown=unread,
                     doubled=state.doubled,
    +                half_moved=half_moved,
                 )
             return state.todo.text
     
    @@ -424,6 +442,8 @@ def build_parser() -> argparse.ArgumentParser:
         add.add_argument("--prefix", help="the letters of the id, if the section's tasks do not tell")
         add.add_argument("--type", help="one of the types in the board's table")
         add.add_argument("--priority", help=", ".join(PRIORITIES))
    +    away = commands.add_parser("archive", help="move every done task into the archive note")
    +    away.add_argument("--dry-run", action="store_true", help="name them and write nothing")
         return p
     
     
    @@ -456,6 +476,8 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
                 priority=args.priority,
                 ranked=args.ranked,
             )
    +    if args.command == "archive":
    +        return archive_done(root=root, dry_run=args.dry_run)
         act: Act | None = None
         if args.command == "move":
             if not args.reason.strip():

`lean_herdr/board/columns.py`:

    diff --git a/lean_herdr/board/columns.py b/lean_herdr/board/columns.py
    index 3dc0ca5..7299c37 100644
    --- a/lean_herdr/board/columns.py
    +++ b/lean_herdr/board/columns.py
    @@ -275,6 +275,7 @@ def settle(
         *,
         unknown: Collection[str] = (),
         doubled: Mapping[str, Sequence[str]] | None = None,
    +    half_moved: Collection[str] = (),
         tag: str = TAG,
         today: str,
     ) -> list[Change]:
    @@ -286,16 +287,19 @@ def settle(
         they keep their column and their lines until it can. `doubled` are tasks whose id another
         task carries too, with the notes it stands in: nobody can tell which one a run or a move
         means, so they stay where they are, and what happened meanwhile is judged afterwards.
    +    `half_moved` are tasks on their way into the archive: not a character of theirs changes.
         `tag` is the board's own: every card carries it.
         """
         changes: list[Change] = []
         for task_id in list(todo.cards):
    +        if task_id in half_moved:
    +            continue
             todo.tag(task_id, tag)
             if task_id.startswith(DECISION) or task_id in unknown or task_id in (doubled or {}):
                 continue
             entry = memory.setdefault(task_id, entry_of(None))
             changes += _moves(todo, todo.cards[task_id], entry, runs.get(task_id), today=today)
    -    tell(todo, memory, runs, changes, unknown=unknown, doubled=doubled)
    +    tell(todo, memory, runs, changes, unknown=unknown, doubled=doubled, half_moved=half_moved)
         return changes
     
     
    @@ -307,6 +311,7 @@ def tell(
         *,
         unknown: Collection[str] = (),
         doubled: Mapping[str, Sequence[str]] | None = None,
    +    half_moved: Collection[str] = (),
     ) -> None:
         """Bring what lean-herdr says on and below every card up to date. Moves nothing.
     
    @@ -316,6 +321,8 @@ def tell(
         # Of a card still marked as sent back, the last change is the one that sent it.
         sent = {change.task: change.reason for change in changes}
         for task_id in list(todo.cards):
    +        if task_id in half_moved:
    +            continue
             decision = task_id.startswith(DECISION)
             others = (doubled or {}).get(task_id, ())
             if task_id in unknown and not decision:

`lean_herdr/board/ids.py`:

    diff --git a/lean_herdr/board/ids.py b/lean_herdr/board/ids.py
    index dc7e9e4..26176d5 100644
    --- a/lean_herdr/board/ids.py
    +++ b/lean_herdr/board/ids.py
    @@ -1,14 +1,17 @@
     """Which ids the vault has given away, over every board in it (spec 5.5).
     
     The Tasks plugin knows no projects: an id on two tasks anywhere in the vault is one too many.
    -Ids, the marks of open tasks and names of notes are all that leaves here, never a text.
    +Ids, the marks of open tasks, names of notes and digests of archived cards are all that leaves
    +here, never a text.
     """
     
     from __future__ import annotations
     
     from dataclasses import dataclass, field
    +from hashlib import sha256
     from pathlib import Path
     
    +from lean_herdr.board.columns import DECISION, DONE
     from lean_herdr.board.config import BoardPaths, other_boards
     from lean_herdr.board.todo import Todo, ids_in, open_marks, task_ids
     
    @@ -19,6 +22,8 @@ class VaultIds:
     
         #: The todo at hand, as a note is named to the human.
         own: str
    +    #: The archive note of the same board.
    +    archive: str = ""
         #: An id, and the notes with a task that carries it.
         notes: dict[str, list[str]] = field(default_factory=dict)
         #: Every id that stands anywhere in them: a new one must not repeat any.
    @@ -28,12 +33,36 @@ class VaultIds:
         open_marks: dict[str, str] = field(default_factory=dict)
         #: What could not be read. While there is one, no id is sure to be free.
         problems: list[str] = field(default_factory=list)
    +    #: The digest of every card in the board's own archive.
    +    archived: dict[str, str] = field(default_factory=dict)
     
         @property
         def elsewhere(self) -> set[str] | None:
             """Every id outside the todo at hand. None: a note went unread, so one may be missing."""
             return None if self.problems else self.taken
     
    +    def in_archive(self, task_id: str) -> bool:
    +        """Whether the board's own archive has a task with this id."""
    +        return self.archive in self.notes.get(task_id, ())
    +
    +    def strangers(self, task_id: str) -> list[str]:
    +        """The notes with a task of this id, the board's own two left out."""
    +        return [note for note in self.notes.get(task_id, ()) if note != self.archive]
    +
    +    def half_moved(self, todo: Todo) -> set[str]:
    +        """The cards `board archive` has put into the archive and not yet taken out of the todo.
    +
    +        It finds them again by their text, so a pass must not touch them."""
    +        return {
    +            card.id
    +            for card in todo.cards.values()
    +            if card.mark == DONE
    +            and not card.id.startswith(DECISION)
    +            and card.id not in todo.duplicates
    +            and not self.strangers(card.id)
    +            and self.archived.get(card.id) == _digest(todo, card.id)
    +        }
    +
         def doubled(self, todo: Todo) -> dict[str, list[str]]:
             """The todo's tasks whose id is not theirs alone, and the notes of the other ones."""
             found = {}
    @@ -44,6 +73,10 @@ class VaultIds:
             return found
     
     
    +def _digest(todo: Todo, task_id: str) -> str:
    +    return sha256("\n".join(todo.block(task_id)).encode("utf-8")).hexdigest()
    +
    +
     def _name(path: Path, vault: Path) -> str:
         return path.relative_to(vault).with_suffix("").as_posix()
     
    @@ -51,7 +84,7 @@ def _name(path: Path, vault: Path) -> str:
     def vault_ids(repo: str, paths: BoardPaths) -> VaultIds:
         """Every todo and archive of the vault but the todo of `repo` itself."""
         vault, others, broken = other_boards(repo)
    -    found = VaultIds(own=_name(paths.todo, vault))
    +    found = VaultIds(own=_name(paths.todo, vault), archive=_name(paths.archive, vault))
         found.problems += [f"ids_unreadable: {text}" for text in broken]
         notes = [paths.archive, *(note for other in others for note in (other.todo, other.archive))]
         todos = {other.todo for other in others}
    @@ -61,13 +94,17 @@ def vault_ids(repo: str, paths: BoardPaths) -> VaultIds:
                 continue
             name = _name(note, vault)
             try:
    -            text = note.read_text(encoding="utf-8")
    +            text = note.read_bytes().decode("utf-8")
             except (OSError, UnicodeError) as exc:
                 found.problems.append(f"ids_unreadable: {name}: {type(exc).__name__}")
                 continue
             found.taken.update(ids_in(text))
             if note in todos:
                 found.open_marks = open_marks(text) | found.open_marks
    +        if note == paths.archive:
    +            kept = Todo(text)
    +            clean = kept.cards.keys() - kept.duplicates
    +            found.archived = {task_id: _digest(kept, task_id) for task_id in clean}
             for task_id in dict.fromkeys(task_ids(text)):
                 found.notes.setdefault(task_id, []).append(name)
         return found

`lean_herdr/board/todo.py`:

    diff --git a/lean_herdr/board/todo.py b/lean_herdr/board/todo.py
    index f37f3cc..2d82c67 100644
    --- a/lean_herdr/board/todo.py
    +++ b/lean_herdr/board/todo.py
    @@ -20,10 +20,13 @@ from lean_herdr.board.texts import texts
     TAG = "#lh"
     #: The mark of a task that is done: what a dependency on it asks for.
     _SETTLED = "x"
    +#: The marks of a subtask nobody has to do any more: done, as people type it, or dropped.
    +_CLOSED = "xX-"
     
     _TASK = re.compile(r"([-*+] \[)(.)(\] )(.*)")
     #: A task wherever the Tasks plugin sees one: below another one and in a quote as well.
     _ANY_TASK = re.compile(r"[\s>]*(?:[-*+]|\d+[.)]) \[(.)\] (.*)")
    +_LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)]) ")
     _LINE_END = re.compile(r"(\r?\n)")
     _ID = re.compile(r"\[id:: *([A-Za-z0-9-]+) *\]")
     _DEPENDS = re.compile(r"\[dependsOn:: *([^\]]*)\]")
    @@ -294,6 +297,64 @@ class Todo:
             """One more line at the end of the task's block. It is not ours afterwards."""
             self._insert(self.cards[task_id].end, [f"\t- {text}"])
     
    +    # -- a card that goes to another note ---------------------------------------------
    +
    +    def block(self, task_id: str) -> tuple[str, ...]:
    +        """The card as it stands: its line and everything indented below, without the line ends."""
    +        card = self.cards[task_id]
    +        return tuple(self._lines[card.start : card.end])
    +
    +    def has_open_subtask(self, task_id: str) -> bool:
    +        """Whether a task below the card is neither done nor dropped."""
    +        found = map(_ANY_TASK.fullmatch, self.block(task_id)[1:])
    +        return any(task[1] not in _CLOSED for task in found if task)
    +
    +    def cut(self, task_id: str) -> None:
    +        """Take the card out. Every other line keeps its end, the one before the card as well."""
    +        card = self.cards[task_id]
    +        del self._lines[card.start : card.end], self._ends[card.start : card.end]
    +        if not self._ends or self._ends[-1]:
    +            self._lines.append("")
    +            self._ends.append("")
    +        self._parse()
    +
    +    def take_over(self, other: Todo, card: Card) -> None:
    +        """Put a card of another note, char for char, at the end of the section with its heading's
    +        name. Without one that heading comes last, on the same level. A card below no heading
    +        goes above the first one."""
    +        tail, above = self._settings(), other._above(card)
    +        found = [s for s in self._sections if s[2] < tail]
    +        start, new = -1, []
    +        if above is not None:
    +            level, name, _ = above
    +            # Of two with this name the one on the same level.
    +            named = [s for s in found if s[1].casefold() == name.casefold()]
    +            named.sort(key=lambda s: s[0] != level)
    +            start = named[0][2] if named else tail
    +            new = [] if named else [f"{'#' * level} {name}"]
    +        # Up to the next heading of any level: what stands deeper is another section.
    +        stop = tail if new else next((at for _, _, at in found if at > start), tail)
    +        at = next((n + 1 for n in range(stop - 1, -1, -1) if self._full(n)), 0)
    +        before = self._lines[at - 1] if at else ""
    +        gap = not new and (_LIST_ITEM.match(before) or before[:1].isspace())
    +        lines = [*([""] if at and not gap else []), *(line for name in new for line in (name, ""))]
    +        end = self._end(max(at - 1, 0))
    +        rows = [(line, end) for line in lines]
    +        rows += [(other._lines[n], other._ends[n] or end) for n in range(card.start, card.end)]
    +        rows += [("", end)] if at < len(self._lines) and self._full(at) else []
    +        self._splice(at, at, rows)
    +
    +    def _settings(self) -> int:
    +        """Where the comment `%% … %%` begins that ends the note: a plugin keeps its settings there,
    +        and they stay last. Without one, behind the last line."""
    +        lines = [line.strip() for line in self._lines]
    +        last = next((n for n in range(len(lines) - 1, -1, -1) if lines[n]), None)
    +        if last is None or not lines[last].endswith("%%"):
    +            return len(lines)
    +        # A line that is `%%` alone closes; the comment opens further up.
    +        opens = (n for n in range(last, -1, -1) if lines[n].startswith("%%"))
    +        return next((n for n in opens if n < last or lines[n] != "%%"), len(lines))
    +
         # -- the lines and their ends ----------------------------------------------------
     
         def _end(self, number: int) -> str:
    @@ -331,8 +392,11 @@ class Todo:
     
         def heading(self, card: Card) -> str | None:
             """The nearest heading above a card."""
    -        above = (name for _, name, start in reversed(self._sections) if start < card.start)
    -        return next(above, None)
    +        above = self._above(card)
    +        return None if above is None else above[1]
    +
    +    def _above(self, card: Card) -> tuple[int, str, int] | None:
    +        return next((s for s in reversed(self._sections) if s[2] < card.start), None)
     
         def next_id(self, section: str, taken: Iterable[str], prefix: str | None = None) -> str:
             """The next free id of a section. `taken`: every id in use outside this note.

`lean_herdr/templates/claude/orchestrator.json`:

    diff --git a/lean_herdr/templates/claude/orchestrator.json b/lean_herdr/templates/claude/orchestrator.json
    index 215325b..27b147a 100644
    --- a/lean_herdr/templates/claude/orchestrator.json
    +++ b/lean_herdr/templates/claude/orchestrator.json
    @@ -27,6 +27,7 @@
           "Bash(lean-herdr board show:*)",
           "Bash(lean-herdr board move:*)",
           "Bash(lean-herdr board add:*)",
    +      "Bash(lean-herdr board archive:*)",
           "Bash(herdr worktree list:*)",
           "Bash(herdr workspace report-metadata:*)",
           "Bash(wt:*)",

`lean_herdr/templates/opencode.jsonc`:

    diff --git a/lean_herdr/templates/opencode.jsonc b/lean_herdr/templates/opencode.jsonc
    index eb019ac..75c8550 100644
    --- a/lean_herdr/templates/opencode.jsonc
    +++ b/lean_herdr/templates/opencode.jsonc
    @@ -72,6 +72,7 @@
             {"action": "shell", "resource": "lean-herdr board show *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board move *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board add *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board archive *", "effect": "allow"},
             // Of herdr only what the teardown and the escalation need: no `herdr agent`,
             // no `herdr pane` -- a keystroke into a worker's pane would answer its dialog.
             {"action": "shell", "resource": "herdr worktree list *", "effect": "allow"},

`lean_herdr/templates/roles/orchestrator.md`:

    diff --git a/lean_herdr/templates/roles/orchestrator.md b/lean_herdr/templates/roles/orchestrator.md
    index 3a7afe9..57c3cda 100644
    --- a/lean_herdr/templates/roles/orchestrator.md
    +++ b/lean_herdr/templates/roles/orchestrator.md
    @@ -316,6 +316,13 @@ order and without a plan review. `reason: plan_changed` means the plan on the br
     the approved one: escalate, and order no new plan. You never run `lean-herdr plan adopt`: only the
     human or their planning session approves a plan.
     
    +Once per run, before the first order of a new one, clear the board of what is done:
    +
    +    lean-herdr board archive
    +
    +It moves every task on `done` into the archive note. Whatever it answers, an error too, the run goes on:
    +tell the human the `error`, or the ids in `kept` with their `reason`, and start.
    +
     You count nothing yourself: the order log is the state, and one call names the next step.
     The loop is not polling — every turn of it waits inside `dispatch --await`.
     

`opencode.jsonc`:

    diff --git a/opencode.jsonc b/opencode.jsonc
    index 82bf53a..510cad5 100644
    --- a/opencode.jsonc
    +++ b/opencode.jsonc
    @@ -72,6 +72,7 @@
             {"action": "shell", "resource": "lean-herdr board show *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board move *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board add *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board archive *", "effect": "allow"},
             // Of herdr only what the teardown and the escalation need: no `herdr agent`,
             // no `herdr pane` -- a keystroke into a worker's pane would answer its dialog.
             {"action": "shell", "resource": "herdr worktree list *", "effect": "allow"},

Run the command of step 1 again. Expected: 320 passed.
The whole suite (`uv run pytest`, about 2 min): 3694 passed, 19 deselected. `uv run ruff check`,
`uv run ruff format --check` and `uv run ty check` find nothing.

@call verify(.lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/archive.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/todo.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc)
@call gate(lean_herdr/board/archive.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/todo.py tests/test_board_archive.py tests/test_board_todo.py tests/test_roles.py tests/test_worker_permissions.py)
@call commit(".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/archive.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/todo.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc tests/test_board_archive.py tests/test_board_todo.py tests/test_roles.py tests/test_worker_permissions.py", "feat(board): move done cards into the archive note")
@phase-end

@phase "task-2"
@call route(implement, core, "README.md lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/solo.py lean_herdr/templates/notes/de.toml tests/test_board_config.py tests/test_board_hooks.py")
## Task 2: a note of their own for finished single orders (spec section 3)

**Interfaces — Produces:**

- `lean_herdr.board.config`: `SOLO_ARCHIVE`; `BoardPaths.solo_archive: Path | None`.
- `lean_herdr.board.solo`: `write_solo(path, views, tag, archive=None) -> None`. `solo_note` is gone.
- `de.toml`: `[solo] archive_intro`, the first line of the new note.

Decisions:

- The path is compared as it is written with every note of every `[board.…]` table, even of a table that is
  wrong otherwise. The error names the board that has the key `solo_archive`.
- With the key, `solo` shows all failed orders, not only the last 20: they stand nowhere else.
- The archive is written first. When that fails, because a foreign note stands there for one, `solo` shows what it
  shows without the key, and the pass warns `solo_failed`. No order disappears from both notes.
- The comment in `templates/config.toml` stays as it is: a change would make every project's own copy
  `diverged` for a key that belongs into the vault's file. README describes the key.

### Step 1 — tests

`tests/test_board_config.py`:

    diff --git a/tests/test_board_config.py b/tests/test_board_config.py
    index 183dd46..d9f0b58 100644
    --- a/tests/test_board_config.py
    +++ b/tests/test_board_config.py
    @@ -75,6 +75,56 @@ def test_a_wrong_table_is_named_and_costs_no_role(monkeypatch, tmp_path, text, n
         assert vault_roles() == {} and project_settings(tmp_path / "repo") == {}
     
     
    +ARCHIVED = f'{TABLE}solo_archive = "Lean/Old/Orders.md"\n'
    +OTHER = TABLE.replace("repo", "other").replace("Lean/", "Noo/")
    +
    +
    +def test_the_note_of_the_finished_orders_is_optional(monkeypatch, tmp_path):
    +    write_vault(monkeypatch, tmp_path, TABLE)
    +    paths = board_paths("repo")
    +    assert paths is not None and paths.solo_archive is None
    +    vault = write_vault(monkeypatch, tmp_path, ARCHIVED + OTHER).parents[2]
    +    paths = board_paths("repo")
    +    assert paths is not None and paths.solo_archive == vault / "Lean" / "Old" / "Orders.md"
    +
    +
    +@pytest.mark.parametrize("note", ["The Todo", "The Archive", "Solo"])
    +def test_the_note_of_the_finished_orders_is_none_of_the_others(monkeypatch, tmp_path, note):
    +    """It is written whole: on the path of another note it would replace that one."""
    +    write_vault(monkeypatch, tmp_path, ARCHIVED.replace("Old/Orders", note))
    +    with pytest.raises(SettingsError, match="must name different notes"):
    +        board_paths("repo")
    +    text = ARCHIVED.replace("Lean/Old/Orders", f"Noo/{note}") + OTHER
    +    target = write_vault(monkeypatch, tmp_path, text)
    +    with pytest.raises(SettingsError) as caught:
    +        board_paths("repo")
    +    where = f"{target}: board.repo.solo_archive: 'Noo/{note}.md' is a note of board.other"
    +    assert str(caught.value) == where
    +    assert board_paths("other") is not None, "the other board is not to blame"
    +
    +
    +def test_two_boards_share_no_note_of_finished_orders(monkeypatch, tmp_path):
    +    """And a table that is wrong elsewhere still counts."""
    +    wrong = ARCHIVED.replace("repo", "other").replace("The Todo.md", "The Todo")
    +    write_vault(monkeypatch, tmp_path, ARCHIVED + wrong)
    +    with pytest.raises(SettingsError, match="is a note of board.other"):
    +        board_paths("repo")
    +
    +
    +@pytest.mark.parametrize(
    +    ("value", "error", "named"),
    +    [
    +        ("5", SettingsError, "board.repo.solo_archive: 5 is no path of a note"),
    +        ('"Lean/Orders"', SettingsError, "is no path of a note"),
    +        ('"../Orders.md"', VaultError, "bad_note_name"),
    +    ],
    +)
    +def test_a_wrong_path_of_the_finished_orders_is_refused(monkeypatch, tmp_path, value, error, named):
    +    write_vault(monkeypatch, tmp_path, f"{TABLE}solo_archive = {value}\n")
    +    with pytest.raises(error, match=named):
    +        board_paths("repo")
    +
    +
     @pytest.mark.parametrize("path", ["../Todo.md", "/etc/Todo.md", "Lean/../../Todo.md", "a//b.md"])
     def test_a_path_that_leads_out_of_the_vault_is_refused(monkeypatch, tmp_path, path):
         write_vault(monkeypatch, tmp_path, TABLE.replace("Lean/The Todo.md", path))

`tests/test_board_hooks.py`:

    diff --git a/tests/test_board_hooks.py b/tests/test_board_hooks.py
    index 49a76c3..d587b63 100644
    --- a/tests/test_board_hooks.py
    +++ b/tests/test_board_hooks.py
    @@ -149,6 +149,75 @@ def test_a_note_that_is_not_ours_survives_and_the_todo_is_still_written(root, le
         assert "#lh" in (lean / "Todo.md").read_text(encoding="utf-8")
     
     
    +@pytest.fixture
    +def finished(tmp_path, monkeypatch, lean):
    +    """The board's note of finished orders, in a folder that is not there yet."""
    +    write_vault(monkeypatch, tmp_path, f'{TABLE}solo_archive = "Lean/Old/2026/Orders.md"\n')
    +    return lean / "Old" / "2026" / "Orders.md"
    +
    +
    +def named(rows):
    +    return [row.partition("[id:: ")[2].partition("]")[0] for row in rows if row.startswith("- [")]
    +
    +
    +def test_with_an_archive_the_finished_orders_leave_the_note(root, lean, finished):
    +    count = FINISHED_MAX + 2
    +    for number in range(count):
    +        for prefix, kind in (("a", "completed"), ("f", "failed")):
    +            created(root, f"o-{prefix}{number:02}")
    +            ended(root, f"o-{prefix}{number:02}", kind, at=f"2026-12-30T11:{number:02}:00Z")
    +    created(root, "o-b1")
    +    created(root, "o-c1")
    +    ended(root, "o-c1", "canceled", at="2026-12-30T11:00:30Z")
    +    created(root, "o-p1", plan="x", step="plan")
    +    ended(root, "o-p1", "completed")
    +    assert hooks.refresh(root=root) == []
    +    assert named(solo(lean)) == ["o-b1", *(f"o-f{n:02}" for n in reversed(range(count)))]
    +    intro, blank, *rows = finished.read_text(encoding="utf-8").splitlines()
    +    assert (intro, blank) == (WORDS["solo"]["archive_intro"], "")
    +    done = [f"o-a{n:02}" for n in reversed(range(1, count))]
    +    assert named(rows) == [*done, "o-c1", "o-a00"], "all of them, the newest first"
    +    title = f"{WORDS['solo']['no_step']}: build it #lh"
    +    assert rows[-2:] == [
    +        f"- [{DROPPED}] {title}  [id:: o-c1]",
    +        f"- [{DONE}] {title}  [id:: o-a00]  [completion:: 2026-12-30]",
    +    ]
    +
    +
    +def test_the_note_of_finished_orders_is_written_only_when_something_changed(root, finished):
    +    created(root, "o-1")
    +    ended(root, "o-1", "completed")
    +    hooks.refresh(root=root)
    +    before = finished.stat()
    +    created(root, "o-2")
    +    hooks.refresh(root=root)
    +    after = finished.stat()
    +    assert (after.st_mtime_ns, after.st_ino) == (before.st_mtime_ns, before.st_ino)
    +
    +
    +@pytest.mark.parametrize("text", ["my note\n", WORDS["solo"]["intro"] + "\n"])
    +def test_a_foreign_note_of_finished_orders_survives_and_none_disappears(root, lean, finished, text):
    +    created(root, "o-1")
    +    ended(root, "o-1", "completed")
    +    finished.parent.mkdir(parents=True)
    +    finished.write_text(text, encoding="utf-8")
    +    (warning,) = hooks.refresh(root=root)
    +    assert warning.startswith(f"solo_failed: not_our_note: {finished}")
    +    assert finished.read_text(encoding="utf-8") == text
    +    assert named(solo(lean)) == ["o-1"], "as without an archive"
    +
    +
    +def test_a_folder_that_leads_out_of_the_vault_is_not_followed(tmp_path, root, lean, finished):
    +    outside = tmp_path / "outside"
    +    outside.mkdir()
    +    (lean / "Old").symlink_to(outside)
    +    created(root, "o-1")
    +    ended(root, "o-1", "completed")
    +    answer = hooks.sync(root=root)
    +    assert answer is not None and "outside_vault: " in answer["error"]
    +    assert not list(outside.iterdir())
    +
    +
     def test_a_write_warns_about_the_run_of_its_own_order_alone(root, lean, notices):
         created(root, "o-1", plan="x", step="plan")
         created(root, "o-2", plan="y", step="plan")

Run `uv run pytest --continue-on-collection-errors tests/test_board_config.py tests/test_board_hooks.py`.
Expected: 13 failed, 43 passed.

### Step 2 — implementation

`README.md`:

    diff --git a/README.md b/README.md
    index 76d39c8..e1268ab 100644
    --- a/README.md
    +++ b/README.md
    @@ -522,13 +522,15 @@ repository, by the name of its directory:
         todo = "Project/Todo.md"            # the board
         archive = "Project/Archive.md"      # where `board archive` puts what is done
         solo = "Project/Single orders.md"   # written whole by lean-herdr
    +    solo_archive = "Project/Archive/Single orders.md"   # optional; the finished ones of them
         tag = "#lh/<name>"                  # optional; without it `#lh`
         branch_tag = "#branch"              # optional; see The work branch
         type_tag = "#typ"                   # optional; `#typ/bug` on a card is its type
         types = ["bug", "feature", "deps", "docs", "chore", "research"]    # optional
         area_tag = "#teil"                  # optional; `#teil/<name>` is an area
     
    -The three paths are required, and all of them lie in the vault. `tag` is `#lh` or exactly one level
    +The first three paths are required, and all of them lie in the vault. `solo_archive` is a note of its
    +own, none of another board either; without the key everything stands in `solo`. `tag` is `#lh` or exactly one level
     below it, `#lh/<name>`: letters, digits, `-` and `_`, and not digits alone. The optional keys stand here
     with their defaults. `types` are the types a card may have, and their order ranks the cards. No two of the
     four tags may be the same or lie one below the other. Create the archive note before you
    @@ -647,6 +649,12 @@ Orders without a plan stand in the note `solo`, all open ones and the last 20 fi
     stands in `dropped` like a canceled one, with the reason below it. That note comes whole from the log,
     so a change by hand is overwritten.
     
    +With `solo_archive` the note `solo` shows the open and the failed orders alone, and all of these. Every
    +completed and every canceled order of the log stands in the other note then, the newest first. lean-herdr
    +writes that one whole, too, and creates it and its folders inside the vault. A note that does not begin with
    +lean-herdr's own first line is somebody else's and stays as it is: the pass warns (`solo_failed:
    +not_our_note`), and `solo` goes on showing what it shows without the key.
    +
     The board never holds up an order: whatever goes wrong becomes an entry in `warnings`, and the answer
     stays what it was. A question and a failure also show a notice in Obsidian, if it answers within two
     seconds. What the board remembers, `board.json` and `board-history.jsonl`, lies beside the order log

`lean_herdr/board/board.py`:

    diff --git a/lean_herdr/board/board.py b/lean_herdr/board/board.py
    index 518e5d4..44e8873 100644
    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -273,7 +273,7 @@ def run_board(
             # Read under the lock: whoever writes last writes the newest state.
             views = all_views(orders_dir=orders_dir, herdr=herdr)
             try:
    -            write_solo(paths.solo, views, paths.tag)
    +            write_solo(paths.solo, views, paths.tag, paths.solo_archive)
                 failed = []
             except (VaultError, OSError, UnicodeError) as exc:
                 failed = [f"solo_failed: {exc}"]

`lean_herdr/board/config.py`:

    diff --git a/lean_herdr/board/config.py b/lean_herdr/board/config.py
    index af061cf..4c3925f 100644
    --- a/lean_herdr/board/config.py
    +++ b/lean_herdr/board/config.py
    @@ -18,7 +18,7 @@ TYPES = ("bug", "feature", "deps", "docs", "chore", "research")
     
     @dataclass(frozen=True)
     class BoardPaths:
    -    """The three notes of one board, each inside the vault, and the tags of its cards."""
    +    """The notes of one board, each inside the vault, and the tags of its cards."""
     
         todo: Path
         archive: Path
    @@ -31,6 +31,8 @@ class BoardPaths:
         types: tuple[str, ...] = TYPES
         #: `<area_tag>/<area>` names a part of the project a card touches.
         area_tag: str = AREA_TAG
    +    #: The finished orders without a plan. None: they stand in `solo` with the others.
    +    solo_archive: Path | None = None
     
         @property
         def read_tags(self) -> tuple[str, ...]:
    @@ -40,7 +42,8 @@ class BoardPaths:
     
     #: The keys every table needs, and those that may stand beside them.
     KEYS = ("todo", "archive", "solo")
    -EXTRA = ("tag", "branch_tag", "type_tag", "types", "area_tag")
    +SOLO_ARCHIVE = "solo_archive"
    +EXTRA = (SOLO_ARCHIVE, "tag", "branch_tag", "type_tag", "types", "area_tag")
     #: The tags a name stands below, and what they are without a key.
     _READ_TAGS = {"branch_tag": BRANCH_TAG, "type_tag": TYPE_TAG, "area_tag": AREA_TAG}
     #: One level below `#lh` at most: `tag includes #lh` finds every project, `#lh/<name>` one. Digits
    @@ -90,16 +93,28 @@ def _types(where: str, table: dict[str, Any]) -> tuple[str, ...]:
         return tuple(types)
     
     
    -def _paths(vault: Path, path: Path, repo: str, table: object) -> BoardPaths:
    +def _notes(table: dict[str, Any]) -> dict[str, Any]:
    +    """The entries of a table that name a note."""
    +    return {key: table[key] for key in (*KEYS, SOLO_ARCHIVE) if key in table}
    +
    +
    +def _paths(vault: Path, path: Path, repo: str, boards: dict[str, Any]) -> BoardPaths:
    +    table = boards[repo]
         if not isinstance(table, dict) or set(table) - set(EXTRA) != set(KEYS):
             raise SettingsError(f"{path}: board.{repo} needs exactly the keys {list(KEYS)}")
    -    notes = {key: value for key, value in table.items() if key not in EXTRA}
    +    notes = _notes(table)
         for key, value in notes.items():
             if not isinstance(value, str) or not value.endswith(".md"):
                 raise SettingsError(f"{path}: board.{repo}.{key}: {value!r} is no path of a note")
    -    if len(set(notes.values())) != len(KEYS):
    +    if len(set(notes.values())) != len(notes):
             # `solo` is written whole from the log: on the todo's path it would replace the todo.
    -        raise SettingsError(f"{path}: board.{repo}: {list(KEYS)} must name different notes")
    +        raise SettingsError(f"{path}: board.{repo}: {list(notes)} must name different notes")
    +    for name, other in boards.items():
    +        # As the table says it, right or wrong: a name in there has one spelling (`inside`).
    +        theirs = _notes(other) if name != repo and isinstance(other, dict) else {}
    +        if SOLO_ARCHIVE in notes and notes[SOLO_ARCHIVE] in theirs.values():
    +            taken = f"{notes[SOLO_ARCHIVE]!r} is a note of board.{name}"
    +            raise SettingsError(f"{path}: board.{repo}.{SOLO_ARCHIVE}: {taken}")
         tag = table.get("tag", TAG)
         if not isinstance(tag, str) or not _TAG.fullmatch(tag):
             raise SettingsError(f"{path}: board.{repo}.tag: {tag!r} is neither {TAG} nor {TAG}/<name>")
    @@ -107,7 +122,8 @@ def _paths(vault: Path, path: Path, repo: str, table: object) -> BoardPaths:
         tags, types = _read_tags(where, table), _types(where, table)
         found = {key: inside(vault, "", value.split("/")) for key, value in notes.items()}
         notes_of = (found["todo"], found["archive"], found["solo"])
    -    return BoardPaths(*notes_of, tag=tag, types=types, **tags)
    +    put_away = found.get(SOLO_ARCHIVE)
    +    return BoardPaths(*notes_of, tag=tag, types=types, solo_archive=put_away, **tags)
     
     
     def board_paths(repo: str) -> BoardPaths | None:
    @@ -120,7 +136,7 @@ def board_paths(repo: str) -> BoardPaths | None:
         if found is None or repo not in found[2]:
             return None
         vault, path, boards = found
    -    return _paths(vault, path, repo, boards[repo])
    +    return _paths(vault, path, repo, boards)
     
     
     def other_boards(repo: str) -> tuple[Path, list[BoardPaths], list[str]]:
    @@ -133,11 +149,11 @@ def other_boards(repo: str) -> tuple[Path, list[BoardPaths], list[str]]:
             raise SettingsError("this machine names no vault")
         vault, path, boards = found
         others, broken = [], []
    -    for name, table in boards.items():
    +    for name in boards:
             if name == repo:
                 continue
             try:
    -            others.append(_paths(vault, path, name, table))
    +            others.append(_paths(vault, path, name, boards))
             except (SettingsError, VaultError) as exc:
                 broken.append(str(exc))
         return vault.resolve(), others, broken

`lean_herdr/board/solo.py`:

    diff --git a/lean_herdr/board/solo.py b/lean_herdr/board/solo.py
    index 1473518..40a80da 100644
    --- a/lean_herdr/board/solo.py
    +++ b/lean_herdr/board/solo.py
    @@ -1,6 +1,7 @@
     """The orders without a plan, one card each, in a note of their own (spec 6).
     
    -The note comes whole from the log. Moving a card in it changes nothing and is overwritten.
    +The note comes whole from the log. Moving a card in it changes nothing and is overwritten. A board
    +with `solo_archive` has a second one like it, for those nobody has to look after any more.
     """
     
     from __future__ import annotations
    @@ -17,7 +18,8 @@ from lean_herdr.board.vaultfs import VaultError, write_note
     
     #: How much of an order's text its card shows.
     TITLE_MAX = 100
    -#: Finished orders that stay in the note, the newest. Open ones all stay.
    +#: Finished orders that stay in the note of a board without `solo_archive`, the newest. Open ones
    +#: all stay.
     FINISHED_MAX = 20
     
     
    @@ -38,27 +40,44 @@ def _card(view: OrderView, tag: str) -> list[str]:
         return rows
     
     
    -def solo_note(views: Sequence[OrderView], tag: str = TAG) -> str:
    -    """The whole note. `views` newest first, as `overview.all_views` hands them."""
    -    mine = [view for view in views if view.events and view.order.plan is None]
    -    finished = [view for view in mine if not view.order.is_open]
    -    finished.sort(key=lambda view: view.events[-1].at, reverse=True)
    -    shown = [view for view in mine if view.order.is_open] + finished[:FINISHED_MAX]
    -    rows = [row for view in shown for row in _card(view, tag)]
    -    return "\n".join([texts()["solo"]["intro"], "", *rows, ""])
    +def _write(path: Path, intro: str, shown: Sequence[OrderView], tag: str) -> None:
    +    """Bring a note up to date.
     
    -
    -def write_solo(path: Path, views: Sequence[OrderView], tag: str = TAG) -> bool:
    -    """Bring the note up to date. True: written.
    -
    -    A note that does not start with our first line is somebody else's: a wrong `solo` in the
    -    vault's config.toml must not cost it.
    +    One that does not start with our first line is somebody else's: a wrong path in the vault's
    +    config.toml must not cost it.
         """
    -    text = solo_note(views, tag)
    +    rows = [row for view in shown for row in _card(view, tag)]
    +    text = "\n".join([intro, "", *rows, ""])
     
         def build(old: str | None) -> str:
    -        if old is not None and old.strip() and not old.startswith(texts()["solo"]["intro"]):
    +        if old is not None and old.strip() and not old.startswith(intro):
                 raise VaultError(f"not_our_note: {path} was not written by lean-herdr")
             return text
     
    -    return write_note(path, build)
    +    write_note(path, build)
    +
    +
    +def write_solo(
    +    path: Path, views: Sequence[OrderView], tag: str = TAG, archive: Path | None = None
    +) -> None:
    +    """Bring the note up to date, and the one of the finished orders if the board has it.
    +
    +    `views` newest first, as `overview.all_views` hands them.
    +    """
    +    words = texts()["solo"]
    +    mine = [view for view in views if view.events and view.order.plan is None]
    +    finished = [view for view in mine if not view.order.is_open]
    +    finished.sort(key=lambda view: view.events[-1].at, reverse=True)
    +    stay, failed = finished[:FINISHED_MAX], None
    +    if archive is not None:
    +        try:
    +            put_away = [view for view in finished if view.order.state != "failed"]
    +            _write(archive, words["archive_intro"], put_away, tag)
    +            # All of them: they stand nowhere else.
    +            stay = [view for view in finished if view.order.state == "failed"]
    +        except (VaultError, OSError, UnicodeError) as exc:
    +            # Then this note shows what it shows without an archive.
    +            failed = exc
    +    _write(path, words["intro"], [*(v for v in mine if v.order.is_open), *stay], tag)
    +    if failed is not None:
    +        raise failed

`lean_herdr/templates/notes/de.toml`:

    diff --git a/lean_herdr/templates/notes/de.toml b/lean_herdr/templates/notes/de.toml
    index d2ae3d7..7120910 100644
    --- a/lean_herdr/templates/notes/de.toml
    +++ b/lean_herdr/templates/notes/de.toml
    @@ -73,9 +73,11 @@ hand = "von Hand"
     run = "Lauf {run}: {phase}"
     added = "angelegt"
     
    -# The note of the orders without a plan.
    +# The notes of the orders without a plan. By its first line each is known again: neither may begin
    +# like the other one, and after a change lean-herdr takes the old note for somebody else's.
     [solo]
     intro = "Diese Notiz schreibt lean-herdr aus dem Auftragslog, Änderungen von Hand gehen verloren."
    +archive_intro = "Dieses Archiv der Einzelaufträge schreibt lean-herdr aus dem Auftragslog, Änderungen von Hand gehen verloren."
     no_step = "Auftrag"
     
     [notice]

Run the command of step 1 again. Expected: 56 passed.
The whole suite (`uv run pytest`, about 2 min): 3707 passed, 19 deselected. `uv run ruff check`,
`uv run ruff format --check` and `uv run ty check` find nothing.

@call verify(README.md lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/solo.py lean_herdr/templates/notes/de.toml)
@call gate(lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/solo.py tests/test_board_config.py tests/test_board_hooks.py)
@call commit("README.md lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/solo.py lean_herdr/templates/notes/de.toml tests/test_board_config.py tests/test_board_hooks.py", "feat(board): keep finished single orders in a note of their own")
@phase-end

@phase "task-3"
@call route(implement, core, ".lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/wt.toml tests/test_initcmd.py tests/test_templates.py")
## Task 3: the template without the hook that installs lean-herdr (spec section 4)

**Interfaces — Produces:** nothing new. `lean_herdr/templates/wt.toml` has no `[post-merge]` any more.

Decisions:

- `.config/wt.toml` of this repository does not change. Its entry in `templates.lock.json` becomes the digest of
  the new template, so its state is `edited`: `init --update` leaves it alone and does not warn.
- `init --force` would still take the hook out here, as it overwrites every hand edit. README says so.
- In a project where somebody edited `.config/wt.toml`, the state is `diverged`: `init --update` names it and
  the human takes the hook out by hand.

### Step 1 — tests

`tests/test_initcmd.py`:

    diff --git a/tests/test_initcmd.py b/tests/test_initcmd.py
    index 1b8f159..9487670 100644
    --- a/tests/test_initcmd.py
    +++ b/tests/test_initcmd.py
    @@ -3,6 +3,7 @@
     import json
     import subprocess
     import tomllib
    +from pathlib import Path
     from typing import Any
     
     import pytest
    @@ -727,6 +728,45 @@ def test_update_leaves_a_hand_edit_and_says_why(monkeypatch, repo):
         assert any(w.startswith(".claude/settings.json is diverged") for w in answer["warnings"])
     
     
    +WT_TOML = ".config/wt.toml"
    +#: This repository's own file: character for character what the template was while it had the hook.
    +WITH_HOOK = (Path(__file__).resolve().parents[1] / WT_TOML).read_bytes()
    +
    +
    +def test_a_new_project_gets_no_hook_that_installs_lean_herdr(monkeypatch, repo):
    +    quiet(monkeypatch)
    +    workspace_init(root=repo)
    +    text = (repo / WT_TOML).read_text(encoding="utf-8")
    +    assert set(tomllib.loads(text)) == {"pre-merge", "commit"}
    +    assert "post-merge" not in text and "reinstall" not in text
    +
    +
    +@pytest.mark.parametrize(("edited", "state"), [(False, "current"), (True, "diverged")])
    +def test_update_takes_the_old_hook_out_of_a_file_nobody_edited(monkeypatch, repo, edited, state):
    +    quiet(monkeypatch)
    +    workspace_init(root=repo)
    +    lock = _lock(repo)
    +    lock["files"][WT_TOML] = digest(WITH_HOOK)
    +    (repo / LOCK_PATH).write_text(json.dumps(lock), encoding="utf-8")
    +    text = WITH_HOOK + (b"# mine\n" if edited else b"")
    +    (repo / WT_TOML).write_bytes(text)
    +    answer = workspace_init(root=repo, update=True)
    +    assert answer["templates"][WT_TOML] == state
    +    assert (WT_TOML in answer["written"]) is not edited
    +    assert (b"[post-merge]" in (repo / WT_TOML).read_bytes()) is edited
    +
    +
    +def test_update_leaves_the_hook_of_a_repository_that_added_it_itself(monkeypatch, repo):
    +    """As in the repository of lean-herdr: the lock knows the template without it."""
    +    quiet(monkeypatch)
    +    workspace_init(root=repo)
    +    (repo / WT_TOML).write_bytes(WITH_HOOK)
    +    for update in (False, True):
    +        answer = workspace_init(root=repo, update=update)
    +        assert answer["templates"][WT_TOML] == "edited" and WT_TOML in answer["skipped"]
    +        assert (repo / WT_TOML).read_bytes() == WITH_HOOK
    +
    +
     def test_an_edit_on_its_own_is_intent_and_no_warning(monkeypatch, repo):
         quiet(monkeypatch)
         workspace_init(root=repo)

`tests/test_templates.py`:

    diff --git a/tests/test_templates.py b/tests/test_templates.py
    index 52210fa..a9317b9 100644
    --- a/tests/test_templates.py
    +++ b/tests/test_templates.py
    @@ -16,6 +16,7 @@ lock -- and a stale entry turns a later hand edit into `diverged` instead of
     """
     
     import json
    +import tomllib
     from pathlib import Path
     
     import pytest
    @@ -37,9 +38,12 @@ ROOT = Path(__file__).resolve().parents[1]
     # Copies the operator edits by hand; the render checks skip them until those edits
     # reach the template.
     OPERATOR_EDITED = {".lean-ctx/lean-herdr/config.toml"}
    +# This repository's own change: it installs itself behind a merge. The lock holds the template's
    +# digest, so `init --update` takes the copy for edited.
    +WT_TOML = ".config/wt.toml"
     # Read by the program itself and never laid into a project.
     NOT_LAID = {"notes/de.toml"}
    -CHECKED = sorted((t, c) for t, c in LAYOUT.items() if c not in OPERATOR_EDITED)
    +CHECKED = sorted((t, c) for t, c in LAYOUT.items() if c not in {*OPERATOR_EDITED, WT_TOML})
     
     
     def test_this_repository_carries_its_lock():
    @@ -63,6 +67,16 @@ def test_every_lock_entry_is_the_checked_in_copy(template, copy):
         assert file_state(ROOT, copy, rendered=rendered, locked=lock["files"][copy]) == "current"
     
     
    +def test_the_hook_that_installs_lean_herdr_is_this_repositorys_own_change():
    +    lock = read_lock(ROOT)
    +    rendered = render("wt.toml", resolve_values(lock["values"]))
    +    own = (ROOT / WT_TOML).read_bytes()
    +    table = tomllib.loads(own.decode("utf-8"))
    +    assert set(table.pop("post-merge")) == {"snapshot"}
    +    assert table == tomllib.loads(rendered.decode("utf-8")), "nothing else differs"
    +    assert file_state(ROOT, WT_TOML, rendered=rendered, locked=lock["files"][WT_TOML]) == "edited"
    +
    +
     def test_no_template_without_a_pair_and_no_pair_without_a_template():
         """Both directions: a stray file ships to strangers unannounced."""
         on_disk = {p.relative_to(TEMPLATES).as_posix() for p in TEMPLATES.rglob("*") if p.is_file()}

Run `uv run pytest --continue-on-collection-errors tests/test_initcmd.py tests/test_templates.py`.
Expected: 5 failed, 140 passed.

### Step 2 — implementation

`.lean-ctx/lean-herdr/templates.lock.json`:

    diff --git a/.lean-ctx/lean-herdr/templates.lock.json b/.lean-ctx/lean-herdr/templates.lock.json
    index 698b272..57ee911 100644
    --- a/.lean-ctx/lean-herdr/templates.lock.json
    +++ b/.lean-ctx/lean-herdr/templates.lock.json
    @@ -1,7 +1,7 @@
     {
       "files": {
         ".claude/settings.json": "06ae6cbe8ac5e91067f37aca75d25ecf2753023325033fdfd57c5931f031f86f",
    -    ".config/wt.toml": "87b32ded67397c08bb58e11872a607d7da0897df92637fdb44d970496aa55474",
    +    ".config/wt.toml": "106f44990549fd06a4d88e6d100f691eaa6c155ab513e458ece75a1ccf2c5e7e",
         ".lean-ctx/lean-herdr/briefs/implement.lmd.md": "1c9515609fbc956647fefdf81f731e85e5ab0778170c5961a4461f51fdd17876",
         ".lean-ctx/lean-herdr/briefs/plan-review.lmd.md": "c6200b11718f52a52cf3a0da0e66bac92ecaad0ab9c14cc5c3b12c03b7f2587c",
         ".lean-ctx/lean-herdr/briefs/plan.lmd.md": "7b54e3b07a67cd35750b19ec49b2a80e10c3deb7da66cacee617819749c541aa",

`README.md`:

    diff --git a/README.md b/README.md
    index e1268ab..d8b13bf 100644
    --- a/README.md
    +++ b/README.md
    @@ -949,6 +949,12 @@ needs the ignore line for its temp file:
     
         .lean-ctx/lean-herdr/.tmp-*
     
    +The `.config/wt.toml` it writes has the gate before a merge and no hook behind one. The repository of
    +lean-herdr itself has such a hook: it installs `dev` as the `lean-herdr` on the PATH after every merge into
    +it. That is an edit of its own there, so `--update` leaves it alone; `--force` would take it out. Older
    +templates carried the hook into every project. Where nobody edited `.config/wt.toml` since, the next
    +`--update` takes it out; from an edited file (`diverged`) delete the table `[post-merge]` by hand.
    +
     `init` also sets lean-md up in the project: `lean-md skill install --local` for
     `lmd-writing-plans` and `lmd-brainstorm` writes the skill stubs under `.claude/skills/` and
     lean-md's seeds under `.lean-ctx/lean-md/`. The result reports it as `lean_md`; without

`lean_herdr/templates/wt.toml`:

    diff --git a/lean_herdr/templates/wt.toml b/lean_herdr/templates/wt.toml
    index e7502cf..203062d 100644
    --- a/lean_herdr/templates/wt.toml
    +++ b/lean_herdr/templates/wt.toml
    @@ -11,12 +11,6 @@
     test = "{{lean-herdr:test}}"
     lint = "{{lean-herdr:lint}}"
     
    -# post-merge reinstalls the snapshot once a merge lands on dev, so the
    -# `lean-herdr` on the PATH follows dev, the work branch of this repository. A merge into any other branch leaves
    -# the installed tool alone -- INSTALL.md, Updating, says why it is not automatic.
    -[post-merge]
    -snapshot = 'if [ "$(git rev-parse --abbrev-ref HEAD)" = dev ]; then uv tool install --reinstall "lean-herdr @ git+file://$PWD@dev"; fi'
    -
     # Appended to worktrunk's own commit prompt -- we write no template of our
     # own (spec 9). Needs `wt config approvals add` once, through the same
     # approval store as the pre-merge hook above -- but a stricter gate:

Run the command of step 1 again. Expected: 145 passed.
The whole suite (`uv run pytest`, about 2 min): 3710 passed, 19 deselected. `uv run ruff check`,
`uv run ruff format --check` and `uv run ty check` find nothing.

@call verify(.lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/wt.toml)
@call gate(tests/test_initcmd.py tests/test_templates.py)
@call commit(".lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/wt.toml tests/test_initcmd.py tests/test_templates.py", "fix(templates): lay no hook that installs lean-herdr into projects")
@phase-end

@phase "task-4"
@call route(implement, core, "INSTALL.md README.md lean_herdr/adapters/bus.py lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/llm/llm.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/safety/scan.py lean_herdr/templates/notes/de.toml lean_herdr/workers/awaiting.py tests/test_addenda.py tests/test_blockers.py tests/test_bus_canonical_root.py tests/test_land.py tests/test_llm.py tests/test_plan.py tests/test_release.py")
## Task 4: the loose ends of `claude-judge` (spec section 5)

**Interfaces — Produces:**

- `lean_herdr.adapters.bus.NoRepository(BusError)`: git looked and found no repository. Any other failure of git
  stays a plain `BusError`, no answer stays `GitUnusable`.
- `lean_herdr.board.ids.VaultIds`: `todos_unread`, `own_archive`; `lean_herdr.board.todo.Todo(…,
  todos_unread=False, own_archive=())`, `Cards.unclear`; `de.toml`: `[waits] unclear`.

Decisions:

- Point 1: the words of git and of a hook are masked where `scan.py` makes the error, before anybody cuts them.
  So every answer of `plan land` and `release` has them masked, and `lean-herdr scan` too. `plan.py` asks git
  itself for `plan check` and `plan next` and has a `git_failed` of its own: it is masked as well.
  A colour code ends in a letter, and right behind one no rule finds a word. So `masked` itself takes the codes
  out first, for `merge_failed` as before and now for all of them, and `_ANSI` moves from `land.py` to `scan.py`.
  `plan.git_failed` masks the ref and the path it names, too, not only what git said.
- Point 2: while the todo of another project cannot be read, a dependency the own todo lacks counts as open,
  unless the board's own archive was read and has its id. `board archive` takes done cards out of the todo:
  without this one unread todo elsewhere would hold back every card that waits for one of them. An archive of
  another project exempts nothing, and neither does the own one while it cannot be read. A task that stands
  open in a todo that was read is open, whatever the own archive has. A broken table of another board counts
  as an unread todo. An unread archive alone changes nothing: there a dependency still counts as done.
- That the own archive exempts cannot fail on the code before this task, where everything unread counts as done.
  So one test asks for both, the refusal and the exemption. It was run against this code without the
  exemption, too, and fails there.
- A card on `ready` or further stays where it is and says what is unclear. Only a move onto `ready` is refused.
- Point 3: git is asked with `LC_ALL=C`, because its answer "no repository" is known by its words. A broken
  `.git/config`, a checkout of somebody else or a `GIT_DIR` that leads nowhere is not that answer. `workspace
  init` keeps its message for all of them.
- Point 4 concerns a run. Outside of one the rounds were found backwards from the order at hand already.

### Step 1 — tests

`tests/test_addenda.py`:

    diff --git a/tests/test_addenda.py b/tests/test_addenda.py
    index dffe526..58824c3 100644
    --- a/tests/test_addenda.py
    +++ b/tests/test_addenda.py
    @@ -351,6 +351,16 @@ def test_the_pre_review_knows_the_addenda_of_every_round_of_the_same_work(tmp_pa
         assert "for the reviewer" not in text and "of other work" not in text
     
     
    +def test_the_pre_review_of_a_round_knows_nothing_of_a_later_one(tmp_path, judged):
    +    for task_id, text in (("o-1", "of round one"), ("o-3", "of round two"), ("o-5", "of the next")):
    +        order(tmp_path, task_id, "implement", task="1", start="aaa1111")
    +        add(tmp_path, text, task=task_id)
    +    wait_for(tmp_path, "o-3")
    +    (text,) = judged
    +    assert 0 < text.index("of round one") < text.index("of round two")
    +    assert "of the next" not in text
    +
    +
     def test_a_damaged_earlier_round_costs_the_pre_review_its_addenda_alone(tmp_path, judged):
         order(tmp_path, "o-1", "implement", plan=None, start="aaa1111")
         order(tmp_path, "o-3", "implement", plan=None, after="o-1", start="aaa1111")

`tests/test_blockers.py`:

    diff --git a/tests/test_blockers.py b/tests/test_blockers.py
    index 3280a9d..35bf78a 100644
    --- a/tests/test_blockers.py
    +++ b/tests/test_blockers.py
    @@ -3,7 +3,7 @@
     import pytest
     
     from lean_herdr.board.blockers import NAMED_MAX, note, without_note
    -from lean_herdr.board.columns import DONE, DROPPED, OPEN, READY, WORKING, title
    +from lean_herdr.board.columns import DONE, DROPPED, OPEN, READY, WORKING, title, waiting
     from lean_herdr.board.texts import texts
     from lean_herdr.board.todo import Todo
     from tests.doubles import write_vault
    @@ -214,6 +214,78 @@ def test_an_open_task_elsewhere_counts_beside_a_note_that_cannot_be_read(noo, to
         assert waits(1, 3, "b-1  ", "x-9 /") in todo.read_text(encoding="utf-8")
     
     
    +@pytest.fixture(params=["missing", "undecodable", "broken table"])
    +def unread(request, monkeypatch, tmp_path, noo):
    +    """Call it, and the todo of the other project cannot be read; once more, and it can."""
    +    broken = []
    +
    +    def switch():
    +        broken.append(1)
    +        gone = len(broken) % 2 == 1
    +        if request.param == "broken table":
    +            table = '[board.other]\ntodo = "Noo/Todo.md"\n' if gone else OTHER
    +            write_vault(monkeypatch, tmp_path, TABLE + table)
    +        elif gone and request.param == "missing":
    +            (noo / "Todo.md").unlink()
    +        else:
    +            (noo / "Todo.md").write_bytes(b"\xff" if gone else b"")
    +
    +    return switch
    +
    +
    +def test_an_unread_todo_leaves_open_what_the_own_archive_lacks(unread, todo, say):  # noqa: F811
    +    """b-7 stands in the own archive, x-9 nowhere else, b-1 in the own todo."""
    +    unread()
    +    todo.write_text(WAITING, encoding="utf-8")
    +    refused = say("move", "b-2", "ready", "--reason", "x")
    +    unclear = WORDS["unclear"]
    +    ids = f"b-1 ({title(OPEN)}), x-9 ({unclear})"
    +    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
    +    noted = waits(1, 3, "b-1  ", "x-9").replace(GONE, unclear)
    +    assert f"- [ ] After it{noted} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
    +    answer = say("list")
    +    assert answer["tasks"][0]["waits_for"] == ["b-1", "x-9"]
    +    assert [w.partition(":")[0] for w in answer["warnings"]] == ["ids_unreadable"]
    +    unread()
    +    say("sync")
    +    named = waits(1, 3, "b-1  ", "x-9")
    +    assert f"- [ ] After it{named} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
    +    unread()
    +    todo.write_text(WAITING.replace("b-1, b-7, x-9", "b-7"), encoding="utf-8")
    +    assert say("move", "b-2", "ready", "--reason", "x")["ok"] is True, "what is archived is done"
    +
    +
    +def test_beside_an_unread_own_archive_everything_missing_is_open(unread, todo, say):  # noqa: F811
    +    unread()
    +    todo.with_name("Archive.md").unlink()
    +    todo.write_text(WAITING, encoding="utf-8")
    +    refused = say("move", "b-2", "ready", "--reason", "x")
    +    unclear = WORDS["unclear"]
    +    ids = f"b-1 ({title(OPEN)}), b-7 ({unclear}), x-9 ({unclear})"
    +    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
    +    assert say("list")["tasks"][0]["waits_for"] == ["b-1", "b-7", "x-9"]
    +
    +
    +def test_an_unread_todo_pushes_no_card_back(unread, noo, todo, say):  # noqa: F811
    +    """x-7 stands in the archive of the other project: that settles it while all can be read."""
    +    (noo / "Archive.md").write_text("- [x] theirs  [id:: x-7]\n", encoding="utf-8")
    +    cards = "".join(
    +        f"- [{mark}] Task  [id:: b-{n}]  [dependsOn:: x-7, b-9]\n\t- {DONE_WHEN} it runs\n"
    +        for n, mark in enumerate((OPEN, READY, WORKING), 1)
    +    )
    +    todo.write_text(cards + "- [x] Own  [id:: b-9]\n", encoding="utf-8")
    +    say("sync")
    +    assert WORDS["unclear"] not in todo.read_text(encoding="utf-8")
    +    unread()
    +    assert say("sync")["moved"] == []
    +    text = todo.read_text(encoding="utf-8")
    +    assert all(f"- [{mark}] Task (" in text for mark in (OPEN, READY, WORKING))
    +    assert text.count(WORDS["unclear"]) == 3, "and each says why it would not get there now"
    +    todo.write_text(text.replace(f"- [{OPEN}]", f"- [{READY}]"), encoding="utf-8")
    +    back = [(m["from"], m["to"]) for m in say("sync")["moved"]]
    +    assert back == [(title(OPEN), title(READY)), (title(READY), title(OPEN))]
    +
    +
     def test_the_mark_in_the_own_todo_counts_before_one_elsewhere():
         text = card(DONE, "a-1") + card(OPEN, fields=needs("a-1", "a-2"))
         read = Todo(text, open_elsewhere={"a-1": OPEN, "a-2": WORKING})
    @@ -222,6 +294,14 @@ def test_the_mark_in_the_own_todo_counts_before_one_elsewhere():
         assert read.cards.open_marks["a-1"] == OPEN and read.cards.open_marks["a-2"] == WORKING
     
     
    +def test_an_open_mark_elsewhere_counts_before_the_own_archive():
    +    text = card(OPEN, fields=needs("a-1", "a-2", "a-3"))
    +    marks, archive = {"a-1": WORKING}, {"a-1", "a-2"}
    +    read = Todo(text, open_elsewhere=marks, todos_unread=True, own_archive=archive)
    +    assert waiting(read.cards["b-1"], read.cards) == ["a-1", "a-3"]
    +    assert read.cards.unclear == {"a-3"}
    +
    +
     def test_a_move_by_command_reaches_the_cards_that_wait(todo, say):  # noqa: F811
         todo.write_text(WAITING, encoding="utf-8")
         assert say("move", "b-1", "working", "--reason", "x")["ok"] is True

`tests/test_bus_canonical_root.py`:

    diff --git a/tests/test_bus_canonical_root.py b/tests/test_bus_canonical_root.py
    index beced11..2ce758f 100644
    --- a/tests/test_bus_canonical_root.py
    +++ b/tests/test_bus_canonical_root.py
    @@ -73,13 +73,40 @@ def test_a_git_that_cannot_answer_is_git_unusable(monkeypatch, tmp_path, cause):
         assert caught.value.__cause__ is cause
     
     
    -def test_no_repository_stays_a_plain_bus_error(tmp_path: Path):
    +def test_no_repository_is_a_bus_error_of_its_own(tmp_path: Path):
         """git answered, and its answer was "no". That is not git being unusable."""
    -    from lean_herdr.adapters.bus import BusError, GitUnusable
    +    from lean_herdr.adapters.bus import BusError, GitUnusable, NoRepository
    +
    +    with pytest.raises(BusError) as caught:
    +        canonical_root(tmp_path)
    +    assert isinstance(caught.value, NoRepository) and not isinstance(caught.value, GitUnusable)
    +
    +
    +@pytest.mark.parametrize("broken", ["config", "link", "GIT_DIR"])
    +def test_a_repository_git_cannot_read_is_not_none(monkeypatch, tmp_path: Path, broken):
    +    from lean_herdr.adapters.bus import BusError, GitUnusable, NoRepository
     
    +    if broken == "config":
    +        _git("init", cwd=tmp_path)
    +        (tmp_path / ".git" / "config").write_text("[core\n")
    +    elif broken == "GIT_DIR":
    +        monkeypatch.setenv("GIT_DIR", str(tmp_path / "gone"))
    +    else:
    +        (tmp_path / ".git").write_text("gitdir: gone\n")
         with pytest.raises(BusError) as caught:
             canonical_root(tmp_path)
    -    assert not isinstance(caught.value, GitUnusable)
    +    assert not isinstance(caught.value, (NoRepository, GitUnusable))
    +
    +
    +def test_git_is_asked_in_the_language_its_answer_is_read_in(monkeypatch, tmp_path: Path):
    +    asked = []
    +    real = subprocess.run
    +    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    +    monkeypatch.setattr(
    +        subprocess, "run", lambda cmd, **kw: asked.append(kw["env"]["LC_ALL"]) or real(cmd, **kw)
    +    )
    +    real(["git", "init", "-q"], cwd=tmp_path, check=True)
    +    assert canonical_root(tmp_path) == tmp_path.resolve() and asked == ["C"]
     
     
     def test_checkout_root_is_the_checkout_somebody_stands_in(repo_with_worktree):

`tests/test_land.py`:

    diff --git a/tests/test_land.py b/tests/test_land.py
    index 4b5f23d..7e6e087 100644
    --- a/tests/test_land.py
    +++ b/tests/test_land.py
    @@ -492,6 +492,37 @@ def test_no_error_of_wt_repeats_a_key_or_a_private_word(world, tmp_path, verb, b
         assert "zebra" not in told.lower() and KEY[-10:] not in told
     
     
    +RED, PLAIN = "\x1b[1;31m", "\x1b[0m"
    +MASKED = "in app/my_(withheld).py, (withheld): (withheld)"
    +
    +
    +@pytest.mark.parametrize("red", ["", RED], ids=["plain", "coloured"])
    +def test_no_refused_push_repeats_a_key_or_a_private_word(world, tmp_path, red):
    +    """A colour code ends in a letter, and behind one no rule would look for a word."""
    +    private_word(tmp_path, "zebra")
    +    end = PLAIN if red else ""
    +    said = f"in app/my_zebra.py, {red}Zebra{end}: {red}{KEY}{end} "
    +    world.script(world.hook, HOOK.replace("exec", f"echo '{said}'; exit 1; exec"))
    +    error = world.land()["error"]
    +    assert error.startswith("push_failed: ") and MASKED in error
    +    assert "zebra" not in error.lower() and KEY[-10:] not in error
    +
    +
    +@pytest.mark.parametrize("code", ["check_broken", "git_failed"])
    +def test_no_error_of_git_repeats_a_private_word(world, tmp_path, code):
    +    """git names the address of an origin that is gone: before the merge, or behind it."""
    +    private_word(tmp_path, "zebra")
    +    gone = f"git -C '{world.root}' remote set-url origin '{tmp_path}/my_zebra.git'\n"
    +    if code == "git_failed":
    +        (world.bin / "after-merge").write_text(gone)
    +    else:
    +        subprocess.run(["sh", "-c", gone], check=True)
    +    answer = world.land()
    +    assert code in answer["error"] and answer["merged"] is (code == "git_failed"), answer
    +    said = json.dumps(answer)
    +    assert "my_(withheld).git" in said and "zebra" not in said.lower()
    +
    +
     def test_panes_that_do_not_close_keep_the_worktree(world):
         world.close_answer = {"ok": False, "error": "open_orders", "task_ids": ["o-9"]}
         answer = world.land()

`tests/test_llm.py`:

    diff --git a/tests/test_llm.py b/tests/test_llm.py
    index 84ef4ca..d1c60f0 100644
    --- a/tests/test_llm.py
    +++ b/tests/test_llm.py
    @@ -21,7 +21,7 @@ from pathlib import Path
     
     import pytest
     
    -from lean_herdr.adapters import openrouter
    +from lean_herdr.adapters import bus, openrouter
     from lean_herdr.llm import llm
     from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH, LlmSettings, SettingsError
     from tests.doubles import Completed
    @@ -345,6 +345,35 @@ def test_a_provider_nobody_can_read_gets_no_request(text, monkeypatch, tmp_path,
         assert asked == []
     
     
    +def test_a_config_that_links_to_nothing_gets_no_request(monkeypatch, tmp_path, capsys):
    +    """A missing file means claude. This one is there, and nobody can say what it held."""
    +    path = _write_config(tmp_path, "")
    +    path.unlink()
    +    path.symlink_to(tmp_path / "gone.toml")
    +    asked = _spy_both_providers(monkeypatch, tmp_path)
    +    assert llm.main(["generate"]) == 0
    +    out, err = capsys.readouterr()
    +    assert asked == [] and out == "Changes to lean_herdr/llm.py, tests/test_llm.py\n"
    +    assert "no provider is asked" in err and "a link to nothing" in err, err
    +    (tmp_path / "gone.toml").write_text('[llm]\nprovider = "openrouter"\n', encoding="utf-8")
    +    assert llm.file_settings(tmp_path) == NO_FILE, "a link to a file is as good as the file"
    +
    +
    +@pytest.mark.parametrize(
    +    ("kind", "expected"), [("GitUnusable", []), ("BusError", []), ("NoRepository", ["claude"])]
    +)
    +def test_only_a_git_that_finds_no_repository_means_claude(monkeypatch, capsys, kind, expected):
    +    def boom(*_a, **_kw):
    +        raise getattr(bus, kind)("fatal: what git says")
    +
    +    asked = _spy_both_providers(monkeypatch, Path())
    +    monkeypatch.setattr(llm, "canonical_root", boom)
    +    assert llm.main(["generate"]) == 0
    +    out, err = capsys.readouterr()
    +    assert asked == expected and out == "Changes to lean_herdr/llm.py, tests/test_llm.py\n"
    +    assert "what git says" in err and ("no provider is asked" in err) is not bool(expected)
    +
    +
     def test_a_missing_file_asks_claude(monkeypatch, tmp_path, capsys):
         asked = _spy_both_providers(monkeypatch, tmp_path)
         assert llm.main(["generate"]) == 0

`tests/test_plan.py`:

    diff --git a/tests/test_plan.py b/tests/test_plan.py
    index 9698062..cbb1992 100644
    --- a/tests/test_plan.py
    +++ b/tests/test_plan.py
    @@ -1,4 +1,5 @@
     import json
    +import subprocess
     from pathlib import Path
     
     import pytest
    @@ -11,6 +12,7 @@ from lean_herdr.plan.plan import (
         PlanError,
         Task,
         branch_findings,
    +    git_failed,
         load_plan,
         object_at,
         outline,
    @@ -21,6 +23,7 @@ from lean_herdr.plan.plan import (
         structure,
     )
     from tests.doubles import Completed, FakeProc
    +from tests.landworld import private_word
     
     ROOT = Path("/repo")
     SLUG = "shop"
    @@ -128,6 +131,27 @@ def test_the_text_of_git_is_one_short_line():
         assert said.startswith("error: a fatal: b x") and len(said) == SAID_MAX and said[-1] == "…"
     
     
    +def test_the_text_of_git_repeats_no_private_word(monkeypatch, tmp_path):
    +    """The word would stand where the text is cut: masked first, it does not leave a half."""
    +    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    +    private_word(tmp_path, "zebra")
    +    said = f"fatal: my_zebra {'x' * (SAID_MAX - 21)} zebra"
    +    broken = Completed(returncode=128, stderr=said)
    +    with pytest.raises(PlanError, match=r"^git_failed: .*: fatal: my_\(withheld\) x") as caught:
    +        object_at(ROOT, "main:x", runner=FakeProc(default=broken))
    +    assert "zeb" not in str(caught.value)
    +
    +
    +def test_neither_a_name_nor_a_colour_shows_a_private_word_in_an_error_of_git(monkeypatch, tmp_path):
    +    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    +    private_word(tmp_path, "zebra")
    +    what = "cannot read docs/my-zebra.md on plan/zebra"
    +    named = "git_failed: cannot read docs/my-(withheld).md on plan/(withheld)"
    +    assert str(git_failed(what, None)) == f"{named}: git gave no answer"
    +    red = subprocess.CompletedProcess([], 128, "", "\x1b[31mzebra\x1b[m: \x1b[1;31mZebra")
    +    assert str(git_failed(what, red)) == f"{named}: (withheld): (withheld)"
    +
    +
     def test_outline_hands_the_plan_on_stdin_and_runs_in_the_root():
         seen = {}
     

`tests/test_release.py`:

    diff --git a/tests/test_release.py b/tests/test_release.py
    index 3166efa..f338f79 100644
    --- a/tests/test_release.py
    +++ b/tests/test_release.py
    @@ -409,6 +409,27 @@ def test_a_failed_push_is_repeated_alone(world):
         assert world.tip("main") == world.on_origin("main") == new, "one release, not two"
     
     
    +@pytest.mark.parametrize("code", ["check_broken", "push_failed", "git_failed"])
    +def test_no_error_of_git_repeats_a_private_word(world, tmp_path, monkeypatch, code):
    +    private_word(tmp_path, "zebra")
    +    tip, real = world.tip("dev"), module._advance
    +
    +    def gone(*args):
    +        if args:
    +            real(*args)
    +        world.git("remote", "set-url", "origin", str(tmp_path / "my_zebra.git"))
    +
    +    if code == "check_broken":
    +        gone()
    +    elif code == "git_failed":
    +        monkeypatch.setattr(module, "_advance", gone)
    +    else:
    +        world.script(world.hook, HOOK.replace("exec", "echo in my_zebra.git; exit 1; exec"))
    +    answer = call(world, approve=tip)
    +    assert code in answer["error"] and "my_(withheld).git" in json.dumps(answer), answer
    +    assert "zebra" not in json.dumps(answer).lower()
    +
    +
     class Killed(BaseException):
         pass
     

Run `uv run pytest --continue-on-collection-errors tests/test_addenda.py tests/test_blockers.py tests/test_bus_canonical_root.py tests/test_land.py tests/test_llm.py tests/test_plan.py tests/test_release.py`.
Expected: 28 failed, 362 passed, 2 deselected. The case `GitUnusable` in `tests/test_llm.py` passes before, too: spec point 3 asks for that test alone.

### Step 2 — implementation

`INSTALL.md`:

    diff --git a/INSTALL.md b/INSTALL.md
    index 09e73f7..6b99b5b 100644
    --- a/INSTALL.md
    +++ b/INSTALL.md
    @@ -153,7 +153,9 @@ To ask OpenRouter instead, say so per project:
     
     Its key is read from `$OPENROUTER_API_KEY`, else from opencode's own store at
     `~/.local/share/opencode/auth.json`. With neither, commits fall back the same way. They do so too
    -when `config.toml` cannot be read or holds a wrong value: then neither provider is asked.
    +when `config.toml` cannot be read, when it is wrong in `[llm]`, `[routing]` or at the top level, and when
    +git does not answer or fails: then neither provider is asked. The README's
    +[Configuration](README.md#configuration) lists the cases.
     
         export OPENROUTER_API_KEY=<your key>
     

`README.md`:

    diff --git a/README.md b/README.md
    index d8b13bf..9ba3297 100644
    --- a/README.md
    +++ b/README.md
    @@ -123,9 +123,8 @@ The run's first order records the target, and it holds to the end. An order canc
     start is not that first order: its target does not count, so the next order starts the run anew and may
     name another target, while a `plan/<slug>` branch already built keeps its starting point. A tag
     you change later moves nothing: the board warns with `target_changed`. A run from before this record
    -counts as merged once
    -`work` or `main` carries its plan. The spec is read from the target, then from `work`; when the target
    -lacks it, the first `plan brief` puts it into the worktree and the run commits it.
    +counts as merged once `work` or `main` carries its plan. The spec is read from the target, then from
    +`work`; when the target lacks it, the first `plan brief` puts it into the worktree and the run commits it.
     
     Every order names the branch, the target and the worktree to its worker. `dispatch`, `plan next`,
     `overview` and `board list` answer the target, too. An order without a plan has the target `work`.
    @@ -634,8 +633,10 @@ of the todo. `--archive` adds `archived`, the id, title and date of the tasks in
     goes with no other option.
     Beside the warnings of a pass it tells of tasks that wait for each other (`dependency_cycle`, one shortest
     cycle per group) and of a dependency on an id no note of the vault has (`unknown_dependency`). Such a
    -dependency is open: it stands in `waits_for`, and `ready` refuses the task. While a note of the vault cannot
    -be read it counts as done, because it may stand there.
    +dependency is open: it stands in `waits_for`, and `ready` refuses the task. While an archive cannot be
    +read it counts as done, because it may stand there. While the todo of another project cannot be read,
    +a dependency the own todo lacks counts as open, because it may stand open there, unless the project's own
    +archive has its id: `ready` refuses the task and says so, and a task that is further along stays where it is.
     
     An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
     archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
    @@ -1101,7 +1102,9 @@ out again counts: it would be pushed all the same.
     A finding names `commit`, `file`, `line` and `rule`, never the text it found; a private word appears
     as `private:<its number in the list>`. A finding in a name has `(file name)` as its `file`, and a file
     with such a name is `(name withheld)` in every other finding, and in what `plan land` and `release`
    -say about protected paths and an unclean checkout. An example in a test is exempt from the key rules when its own
    +say about protected paths and an unclean checkout. Where they, `plan check` and `plan next` repeat the words
    +of git, `wt` or a hook (`push_failed`, `merge_failed`, `git_failed`, `check_broken`), `(withheld)` stands in
    +the place of a key or a private word. An example in a test is exempt from the key rules when its own
     line carries the comment `lean-herdr: scan-ok`, and `exemptions` lists it. Private words know no
     exemption. The exit code is 0 only when the search ran to its end and found nothing.
     
    @@ -1159,10 +1162,16 @@ in `models.auto.toml` beside it, which beats the built-in; `--effort` beats
     `[llm].effort`, which beats the built-in `minimal`. The pre-review judge has
     keys of its own — see the work-order section. `models.auto.toml` is what
     `lean-herdr models` writes, and it loses to every line an operator wrote by
    -hand. A broken `models.auto.toml` costs the overlay alone. A `config.toml` that cannot be read or holds
    -a wrong value asks no provider at all, since nobody knows which one you chose: the commit message then
    -comes from the builder's subject line or the file names, `llm prereview` answers `skipped`, and stderr
    -says why. A missing file, or one without `[llm]` or `provider`, means `claude`. Neither costs the commit.
    +hand. A broken `models.auto.toml` costs the overlay alone.
    +
    +No provider is asked while nobody can tell which one you chose. That is so when `config.toml` cannot be
    +read (it is a link to nothing, a directory or no valid TOML), when it holds a wrong value or an unknown
    +key in `[llm]`, an unknown key at the top level, a `[land]` table, a `roles` that is no table or a wrong
    +`[routing]`, and when git does not answer or fails, so that nobody knows where the file is. A wrong value
    +anywhere else in it, inside `[roles.<role>]` or `[models]` for one, is not looked at here: the provider it
    +names is asked. The commit still happens without a provider: its message comes from the builder's subject
    +line or the file names, `llm prereview` answers `skipped`, and stderr says why. A missing file, one
    +without `[llm]` or `provider`, and a directory in no repository are no errors and mean `claude`.
     
     Which model and which runtime each role gets is configured per role, in
     `[roles.orchestrator]`, `[roles.builder]`, `[roles.reviewer]`, `[roles.plan-writer]` and `[roles.plan-reviewer]`:

`lean_herdr/adapters/bus.py`:

    diff --git a/lean_herdr/adapters/bus.py b/lean_herdr/adapters/bus.py
    index b12e7ca..b83434a 100644
    --- a/lean_herdr/adapters/bus.py
    +++ b/lean_herdr/adapters/bus.py
    @@ -8,6 +8,7 @@ wrong in different ways.
     from __future__ import annotations
     
     import json
    +import os
     import re
     import subprocess
     from dataclasses import dataclass
    @@ -25,7 +26,7 @@ class BusError(RuntimeError):
     class GitUnusable(BusError):
         """git itself could not answer -- missing, hung, or output that does not decode.
     
    -    Not "this is no repository": that stays a plain BusError carrying git's own
    +    Not "this is no repository": that is a NoRepository carrying git's own
         words. The two need different repairs -- `git init` there, a PATH or a disk
         here -- and a caller that cannot tell them apart sends the operator to the
         wrong one. A BusError all the same, so every caller that already names a bus
    @@ -33,12 +34,26 @@ class GitUnusable(BusError):
         """
     
     
    +class NoRepository(BusError):
    +    """git looked and found no repository around the directory.
    +
    +    Every other failure of git, somebody else's checkout or a broken `.git/config` for one, says
    +    nothing about whether there is one, and stays a plain BusError.
    +    """
    +
    +
    +#: How git begins that answer in English. For a GIT_DIR that leads nowhere it says
    +#: `not a git repository: <path>`: there somebody has named one, and it is broken.
    +_NO_REPOSITORY = "not a git repository (or any "
    +
    +
     def _rev_parse(option: str, cwd: str | Path | None) -> str:
         """The one line `git rev-parse <option>` prints; the errors of canonical_root()."""
         try:
             proc = subprocess.run(
                 ["git", "rev-parse", option],
                 cwd=str(cwd) if cwd is not None else None,
    +            env={**os.environ, "LC_ALL": "C"},
                 capture_output=True,
                 text=True,
                 timeout=GIT_TIMEOUT_S,
    @@ -50,7 +65,8 @@ def _rev_parse(option: str, cwd: str | Path | None) -> str:
             # non-UTF-8 byte in the path is a ValueError nobody else names.
             raise GitUnusable(f"git_unusable: {exc}") from exc
         if proc.returncode != 0:
    -        raise BusError(f"git rev-parse {option} failed: {proc.stderr.strip()}")
    +        kind = NoRepository if _NO_REPOSITORY in proc.stderr else BusError
    +        raise kind(f"git rev-parse {option} failed: {proc.stderr.strip()}")
         return proc.stdout.strip()
     
     
    @@ -71,9 +87,9 @@ def canonical_root(cwd: str | Path | None = None) -> Path:
         `--project-root` value in the project comes from this function — never from
         $PWD, never from a worktree path (B12).
     
    -    Raises BusError when git answers that this is no repository, and
    -    GitUnusable when git could not be asked at all. Every `main()` with a
    -    BusError rung reports both by name.
    +    Raises NoRepository when git answers that this is none, GitUnusable when
    +    git could not be asked at all, and a plain BusError when it failed itself.
    +    Every `main()` with a BusError rung reports all three by name.
         """
         return _common_dir(cwd).parent
     

`lean_herdr/board/blockers.py`:

    diff --git a/lean_herdr/board/blockers.py b/lean_herdr/board/blockers.py
    index 6e9fb34..49cf22e 100644
    --- a/lean_herdr/board/blockers.py
    +++ b/lean_herdr/board/blockers.py
    @@ -52,7 +52,7 @@ def _shape(template: str, **parts: str) -> str:
     def _written() -> re.Pattern[str]:
         """A code span, which only quotes, or a whole note with the space before it."""
         words = texts()["waits"]
    -    columns = [*texts()["columns"].values(), words["missing"]]
    +    columns = [*texts()["columns"].values(), words["missing"], words["unclear"]]
         column = "|".join([*map(re.escape, columns), r"\[.\]"])
         one = _shape(words["blocker"], id=r"[\w?-]+", column=column)
         more = _shape(words["more"], count=r"\d+")

`lean_herdr/board/board.py`:

    diff --git a/lean_herdr/board/board.py b/lean_herdr/board/board.py
    index 44e8873..ddebab7 100644
    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -183,7 +183,8 @@ def look(
     
     
     def _read(text: str, ids: VaultIds) -> Todo:
    -    return Todo(text, elsewhere=ids.elsewhere, open_elsewhere=ids.open_marks)
    +    others = (ids.elsewhere, ids.open_marks, ids.todos_unread, ids.own_archive)
    +    return Todo(text, (), *others)
     
     
     def update_todo(

`lean_herdr/board/columns.py`:

    diff --git a/lean_herdr/board/columns.py b/lean_herdr/board/columns.py
    index 7299c37..225ab04 100644
    --- a/lean_herdr/board/columns.py
    +++ b/lean_herdr/board/columns.py
    @@ -76,18 +76,23 @@ def waiting(card: Card, cards: Cards) -> list[str]:
         """The dependencies of this card that are not settled, each once.
     
         One is settled when it stands on done, in this todo or in another one of the vault, or when no
    -    todo has it as a task but an archive has its id. An id that is in no note at all is not.
    +    todo has it as a task but an archive has its id. An id that is in no note at all is not, nor
    +    is one this todo lacks while another todo cannot be read, unless the board's own archive has it.
         """
    -    return [d for d in dict.fromkeys(card.depends) if d in cards.unsettled or d in cards.lost]
    +    open_ones = cards.unsettled | cards.lost | cards.unclear
    +    return [d for d in dict.fromkeys(card.depends) if d in open_ones]
     
     
     def _blockers(card: Card, cards: Cards) -> list[tuple[str, str]]:
         """What the card waits for, each with its column."""
    -    gone = texts()["waits"]["missing"]
    -    return [
    -        (d, title(cards.open_marks[d]) if d in cards.open_marks else gone)
    -        for d in waiting(card, cards)
    -    ]
    +    words = texts()["waits"]
    +
    +    def column(task_id: str) -> str:
    +        if task_id in cards.open_marks:
    +            return title(cards.open_marks[task_id])
    +        return words["unclear" if task_id in cards.unclear else "missing"]
    +
    +    return [(d, column(d)) for d in waiting(card, cards)]
     
     
     def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:

`lean_herdr/board/ids.py`:

    diff --git a/lean_herdr/board/ids.py b/lean_herdr/board/ids.py
    index 26176d5..7fec477 100644
    --- a/lean_herdr/board/ids.py
    +++ b/lean_herdr/board/ids.py
    @@ -33,6 +33,8 @@ class VaultIds:
         open_marks: dict[str, str] = field(default_factory=dict)
         #: What could not be read. While there is one, no id is sure to be free.
         problems: list[str] = field(default_factory=list)
    +    #: Another todo is among it, or a table that names one: `open_marks` may lack a task.
    +    todos_unread: bool = False
         #: The digest of every card in the board's own archive.
         archived: dict[str, str] = field(default_factory=dict)
     
    @@ -45,6 +47,11 @@ class VaultIds:
             """Whether the board's own archive has a task with this id."""
             return self.archive in self.notes.get(task_id, ())
     
    +    @property
    +    def own_archive(self) -> set[str]:
    +        """The ids of every task in the board's own archive. Empty while it cannot be read."""
    +        return {task_id for task_id in self.notes if self.in_archive(task_id)}
    +
         def strangers(self, task_id: str) -> list[str]:
             """The notes with a task of this id, the board's own two left out."""
             return [note for note in self.notes.get(task_id, ()) if note != self.archive]
    @@ -86,6 +93,7 @@ def vault_ids(repo: str, paths: BoardPaths) -> VaultIds:
         vault, others, broken = other_boards(repo)
         found = VaultIds(own=_name(paths.todo, vault), archive=_name(paths.archive, vault))
         found.problems += [f"ids_unreadable: {text}" for text in broken]
    +    found.todos_unread = bool(broken)
         notes = [paths.archive, *(note for other in others for note in (other.todo, other.archive))]
         todos = {other.todo for other in others}
         # Two boards may share an archive: once is enough, or each id in it would be double.
    @@ -97,6 +105,7 @@ def vault_ids(repo: str, paths: BoardPaths) -> VaultIds:
                 text = note.read_bytes().decode("utf-8")
             except (OSError, UnicodeError) as exc:
                 found.problems.append(f"ids_unreadable: {name}: {type(exc).__name__}")
    +            found.todos_unread = found.todos_unread or note in todos
                 continue
             found.taken.update(ids_in(text))
             if note in todos:

`lean_herdr/board/listing.py`:

    diff --git a/lean_herdr/board/listing.py b/lean_herdr/board/listing.py
    index f3ecad8..8e00531 100644
    --- a/lean_herdr/board/listing.py
    +++ b/lean_herdr/board/listing.py
    @@ -27,7 +27,9 @@ Steps = Mapping[str, Sequence[str]]
     
     def _note(name: str, path: Path, paths: BoardPaths, ids: VaultIds | None = None) -> Todo:
         """A note of the board. The error names no text of it: a decoding error would quote some."""
    -    others = (None, None) if ids is None else (ids.elsewhere, ids.open_marks)
    +    others = ()
    +    if ids is not None:
    +        others = (ids.elsewhere, ids.open_marks, ids.todos_unread, ids.own_archive)
         try:
             return Todo(path.read_text(encoding="utf-8"), paths.read_tags, *others)
         except (OSError, UnicodeError) as exc:

`lean_herdr/board/todo.py`:

    diff --git a/lean_herdr/board/todo.py b/lean_herdr/board/todo.py
    index 2d82c67..843e84b 100644
    --- a/lean_herdr/board/todo.py
    +++ b/lean_herdr/board/todo.py
    @@ -81,7 +81,11 @@ class Cards(dict[str, Card]):
         """The cards by id, and what a dependency asks of the whole note."""
     
         def __init__(
    -        self, cards: Mapping[str, Card], open_marks: Mapping[str, str], lost: Iterable[str]
    +        self,
    +        cards: Mapping[str, Card],
    +        open_marks: Mapping[str, str],
    +        lost: Iterable[str],
    +        unclear: Iterable[str],
         ) -> None:
             super().__init__(cards)
             #: The mark of every task that is not done, by its id: those of this note, and those of the
    @@ -90,6 +94,9 @@ class Cards(dict[str, Card]):
             self.unsettled = frozenset(open_marks)
             #: The dependencies whose id no note of the vault has.
             self.lost = frozenset(lost)
    +        #: Those another todo may have as open: one could not be read, and neither this note nor the
    +        #: board's own archive has them.
    +        self.unclear = frozenset(unclear)
     
     
     @dataclass(frozen=True)
    @@ -105,6 +112,8 @@ class Todo:
         `read_tags`: a title leaves out the tags below these, `<tag>/<name>`. `elsewhere`: every id
         in the other notes of the vault; None while one of them cannot be read, and then no
         dependency counts as lost. `open_elsewhere`: the `open_marks` of the other todos.
    +    `todos_unread`: one of those could not be read, so these marks may lack some. `own_archive`:
    +    the ids in the board's own archive, which count as done even then.
         """
     
         def __init__(
    @@ -113,10 +122,14 @@ class Todo:
             read_tags: Sequence[str] = (),
             elsewhere: Collection[str] | None = None,
             open_elsewhere: Mapping[str, str] | None = None,
    +        todos_unread: bool = False,
    +        own_archive: Collection[str] = (),
         ) -> None:
             self._read_tags = tuple(read_tags)
             self._elsewhere = elsewhere
             self._open_elsewhere = dict(open_elsewhere or {})
    +        self._todos_unread = todos_unread
    +        self._own_archive = own_archive
             # Each line keeps its own end: a note may mix them.
             parts = _LINE_END.split(text)
             self._lines = parts[::2]
    @@ -153,14 +166,16 @@ class Todo:
             used = Counter(task_ids(self.text))
             others = {i: mark for i, mark in self._open_elsewhere.items() if i not in used}
             cards = {i: twins[0] for i, twins in self._twins.items()}
    -        self.cards = Cards(cards, others | open_marks(self.text), self._lost(cards.values()))
    +        wanted = {task_id for card in cards.values() for task_id in card.depends}
    +        unclear = wanted.difference(used, self._own_archive) if self._todos_unread else ()
    +        marks = others | open_marks(self.text)
    +        self.cards = Cards(cards, marks, self._lost(wanted), unclear)
             #: Cards whose id another task of this note carries too: nobody can tell which is meant.
             self.duplicates: set[str] = {task_id for task_id in self.cards if used[task_id] > 1}
     
    -    def _lost(self, cards: Iterable[Card]) -> set[str]:
    +    def _lost(self, wanted: set[str]) -> set[str]:
             if self._elsewhere is None:
                 return set()
    -        wanted = {task_id for card in cards for task_id in card.depends}
             return wanted.difference(self._elsewhere, ids_in(self.text))
     
         def _card(self, task_id: str, mark: str, body: str, start: int) -> Card:

`lean_herdr/llm/llm.py`:

    diff --git a/lean_herdr/llm/llm.py b/lean_herdr/llm/llm.py
    index 2fc8c43..067e511 100644
    --- a/lean_herdr/llm/llm.py
    +++ b/lean_herdr/llm/llm.py
    @@ -34,7 +34,7 @@ from pathlib import Path
     from typing import Any
     
     from lean_herdr.adapters import claude, openrouter
    -from lean_herdr.adapters.bus import GIT_TIMEOUT_S, BusError, GitUnusable, canonical_root
    +from lean_herdr.adapters.bus import GIT_TIMEOUT_S, BusError, NoRepository, canonical_root
     from lean_herdr.adapters.openrouter import ENDPOINT, api_key
     from lean_herdr.adapters.worktree import find_worktree
     from lean_herdr.orders.orders import COMMIT_RE
    @@ -550,10 +550,10 @@ def file_settings(root: Any = None, *, cwd: Any = None) -> LlmSettings:
         stderr, where an operator sees it without the commit paying for it.
     
         A missing file, no `[llm]` in it and a directory that is no repository are
    -    the built-in defaults. A config.toml that cannot be read or holds a wrong
    -    value is `provider = NO_PROVIDER`: nobody knows which provider the human
    -    chose, so none gets a request. The same goes for a git that cannot say
    -    where the file is.
    +    the built-in defaults. A config.toml that cannot be read, a link to nothing
    +    among them, or that `llm_settings()` refuses is `provider = NO_PROVIDER`:
    +    nobody knows which provider the human chose, so none gets a request. The
    +    same goes for a git that cannot say where the file is, whatever its reason.
     
         `SETTINGS_PATH` is relative and gets joined onto the repo root, not
         onto $PWD: the generator runs in the builder's worktree, and a
    @@ -569,12 +569,14 @@ def file_settings(root: Any = None, *, cwd: Any = None) -> LlmSettings:
         try:
             try:
                 base = Path(root) if root is not None else canonical_root(cwd)
    -        except BusError as exc:
    -            if isinstance(exc, GitUnusable):
    -                raise
    +        except NoRepository as exc:
                 # No repository, no project: nobody has chosen anything there.
                 print(f"lean-herdr llm: ignoring the settings file: {exc}", file=sys.stderr)
                 return LlmSettings()
    +        config = base / SETTINGS_PATH
    +        if config.is_symlink() and not config.exists():
    +            # `read_settings` takes it for a missing file. Somebody has put it there.
    +            raise SettingsError(f"settings unreadable at {config}: a link to nothing")
             try:
                 return llm_settings_layered(base)
             except OverlayError as exc:
    @@ -584,9 +586,9 @@ def file_settings(root: Any = None, *, cwd: Any = None) -> LlmSettings:
                 # config.toml.
                 print(f"lean-herdr llm: ignoring the overlay: {exc}", file=sys.stderr)
                 return llm_settings(read_settings(base / SETTINGS_PATH))
    -    except (SettingsError, GitUnusable, OSError, subprocess.SubprocessError, ValueError) as exc:
    -        # GitUnusable: a git that is missing, hung, or answers a path that does
    -        # not decode. OSError, SubprocessError and ValueError stay as the belt
    +    except (SettingsError, BusError, OSError, subprocess.SubprocessError, ValueError) as exc:
    +        # BusError: a git that is missing, hung, answers a path that does not
    +        # decode, or fails itself. OSError, SubprocessError and ValueError stay as the belt
             # on this function's own promise: it never raises, because a raise here
             # aborts the commit worktrunk is in the middle of, and in `prereview`
             # mode it would end as a traceback with exit 1 -- this CLI's word for

`lean_herdr/plan/land.py`:

    diff --git a/lean_herdr/plan/land.py b/lean_herdr/plan/land.py
    index 110ea41..06fbf5f 100644
    --- a/lean_herdr/plan/land.py
    +++ b/lean_herdr/plan/land.py
    @@ -87,7 +87,6 @@ PROTECTED = (
     DOCS = ("docs/**", "**/*.md")
     
     _HOOK_LINE = re.compile(r"^[^#\n]*\blean-herdr scan --push\b", re.MULTILINE)
    -_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
     
     
     @dataclass(frozen=True)
    @@ -296,7 +295,7 @@ def failure(runner: Any, root: Path, code: str, *cmd: str) -> tuple[int | None,
         except (OSError, subprocess.SubprocessError) as exc:
             return None, LandError(code, masked(f"{cmd[0]}: {exc}"))
         # Before the cut: half a key is one that no rule finds.
    -    said = masked(_ANSI.sub("", f"{done.stdout}\n{done.stderr}")).strip()[-SAID_LEN:]
    +    said = masked(f"{done.stdout}\n{done.stderr}").strip()[-SAID_LEN:]
         return done.returncode, LandError(code, said or f"{cmd[0]} exited {done.returncode}")
     
     

`lean_herdr/plan/plan.py`:

    diff --git a/lean_herdr/plan/plan.py b/lean_herdr/plan/plan.py
    index 5f346a4..3b2e00c 100644
    --- a/lean_herdr/plan/plan.py
    +++ b/lean_herdr/plan/plan.py
    @@ -16,6 +16,7 @@ from pathlib import Path
     from typing import Any
     
     from lean_herdr.plan.rendering import Unavailable, faults
    +from lean_herdr.safety.scan import masked
     from lean_herdr.settings import STAGES, SettingsError, role_for_work
     
     PLANS_DIR = "docs/lean-md/plans"
    @@ -136,10 +137,10 @@ def one_line(text: str) -> str:
     
     
     def git_failed(what: str, proc: subprocess.CompletedProcess[str] | None) -> PlanError:
    -    """The error for a git command that failed itself, with git's own words."""
    -    if proc is None:
    -        return PlanError(f"git_failed: {what}: git gave no answer")
    -    return PlanError(f"git_failed: {what}: {one_line(proc.stderr or f'exit {proc.returncode}')}")
    +    """The error for a git command that failed itself, with git's own words. All of it is masked:
    +    `what` names a ref and a path."""
    +    said = "git gave no answer" if proc is None else proc.stderr or f"exit {proc.returncode}"
    +    return PlanError(f"git_failed: {masked(what)}: {one_line(masked(said))}")
     
     
     def object_at(root: Path, name: str, *, runner: Any) -> str | None:

`lean_herdr/safety/scan.py`:

    diff --git a/lean_herdr/safety/scan.py b/lean_herdr/safety/scan.py
    index a80bae1..846a7ac 100644
    --- a/lean_herdr/safety/scan.py
    +++ b/lean_herdr/safety/scan.py
    @@ -70,6 +70,7 @@ _KEY_BLOCK = re.compile(
         KEY_RULES["private_key"].pattern + r".*?(?:-----END [A-Z0-9 ]*-----|\Z)", re.DOTALL
     )
     
    +_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
     _HUNK = re.compile(rb"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
     _SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
     #: What git writes in quotes for a control character, a quote or a backslash in a name.
    @@ -117,7 +118,10 @@ def _run(
         env: Mapping[str, str] | None = None,
         timeout: float | None = None,
     ) -> subprocess.CompletedProcess[bytes]:
    -    """One git command. Every exit code outside `codes` is a ScanError."""
    +    """One git command. Every exit code outside `codes` is a ScanError.
    +
    +    It carries git's own words, and those of a hook, masked: every caller may answer with them.
    +    """
         cmd = ["git", "--no-replace-objects", "-c", "core.quotePath=false", *args]
         try:
             proc = subprocess.run(
    @@ -135,7 +139,7 @@ def _run(
             said = (proc.stdout + proc.stderr if args[0] == "push" else proc.stderr).decode(
                 "utf-8", "replace"
             )
    -        raise ScanError(f"git {args[0]} exited {proc.returncode}: {said.strip()}")
    +        raise ScanError(f"git {args[0]} exited {proc.returncode}: {masked(said.strip())}")
         return proc
     
     
    @@ -202,13 +206,14 @@ def shown(names: Iterable[str]) -> list[str]:
     def masked(text: str) -> str:
         """The output of a program for an answer: `MASK` in the place of whatever a rule finds.
     
    +    Its colour codes go first. One ends in a letter, and most rules find nothing right behind one.
         Without a readable list of private words nobody can tell, so nothing of it is shown.
         """
         try:
             rules = [_KEY_BLOCK, *KEY_RULES.values(), *private_rules().values()]
         except SettingsError as exc:
             return f"{MASK}: {exc}"
    -    text = unicodedata.normalize("NFC", text)
    +    text = unicodedata.normalize("NFC", _ANSI.sub("", text))
         for rule in rules:
             text = rule.sub(MASK, text)
         return text

`lean_herdr/templates/notes/de.toml`:

    diff --git a/lean_herdr/templates/notes/de.toml b/lean_herdr/templates/notes/de.toml
    index 7120910..dcb34b8 100644
    --- a/lean_herdr/templates/notes/de.toml
    +++ b/lean_herdr/templates/notes/de.toml
    @@ -50,6 +50,7 @@ note = "(Wartet auf: {blockers}, {settled} von {total} gelöst)"
     blocker = "{id} ({column})"
     more = " und {count} weitere"
     missing = "nicht gefunden"
    +unclear = "ungeklärt, eine andere Todo ist nicht lesbar"
     
     # What a column still asks of a card.
     [missing]

`lean_herdr/workers/awaiting.py`:

    diff --git a/lean_herdr/workers/awaiting.py b/lean_herdr/workers/awaiting.py
    index 70a4d3f..bfe3a58 100644
    --- a/lean_herdr/workers/awaiting.py
    +++ b/lean_herdr/workers/awaiting.py
    @@ -174,7 +174,9 @@ def _rounds(order: Order, orders_dir: str | Path) -> list[Order]:
             from lean_herdr.plan.plancmd import same_work
             from lean_herdr.plan.target import plan_orders
     
    -        return same_work(counted(plan_orders(order.plan, orders_dir=orders_dir)), order)
    +        rounds = same_work(counted(plan_orders(order.plan, orders_dir=orders_dir)), order)
    +        own = next((n for n, one in enumerate(rounds, 1) if one.id == order.id), None)
    +        return rounds[:own]
         found, one = [order], order
         while one.after and one.after not in [seen.id for seen in found]:
             one = fold(read_events(one.after, orders=orders_dir))

Run the command of step 1 again. Expected: 390 passed, 2 deselected.
The whole suite (`uv run pytest`, about 2 min): 3738 passed, 19 deselected. `uv run ruff check`,
`uv run ruff format --check` and `uv run ty check` find nothing.

@call verify(INSTALL.md README.md lean_herdr/adapters/bus.py lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/llm/llm.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/safety/scan.py lean_herdr/templates/notes/de.toml lean_herdr/workers/awaiting.py)
@call gate(lean_herdr/adapters/bus.py lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/llm/llm.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/safety/scan.py lean_herdr/workers/awaiting.py tests/test_addenda.py tests/test_blockers.py tests/test_bus_canonical_root.py tests/test_land.py tests/test_llm.py tests/test_plan.py tests/test_release.py)
@call commit("INSTALL.md README.md lean_herdr/adapters/bus.py lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/llm/llm.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/safety/scan.py lean_herdr/templates/notes/de.toml lean_herdr/workers/awaiting.py tests/test_addenda.py tests/test_blockers.py tests/test_bus_canonical_root.py tests/test_land.py tests/test_llm.py tests/test_plan.py tests/test_release.py", "fix(claude): close the loose ends of the plan claude-judge")
@phase-end
