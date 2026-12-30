@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# The todo as a kanban board — lean-herdr plan

Spec: `docs/specs/2026-12-30-aufgaben-board-design.md`

The valid text is that of commit `36f387f` on `main`. The copy in this worktree is older: it lacks
section 5.5 and the last changes to sections 4 and 6. Read `git show 36f387f:docs/specs/2026-12-30-aufgaben-board-design.md`.

## Goal

The tasks of the vault's todo are the cards of a kanban board. lean-herdr moves a card along with the
plan run that works on it, checks every move made by hand, and writes the run's state, a question and a
trouble below the task. Orders without a plan stand in a note of their own. The mirror with one note per
order is gone.

## Architecture

The new package `lean_herdr/board/` replaces `lean_herdr/mirror/`:

- `vaultfs.py` and `overview.py` move there from `mirror/` (task 1).
- `texts.py` reads `de.toml` and makes agents' texts harmless, `config.py` reads `[board.<repo>]`,
  `todo.py` parses and edits the note (task 1).
- `ids.py` reads the ids of every todo and archive in the vault, so that none is used twice (task 1).
- `columns.py` holds the conditions and the rules of a pass and is pure, `runs.py` reads the runs out of
  the log and git, `memory.py` keeps the last pass and the history (task 2).
- `board.py` is one pass from the lock to the history, and the verb `lean-herdr board` (task 3).
- `solo.py` writes the single orders, `hooks.py` is what the other commands call (task 4).

`columns.py` never reads a file and `todo.py` never sees git, so the rules are testable on plain text.
`plancmd.next_answer` (task 2) is the one source for a run's state: a card and `plan next` cannot
disagree. Task 4 removes `lean_herdr/mirror/`; until then both exist and the tree is green after each task.

The code of all tasks ran in a throwaway clone of `0b62a13`: `pytest`, `ruff`, `ruff format --check` and
`ty` were clean after each task, each commit holding only the files its task names. The expected results below come from there. The parser also read the
real todo, read-only: 36 cards, and the text came back byte for byte.

The phase `acceptance` belongs to the human, after the merge. No worker gets it.

@phase "constraints"
## Global Constraints

The spec that counts is the text of commit `36f387f`. The copy in this worktree is older: it lacks section
5.5 (one id, one task in the whole vault) and `--prefix` in 5.2a, and it is outdated in section 4 (which
answers carry `no_tasks` and `unknown_task`), 5.4 (the archive) and 6 (failed orders). Read the valid text through `ctx_shell` with `raw=true`:

    git show 36f387f:docs/specs/2026-12-30-aufgaben-board-design.md

Do not judge against the copy, and do not edit it: the merge brings the new text. A diff against the tip
of `main` that seems to undo these sections only shows the older base of this branch.

Limits of the human, for every task and every review:

- No `lean_herdr/` file goes above 800 production lines; the target is 600. Blank, comment and docstring
  lines do not count. Measure with the script below, never with `wc -l`. `workspace/checkcmd.py` (716) and
  `workers/dispatch.py` (658) were above the target before this plan; dispatch grows by 4.
- The German texts of the notes stand in `lean_herdr/templates/notes/de.toml` and nowhere else. Code,
  tests, prompts, README and commits are English. Tests take German words from `texts()`.
- Tests and workers never write into the real Obsidian vault: temporary directories only. Nobody edits a
  file in the vault or its `config.toml`.
- The human adds the table `[board.lean-herdr]` to the vault's `config.toml` after the merge, because
  today's version refuses it. No task does it, none depends on it.
- Nobody runs `lean-herdr workspace up`, `lean-herdr mirror sync` or `lean-herdr board` by hand, nobody
  pushes, nobody uses `--force`. Nobody runs `lean-herdr workspace init` either: from a worktree it writes
  into the main checkout.
- The installed version keeps mirroring during the run. New notes below `Lean-Herdr/Läufe` are expected.

Invariants of the spec:

- Not part of this: a running watcher, starting a run or approving a merge by dragging a card, automatic
  archiving, an Obsidian plugin of our own.
- A failure of the board never changes `ok` of another command. It becomes an entry in `warnings`.
- Without `[board.<repo>]` lean-herdr acts as without a vault: no error, no note, no notice.
- A pass uses no network. `origin/main` is what this machine knows of it.
- Only top-level tasks with an id are touched. `ent-` tasks get their tag and never move.
- An archive is read for its ids alone. No command prints anything else of it, no warning either.
- An id belongs to one task in the whole vault: the todos and archives of all `[board.…]` tables count.
  lean-herdr never gives a task another id. It writes no other project's note.
- `no_tasks` and `unknown_task` stand only in answers about that very run, before and after its merge: a
  write to one of its orders, `plan next` and `dispatch close`. `board sync`, `workspace up` and calls about
  other runs do not name them.
- A failed single order stands in dropped, like a canceled one, with the reason below it.
- While an id is used twice, lean-herdr does not move that task and `board move` refuses it.
- Looking for a free id and writing it happen under one lock for all projects.
- A run never takes a card to dropped, nor out of done or dropped. It takes a card to done only from
  acceptance.
- The note is written under the lock, through a temporary file, and only if it did not change since it
  was read.

Where the spec leaves a choice, the plan decided:

- A line below a task is ours when its text is exactly one lean-herdr wrote and remembers. The todo
  carries lines by hand that also start like ours, and those stay.
- A task seen for the first time stays as it is, but an open run moves it at once. A task written right
  before its run's first order would otherwise never leave its column.
- A run merged and pushed between two passes takes its card through acceptance to done, if the card still
  stands where the run had put it.
- Leaving done removes the completion date.
- A run that cannot be read (`run_unknown`) is told by `board sync` too: the spec limits only `no_tasks`
  and `unknown_task`, and nothing else would say why its cards stand still.
- An id counts as used twice when two tasks carry it, subtasks included, because the Tasks plugin sees
  those too. A text that only names an id does not count there, but `board add` avoids its number.
- A pass warns of the ids in the own todo. A double between two other notes is their project's to tell.
- The notes are named by their path in the vault without `.md`, as plain text and never as a link.
- The next number is counted per letters: `b-12` says nothing about `c-`.
- The one line `Störung` carries the run's trouble and the doubled id together.
- An `ent-` task with a doubled id gets that line too; it is the only one it ever gets.
- An archive that cannot be read, the own one included, is treated like a todo that cannot be read: a
  warning in a pass, a refusal in `board add`.
- The orchestrator may run `board show`, `move` and `add`; no worker may run `board`.

The script that measures. Create it as `.lean-ctx/lean-herdr/.tmp-loc.py` with exactly this content; git
ignores it, and it stays there for the later tasks and the reviews:

    import ast
    import tokenize
    from pathlib import Path

    SKIP = (
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENDMARKER,
        tokenize.ENCODING,
    )
    DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


    def production_loc(path):
        code = set()
        with path.open("rb") as handle:
            for token in tokenize.tokenize(handle.readline):
                if token.type not in SKIP:
                    code.update(range(token.start[0], token.end[0] + 1))
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, DOCUMENTED) and ast.get_docstring(node, clean=False) is not None:
                code -= set(range(node.body[0].lineno, node.body[0].end_lineno + 1))
        return len(code)


    rows = sorted(((production_loc(p), str(p)) for p in Path("lean_herdr").rglob("*.py")), reverse=True)
    for count, name in rows[:12]:
        print(count, name)
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "lean_herdr/board/__init__.py lean_herdr/board/config.py lean_herdr/board/ids.py lean_herdr/mirror/overview.py lean_herdr/board/overview.py lean_herdr/board/texts.py lean_herdr/board/todo.py lean_herdr/mirror/vaultfs.py lean_herdr/board/vaultfs.py lean_herdr/cli.py lean_herdr/mirror/mirror.py lean_herdr/mirror/notes.py lean_herdr/settings.py lean_herdr/templates/notes/de.toml tests/test_board_config.py tests/test_board_ids.py tests/test_board_todo.py tests/test_manifest.py tests/test_mirror.py tests/test_mirror_notes.py tests/test_overview.py tests/test_vaultfs.py")
## Task 1: Read and write the todo

**Files:** move `vaultfs.py` and `overview.py`, create `texts.py`, `config.py`, `todo.py`, `ids.py` and three
test files, modify the rest of the route line.

**Interfaces — Produces:**
- `texts() -> dict[str, dict[str, str]]`, `clean(text: str, limit: int = 200) -> str` in `board/texts.py`
- `board_paths(repo: str) -> BoardPaths | None` with `todo`, `archive`, `solo`, and
  `other_boards(repo) -> tuple[Path, list[BoardPaths], list[str]]` in `board/config.py`
- `vault_ids(repo, paths) -> VaultIds` in `board/ids.py`: `.own`, `.notes`, `.taken`, `.problems`,
  `.doubled(todo) -> dict[str, list[str]]`
- `Todo(text)` in `board/todo.py`: `.text`, `.cards: dict[str, Card]`, `.duplicates`, `set_mark`, `tag`,
  `set_field`, `drop_field`, `put_lines(id, old, new)`, `add_line`,
  `next_id(section, taken, prefix=None)`, `add(section, id, title, done_when)`; `ids_in(text)` and
  `task_ids(text)`, both `-> list[str]`; `TodoError`; `TAG`
- `vault_lock`, `VaultError`, `inside`, `write_note` in `board/vaultfs.py`; `vault_tables()` in `settings.py`

Blocks marked "diff" show `-` lines to replace, `+` lines to write and unmarked lines as context.
A `~~` line only says where the next change sits; neither it nor the first column goes into the file.
Blocks marked "new" are the whole file, indented by four spaces here.

### Step 1 — move the two modules

Create the empty file `lean_herdr/board/__init__.py`, then run:

    git mv lean_herdr/mirror/vaultfs.py lean_herdr/board/vaultfs.py
    git mv lean_herdr/mirror/overview.py lean_herdr/board/overview.py

`overview.py` keeps its text. The lock and two error codes lose the mirror's name:

`lean_herdr/board/vaultfs.py`, diff:

    ~~ line 1 before this task
    -"""Writing into the vault: only where lean-herdr may, and never over a newer note."""
    +"""Writing into the vault: only inside it, and never over a newer note."""

     from __future__ import annotations
    ~~ line 12 before this task
     from pathlib import Path

    -LOCK_FILE = "mirror.lock"
    +LOCK_FILE = "board.lock"
     #: More than the holder may wait for herdr (`overview.AGENTS_TIMEOUT_S`).
     LOCK_TIMEOUT_S = 5.0
    ~~ line 26 before this task

     @contextlib.contextmanager
    -def mirror_lock(
    +def vault_lock(
         directory: Path,
         *,
    ~~ line 41 before this task
                 except BlockingIOError:
                     if now() >= deadline:
    -                    raise VaultError("mirror_busy: another process writes the notes") from None
    +                    raise VaultError("vault_busy: another process writes the notes") from None
                     sleep(LOCK_INTERVAL_S)
             # Closing the handle frees the lock.
    ~~ line 56 before this task
         path = (vault.resolve() / folder).joinpath(*names)
         if path.parent.resolve() != path.parent or path.is_symlink():
    -        raise VaultError(f"outside_mirror: {path} is or lies behind a symlink")
    +        raise VaultError(f"outside_vault: {path} is or lies behind a symlink")
         return path


`lean_herdr/cli.py`, diff:

    ~~ line 40 before this task
         "mirror": "lean_herdr.mirror.mirror",
         "models": "lean_herdr.llm.catalog",
    -    "overview": "lean_herdr.mirror.overview",
    +    "overview": "lean_herdr.board.overview",
         "plan": "lean_herdr.plan.plancmd",
         "plugin": "lean_herdr.herdrplugin.main",

`lean_herdr/mirror/mirror.py`, diff:

    ~~ line 16 before this task
     from lean_herdr.adapters.bus import BusError, canonical_root
     from lean_herdr.adapters.herdr import Herdr
    +from lean_herdr.board.overview import OrderView, all_views
    +from lean_herdr.board.vaultfs import (
    +    NAME_RE,
    +    VaultError,
    +    create_once,
    +    inside,
    +    vault_lock,
    +    write_note,
    +)
     from lean_herdr.mirror.notes import (
         done_block,
    ~~ line 27 before this task
         texts,
     )
    -from lean_herdr.mirror.overview import OrderView, all_views
    -from lean_herdr.mirror.vaultfs import (
    -    NAME_RE,
    -    VaultError,
    -    create_once,
    -    inside,
    -    mirror_lock,
    -    write_note,
    -)
     from lean_herdr.orders.orderlog import read_events, state_dir
     from lean_herdr.settings import SettingsError, vault_dir
    ~~ line 130 before this task
         try:
             writer = _Writer(vault, root.name)
    -        with mirror_lock(orders_dir.parent):
    +        with vault_lock(orders_dir.parent):
                 # Read under the lock: whoever writes last writes the newest state.
                 views = [
    ~~ line 159 before this task
             writer = _Writer(vault, root.name)
             names = texts()["names"]
    -        with mirror_lock(orders_dir.parent):
    +        with vault_lock(orders_dir.parent):
                 try:
                     base = inside(vault, names["folder"], (names["base"],))

`lean_herdr/mirror/notes.py`, diff (it takes `texts` from the new module of step 3):

    ~~ line 9 before this task
     import json
     import re
    -import tomllib
     from collections import Counter
     from collections.abc import Mapping, Sequence
    -from functools import cache
     from typing import Any

    -from lean_herdr.mirror.overview import OrderView
    +from lean_herdr.board.overview import OrderView
    +from lean_herdr.board.texts import texts
     from lean_herdr.orders.orders import is_terminal
    -from lean_herdr.workspace.templating import TEMPLATES

     START = "<!-- lean-herdr:start -->"
    ~~ line 32 before this task


    -@cache
    -def texts() -> dict[str, dict[str, str]]:
    -    """`templates/notes/de.toml`: every German text, and the names of folders and notes."""
    -    return tomllib.loads((TEMPLATES / "notes" / "de.toml").read_text(encoding="utf-8"))
    -
    -
     def fenced(text: str) -> str:
         """`text` in a text block whose fence is longer than any run of backticks in it.

### Step 2 — tests

`tests/test_manifest.py`, diff:

    ~~ line 21 before this task
     PACKAGES = {
         "adapters",
    +    "board",
         "herdrplugin",
         "llm",

`tests/test_mirror.py`, diff:

    ~~ line 158 before this task
         assert answer is not None and answer["ok"] is True
         (warning,) = answer["warnings"]
    -    assert warning.startswith("board_failed: outside_mirror")
    +    assert warning.startswith("board_failed: outside_vault")
         assert (notes / "x" / "o-1.md").is_file()


`tests/test_mirror_notes.py`, diff:

    ~~ line 5 before this task
     import pytest

    +from lean_herdr.board.overview import view_of
     from lean_herdr.mirror.notes import (
         END,
    ~~ line 19 before this task
         status_of,
     )
    -from lean_herdr.mirror.overview import view_of
     from lean_herdr.orders.orderlog import append


`tests/test_overview.py`, diff:

    ~~ line 6 before this task

     from lean_herdr.adapters.herdr import Herdr
    -from lean_herdr.mirror import overview as module
    -from lean_herdr.mirror.overview import overview
    +from lean_herdr.board import overview as module
    +from lean_herdr.board.overview import overview
     from lean_herdr.orders.orderlog import OrderLogError, append, state_dir
     from tests.doubles import FakeProc, which_stub

`tests/test_vaultfs.py`, diff:

    ~~ line 1 before this task
    -"""Where the mirror may write, and what it does when somebody else writes too."""
    +"""Where lean-herdr may write, and what it does when somebody else writes too."""

     import pytest

    -from lean_herdr.mirror import vaultfs
    -from lean_herdr.mirror.vaultfs import VaultError, create_once, inside, mirror_lock, write_note
    +from lean_herdr.board import vaultfs
    +from lean_herdr.board.vaultfs import VaultError, create_once, inside, vault_lock, write_note


    ~~ line 30 before this task
         (vault / link).parent.mkdir(parents=True, exist_ok=True)
         (vault / link).symlink_to(outside, target_is_directory=True)
    -    with pytest.raises(VaultError, match="outside_mirror"):
    +    with pytest.raises(VaultError, match="outside_vault"):
             inside(vault, "A", ("repo", "x", "n.md"))
         assert list(outside.iterdir()) == []
    ~~ line 38 before this task
         (vault / "A" / "repo").mkdir(parents=True)
         (vault / "A" / "repo" / "n.md").symlink_to(tmp_path / "elsewhere.md")
    -    with pytest.raises(VaultError, match="outside_mirror"):
    +    with pytest.raises(VaultError, match="outside_vault"):
             inside(vault, "A", ("repo", "n.md"))

    ~~ line 102 before this task
         monkeypatch.setattr(vaultfs, "LOCK_TIMEOUT_S", 0.0)
         with (
    -        mirror_lock(tmp_path),
    -        pytest.raises(VaultError, match="mirror_busy"),
    -        mirror_lock(tmp_path),
    +        vault_lock(tmp_path),
    +        pytest.raises(VaultError, match="vault_busy"),
    +        vault_lock(tmp_path),
         ):
             pass
    -    with mirror_lock(tmp_path):
    +    with vault_lock(tmp_path):
             pass

`tests/test_board_todo.py`, new:

    """The todo as cards: what is one, what a change touches, and that all else stays as it is."""

    import pytest

    from lean_herdr.board.texts import TEXT_MAX, clean, texts
    from lean_herdr.board.todo import Todo, TodoError, ids_in

    DONE_WHEN = texts()["todo"]["done_when"]
    DROPPED = texts()["todo"]["dropped"]

    NOTE = f"""\
    # Todo

    - **Ids:** `grep "[id:: a-9]"`

    ## A Runtime

    - [ ] Copy and paste  [id:: a-4]
    \t- State: untested
    \t- {DONE_WHEN} all three keys work
    - [ ] no id, no card
    - [/] Use `atuin` #lh  [id:: a-6]  [dependsOn:: a-2, a-4]
    \t- [ ] a subtask  [id:: a-60]

    \tstill below a-6

    ## B Surface

    ```
    - [ ] in a code block  [id:: b-8]
    ```

    - [-] Dropped  [id:: b-1]
      - {DROPPED} too late

    ## G Later
    """


    def test_a_card_is_a_top_level_task_with_an_id():
        todo = Todo(NOTE)
        assert list(todo.cards) == ["a-4", "a-6", "b-1"]
        first, second, third = todo.cards.values()
        assert (first.mark, first.title, first.depends) == (" ", "Copy and paste", ())
        assert first.done_when == "all three keys work"
        assert (second.mark, second.title) == ("/", "Use `atuin`")
        assert second.depends == ("a-2", "a-4") and second.done_when == ""
        assert (third.mark, third.dropped) == ("-", "too late")
        assert todo.text == NOTE


    def test_an_id_on_two_tasks_is_told_and_both_get_our_lines():
        todo = Todo("- [ ] one  [id:: a-1]\n- [x] two  [id:: a-1]\n- [ ] three  [id:: a-2]\n")
        assert todo.duplicates == {"a-1"} and todo.cards["a-1"].title == "one"
        todo.tag("a-1")
        todo.put_lines("a-1", [], ["Trouble"])
        told = (
            "- [ ] one #lh  [id:: a-1]\n\t- Trouble\n- [x] two #lh  [id:: a-1]\n\t- Trouble\n"
            "- [ ] three  [id:: a-2]\n"
        )
        assert todo.text == told
        todo.put_lines("a-1", ["Trouble"], [])
        assert "Trouble" not in todo.text
        below = Todo("- [ ] one  [id:: a-1]\n\t- [ ] below  [id:: a-1]\n")
        assert below.duplicates == {"a-1"}, "the Tasks plugin does not tell a subtask apart"


    def test_the_tag_goes_between_text_and_fields_once():
        todo = Todo(NOTE)
        for task_id in todo.cards:
            todo.tag(task_id)
        once = todo.text
        assert "- [ ] Copy and paste #lh  [id:: a-4]\n" in once
        assert "- [/] Use `atuin` #lh  [id:: a-6]  [dependsOn:: a-2, a-4]\n" in once
        assert "- [ ] no id, no card\n" in once and "a subtask  [id:: a-60]" in once
        for task_id in todo.cards:
            todo.tag(task_id)
        assert todo.text == once
        other = Todo("- [ ] text #lh/sub  [id:: a-1]")
        other.tag("a-1")
        assert other.text == "- [ ] text #lh/sub #lh  [id:: a-1]"


    def test_a_mark_changes_one_character():
        todo = Todo(NOTE)
        todo.set_mark("a-4", ">")
        assert todo.cards["a-4"].mark == ">"
        assert todo.text == NOTE.replace("- [ ] Copy", "- [>] Copy")


    def test_a_field_is_set_once_and_can_go_again():
        todo = Todo(NOTE)
        todo.set_field("a-4", "completion", "2026-12-30")
        todo.set_field("a-4", "completion", "2027-01-01")
        assert "[id:: a-4]  [completion:: 2026-12-30]\n" in todo.text
        todo.drop_field("a-4", "completion")
        assert todo.text == NOTE


    def test_our_lines_are_replaced_and_every_other_line_stays():
        todo = Todo(NOTE)
        todo.put_lines("a-4", [], ["Run: x", "Question: which?"])
        assert todo.text == NOTE.replace(
            "\t- State: untested", "\t- Run: x\n\t- Question: which?\n\t- State: untested"
        )
        todo.put_lines("a-4", ["Run: x", "Question: which?"], ["Run: x"])
        assert todo.text == NOTE.replace("\t- State: untested", "\t- Run: x\n\t- State: untested")
        todo.put_lines("a-4", ["Run: x"], [])
        assert todo.text == NOTE


    def test_a_line_that_only_starts_like_ours_is_the_humans():
        note = "- [/] t  [id:: a-1]\n\t- Run: x, see the spec\n"
        todo = Todo(note)
        todo.put_lines("a-1", ["Run: x"], ["Run: x, done"])
        assert todo.text == "- [/] t  [id:: a-1]\n\t- Run: x, done\n\t- Run: x, see the spec\n"


    def test_our_lines_stay_where_the_human_put_them():
        """The same lines in the same order cost no write, wherever in the block they stand."""
        note = "- [/] t  [id:: a-1]\n\t- mine\n\t- Run: x\n"
        todo = Todo(note)
        todo.put_lines("a-1", ["Run: x"], ["Run: x"])
        assert todo.text == note


    def test_a_new_line_takes_the_blocks_indent_and_a_tab_without_one():
        todo = Todo(NOTE)
        todo.put_lines("b-1", [], ["Run: x"])
        assert f"[id:: b-1]\n  - Run: x\n  - {DROPPED} too late\n" in todo.text
        bare = Todo("- [ ] t  [id:: a-1]")
        bare.put_lines("a-1", [], ["Run: x"])
        assert bare.text == "- [ ] t  [id:: a-1]\n\t- Run: x"


    def test_windows_line_ends_survive():
        todo = Todo("- [ ] t  [id:: a-1]\r\n\t- mine\r\n")
        todo.put_lines("a-1", [], ["Run: x"])
        todo.tag("a-1")
        assert todo.text == "- [ ] t #lh  [id:: a-1]\r\n\t- Run: x\r\n\t- mine\r\n"


    def test_a_line_at_the_end_of_the_block():
        todo = Todo(NOTE)
        todo.add_line("a-6", f"{DROPPED} no need")
        assert f"\tstill below a-6\n\t- {DROPPED} no need\n\n## B" in todo.text
        assert todo.cards["a-6"].dropped == "no need"


    def test_the_next_id_counts_every_id_in_use():
        todo = Todo(NOTE)
        assert todo.next_id("A Runtime", ()) == "a-61", "ids below a task count as well"
        assert todo.next_id("a runtime", ("a-70", "b-99")) == "a-71"
        with pytest.raises(TodoError, match="^unknown_section"):
            todo.next_id("Z", (), "z")


    def test_a_section_without_one_clear_prefix_asks_for_it():
        mixed = "## Mixed\n\n- [ ] one  [id:: a-1]\n- [ ] two  [id:: b-4]\n\n## Empty\n"
        todo = Todo(mixed + "\n## Odd\n\n- [ ] t  [id:: abc]\n")
        for section in ("Mixed", "Empty", "Odd"):
            with pytest.raises(TodoError, match="^no_id_prefix"):
                todo.next_id(section, ())
            assert todo.next_id(section, ("b-6",), "b") == "b-7"
        assert todo.next_id("Empty", (), "g") == "g-1"


    def test_a_new_card_goes_to_the_end_of_its_section():
        todo = Todo(NOTE)
        todo.add("A Runtime", "a-7", "New", "it runs")
        new = f"- [ ] New #lh  [id:: a-7]\n\t- {DONE_WHEN} it runs\n"
        assert f"\tstill below a-6\n{new}\n## B Surface\n" in todo.text
        todo.add("G Later", "g-1", "First", "it runs")
        assert todo.text.endswith(f"## G Later\n\n{new.replace('a-7', 'g-1').replace('New', 'First')}")
        assert todo.cards["g-1"].done_when == "it runs"


    def test_ids_are_all_an_archive_gives_away():
        assert ids_in("- [x] secret  [id:: a-1]\n\t- x [id:: ent-4]") == ["a-1", "ent-4"]


    def test_an_agents_text_is_one_plain_line():
        text = "a\n\n[[Note]] ![[x]] `= 1` ```js\n[id:: a-1] (k:: v) <b> %%c%% https://x.y"
        assert clean(text) == ("a ((Note)) !((x)) '= 1' '''js (id: a-1) (k: v) ‹b› %c% https: //x.y")
        assert len(clean("x" * 500)) == TEXT_MAX and clean("x" * 500).endswith("…")
        assert clean("x" * TEXT_MAX) == "x" * TEXT_MAX

`tests/test_board_config.py`, new:

    """`[board.<repo>]` in the vault's config.toml, and that a broken one stops no dispatch."""

    import pytest

    from lean_herdr.board.config import BoardPaths, board_paths
    from lean_herdr.board.vaultfs import VaultError
    from lean_herdr.settings import SettingsError, project_settings, vault_roles
    from tests.doubles import write_vault

    TABLE = """\
    [board.repo]
    todo = "Lean/The Todo.md"
    archive = "Lean/The Archive.md"
    solo = "Lean/Solo.md"
    """


    def test_the_three_notes_lie_in_the_vault(monkeypatch, tmp_path):
        vault = write_vault(monkeypatch, tmp_path, TABLE).parents[2]
        lean = vault / "Lean"
        assert board_paths("repo") == BoardPaths(
            todo=lean / "The Todo.md", archive=lean / "The Archive.md", solo=lean / "Solo.md"
        )


    def test_no_vault_and_no_table_mean_no_board(monkeypatch, tmp_path):
        assert board_paths("repo") is None
        write_vault(monkeypatch, tmp_path, TABLE)
        assert board_paths("other") is None
        write_vault(monkeypatch, tmp_path, "")
        assert board_paths("repo") is None


    @pytest.mark.parametrize(
        ("text", "named"),
        [
            ("board = 1\n", "board is not a table"),
            ("[board]\nrepo = 1\n", "board.repo needs exactly the keys"),
            (TABLE.replace("solo", "single"), "board.repo needs exactly the keys"),
            (TABLE.replace('"Lean/Solo.md"', "5"), "board.repo.solo: 5 is no path of a note"),
            (TABLE.replace("Solo.md", "Solo"), "is no path of a note"),
            (TABLE.replace("Solo.md", "The Todo.md"), "must name different notes"),
        ],
    )
    def test_a_wrong_table_is_named_and_costs_no_role(monkeypatch, tmp_path, text, named):
        target = write_vault(monkeypatch, tmp_path, text)
        with pytest.raises(SettingsError) as caught:
            board_paths("repo")
        assert str(target) in str(caught.value) and named in str(caught.value)
        assert vault_roles() == {} and project_settings(tmp_path / "repo") == {}


    @pytest.mark.parametrize("path", ["../Todo.md", "/etc/Todo.md", "Lean/../../Todo.md", "a//b.md"])
    def test_a_path_that_leads_out_of_the_vault_is_refused(monkeypatch, tmp_path, path):
        write_vault(monkeypatch, tmp_path, TABLE.replace("Lean/The Todo.md", path))
        with pytest.raises(VaultError, match="bad_note_name"):
            board_paths("repo")


    def test_a_symlinked_note_is_refused(monkeypatch, tmp_path):
        vault = write_vault(monkeypatch, tmp_path, TABLE).parents[2]
        (vault / "Lean").mkdir()
        (vault / "Lean" / "The Todo.md").symlink_to(tmp_path / "elsewhere.md")
        with pytest.raises(VaultError, match="outside_vault"):
            board_paths("repo")

`tests/test_board_ids.py`, new:

    """One id, one task in the whole vault: what counts, and what is told of it."""

    import pytest

    from lean_herdr.board.config import board_paths
    from lean_herdr.board.ids import vault_ids
    from lean_herdr.board.todo import Todo, task_ids
    from tests.doubles import write_vault


    def table(repo, folder, archive=None):
        archive = archive or f"{folder}/Archive.md"
        return (
            f'[board.{repo}]\ntodo = "{folder}/Todo.md"\n'
            f'archive = "{archive}"\nsolo = "{folder}/Solo.md"\n'
        )


    BOTH = table("repo", "Lean") + table("other", "Noo")


    @pytest.fixture
    def vault(monkeypatch, tmp_path):
        root = write_vault(monkeypatch, tmp_path, BOTH).parents[2]
        for name, text in (
            ("Lean/Todo", "- [ ] mine  [id:: b-1]\n- [ ] mine  [id:: b-2]\n"),
            ("Lean/Archive", "- [x] secret  [id:: b-3]\n"),
            ("Noo/Todo", "Not like `[id:: b-2]`\n\n- [ ] theirs  [id:: b-1]\n"),
            ("Noo/Archive", "- [x] secret  [id:: b-1]\n\t- [x] below  [id:: b-9]\n"),
        ):
            path = root / f"{name}.md"
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return root


    def read():
        paths = board_paths("repo")
        assert paths is not None
        return vault_ids("repo", paths)


    def test_a_task_carries_an_id_and_a_text_only_names_one():
        text = "`[id:: a-1]`\n```\n- [ ] code  [id:: a-2]\n```\n- [ ] t  [id:: a-3]\n"
        assert task_ids(text + "  - [x] below  [id:: a-4]\n> - [ ] quoted  [id:: a-5]\n") == [
            "a-3",
            "a-4",
            "a-5",
        ]


    def test_every_todo_and_archive_of_the_vault_counts(vault):
        found = read()
        assert found.taken == {"b-1", "b-2", "b-3", "b-9"} and found.problems == []
        todo = Todo((vault / "Lean" / "Todo.md").read_text(encoding="utf-8"))
        assert found.doubled(todo) == {"b-1": ["Noo/Todo", "Noo/Archive"]}
        assert "secret" not in repr(found)


    def test_an_id_twice_in_the_own_todo_names_that_todo(vault):
        todo = Todo("- [ ] one  [id:: b-3]\n- [ ] two  [id:: b-3]\n- [ ] three  [id:: b-4]\n")
        assert read().doubled(todo) == {"b-3": ["Lean/Todo", "Lean/Archive"]}


    def test_a_shared_archive_is_read_once(monkeypatch, tmp_path, vault):
        text = table("repo", "Lean") + table("other", "Noo", archive="Lean/Archive.md")
        write_vault(monkeypatch, tmp_path, text)
        assert read().notes["b-3"] == ["Lean/Archive"]


    def test_what_cannot_be_read_is_named_and_the_rest_still_counts(monkeypatch, tmp_path, vault):
        (vault / "Noo" / "Todo.md").unlink()
        (vault / "Noo" / "Archive.md").write_bytes(b"- [x] \xff  [id:: b-1]\n")
        found = read()
        assert found.problems == [
            "ids_unreadable: Noo/Todo: FileNotFoundError",
            "ids_unreadable: Noo/Archive: UnicodeDecodeError",
        ]
        assert found.taken == {"b-3"}
        broken = BOTH.replace("Noo/Archive.md", "../x.md") + "[board.third]\ntodo = 1\n"
        write_vault(monkeypatch, tmp_path, broken)
        first, second = read().problems
        assert "bad_note_name" in first and "board.third needs exactly the keys" in second

Run: `uv run pytest -q tests/test_board_todo.py tests/test_board_config.py tests/test_board_ids.py` —
Expected: FAIL, 3 errors (`ModuleNotFoundError`: `lean_herdr.board.texts` and `lean_herdr.board.config`).

### Step 3 — texts and settings

`lean_herdr/templates/notes/de.toml`, diff:

    ~~ line 1 before this task
     # Every German text of the notes in the vault, and nothing else. The one file
    -# tests/test_language.py exempts. `{...}` is filled in by lean_herdr/mirror/notes.py.
    +# tests/test_language.py exempts. `{...}` is filled in by lean_herdr/board/ and lean_herdr/mirror/.
    +
    +# What the todo itself says. A line below a task starts with these words.
    +[todo]
    +done_when = "Fertig, wenn:"
    +dropped = "Verworfen:"

     [names]

`lean_herdr/board/texts.py`, new:

    """The German texts of the vault's notes, and what makes an agent's text safe to stand there."""

    from __future__ import annotations

    import re
    import tomllib
    from functools import cache

    from lean_herdr.workspace.templating import TEMPLATES

    #: The longest text of an agent on one line of a note (spec 5.3).
    TEXT_MAX = 200

    #: What would build a link, an embed, a field, a tag of HTML or a code block. Replaced by a
    #: look-alike rather than escaped: a backslash does not stop the Tasks plugin or Dataview.
    _HARMLESS = str.maketrans({"[": "(", "]": ")", "`": "'", "<": "‹", ">": "›"})
    _COLONS = re.compile(r":{2,}")
    _COMMENT = re.compile(r"%{2,}")


    @cache
    def texts() -> dict[str, dict[str, str]]:
        """`templates/notes/de.toml`: every German text of the notes, and what the todo writes."""
        return tomllib.loads((TEMPLATES / "notes" / "de.toml").read_text(encoding="utf-8"))


    def clean(text: str, limit: int = TEXT_MAX) -> str:
        """`text` on one line of at most `limit` characters that Obsidian reads as plain words."""
        line = " ".join(text.split()).translate(_HARMLESS)
        line = _COMMENT.sub("%", _COLONS.sub(":", line)).replace("://", ": //")
        return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"

`lean_herdr/settings.py`, diff:

    ~~ line 845 before this task
     VAULT_KEYS = ("kind", "model", "profile", "shares_reviewed_model")

    +#: The tables of the vault's file. `board` is checked where the board is read
    +#: (`board.config`): a broken one must not stop a dispatch.
    +VAULT_TABLES = ("board", "roles")
    +

     def machine_settings_path() -> Path:
    ~~ line 895 before this task


    -def vault_roles() -> dict[str, dict[str, Any]]:
    -    """`[roles.<role>]` of the vault's config.toml, checked. No vault: `{}`.
    +def vault_tables() -> tuple[Path, dict[str, Any]] | None:
    +    """The vault's config.toml with its path. None: this machine names no vault.

         A vault that is named but cannot be read is an error, unlike a missing file in the
    ~~ line 904 before this task
         vault = vault_dir()
         if vault is None:
    -        return {}
    +        return None
         path = vault / SETTINGS_PATH
         if not path.is_file():
             raise SettingsError(f"no vault settings at {path} (named in {machine_settings_path()})")
         data = read_settings(path)
    -    unknown = sorted(set(data) - {"roles"})
    +    unknown = sorted(set(data) - set(VAULT_TABLES))
         if unknown:
    -        raise SettingsError(f"{path}: unknown top-level keys {unknown}; allowed: ['roles']")
    +        allowed = list(VAULT_TABLES)
    +        raise SettingsError(f"{path}: unknown top-level keys {unknown}; allowed: {allowed}")
    +    return path, data
    +
    +
    +def vault_roles() -> dict[str, dict[str, Any]]:
    +    """`[roles.<role>]` of the vault's config.toml, checked. No vault: `{}`."""
    +    tables = vault_tables()
    +    if tables is None:
    +        return {}
    +    path, data = tables
         roles = data.get("roles", {})
         if not isinstance(roles, dict):

`lean_herdr/board/config.py`, new:

    """Which notes of the vault are the board of a repository: `[board.<repo>]` (spec 5.4)."""

    from __future__ import annotations

    from dataclasses import dataclass, fields
    from pathlib import Path
    from typing import Any

    from lean_herdr.board.vaultfs import VaultError, inside
    from lean_herdr.settings import SettingsError, vault_dir, vault_tables


    @dataclass(frozen=True)
    class BoardPaths:
        """The three notes of one board, each inside the vault."""

        todo: Path
        archive: Path
        solo: Path


    KEYS = tuple(f.name for f in fields(BoardPaths))


    def _boards() -> tuple[Path, Path, dict[str, Any]] | None:
        """The vault, its config.toml and every `[board.<repo>]` as it stands. None: no vault."""
        vault, tables = vault_dir(), vault_tables()
        if vault is None or tables is None:
            return None
        path, data = tables
        boards = data.get("board", {})
        if not isinstance(boards, dict):
            raise SettingsError(f"{path}: board is not a table, but {type(boards).__name__}")
        return vault, path, boards


    def _paths(vault: Path, path: Path, repo: str, table: object) -> BoardPaths:
        if not isinstance(table, dict) or set(table) != set(KEYS):
            raise SettingsError(f"{path}: board.{repo} needs exactly the keys {list(KEYS)}")
        for key, value in table.items():
            if not isinstance(value, str) or not value.endswith(".md"):
                raise SettingsError(f"{path}: board.{repo}.{key}: {value!r} is no path of a note")
        if len(set(table.values())) != len(KEYS):
            # `solo` is written whole from the log: on the todo's path it would replace the todo.
            raise SettingsError(f"{path}: board.{repo}: {list(KEYS)} must name different notes")
        return BoardPaths(**{key: inside(vault, "", value.split("/")) for key, value in table.items()})


    def board_paths(repo: str) -> BoardPaths | None:
        """The board of `repo`. None: no vault, or no table for this repository.

        A table that is there and wrong is a SettingsError. Only the board's own callers read it,
        so it costs a warning and never a dispatch.
        """
        found = _boards()
        if found is None or repo not in found[2]:
            return None
        vault, path, boards = found
        return _paths(vault, path, repo, boards[repo])


    def other_boards(repo: str) -> tuple[Path, list[BoardPaths], list[str]]:
        """The vault, the boards of all other repositories, and what is wrong with their tables.

        Only for a `repo` that has a board itself.
        """
        found = _boards()
        if found is None:
            raise SettingsError("this machine names no vault")
        vault, path, boards = found
        others, broken = [], []
        for name, table in boards.items():
            if name == repo:
                continue
            try:
                others.append(_paths(vault, path, name, table))
            except (SettingsError, VaultError) as exc:
                broken.append(str(exc))
        return vault.resolve(), others, broken

### Step 4 — the todo, and the ids of the vault

`lean_herdr/board/todo.py`, new:

    """The todo as cards: read its tasks, change one of them, leave every other line alone.

    Pure: text in, text out. A card is a task on the top level with an `[id:: …]`. Tasks without
    an id, subtasks and everything in a code block are the human's and are never touched.
    """

    from __future__ import annotations

    import re
    from collections import Counter
    from collections.abc import Iterable, Iterator, Sequence
    from dataclasses import dataclass

    from lean_herdr.board.texts import texts

    #: The tag the board filters on: subtasks do not carry it and are no cards (spec 3).
    TAG = "#lh"

    _TASK = re.compile(r"([-*+] \[)(.)(\] )(.*)")
    #: A task wherever the Tasks plugin sees one: below another one and in a quote as well.
    _ANY_TASK = re.compile(r"[\s>]*(?:[-*+]|\d+[.)]) \[.\] .*")
    _ID = re.compile(r"\[id:: *([A-Za-z0-9-]+) *\]")
    _DEPENDS = re.compile(r"\[dependsOn:: *([^\]]*)\]")
    _FIELD = re.compile(r"\s*\[[A-Za-z][\w-]*:: *[^\[\]]*\]")
    _TAGGED = re.compile(rf"(?<!\S){TAG}(?!\S)")
    _HEADING = re.compile(r"(#{1,6}) +(.*?)\s*")
    _FENCE = re.compile(r"(`{3,}|~{3,})")


    class TodoError(ValueError):
        """What a caller asked of the todo cannot be done. The message starts with a code."""


    @dataclass(frozen=True)
    class Card:
        id: str
        mark: str
        title: str
        depends: tuple[str, ...]
        #: What stands behind the prefix of "done when", and behind that of a dropped task.
        done_when: str
        dropped: str
        #: The task's own line, and the first line behind everything indented below it.
        start: int
        end: int


    @dataclass(frozen=True)
    class _Section:
        title: str
        start: int
        end: int


    class Todo:
        """The lines of one note. `cards` is current after every change."""

        def __init__(self, text: str) -> None:
            self._newline = "\r\n" if "\r\n" in text else "\n"
            self._lines = text.split(self._newline)
            self._parse()

        @property
        def text(self) -> str:
            return self._newline.join(self._lines)

        def _parse(self) -> None:
            #: Every card of an id, in the note's order. More than one is a mistake of the human's.
            self._twins: dict[str, list[Card]] = {}
            self._sections: list[tuple[int, str, int]] = []
            for number, line in _outside_code(self._lines):
                heading = _HEADING.fullmatch(line)
                if heading is not None:
                    self._sections.append((len(heading[1]), heading[2], number))
                    continue
                task = _TASK.fullmatch(line)
                hit = _ID.search(task[4]) if task is not None else None
                if task is not None and hit is not None:
                    card = self._card(hit[1], task[2], task[4], number)
                    self._twins.setdefault(hit[1], []).append(card)
            self.cards: dict[str, Card] = {i: twins[0] for i, twins in self._twins.items()}
            used = Counter(task_ids(self.text))
            #: Cards whose id another task of this note carries too: nobody can tell which is meant.
            self.duplicates: set[str] = {task_id for task_id in self.cards if used[task_id] > 1}

        def _card(self, task_id: str, mark: str, body: str, start: int) -> Card:
            end = start + 1
            for number in range(start + 1, len(self._lines)):
                line = self._lines[number]
                if not line.strip():
                    continue
                if not line[0].isspace():
                    break
                end = number + 1
            words = texts()["todo"]
            depends = _DEPENDS.search(body)
            return Card(
                id=task_id,
                mark=mark,
                title=" ".join(_TAGGED.sub("", _FIELD.sub("", body)).split()),
                depends=tuple(filter(None, re.split(r"[,\s]+", depends[1]))) if depends else (),
                done_when=self._behind(words["done_when"], start + 1, end),
                dropped=self._behind(words["dropped"], start + 1, end),
                start=start,
                end=end,
            )

        def _behind(self, prefix: str, start: int, end: int) -> str:
            """The text of the first line of a block that starts with `- <prefix>`."""
            lead = f"- {prefix}"
            rows = (line.strip() for line in self._lines[start:end])
            return next((row[len(lead) :].strip() for row in rows if row.startswith(lead)), "")

        # -- changes of one card -------------------------------------------------------

        def _line(self, task_id: str) -> str:
            return self._lines[self.cards[task_id].start]

        def set_mark(self, task_id: str, mark: str) -> None:
            start = self.cards[task_id].start
            self._lines[start] = _TASK.sub(lambda m: m[1] + mark + m[3] + m[4], self._lines[start])
            self._parse()

        def tag(self, task_id: str) -> None:
            """Set the tag behind the text and before the fields, unless the line carries it.

            On every task with this id, like `put_lines`."""
            for card in self._twins[task_id]:
                line = self._lines[card.start]
                if _TAGGED.search(line):
                    continue
                first = _FIELD.search(line)
                at = first.start() if first is not None else len(line)
                tagged = f"{line[:at].rstrip()} {TAG}  {line[at:].lstrip()}".rstrip()
                self._lines[card.start] = tagged
            self._parse()

        def set_field(self, task_id: str, name: str, value: str) -> None:
            """Write `[name:: value]` at the end of the line, unless the field is there."""
            line = self._line(task_id)
            if f"[{name}::" not in line:
                self._lines[self.cards[task_id].start] = f"{line.rstrip()}  [{name}:: {value}]"
                self._parse()

        def drop_field(self, task_id: str, name: str) -> None:
            line = self._line(task_id)
            self._lines[self.cards[task_id].start] = re.sub(rf"\s*\[{name}:: *[^\[\]]*\]", "", line)
            self._parse()

        def put_lines(self, task_id: str, old: Sequence[str], new: Sequence[str]) -> None:
            """Replace our lines `old` below the task by `new`, right below the task's own line.

            A line is ours when its text is exactly one we wrote. Whatever else stands there,
            a line that merely starts like ours included, belongs to the human.
            """
            for twin in range(len(self._twins[task_id])):
                self._put(self._twins[task_id][twin], old, new)

        def _put(self, card: Card, old: Sequence[str], new: Sequence[str]) -> None:
            block = self._lines[card.start + 1 : card.end]
            ours = {f"- {text}" for text in (*old, *new)}
            wanted = [f"- {text}" for text in new]
            if [line.strip() for line in block if line.strip() in ours] == wanted:
                return
            child = next((line for line in block if line.strip()), "\t")
            indent = child[: len(child) - len(child.lstrip())] or "\t"
            kept = [line for line in block if line.strip() not in ours]
            self._lines[card.start + 1 : card.end] = [f"{indent}{line}" for line in wanted] + kept
            self._parse()

        def add_line(self, task_id: str, text: str) -> None:
            """One more line at the end of the task's block. It is not ours afterwards."""
            self._lines.insert(self.cards[task_id].end, f"\t- {text}")
            self._parse()

        # -- a new card ----------------------------------------------------------------

        def _section(self, title: str) -> _Section:
            for position, (level, name, start) in enumerate(self._sections):
                if name.casefold() == title.strip().casefold():
                    later = self._sections[position + 1 :]
                    end = next((at for deep, _, at in later if deep <= level), len(self._lines))
                    return _Section(name, start, end)
            raise TodoError(f"unknown_section: {title!r} is no heading of the todo")

        def next_id(self, section: str, taken: Iterable[str], prefix: str | None = None) -> str:
            """The next free id of a section. `taken`: every id in use outside this note.

            The section's own tasks name the prefix, unless the caller does.
            """
            found = self._section(section)
            if prefix is None:
                inside = (c.id for c in self.cards.values() if found.start < c.start < found.end)
                named = {task_id.rpartition("-")[0] for task_id in inside}
                if len(named) != 1 or "" in named:
                    raise TodoError(f"no_id_prefix: the ids of {section!r} name no single one")
                (prefix,) = named
            numbers = [
                int(number)
                for name, _, number in (i.rpartition("-") for i in (*ids_in(self.text), *taken))
                if name == prefix and number.isdecimal()
            ]
            return f"{prefix}-{max(numbers, default=0) + 1}"

        def add(self, section: str, task_id: str, title: str, done_when: str) -> None:
            """An open task at the end of the section."""
            found = self._section(section)
            last = max(n for n in range(found.start, found.end) if n == found.start or self._full(n))
            lines = [
                f"- [ ] {title} {TAG}  [id:: {task_id}]",
                f"\t- {texts()['todo']['done_when']} {done_when}",
            ]
            self._lines[last + 1 : last + 1] = ["", *lines] if last == found.start else lines
            self._parse()

        def _full(self, number: int) -> bool:
            return bool(self._lines[number].strip())


    def _outside_code(lines: Iterable[str]) -> Iterator[tuple[int, str]]:
        """The lines outside of code blocks, with their numbers."""
        fence = ""
        for number, line in enumerate(lines):
            opened = _FENCE.match(line)
            if fence:
                closes = opened is not None and opened[1].startswith(fence)
                fence = "" if closes and not line.strip(fence[0] + " \t") else fence
            elif opened is not None:
                fence = opened[1]
            else:
                yield number, line


    def task_ids(text: str) -> list[str]:
        """The id of every task of a note that carries one, subtasks included."""
        rows = (line for _, line in _outside_code(text.splitlines()) if _ANY_TASK.fullmatch(line))
        return [hit[1] for hit in map(_ID.search, rows) if hit is not None]


    def ids_in(text: str) -> list[str]:
        """Every id a note gives away, wherever it stands. Nothing else of the note leaves here."""
        return _ID.findall(text)

`lean_herdr/board/ids.py`, new:

    """Which ids the vault has given away, over every board in it (spec 5.5).

    The Tasks plugin knows no projects: an id on two tasks anywhere in the vault is one too many.
    Ids and names of notes are all that leaves here, never a text out of an archive.
    """

    from __future__ import annotations

    from dataclasses import dataclass, field
    from pathlib import Path

    from lean_herdr.board.config import BoardPaths, other_boards
    from lean_herdr.board.todo import Todo, ids_in, task_ids


    @dataclass
    class VaultIds:
        """The ids outside the todo at hand. That one is read again on every attempt to write."""

        #: The todo at hand, as a note is named to the human.
        own: str
        #: An id, and the notes with a task that carries it.
        notes: dict[str, list[str]] = field(default_factory=dict)
        #: Every id that stands anywhere in them: a new one must not repeat any.
        taken: set[str] = field(default_factory=set)
        #: What could not be read. While there is one, no id is sure to be free.
        problems: list[str] = field(default_factory=list)

        def doubled(self, todo: Todo) -> dict[str, list[str]]:
            """The todo's tasks whose id is not theirs alone, and the notes of the other ones."""
            found = {}
            for task_id in todo.cards:
                own = [self.own] if task_id in todo.duplicates else []
                if own or task_id in self.notes:
                    found[task_id] = own + self.notes.get(task_id, [])
            return found


    def _name(path: Path, vault: Path) -> str:
        return path.relative_to(vault).with_suffix("").as_posix()


    def vault_ids(repo: str, paths: BoardPaths) -> VaultIds:
        """Every todo and archive of the vault but the todo of `repo` itself."""
        vault, others, broken = other_boards(repo)
        found = VaultIds(own=_name(paths.todo, vault))
        found.problems += [f"ids_unreadable: {text}" for text in broken]
        notes = [paths.archive, *(note for other in others for note in (other.todo, other.archive))]
        # Two boards may share an archive: once is enough, or each id in it would be double.
        for note in dict.fromkeys(notes):
            if note == paths.todo:
                continue
            name = _name(note, vault)
            try:
                text = note.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                found.problems.append(f"ids_unreadable: {name}: {type(exc).__name__}")
                continue
            found.taken.update(ids_in(text))
            for task_id in dict.fromkeys(task_ids(text)):
                found.notes.setdefault(task_id, []).append(name)
        return found

Run: `uv run pytest -q tests/test_board_todo.py tests/test_board_config.py tests/test_board_ids.py tests/test_vaultfs.py tests/test_overview.py tests/test_mirror.py tests/test_mirror_notes.py tests/test_vault_settings.py tests/test_manifest.py` —
Expected: PASS.

@call verify(lean_herdr/board/__init__.py lean_herdr/board/config.py lean_herdr/board/ids.py lean_herdr/board/overview.py lean_herdr/board/texts.py lean_herdr/board/todo.py lean_herdr/board/vaultfs.py lean_herdr/cli.py lean_herdr/mirror/mirror.py lean_herdr/mirror/notes.py lean_herdr/settings.py lean_herdr/templates/notes/de.toml tests/test_board_config.py tests/test_board_ids.py tests/test_board_todo.py tests/test_manifest.py tests/test_mirror.py tests/test_mirror_notes.py tests/test_overview.py tests/test_vaultfs.py)
@call gate(lean_herdr/board/__init__.py lean_herdr/board/config.py lean_herdr/board/ids.py lean_herdr/board/overview.py lean_herdr/board/texts.py lean_herdr/board/todo.py lean_herdr/board/vaultfs.py lean_herdr/cli.py lean_herdr/mirror/mirror.py lean_herdr/mirror/notes.py lean_herdr/settings.py tests/test_board_config.py tests/test_board_ids.py tests/test_board_todo.py tests/test_manifest.py tests/test_mirror.py tests/test_mirror_notes.py tests/test_overview.py tests/test_vaultfs.py)
4. Run: `uv run ruff format --check` — Expected: clean.
5. Run: `uv run ty check` — Expected: `All checks passed!`
6. Stage the paths of the commit below, then run `uv run pytest -q tests/test_language.py` — Expected:
   PASS. It reads only files git knows, so a new file counts only once it is staged.
7. Run: `uv run python .lean-ctx/lean-herdr/.tmp-loc.py` (from the constraints; create it if it is not
   there) — Expected: no number above 800.
@call commit("lean_herdr/board/__init__.py lean_herdr/board/config.py lean_herdr/board/ids.py lean_herdr/board/overview.py lean_herdr/board/texts.py lean_herdr/board/todo.py lean_herdr/board/vaultfs.py lean_herdr/cli.py lean_herdr/mirror/mirror.py lean_herdr/mirror/notes.py lean_herdr/settings.py lean_herdr/templates/notes/de.toml tests/test_board_config.py tests/test_board_ids.py tests/test_board_todo.py tests/test_manifest.py tests/test_mirror.py tests/test_mirror_notes.py tests/test_overview.py tests/test_vaultfs.py", "feat(board): read and write the todo as cards")
@phase-end

@phase "task-2"
@call route(implement, core, "lean_herdr/board/columns.py lean_herdr/board/memory.py lean_herdr/board/runs.py lean_herdr/plan/plancmd.py lean_herdr/templates/notes/de.toml tests/test_board_columns.py tests/test_board_runs.py")
## Task 2: Columns, conditions, state and history

**Files:** create `columns.py`, `runs.py`, `memory.py` and two test files, modify `plancmd.py` and `de.toml`.

**Interfaces — Consumes:** `Todo`, `Card`, `texts`, `clean`, `VaultError` of task 1; `OrderView`,
`all_views` in `board/overview.py`.

**Interfaces — Produces:**
- `board/columns.py`: the marks `OPEN` … `DROPPED`, `COLUMNS`, `DECISION`, `title(mark)`, `mark_of(name)`,
  `Run(slug, target, phase, question, trouble, remote)`, `Change(task, old, new, trigger, reason)`,
  `missing(card, mark, cards, run) -> str | None`, `move(todo, id, mark, *, today)`, `entry_of(mark)`,
  `settle(todo, memory, runs, *, unknown=(), doubled=None, today) -> list[Change]`; `doubled` maps an id
  to the notes of its other tasks, as `VaultIds.doubled` answers it
- `board/runs.py`: `read_runs(views, data, *, root, runner) -> Runs` with `by_task`, `unknown`, `unread`,
  `tasks`, `no_tasks`; `question_of(view)`, `trouble_of(view)`
- `board/memory.py`: `load(home)`, `save(home, memory)`, `record(home, changes)`, `history(home, id)`
- `plancmd.next_answer(root, slug, data, orders, *, runner) -> tuple[dict, Plan | None]`

Blocks marked "diff" show `-` lines to replace, `+` lines to write and unmarked lines as context.
A `~~` line only says where the next change sits; neither it nor the first column goes into the file.
Blocks marked "new" are the whole file, indented by four spaces here.

### Step 1 — failing tests

`tests/test_board_columns.py`, new:

    """What a column asks, how a card follows its run, and what a move by hand meets."""

    import pytest

    from lean_herdr.board.columns import (
        ACCEPTANCE,
        COLUMNS,
        DONE,
        DROPPED,
        OPEN,
        PREPUSH,
        READY,
        WORKING,
        Run,
        mark_of,
        move,
        settle,
        title,
    )
    from lean_herdr.board.texts import texts
    from lean_herdr.board.todo import Todo

    DAY = "2026-12-30"
    WORDS = texts()
    HAND, SELF = WORDS["trigger"]["hand"], WORDS["trigger"]["self"]


    def card(mark, task="b-1", *lines, fields=""):
        below = "".join(f"\t- {line}\n" for line in lines)
        return f"- [{mark}] Build it #lh  [id:: {task}]{fields}\n{below}"


    def run(target, phase="there", **more):
        return Run("x", target, phase, **more)


    def ran(phase="there"):
        return WORDS["line"]["run"].format(run="x", phase=phase)


    def back(mark, lack):
        return WORDS["line"]["back"].format(column=title(mark), missing=lack)


    class Board:
        """A todo and its memory over several passes."""

        def __init__(self, text):
            self.text, self.memory = text, {}

        def settle(self, runs=None, **more):
            todo = Todo(self.text)
            changes = settle(todo, self.memory, runs or {}, today=DAY, **more)
            self.text = todo.text
            return [(c.task, c.old, c.new, c.trigger) for c in changes]

        def drag(self, mark, task="b-1"):
            todo = Todo(self.text)
            todo.set_mark(task, mark)
            self.text = todo.text

        def mark(self, task="b-1"):
            return Todo(self.text).cards[task].mark


    def test_every_column_has_a_title_and_is_found_by_it():
        assert set(WORDS["columns"]) == set(COLUMNS)
        for key, mark in COLUMNS.items():
            assert mark_of(key) == mark_of(title(mark).upper()) == mark
        assert mark_of("nowhere") is None and title("?") == "[?]"


    def test_a_card_seen_for_the_first_time_stays_as_it_is():
        for mark in (*COLUMNS.values(), "?"):
            board = Board(card(mark))
            assert board.settle() == [] and board.text == card(mark)


    def test_a_card_follows_its_run_to_acceptance_and_after_the_push_to_done():
        board = Board(card(OPEN))
        board.settle()
        seen = []
        for target in (WORKING, WORKING, PREPUSH, WORKING, PREPUSH, ACCEPTANCE, ACCEPTANCE, DONE):
            board.settle({"b-1": run(target)})
            seen.append(board.mark())
        assert seen == ["/", "/", "p", "/", "p", "a", "a", "x"]
        assert board.text == card(DONE, "b-1", ran(), fields=f"  [completion:: {DAY}]")


    def test_a_new_card_whose_run_is_open_follows_it_at_once():
        """Written right before the run's first order: no pass has seen it without its run."""
        board = Board(card(READY))
        assert board.settle({"b-1": run(WORKING)}) == [("b-1", READY, WORKING, SELF)]


    @pytest.mark.parametrize("target", [ACCEPTANCE, DONE])
    def test_a_new_card_whose_run_is_merged_stays_until_the_run_moves(target):
        board = Board(card(WORKING))
        assert board.settle({"b-1": run(target)}) == [] == board.settle({"b-1": run(target)})
        assert board.mark() == WORKING


    def test_merged_and_pushed_between_two_passes_goes_through_acceptance():
        board = Board(card(PREPUSH))
        board.settle({"b-1": run(PREPUSH)})
        assert board.settle({"b-1": run(DONE)}) == [
            ("b-1", PREPUSH, ACCEPTANCE, SELF),
            ("b-1", ACCEPTANCE, DONE, SELF),
        ]


    def test_a_card_pulled_back_after_the_merge_stays_open_after_the_push():
        board = Board(card(ACCEPTANCE))
        board.settle({"b-1": run(ACCEPTANCE)})
        board.drag(WORKING)
        assert board.settle({"b-1": run(ACCEPTANCE)}) == [("b-1", ACCEPTANCE, WORKING, HAND)]
        assert board.settle({"b-1": run(DONE)}) == []
        assert board.mark() == WORKING
        board.drag(DONE)
        assert board.settle({"b-1": run(DONE)}) == [("b-1", WORKING, DONE, HAND)]


    @pytest.mark.parametrize("mark", [DONE, DROPPED])
    def test_a_run_never_takes_a_card_out_of_done_or_dropped(mark):
        board = Board(card(mark))
        board.settle()
        for target in (WORKING, PREPUSH, ACCEPTANCE, DONE):
            assert board.settle({"b-1": run(target)}) == []


    def test_done_before_the_push_comes_back_with_the_reason_and_without_the_date():
        board = Board(card(ACCEPTANCE, "b-1", "mine"))
        board.settle({"b-1": run(ACCEPTANCE)})
        todo = Todo(board.text)
        todo.set_mark("b-1", DONE)
        todo.set_field("b-1", "completion", DAY)
        board.text = todo.text
        lack = WORDS["missing"]["pushed"].format(run="x")
        assert board.settle({"b-1": run(ACCEPTANCE)}) == [
            ("b-1", ACCEPTANCE, DONE, HAND),
            ("b-1", DONE, ACCEPTANCE, SELF),
        ]
        assert board.text == card(ACCEPTANCE, "b-1", ran(), back(ACCEPTANCE, lack), "mine")
        board.settle({"b-1": run(ACCEPTANCE)})
        assert back(ACCEPTANCE, lack) in board.text, "it stays while it is true"
        board.settle({"b-1": run(DONE)})
        assert board.text == card(DONE, "b-1", ran(), "mine", fields=f"  [completion:: {DAY}]")


    def test_without_origin_main_the_merge_is_enough_and_the_human_moves():
        board = Board(card(ACCEPTANCE))
        merged = {"b-1": run(ACCEPTANCE, remote=False)}
        board.settle(merged)
        assert board.settle(merged) == [] and board.mark() == ACCEPTANCE
        board.drag(DONE)
        assert board.settle(merged) == [("b-1", ACCEPTANCE, DONE, HAND)]


    def test_ready_asks_for_done_when_and_every_dependency():
        fields = "  [dependsOn:: a-1, a-2, a-9]"
        others = card(DONE, "a-1") + card(OPEN, "a-2")
        board = Board(others + card(OPEN, "b-1", fields=fields))
        board.settle()
        board.drag(READY)
        board.settle()
        asked = WORDS["missing"]
        lack = f"{asked['done_when']}, {asked['depends'].format(ids='a-2')}"
        assert board.mark() == OPEN and back(OPEN, lack) in board.text
        board.drag(DONE, "a-2")
        board.settle()
        assert back(OPEN, asked["done_when"]) in board.text, "only what is still missing"
        board.text += f"\t- {WORDS['todo']['done_when']} it runs\n"
        board.settle()
        assert back(OPEN, "").rstrip() not in board.text
        board.drag(READY)
        assert board.settle() == [("b-1", OPEN, READY, HAND)]


    @pytest.mark.parametrize(
        ("mark", "runs", "asked"),
        [
            (PREPUSH, None, "run"),
            (ACCEPTANCE, None, "run"),
            (DROPPED, None, "dropped"),
            ("?", None, "mark"),
            (PREPUSH, run(WORKING), "prepush"),
            (ACCEPTANCE, run(WORKING), "merged"),
            (DONE, run(PREPUSH), "merged"),
            (ACCEPTANCE, run(DONE), "is_pushed"),
        ],
    )
    def test_a_move_by_hand_that_lacks_something_comes_back(mark, runs, asked):
        board = Board(card(OPEN))
        now = {"b-1": runs} if runs else {}
        board.settle()
        board.memory["b-1"]["run"] = [runs.slug, runs.target] if runs else None
        board.drag(mark)
        assert board.settle(now)[-1] == ("b-1", mark, OPEN, SELF)
        lack = WORDS["missing"][asked].format(run="x", phase="there")
        assert back(OPEN, lack) in board.text


    def test_a_task_without_a_run_may_go_to_working_and_done_by_hand():
        board = Board(card(OPEN))
        board.settle()
        for mark in (WORKING, DONE, OPEN):
            board.drag(mark)
            board.settle()
            assert board.mark() == mark


    def test_the_date_goes_with_the_column():
        todo = Todo(card(OPEN))
        move(todo, "b-1", DONE, today=DAY)
        assert todo.text == card(DONE, fields=f"  [completion:: {DAY}]")
        move(todo, "b-1", OPEN, today=DAY)
        assert todo.text == card(OPEN)


    def test_question_and_trouble_come_and_go_and_the_humans_lines_stay():
        mine = ("Lauf by hand", "mine")
        board = Board(card(WORKING, "b-1", *mine))
        line = WORDS["line"]
        stuck = run(WORKING, question="which?", trouble="gone")
        board.settle({"b-1": stuck})
        told = (ran(), line["question"].format(text="which?"), line["trouble"].format(text="gone"))
        assert board.text == card(WORKING, "b-1", *told, *mine)
        board.settle({"b-1": run(WORKING, "next")})
        assert board.text == card(WORKING, "b-1", ran("next"), *mine)


    def test_a_decision_gets_its_tag_and_nothing_else():
        board = Board("- [ ] Hooks  [id:: ent-4]\n")
        board.settle({"ent-4": run(WORKING)})
        board.drag(PREPUSH, "ent-4")
        assert board.settle({"ent-4": run(WORKING)}) == []
        assert board.text == "- [p] Hooks #lh  [id:: ent-4]\n" and board.memory == {}


    def double(*notes, trouble=""):
        text = trouble + WORDS["trouble"]["double"].format(notes=", ".join(notes))
        return WORDS["line"]["trouble"].format(text=text)


    def test_a_doubled_id_stops_every_move_until_it_is_single_again():
        board = Board(card(OPEN))
        board.settle()
        both = {"b-1": ["Noo/Todo", "Noo/Archive"]}
        assert board.settle({"b-1": run(WORKING, trouble="gone")}, doubled=both) == []
        told = double("Noo/Todo", "Noo/Archive", trouble="gone; ")
        assert board.text == card(OPEN, "b-1", ran(), told)
        board.drag(PREPUSH)
        assert board.settle(doubled=both) == [] and board.mark() == PREPUSH, "not sent back either"
        assert board.settle({"b-1": run(PREPUSH)}) == [("b-1", OPEN, PREPUSH, HAND)]
        assert board.text == card(PREPUSH, "b-1", ran())


    def test_a_card_first_seen_with_a_doubled_id_is_taken_over_as_it_is_afterwards():
        """Two tasks of one note: whichever keeps the id, its column is no move by hand."""
        board = Board(card(OPEN) + card(PREPUSH))
        assert board.settle(doubled={"b-1": ["Lean/Todo"]}) == []
        line = double("Lean/Todo")
        assert board.text == card(OPEN, "b-1", line) + card(PREPUSH, "b-1", line)
        board.text = card(PREPUSH, "b-1", line)
        assert board.settle() == [] and board.text == card(PREPUSH)


    def test_a_decision_with_a_doubled_id_says_so_and_nothing_more():
        board = Board(card(OPEN, "ent-4"))
        board.settle({"ent-4": run(WORKING)}, doubled={"ent-4": ["Noo/Todo"]})
        assert board.text == card(OPEN, "ent-4", double("Noo/Todo"))
        board.settle()
        assert board.text == card(OPEN, "ent-4") and board.memory == {}


    def test_a_run_that_gives_no_answer_leaves_its_cards_alone():
        board = Board(card(PREPUSH))
        board.settle({"b-1": run(PREPUSH)})
        before = board.text
        assert board.settle(unknown={"b-1"}) == [] and board.text == before
        assert board.settle({"b-1": run(PREPUSH)}) == [] and board.text == before

`tests/test_board_runs.py`, new:

    """The runs behind the cards: tasks from the spec on main, state from `plan next` and git."""

    import pytest

    from lean_herdr.board import memory
    from lean_herdr.board.columns import ACCEPTANCE, DONE, OPEN, PREPUSH, WORKING, Change, title
    from lean_herdr.board.overview import view_of
    from lean_herdr.board.runs import REMOTE_MAIN, read_runs, spec_tasks
    from lean_herdr.board.texts import texts
    from lean_herdr.board.vaultfs import VaultError
    from lean_herdr.orders.orderlog import append, task_ids
    from tests.doubles import Completed
    from tests.test_plancmd import CLEAN, PLAN_FILE, ROOT, WORKER, Repo, order

    SPEC = "docs/specs/shop-design.md"
    TASKS = "---\ntasks: [b-1, c-2]\n---\n# Spec\n"
    WORDS = texts()
    PASSED = "VERDIKT: result\nfine"


    class NoRemote(Repo):
        """A repository that was never pushed: `origin/main` does not resolve."""

        def __call__(self, cmd, **kwargs):
            if cmd[:3] == ["git", "rev-parse", "--verify"]:
                return Completed(returncode=1)
            return super().__call__(cmd, **kwargs)


    def repo(files=None, kind=Repo):
        plan = {f"plan/shop:{PLAN_FILE}": "clean", f"main:{SPEC}": TASKS}
        return kind({**plan, **(files or {})}, {"clean": CLEAN})


    def read(orders, runner, agents=frozenset({WORKER})):
        views = [view_of(t, orders_dir=orders, agents=agents) for t in task_ids(orders=orders)]
        return read_runs(views, {}, root=ROOT, runner=runner)


    def planned(orders):
        order(orders, "o-1", "plan", spec=SPEC, done="eee1111")
        order(orders, "o-2", "plan-review", done="eee1111", message=PASSED)


    @pytest.mark.parametrize(
        ("text", "tasks"),
        [
            (TASKS, ("b-1", "c-2")),
            ("---\ntitle: x\ntasks:\n  - b-1\n  - 'c-2'\nother: 1\n---\n", ("b-1", "c-2")),
            ('---\ntasks: ["b-1", b-1]  # one\n---\n', ("b-1",)),
            ("---\ntasks: []\n---\n", ()),
            ("---\ntitle: x\n---\ntasks: [b-1]\n", ()),
            ("tasks: [b-1]\n", ()),
            ("", ()),
        ],
    )
    def test_the_tasks_stand_in_the_frontmatter_alone(text, tasks):
        assert spec_tasks(text) == tasks


    def test_a_run_goes_from_working_to_done(tmp_path):
        planned(tmp_path)
        order(tmp_path, "o-3", "implement", task="1", start="eee1111", done="fff1111")
        order(tmp_path, "o-4", "review", task="1")
        phase = WORDS["phase"]
        first = read(tmp_path, repo())
        assert first.no_tasks == first.unread == {} and first.tasks == {"shop": ("b-1", "c-2")}
        assert first.by_task["b-1"] is first.by_task["c-2"]
        run = first.by_task["b-1"]
        assert (run.target, run.question, run.trouble) == (WORKING, None, None)
        assert run.phase == f"{phase['task'].format(task=1, total=2)}, {phase['review']}"

        append("o-4", "completed", WORKER, {"message": PASSED}, orders=tmp_path)
        order(tmp_path, "o-5", "implement", task="2", start="fff1111", done="aaa1111")
        order(tmp_path, "o-6", "review", task="2", done="aaa1111", message=PASSED)
        run = read(tmp_path, repo()).by_task["b-1"]
        assert (run.target, run.phase) == (WORKING, f"{phase['branch']}, {phase['review']}")

        order(tmp_path, "o-7", "review", task="branch", done="aaa1111", message=PASSED)
        run = read(tmp_path, repo()).by_task["b-1"]
        assert (run.target, run.phase) == (PREPUSH, phase["merge"])

        merged = {f"main:{PLAN_FILE}": "clean"}
        run = read(tmp_path, repo(merged)).by_task["b-1"]
        assert (run.target, run.phase, run.remote) == (ACCEPTANCE, phase["merged"], True)
        pushed = {**merged, f"{REMOTE_MAIN}:{PLAN_FILE}": "clean"}
        run = read(tmp_path, repo(pushed)).by_task["b-1"]
        assert (run.target, run.phase) == (DONE, phase["pushed"])
        run = read(tmp_path, repo(merged, NoRemote)).by_task["b-1"]
        assert (run.target, run.remote) == (ACCEPTANCE, False)


    def test_a_question_and_an_agent_that_is_gone(tmp_path):
        planned(tmp_path)
        order(tmp_path, "o-3", "implement", task="1", start="eee1111")
        append("o-3", "input-required", WORKER, {"message": "[[which]]\none?"}, orders=tmp_path)
        append("o-3", "note", WORKER, {"message": "still here"}, orders=tmp_path)
        run = read(tmp_path, repo()).by_task["b-1"]
        assert (run.question, run.trouble) == ("((which)) one?", None)
        run = read(tmp_path, repo(), agents=frozenset()).by_task["b-1"]
        assert run.trouble == WORDS["trouble"]["gone"].format(agent=WORKER)
        assert read(tmp_path, repo(), agents=None).by_task["b-1"].trouble is None
        append("o-3", "answered", "orch", {"message": "this"}, orders=tmp_path)
        assert read(tmp_path, repo()).by_task["b-1"].question is None


    def test_a_failed_order_and_an_escalation_are_trouble(tmp_path):
        planned(tmp_path)
        order(tmp_path, "o-3", "implement", task="1", start="eee1111")
        append("o-3", "failed", WORKER, {"message": "no disk"}, orders=tmp_path)
        run = read(tmp_path, repo()).by_task["b-1"]
        assert run.trouble == WORDS["trouble"]["failed"].format(text="no disk")
        assert run.phase.endswith(WORDS["phase"]["escalate"]) and run.target == WORKING

        rejects = tmp_path / "rejects"
        planned(rejects)
        for number, step in enumerate(("implement", "review") * 2, start=3):
            message = "VERDIKT: reject\nno" if step == "review" else "built"
            order(rejects, f"o-{number}", step, task="1", start="eee1111", done="f1", message=message)
        run = read(rejects, repo()).by_task["b-1"]
        assert run.trouble == WORDS["trouble"]["escalate"].format(reason="review reject×2")


    def test_the_newest_run_of_a_task_counts(tmp_path):
        planned(tmp_path)
        order(tmp_path, "o-3", "plan", plan="again", spec="docs/specs/again.md")
        files = {f"main:{PLAN_FILE}": "clean", "main:docs/specs/again.md": "---\ntasks: [b-1]\n---\n"}
        found = read(tmp_path, repo(files))
        assert {task: run.slug for task, run in found.by_task.items()} == {
            "b-1": "again",
            "c-2": "shop",
        }
        assert found.tasks == {"again": ("b-1",), "shop": ("b-1", "c-2")}


    @pytest.mark.parametrize(
        ("text", "why"),
        [("# no frontmatter\n", f"{SPEC} names no tasks"), (None, f"main carries no {SPEC}")],
    )
    def test_a_run_without_tasks_is_told_before_and_after_the_merge(tmp_path, text, why):
        """`dispatch close` comes after the merge and still has to say it."""
        planned(tmp_path)
        files = {f"plan/shop:{PLAN_FILE}": "clean", **({f"main:{SPEC}": text} if text else {})}
        for merged in ({}, {f"main:{PLAN_FILE}": "clean"}):
            found = read(tmp_path, Repo({**files, **merged}, {"clean": CLEAN}))
            assert list(found.no_tasks) == ["shop"]
            assert found.no_tasks["shop"].startswith(f"no_tasks: shop: {why}")
            assert found.by_task == {} and found.unknown == set()


    def test_a_run_that_cannot_be_read_leaves_its_tasks_unknown(tmp_path):
        planned(tmp_path)
        found = read(tmp_path, Repo({f"plan/shop:{PLAN_FILE}": "x", f"main:{SPEC}": TASKS}))
        assert found.by_task == {} and found.unknown == {"b-1", "c-2"}
        assert list(found.unread) == ["shop"]
        assert found.unread["shop"].startswith("run_unknown: shop: config_error: lean-md")


    def test_the_memory_survives_and_a_damaged_one_is_an_error(tmp_path):
        entry = {"mark": "/", "run": ["x", "/"], "lines": ["ä"], "back": None}
        assert memory.load(tmp_path) == {}
        memory.save(tmp_path, {"b-1": entry})
        assert memory.load(tmp_path) == {"b-1": entry}
        for text in ("{", "[]", '{"b-1": {"mark": "/"}}'):
            (tmp_path / memory.MEMORY_FILE).write_text(text, encoding="utf-8")
            with pytest.raises(VaultError, match="^board_state_unreadable"):
                memory.load(tmp_path)


    def test_the_history_names_columns_as_the_human_reads_them(tmp_path):
        assert memory.history(tmp_path, "b-1") == []
        memory.record(tmp_path, [])
        memory.record(
            tmp_path,
            [Change("b-1", None, OPEN, "t", "new"), Change("b-2", OPEN, WORKING, "t", "")],
            at="2026-12-30T10:00:00Z",
        )
        memory.record(tmp_path, [Change("b-1", OPEN, DONE, "t", "ok")], at="2026-12-31T10:00:00Z")
        first, second = memory.history(tmp_path, "b-1")
        assert first == {
            "at": "2026-12-30T10:00:00Z",
            "task": "b-1",
            "from": None,
            "to": title(OPEN),
            "trigger": "t",
            "reason": "new",
        }
        assert (second["from"], second["to"]) == (title(OPEN), title(DONE))

Run: `uv run pytest -q tests/test_board_columns.py tests/test_board_runs.py` — Expected: FAIL, 2 errors
(the modules do not exist).

### Step 2 — the words

`lean_herdr/templates/notes/de.toml`, diff:

    ~~ line 7 before this task
     dropped = "Verworfen:"

    +# The board's columns. `board move` takes these names.
    +[columns]
    +open = "Offen"
    +ready = "Bereit"
    +working = "In Arbeit"
    +prepush = "PrePush"
    +acceptance = "Abnahme"
    +done = "Done"
    +dropped = "Verworfen"
    +
    +# The lines lean-herdr keeps below a task.
    +[line]
    +run = "Lauf: `{run}`, {phase}"
    +question = "Frage: „{text}“"
    +trouble = "Störung: {text}"
    +back = "Zurück auf {column}: {missing}"
    +
    +[phase]
    +task = "Aufgabe {task} von {total}"
    +branch = "ganzer Branch"
    +plan = "Plan"
    +plan-review = "Plan-Review"
    +implement = "Umsetzung"
    +review = "Review"
    +escalate = "wartet auf eine Entscheidung"
    +merge = "bereit zum Merge"
    +merged = "gemergt, noch nicht gepusht"
    +pushed = "gepusht"
    +
    +[trouble]
    +gone = "Agent {agent} ist verschwunden"
    +failed = "Auftrag fehlgeschlagen: {text}"
    +escalate = "Eskalation: {reason}"
    +double = "ID doppelt, auch in {notes}"
    +
    +# What a column still asks of a card.
    +[missing]
    +mark = "unbekanntes Zeichen"
    +done_when = "„Fertig, wenn“ fehlt"
    +depends = "nicht erledigt: {ids}"
    +dropped = "eine Unterzeile „Verworfen:“ mit dem Grund fehlt"
    +run = "kein Lauf für diese Aufgabe"
    +prepush = "Lauf `{run}` ist nicht bereit zum Merge ({phase})"
    +merged = "Lauf `{run}` ist noch nicht gemergt"
    +pushed = "Lauf `{run}` ist noch nicht gepusht"
    +is_pushed = "Lauf `{run}` ist schon gepusht"
    +
    +# Who moved a card, and why: the board's history.
    +[trigger]
    +self = "lean-herdr"
    +command = "Befehl"
    +hand = "von Hand"
    +
    +[reason]
    +run = "Lauf {run}: {phase}"
    +
     [names]
     folder = "Lean-Herdr/Läufe"

### Step 3 — the rules

`lean_herdr/board/columns.py`, new:

    """The seven columns, what each asks of a card, and how a card moves (spec 3 and 5.2).

    Pure: a todo, the memory of the last pass and the runs in, the changes out. No file, no git.
    """

    from __future__ import annotations

    from collections.abc import Collection, Mapping, Sequence
    from dataclasses import dataclass
    from typing import Any

    from lean_herdr.board.texts import texts
    from lean_herdr.board.todo import Card, Todo

    OPEN, READY, WORKING, PREPUSH, ACCEPTANCE, DONE, DROPPED = " ", ">", "/", "p", "a", "x", "-"

    #: Every column's name in the code and in `de.toml`, in the board's order.
    COLUMNS = {
        "open": OPEN,
        "ready": READY,
        "working": WORKING,
        "prepush": PREPUSH,
        "acceptance": ACCEPTANCE,
        "done": DONE,
        "dropped": DROPPED,
    }

    #: Tasks with this prefix are the human's decisions: lean-herdr never moves them.
    DECISION = "ent-"


    @dataclass(frozen=True)
    class Run:
        """What a plan run says about its cards. `target` is the column that fits its state."""

        slug: str
        target: str
        #: Where it stands, in words, and what is wrong with it or asked by it, if anything.
        phase: str
        question: str | None = None
        trouble: str | None = None
        #: `origin/main` is known here. Without it the merge is all lean-herdr can see.
        remote: bool = True


    @dataclass(frozen=True)
    class Change:
        """One line of the history."""

        task: str
        old: str | None
        new: str
        trigger: str
        reason: str


    def title(mark: str) -> str:
        """A column as the human reads it; an unknown mark as it stands."""
        names = texts()["columns"]
        return next((names[key] for key, value in COLUMNS.items() if value == mark), f"[{mark}]")


    def mark_of(name: str) -> str | None:
        """The mark of a column named by its title or by its name in the code."""
        wanted = " ".join(name.split()).casefold()
        names = texts()["columns"]
        return next(
            (mark for key, mark in COLUMNS.items() if wanted in (key, names[key].casefold())), None
        )


    def missing(card: Card, mark: str, cards: Mapping[str, Card], run: Run | None) -> str | None:
        """What the column behind `mark` still asks of this card -- None when it may stand there.

        A dependency is settled when its id is gone from the todo or stands on done. A task
        without a run may go to `working` and `done` by hand.
        """
        words = texts()["missing"]
        if mark not in COLUMNS.values():
            return words["mark"]
        if mark == READY:
            waiting = [d for d in card.depends if d in cards and cards[d].mark != DONE]
            lacks = [] if card.done_when else [words["done_when"]]
            lacks += [words["depends"].format(ids=", ".join(waiting))] if waiting else []
            return ", ".join(lacks) or None
        if mark == DROPPED:
            return None if card.dropped else words["dropped"]
        if run is None:
            return words["run"] if mark in (PREPUSH, ACCEPTANCE) else None
        if mark == PREPUSH and run.target != PREPUSH:
            return words["prepush"].format(run=run.slug, phase=run.phase)
        if mark in (ACCEPTANCE, DONE) and run.target not in (ACCEPTANCE, DONE):
            return words["merged"].format(run=run.slug)
        if mark == ACCEPTANCE and run.target == DONE:
            return words["is_pushed"].format(run=run.slug)
        if mark == DONE and run.target == ACCEPTANCE and run.remote:
            return words["pushed"].format(run=run.slug)
        return None


    def _follow(mark: str, before: list[str] | None, run: Run) -> tuple[str, ...]:
        """The columns a card goes through because its run moved on.

        Only a card in acceptance goes to done: whoever pulled it back keeps it open. A run merged
        and pushed between two passes takes the card along if it still stands where the run had
        put it -- nobody pulled that one back.
        """
        if mark in (DONE, DROPPED):
            return ()
        if run.target != DONE:
            return () if mark == run.target else (run.target,)
        if mark == ACCEPTANCE:
            return (DONE,)
        untouched = before is not None and before == [run.slug, mark] and mark in (WORKING, PREPUSH)
        return (ACCEPTANCE, DONE) if untouched else ()


    def move(todo: Todo, task_id: str, mark: str, *, today: str) -> None:
        """Set the mark. The date of completion comes with done, unless the task has one, and
        goes with it."""
        left = todo.cards[task_id].mark
        todo.set_mark(task_id, mark)
        if mark == DONE:
            todo.set_field(task_id, "completion", today)
        elif left == DONE:
            todo.drop_field(task_id, "completion")


    def entry_of(mark: str | None) -> dict[str, Any]:
        """What the memory keeps of a card: its column, its run's last state, the lines we wrote
        below it, and the column it was sent back from. No column: nobody has judged it yet."""
        return {"mark": mark, "run": None, "lines": [], "back": None}


    def _by_hand(
        todo: Todo, card: Card, entry: dict[str, Any], run: Run | None, *, today: str
    ) -> list[Change]:
        """Rule 1: somebody moved the card. It stays, or it comes back with the reason."""
        trigger, before = texts()["trigger"], entry["mark"]
        lack = missing(card, card.mark, todo.cards, run)
        moved = Change(card.id, before, card.mark, trigger["hand"], "")
        if lack is None:
            entry.update(mark=card.mark, back=None)
            return [moved]
        # The Tasks plugin dates a card dragged to done: the move is undone, date and all.
        move(todo, card.id, before, today=today)
        entry["back"] = card.mark
        return [moved, Change(card.id, card.mark, before, trigger["self"], lack)]


    def _lines(
        todo: Todo, card: Card, entry: dict[str, Any], run: Run | None, others: Sequence[str]
    ) -> list[str]:
        """What we have to say below the card, at most these four lines (spec 5.3)."""
        words, lines = texts()["line"], []
        # One line of trouble for both kinds of it.
        troubles = [] if run is None or run.trouble is None else [run.trouble]
        if others:
            troubles.append(texts()["trouble"]["double"].format(notes=", ".join(others)))
        if run is not None:
            lines.append(words["run"].format(run=run.slug, phase=run.phase))
            if run.question is not None:
                lines.append(words["question"].format(text=run.question))
        if troubles:
            lines.append(words["trouble"].format(text="; ".join(troubles)))
        if entry["back"] is not None:
            lack = missing(card, entry["back"], todo.cards, run)
            if lack is None:
                entry["back"] = None
            else:
                lines.append(words["back"].format(column=title(entry["mark"]), missing=lack))
        return lines


    def _moves(
        todo: Todo, card: Card, entry: dict[str, Any], run: Run | None, *, today: str
    ) -> list[Change]:
        """The rules of spec 5.2 in their order, for one card."""
        changes: list[Change] = []
        state = None if run is None else [run.slug, run.target]
        if entry["mark"] is None:
            # Taken over as it stands. An open run is news all the same, or a task written right
            # before its run's first order would never leave its column.
            entry["mark"] = card.mark
            if run is not None and run.target in (ACCEPTANCE, DONE):
                entry["run"] = state
        elif card.mark != entry["mark"]:
            changes += _by_hand(todo, card, entry, run, today=today)
        # A run that cannot be found this time keeps its last state: found again, it is no news.
        if run is not None and state != entry["run"]:
            for mark in _follow(entry["mark"], entry["run"], run):
                reason = texts()["reason"]["run"].format(run=run.slug, phase=run.phase)
                changes.append(Change(card.id, entry["mark"], mark, texts()["trigger"]["self"], reason))
                move(todo, card.id, mark, today=today)
                entry.update(mark=mark, back=None)
            entry["run"] = state
        return changes


    def settle(
        todo: Todo,
        memory: dict[str, dict[str, Any]],
        runs: Mapping[str, Run],
        *,
        unknown: Collection[str] = (),
        doubled: Mapping[str, Sequence[str]] | None = None,
        today: str,
    ) -> list[Change]:
        """One pass over every card: `todo` and `memory` are brought up to date in place.

        `runs` maps a task to its newest run. `unknown` are tasks whose run could not be read:
        they keep their column and their lines until it can. `doubled` are tasks whose id another
        task carries too, with the notes it stands in: nobody can tell which one a run or a move
        means, so they stay where they are, and what happened meanwhile is judged afterwards.
        """
        changes: list[Change] = []
        for task_id in list(todo.cards):
            todo.tag(task_id)
            if task_id in unknown:
                continue
            decision = task_id.startswith(DECISION)
            run = None if decision else runs.get(task_id)
            others = (doubled or {}).get(task_id, ())
            entry = memory.setdefault(task_id, entry_of(None))
            if not decision and not others:
                changes += _moves(todo, todo.cards[task_id], entry, run, today=today)
            lines = _lines(todo, todo.cards[task_id], entry, run, others)
            todo.put_lines(task_id, entry["lines"], lines)
            entry["lines"] = lines
            if decision and not lines:
                del memory[task_id]
        return changes

`lean_herdr/board/memory.py`, new:

    """What the board remembers between two passes, and the history of every move.

    Both lie in the project's state directory beside the order log, never in the vault. The
    caller holds `vaultfs.vault_lock`.
    """

    from __future__ import annotations

    import json
    from collections.abc import Iterable
    from datetime import UTC, datetime
    from pathlib import Path
    from typing import Any

    from lean_herdr.board.columns import Change, title
    from lean_herdr.board.vaultfs import VaultError

    MEMORY_FILE = "board.json"
    HISTORY_FILE = "board-history.jsonl"

    #: What an entry carries, see `columns.entry_of`.
    _KEYS = {"mark", "run", "lines", "back"}


    def load(home: Path) -> dict[str, dict[str, Any]]:
        """The entry of every card seen so far. A damaged file is an error, never an empty one:
        every card would count as new and lose the lines we know as ours."""
        path = home / MEMORY_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise VaultError(f"board_state_unreadable: {path}: {exc}") from exc
        whole = isinstance(data, dict) and all(
            isinstance(entry, dict) and set(entry) == _KEYS for entry in data.values()
        )
        if not whole:
            raise VaultError(f"board_state_unreadable: {path}: not the board's own format")
        return data


    def save(home: Path, memory: dict[str, dict[str, Any]]) -> None:
        path = home / MEMORY_FILE
        text = json.dumps(memory, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)


    def record(home: Path, changes: Iterable[Change], *, at: str | None = None) -> None:
        """Append every change to the history, one JSON line each."""
        stamp = at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = [
            json.dumps(
                {
                    "at": stamp,
                    "task": change.task,
                    "from": None if change.old is None else title(change.old),
                    "to": title(change.new),
                    "trigger": change.trigger,
                    "reason": change.reason,
                },
                ensure_ascii=False,
            )
            for change in changes
        ]
        if lines:
            with (home / HISTORY_FILE).open("a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")


    def history(home: Path, task_id: str) -> list[dict[str, Any]]:
        """Every recorded move of one task, oldest first."""
        try:
            text = (home / HISTORY_FILE).read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        rows = (json.loads(line) for line in text.splitlines() if line.strip())
        return [row for row in rows if row.get("task") == task_id]

### Step 4 — the runs

`lean_herdr/plan/plancmd.py`, diff:

    ~~ line 311 before this task


    -def next_result(
    +def next_answer(
         root: Path,
         slug: str,
         data: dict[str, Any],
    +    orders: list[Order],
         *,
    -    orders_dir: str | Path,
         runner: Any = subprocess.run,
    -) -> dict[str, Any]:
    -    """`plan next`: one step for the orchestrator (spec section 6.4)."""
    -    orders = plan_orders(slug, orders_dir=orders_dir)
    +) -> tuple[dict[str, Any], Plan | None]:
    +    """What `plan next` answers for these orders, oldest first, and the plan it was read from.
    +
    +    The board asks here too: a card and the orchestrator see the same state of a run.
    +    """
         if show(root, "main", plan_path(slug), runner=runner) is not None:
    -        return {"ok": True, **next_step(None, orders, checks={}, merged=True)}
    +        return {"ok": True, **next_step(None, orders, checks={}, merged=True)}, None
         try:
             checks = _checks(root, slug, data, orders, runner=runner)
         except PlanError as exc:
    -        return {"ok": False, "error": str(exc)}
    +        return {"ok": False, "error": str(exc)}, None
         plan: Plan | None
         try:
    ~~ line 332 before this task
         except PlanError as exc:
             if not str(exc).startswith("no_plan:"):
    -            return {"ok": False, "error": str(exc)}
    +            return {"ok": False, "error": str(exc)}, None
             plan = None
    -    return {"ok": True, **next_step(plan, orders, checks=checks, merged=False)}
    +    return {"ok": True, **next_step(plan, orders, checks=checks, merged=False)}, plan
    +
    +
    +def next_result(
    +    root: Path,
    +    slug: str,
    +    data: dict[str, Any],
    +    *,
    +    orders_dir: str | Path,
    +    runner: Any = subprocess.run,
    +) -> dict[str, Any]:
    +    """`plan next`: one step for the orchestrator (spec section 6.4)."""
    +    orders = plan_orders(slug, orders_dir=orders_dir)
    +    return next_answer(root, slug, data, orders, runner=runner)[0]



`lean_herdr/board/runs.py`, new:

    """The plan runs behind the cards: which tasks a run works on, and which column fits it.

    A run names its tasks in the frontmatter of its spec, read from `main` (spec 4). Its state is
    what `plan next` answers, plus whether `main` and `origin/main` carry the plan. No network.
    """

    from __future__ import annotations

    import re
    import subprocess
    from collections.abc import Sequence
    from dataclasses import dataclass, field
    from pathlib import Path
    from typing import Any

    from lean_herdr.board.columns import ACCEPTANCE, DONE, PREPUSH, WORKING, Run
    from lean_herdr.board.overview import OrderView
    from lean_herdr.board.texts import clean, texts
    from lean_herdr.orders.orders import PLAN_SLUG_RE
    from lean_herdr.plan.plan import plan_path, run_git, show
    from lean_herdr.plan.plancmd import next_answer

    REMOTE_MAIN = "refs/remotes/origin/main"

    _ITEM = re.compile(r"\s*-\s+(.+)")


    @dataclass
    class Runs:
        """Every task's newest run, and what could not be read."""

        by_task: dict[str, Run] = field(default_factory=dict)
        #: Tasks whose run gave no answer this time.
        unknown: set[str] = field(default_factory=set)
        #: slug -> why its state could not be read.
        unread: dict[str, str] = field(default_factory=dict)
        #: slug -> the tasks its spec names, and the warning about a run whose spec names none.
        #: Both are news only to whoever asks about that run (spec 4).
        tasks: dict[str, tuple[str, ...]] = field(default_factory=dict)
        no_tasks: dict[str, str] = field(default_factory=dict)


    def spec_tasks(text: str) -> tuple[str, ...]:
        """`tasks` out of a spec's frontmatter: `[a-1, b-2]`, or one `- a-1` per line."""
        lines = text.removeprefix("\ufeff").splitlines()
        if not lines or lines[0].rstrip() != "---":
            return ()
        head = []
        for line in lines[1:]:
            if line.rstrip() == "---":
                break
            head.append(line)
        at = next((n for n, line in enumerate(head) if line.startswith("tasks:")), None)
        if at is None:
            return ()
        value = head[at].removeprefix("tasks:").partition(" #")[0].strip()
        found = value.strip("[]").split(",") if value else []
        if not value:
            for line in head[at + 1 :]:
                item = _ITEM.fullmatch(line)
                if item is None:
                    break
                found.append(item[1])
        return tuple(dict.fromkeys(filter(None, (name.strip().strip("\"'") for name in found))))


    def question_of(view: OrderView) -> str | None:
        """What the worker asks, while the order waits for the answer. Not the newest message: a
        progress note may stand behind the question."""
        if view.order.state != "input-required":
            return None
        asked = (e.message for e in reversed(view.events) if e.kind == "input-required")
        return clean(next(asked, ""))


    def trouble_of(view: OrderView) -> str | None:
        """An open order whose agent is gone, or a failed one. A silent herdr is no trouble."""
        words = texts()["trouble"]
        if view.order.is_open and view.row["agent_alive"] is False:
            return words["gone"].format(agent=clean(view.order.to_agent))
        if view.order.state == "failed":
            return clean(words["failed"].format(text=view.row["last_message"] or view.order.id))
        return None


    def _phase(answer: dict[str, Any], total: int) -> str:
        """Where the run stands, for a human: the task and the step, or what it waits for."""
        words = texts()["phase"]
        if answer.get("escalate"):
            step = words["escalate"]
        else:
            step = words[str(answer.get("of") or answer["step"])]
        task = answer.get("task")
        if isinstance(task, int):
            return f"{words['task'].format(task=task, total=total)}, {step}"
        return f"{words['branch']}, {step}" if task == "branch" else step


    def read_run(
        slug: str,
        views: Sequence[OrderView],
        data: dict[str, Any],
        *,
        root: Path,
        remote: bool,
        runner: Any,
    ) -> Run | str:
        """The state of one run, `views` oldest first -- or why there is no saying."""
        words = texts()["phase"]
        answer, plan = next_answer(root, slug, data, [v.order for v in views], runner=runner)
        if not answer["ok"]:
            return str(answer["error"])
        if answer.get("done"):
            pushed = remote and show(root, REMOTE_MAIN, plan_path(slug), runner=runner) is not None
            target, phase = (DONE, words["pushed"]) if pushed else (ACCEPTANCE, words["merged"])
            return Run(slug, target, phase, remote=remote)
        question = next((q for q in map(question_of, reversed(views)) if q is not None), None)
        trouble = next((t for v in reversed(views) if v.order.is_open and (t := trouble_of(v))), None)
        if trouble is None and answer.get("escalate"):
            stuck = next((v for v in views if v.order.id == answer.get("task_id")), None)
            trouble = (trouble_of(stuck) if stuck is not None else None) or clean(
                texts()["trouble"]["escalate"].format(reason=answer["reason"])
            )
        return Run(
            slug,
            PREPUSH if answer.get("step") == "merge" else WORKING,
            _phase(answer, len(plan.tasks) if plan is not None else 0),
            question,
            trouble,
            remote,
        )


    def read_runs(
        views: Sequence[OrderView], data: dict[str, Any], *, root: Path, runner: Any = subprocess.run
    ) -> Runs:
        """Every run in the log. `views` newest first, as `overview.all_views` hands them.

        The newest run is the one whose first order is the newest. Of two runs on one task the
        newest counts, so an older one is not even asked for its state.
        """
        grouped: dict[str, list[OrderView]] = {}
        for view in views:
            if view.events and view.order.plan and PLAN_SLUG_RE.fullmatch(view.order.plan):
                grouped.setdefault(view.order.plan, []).insert(0, view)
        found = Runs()
        ref = run_git(root, "rev-parse", "--verify", "--quiet", REMOTE_MAIN, runner=runner)
        remote = ref is not None and ref.returncode == 0
        for slug, mine in sorted(grouped.items(), key=lambda kv: kv[1][0].order.id, reverse=True):
            spec = next((v.order.spec for v in reversed(mine) if v.order.spec), None)
            text = show(root, "main", spec, runner=runner) if spec else None
            tasks = spec_tasks(text) if text is not None else ()
            found.tasks[slug] = tasks
            if not tasks:
                found.no_tasks[slug] = f"no_tasks: {slug}: {_no_tasks(spec, text)}"
            new = [t for t in tasks if t not in found.by_task and t not in found.unknown]
            if not new:
                continue
            run = read_run(slug, mine, data, root=root, remote=remote, runner=runner)
            if isinstance(run, str):
                found.unknown.update(new)
                found.unread[slug] = f"run_unknown: {slug}: {run}"
            else:
                found.by_task.update(dict.fromkeys(new, run))
        return found


    def _no_tasks(spec: str | None, text: str | None) -> str:
        if spec is None:
            return "no order of this run names a spec"
        if text is None:
            return f"main carries no {spec}"
        return f"{spec} names no tasks in its frontmatter"

Run: `uv run pytest -q tests/test_board_columns.py tests/test_board_runs.py tests/test_plancmd.py` —
Expected: PASS.

@call verify(lean_herdr/board/columns.py lean_herdr/board/memory.py lean_herdr/board/runs.py lean_herdr/plan/plancmd.py lean_herdr/templates/notes/de.toml tests/test_board_columns.py tests/test_board_runs.py)
@call gate(lean_herdr/board/columns.py lean_herdr/board/memory.py lean_herdr/board/runs.py lean_herdr/plan/plancmd.py tests/test_board_columns.py tests/test_board_runs.py)
4. Run: `uv run ruff format --check` — Expected: clean.
5. Run: `uv run ty check` — Expected: `All checks passed!`
6. Stage the paths of the commit below, then run `uv run pytest -q tests/test_language.py` — Expected:
   PASS. It reads only files git knows, so a new file counts only once it is staged.
7. Run: `uv run python .lean-ctx/lean-herdr/.tmp-loc.py` (from the constraints; create it if it is not
   there) — Expected: no number above 800.
@call commit("lean_herdr/board/columns.py lean_herdr/board/memory.py lean_herdr/board/runs.py lean_herdr/plan/plancmd.py lean_herdr/templates/notes/de.toml tests/test_board_columns.py tests/test_board_runs.py", "feat(board): settle the cards by their runs")
@phase-end

@phase "task-3"
@call route(implement, core, "INSTALL.md lean_herdr/board/board.py lean_herdr/cli.py lean_herdr/templates/notes/de.toml tests/test_board.py")
## Task 3: The commands board sync, show, move and add

**Files:** create `board.py` and its test file, modify `de.toml`, `cli.py`, `INSTALL.md`.

**Interfaces — Consumes:** everything tasks 1 and 2 produce.

**Interfaces — Produces:** in `board/board.py`
`run_board(act=None, *, root, herdr=None, only=None, runner) -> dict | None` (None: no board; `only`: the
slug of the run the answer is about), `main(argv) -> int`. `lean-herdr board` takes the place of
`lean-herdr mirror` among the ten verbs; the mirror itself keeps running until task 4. The lock lies in
`<data>/lean-herdr/`, above the projects' own directories, so one lock serves them all.

Blocks marked "diff" show `-` lines to replace, `+` lines to write and unmarked lines as context.
A `~~` line only says where the next change sits; neither it nor the first column goes into the file.
Blocks marked "new" are the whole file, indented by four spaces here.

### Step 1 — failing tests

`tests/test_board.py`, new:

    """`lean-herdr board`: one pass from the log to the todo, and the four commands."""

    import json
    from datetime import datetime

    import pytest

    from lean_herdr.board import board as module
    from lean_herdr.board import memory
    from lean_herdr.board.board import run_board
    from lean_herdr.board.columns import ACCEPTANCE, DONE, DROPPED, OPEN, PREPUSH, WORKING, title
    from lean_herdr.board.texts import texts
    from lean_herdr.board.todo import Todo
    from lean_herdr.orders.orderlog import state_dir
    from tests.doubles import which_stub, write_vault
    from tests.test_plancmd import CLEAN, PLAN_FILE, Repo, order

    SPEC = "docs/specs/shop-design.md"
    WORDS = texts()
    DONE_WHEN, GONE = WORDS["todo"]["done_when"], WORDS["todo"]["dropped"]
    TODO = f"""\
    ## B Surface

    - [ ] Build it  [id:: b-1]
    \t- {DONE_WHEN} it runs
    \t- mine
    - [ ] After it  [id:: b-2]  [dependsOn:: b-1]

    ## Decisions

    - [ ] Hooks  [id:: ent-4]
    """
    TABLE = """\
    [board.repo]
    todo = "Lean/Todo.md"
    archive = "Lean/Archive.md"
    solo = "Lean/Solo.md"
    """


    @pytest.fixture
    def root(tmp_path, monkeypatch):
        """A repository with a board in a vault under tmp_path, and a herdr that is silent."""
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setattr("shutil.which", which_stub(False))
        lean = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
        lean.mkdir()
        (lean / "Todo.md").write_text(TODO, encoding="utf-8")
        (lean / "Archive.md").write_text("- [x] secret  [id:: b-7]\n", encoding="utf-8")
        repo = tmp_path / "repo"
        repo.mkdir()
        monkeypatch.setattr(module, "canonical_root", lambda: repo)
        return repo


    @pytest.fixture
    def todo(tmp_path):
        return tmp_path / "vault" / "Lean" / "Todo.md"


    @pytest.fixture
    def say(root, capsys):
        """One command, its one JSON line."""

        def run(*argv):
            assert module.main(list(argv)) == 0
            out = capsys.readouterr().out
            assert out.count("\n") == 1, out
            return json.loads(out)

        return run


    def git(tasks="[b-1, b-9]", **files):
        text = f"---\ntasks: {tasks}\n---\n"
        plan = {f"plan/shop:{PLAN_FILE}": "clean", f"main:{SPEC}": text}
        return Repo({**plan, **files}, {"clean": CLEAN})


    def cards(path):
        return Todo(path.read_text(encoding="utf-8")).cards


    def test_a_pass_moves_the_card_of_a_run_and_answers_what_it_did(root, todo):
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        answer = run_board(root=root, runner=git())
        assert answer == {
            "ok": True,
            "moved": [{"id": "b-1", "from": title(OPEN), "to": title(WORKING)}],
        }
        line = WORDS["line"]["run"].format(run="shop", phase=WORDS["phase"]["plan"])
        expected = TODO.replace("- [ ] Build it  [id", f"- [/] Build it {'#lh'}  [id")
        expected = expected.replace(f"\t- {DONE_WHEN}", f"\t- {line}\n\t- {DONE_WHEN}")
        expected = expected.replace("After it  [", "After it #lh  [").replace(
            "Hooks  [", "Hooks #lh  ["
        )
        assert todo.read_text(encoding="utf-8") == expected
        before = todo.stat().st_mtime_ns
        again = run_board(root=root, runner=git())
        assert again is not None and again["moved"] == []
        assert todo.stat().st_mtime_ns == before, "nothing new, nothing written"


    def test_only_an_answer_about_the_run_says_what_its_spec_lacks(root):
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        merged = {f"main:{PLAN_FILE}": "clean"}
        for files in ({}, merged):
            for only in (None, "", "other"):
                for tasks in ("[b-1, b-9]", "[]"):
                    answer = run_board(root=root, only=only, runner=git(tasks, **files))
                    assert answer is not None and "warnings" not in answer, (only, tasks)
            answer = run_board(root=root, only="shop", runner=git(**files))
            assert answer is not None and answer["warnings"] == ["unknown_task: shop: b-9"]
            answer = run_board(root=root, only="shop", runner=git(tasks="[]", **files))
            assert answer is not None and len(answer["warnings"]) == 1
            assert answer["warnings"][0].startswith("no_tasks: shop: ")


    def test_a_run_that_cannot_be_read_is_told_by_a_pass_over_all(root):
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        broken = git(**{f"plan/shop:{PLAN_FILE}": "x"})
        for only, count in ((None, 1), ("shop", 1), ("other", 0)):
            answer = run_board(root=root, only=only, runner=broken)
            assert answer is not None
            told = [w for w in answer.get("warnings", []) if w.startswith("run_unknown: shop: ")]
            assert len(told) == count, only


    def test_without_a_table_there_is_no_board_and_no_error(monkeypatch, tmp_path, root, todo, say):
        write_vault(monkeypatch, tmp_path, "")
        assert say("sync") == {"ok": True, "moved": []}
        for argv in (("show", "b-1"), ("move", "b-1", "done", "--reason", "x")):
            assert say(*argv)["error"].startswith("no_board: ")
        assert todo.read_text(encoding="utf-8") == TODO
        assert not (tmp_path / "data" / "lean-herdr" / "repo" / memory.MEMORY_FILE).exists()


    def test_a_missing_todo_is_an_error_and_is_not_created(todo, say):
        todo.unlink()
        assert say("sync")["error"].startswith("todo_missing: ")
        assert not todo.exists()


    def test_add_move_and_show(todo, say):
        added = say("add", "--section", "B Surface", "--title", "New", "--done-when", "it `runs`")
        assert (added["ok"], added["id"], added["column"]) == (True, "b-8", title(OPEN))
        assert "secret" not in json.dumps(added)
        new = f"- [ ] New #lh  [id:: b-8]\n\t- {DONE_WHEN} it `runs`\n"
        assert new in todo.read_text(encoding="utf-8")
        moved = say("move", "b-8", title(DONE), "--reason", "tried by hand")
        assert moved["ok"] is True and moved["column"] == title(DONE)
        today = datetime.now().astimezone().date().isoformat()
        assert f"[id:: b-8]  [completion:: {today}]\n" in todo.read_text(encoding="utf-8")
        shown = say("show", "b-8")
        assert (shown["title"], shown["column"], shown["run"]) == ("New", title(DONE), None)
        command = WORDS["trigger"]["command"]
        assert [(h["from"], h["to"], h["trigger"], h["reason"]) for h in shown["history"]] == [
            (None, title(OPEN), command, WORDS["reason"]["added"]),
            (title(OPEN), title(DONE), command, "tried by hand"),
        ]
        assert say("sync")["moved"] == [], "our own move is no move by hand"
        assert say("move", "b-8", "open", "--reason", "not yet")["ok"] is True
        assert new in todo.read_text(encoding="utf-8"), "the date goes with the column"


    def test_a_refused_move_names_what_is_missing_and_moves_nothing(todo, say):
        before = say("sync") and todo.read_text(encoding="utf-8")
        lack = WORDS["missing"]
        for argv, error in (
            (("b-2", "ready"), f"not_yet: {lack['done_when']}, {lack['depends'].format(ids='b-1')}"),
            (("b-1", "acceptance"), f"not_yet: {lack['run']}"),
            (("ent-4", "done"), "decision: ent-4 is the human's to move"),
            (("b-9", "done"), "unknown_task: b-9"),
        ):
            answer = say("move", *argv, "--reason", "x")
            assert (answer["ok"], answer["error"]) == (False, error)
        assert say("move", "b-1", "nowhere", "--reason", "x")["error"].startswith("unknown_column: ")
        assert todo.read_text(encoding="utf-8") == before


    def test_dropping_a_task_writes_the_reason_below_it(todo, say):
        assert say("move", "b-1", "dropped", "--reason", "too\nlate [[x]]")["ok"] is True
        text = todo.read_text(encoding="utf-8")
        assert f"\t- mine\n\t- {GONE} too late ((x))\n- [ ] After it" in text
        assert say("sync")["moved"] == [] and cards(todo)["b-1"].mark == DROPPED


    def test_a_command_takes_the_send_back_line_away(root, todo, say):
        say("sync")
        text = todo.read_text(encoding="utf-8")
        todo.write_text(text.replace("- [ ] Build", f"- [{PREPUSH}] Build"), encoding="utf-8")
        assert [m["to"] for m in say("sync")["moved"]] == [title(PREPUSH), title(OPEN)]
        lack = WORDS["missing"]["run"]
        line = WORDS["line"]["back"].format(column=title(OPEN), missing=lack)
        assert line in todo.read_text(encoding="utf-8")
        assert say("move", "b-1", "working", "--reason", "by hand")["ok"] is True
        assert line not in todo.read_text(encoding="utf-8")


    def test_show_names_the_run_and_writes_nothing(monkeypatch, root, todo, say):
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        runner = git(**{f"main:{PLAN_FILE}": "clean"})
        real = module.read_runs
        monkeypatch.setattr(module, "read_runs", lambda *a, **k: real(*a, **{**k, "runner": runner}))
        shown = say("show", "b-1")
        phase = WORDS["phase"]["merged"]
        assert shown["run"] == {"slug": "shop", "phase": phase, "question": None, "trouble": None}
        assert todo.read_text(encoding="utf-8") == TODO
        assert say("move", "b-1", title(ACCEPTANCE), "--reason", "merged")["ok"] is True


    @pytest.mark.parametrize(
        ("argv", "error"),
        [
            ((), "usage_error: "),
            (("move", "b-1", "done"), "usage_error: "),
            (("move", "b-1", "done", "--reason", " "), "usage_error: --reason is empty"),
            (("add", "--section", "Z", "--title", "t", "--done-when", "d"), "unknown_section: "),
            (
                ("add", "--section", "B Surface", "--title", "t [id:: b-1]", "--done-when", "d"),
                "usage_error: --title must not carry '::'",
            ),
            (
                ("add", "--section", "B Surface", "--title", "t", "--done-when", "\n"),
                "usage_error: --done-when is empty",
            ),
        ],
    )
    def test_a_wrong_call_is_one_json_line(say, argv, error):
        answer = say(*argv)
        assert answer["ok"] is False and answer["error"].startswith(error)


    OTHER = TABLE.replace("repo", "other").replace("Lean/", "Noo/")
    NEW = ("add", "--section", "B Surface", "--title", "t", "--done-when", "d")


    @pytest.fixture
    def other(monkeypatch, tmp_path, root):
        """A second project's todo in the same vault."""
        write_vault(monkeypatch, tmp_path, TABLE + OTHER)
        folder = tmp_path / "vault" / "Noo"
        folder.mkdir()
        (folder / "Todo.md").write_text("- [ ] theirs  [id:: b-11]\n", encoding="utf-8")
        (folder / "Archive.md").write_text("- [x] secret  [id:: b-12]\n", encoding="utf-8")
        return folder / "Todo.md"


    @pytest.mark.parametrize("note", ["Lean/Archive", "Noo/Todo", "Noo/Archive"])
    def test_a_note_that_cannot_be_read_warns_a_pass_and_stops_add(tmp_path, todo, other, say, note):
        path = tmp_path / "vault" / f"{note}.md"
        path.unlink()
        problem = f"ids_unreadable: {note}: FileNotFoundError"
        synced = say("sync")
        assert synced["ok"] is True and synced["warnings"] == [problem]
        before = todo.read_text(encoding="utf-8")
        answer = say(*NEW)
        assert (answer["ok"], answer["error"]) == (False, problem)
        assert todo.read_text(encoding="utf-8") == before and not path.exists()


    def test_add_counts_every_board_of_the_vault_and_takes_a_prefix(todo, other, say):
        assert say(*NEW)["id"] == "b-13"
        text = todo.read_text(encoding="utf-8")
        todo.write_text(text + "\n## Later\n", encoding="utf-8")
        later = ("add", "--section", "Later", *NEW[3:])
        assert say(*later)["error"].startswith("no_id_prefix: ")
        assert say(*later, "--prefix", "b")["id"] == "b-14"
        assert say(*later)["id"] == "b-15", "now the section tells"
        assert say(*later, "--prefix", "b-1")["error"].startswith("usage_error: --prefix ")


    def test_a_doubled_id_is_told_and_moved_by_nobody(root, todo, other, say):
        theirs = other.read_text(encoding="utf-8") + "- [ ] same  [id:: b-1]\n"
        other.write_text(theirs, encoding="utf-8")
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        answer = run_board(root=root, only="other", runner=git())
        double = "duplicate_id: b-1: Lean/Todo, Noo/Todo"
        assert answer == {"ok": True, "moved": [], "warnings": [double]}
        text = WORDS["trouble"]["double"].format(notes="Noo/Todo")
        line = WORDS["line"]["trouble"].format(text=text)
        assert line in todo.read_text(encoding="utf-8") and cards(todo)["b-1"].mark == OPEN
        assert say("move", "b-1", "working", "--reason", "x")["error"] == double
        assert other.read_text(encoding="utf-8") == theirs, "only the own todo is written"
        other.write_text(theirs.replace("b-1]", "b-10]"), encoding="utf-8")
        answer = run_board(root=root, only="other", runner=git())
        assert answer is not None and [m["to"] for m in answer["moved"]] == [title(WORKING)]
        assert line not in todo.read_text(encoding="utf-8")


    def test_two_projects_wait_for_the_same_lock(monkeypatch, root, other):
        second = root.with_name("other")
        second.mkdir()
        seen, real = [], module.vault_lock
        monkeypatch.setattr(module, "vault_lock", lambda path: (seen.append(path), real(path))[1])
        for repo in (root, second):
            run_board(root=repo, runner=git())
        assert len(seen) == 2 and seen[0] == seen[1]


    def test_what_the_human_types_meanwhile_survives(monkeypatch, root, todo):
        """The note changes between reading and writing: the pass starts over on the new text."""
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        real, typed = module.settle, []

        def settle(*args, **kwargs):
            if not typed:
                typed.append(todo.write_text(TODO.replace("mine", "mine, longer"), encoding="utf-8"))
            return real(*args, **kwargs)

        monkeypatch.setattr(module, "settle", settle)
        answer = run_board(root=root, runner=git())
        assert answer is not None and len(answer["moved"]) == 1
        assert "\t- mine, longer\n" in todo.read_text(encoding="utf-8")
        assert len(memory.history(state_dir(root).parent, "b-1")) == 1

Run: `uv run pytest -q tests/test_board.py` — Expected: FAIL, 1 error (`ImportError`: `board`).

### Step 2 — the word for a new task

`lean_herdr/templates/notes/de.toml`, diff:

    ~~ line 62 before this task
     [reason]
     run = "Lauf {run}: {phase}"
    +added = "angelegt"

     [names]

### Step 3 — the pass and the commands

`lean_herdr/board/board.py`, new:

    """`lean-herdr board sync | show | move | add`: the todo in the vault as a kanban board.

    One JSON line with `ok`, exit ALWAYS 0. Every command but `show` is one pass over the whole
    todo, with the command's own change on top: read and written under one lock.
    """

    from __future__ import annotations

    import argparse
    import json
    import re
    import subprocess
    import sys
    from collections.abc import Callable
    from dataclasses import dataclass, field
    from datetime import datetime
    from pathlib import Path
    from typing import Any

    from lean_herdr.adapters.bus import BusError, canonical_root
    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.board import memory
    from lean_herdr.board.columns import (
        COLUMNS,
        DECISION,
        DROPPED,
        OPEN,
        Change,
        entry_of,
        mark_of,
        missing,
        move,
        settle,
        title,
    )
    from lean_herdr.board.config import BoardPaths, board_paths
    from lean_herdr.board.ids import VaultIds, vault_ids
    from lean_herdr.board.overview import OrderView, all_views
    from lean_herdr.board.runs import Runs, read_runs
    from lean_herdr.board.texts import clean, texts
    from lean_herdr.board.todo import Todo, TodoError
    from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
    from lean_herdr.orders.orderlog import OrderLogError, state_dir
    from lean_herdr.settings import SettingsError, project_settings
    from lean_herdr.workers.dispatch import UsageError, _Parser

    #: Warnings one answer carries at most.
    WARNINGS_MAX = 5

    NO_BOARD = "no_board: the vault's config.toml has no [board.<repo>] for this repository"

    #: What would break the one line of a new task, or let it carry a field, a link or an embed.
    _REFUSED = ("::", "[[", "```", "<!--")


    @dataclass
    class Pass:
        """One pass while it runs. `todo` and `memory` are fresh on every attempt to write."""

        ids: VaultIds
        runs: Runs
        today: str
        todo: Todo = field(default_factory=lambda: Todo(""))
        memory: dict[str, dict[str, Any]] = field(default_factory=dict)
        doubled: dict[str, list[str]] = field(default_factory=dict)
        changes: list[Change] = field(default_factory=list)


    #: A command's own part of a pass: it changes `todo`, `memory` and `changes`, and answers.
    Act = Callable[[Pass], dict[str, Any]]


    def told(warnings: list[str]) -> list[str]:
        """The warnings of one answer, shortened to WARNINGS_MAX and a count of the rest."""
        more = len(warnings) - WARNINGS_MAX
        return warnings[:WARNINGS_MAX] + ([f"{more} more warnings"] if more > 0 else [])


    def _warnings(state: Pass, only: str | None) -> list[str]:
        """What this answer says about the ids and the runs. `only`: the run it is about.

        That a spec names no task, or one that is not there, is told in an answer about that very
        run and nowhere else (spec 4). A run that cannot be read is told by a pass over all, too.
        """
        runs = state.runs
        found = [text for slug, text in runs.unread.items() if only in (None, slug)]
        if only is not None:
            found += [runs.no_tasks[only]] if only in runs.no_tasks else []
            named = runs.tasks.get(only, ())
            found += [f"unknown_task: {only}: {t}" for t in named if t not in state.todo.cards]
        # First of all what no run is to blame for: nothing else tells the human.
        twice = [_double(state, task_id) for task_id in state.doubled]
        return [*twice, *state.ids.problems, *found]


    def _double(state: Pass, task_id: str) -> str:
        """The warning, and the refusal of a move: the id and every note it stands in."""
        notes = dict.fromkeys([state.ids.own, *state.doubled[task_id]])
        return f"duplicate_id: {task_id}: {', '.join(notes)}"


    def update_todo(
        paths: BoardPaths,
        views: list[OrderView],
        act: Act | None = None,
        *,
        root: Path,
        home: Path,
        only: str | None = None,
        runner: Any = subprocess.run,
    ) -> dict[str, Any]:
        """One pass over the todo. The caller holds the lock and read `views` under it.

        The note first, then the memory, then the history: a crash in between leaves a card where
        the note says, and the next pass takes it for a move by hand that lacks nothing.
        """
        state = Pass(
            ids=vault_ids(root.name, paths),
            runs=read_runs(views, project_settings(root), root=root, runner=runner),
            today=datetime.now().astimezone().date().isoformat(),
        )
        answer: dict[str, Any] = {}

        def build(old: str | None) -> str:
            nonlocal answer
            if old is None:
                raise VaultError(f"todo_missing: {paths.todo}")
            state.todo, state.memory = Todo(old), memory.load(home)
            state.doubled = state.ids.doubled(state.todo)
            state.changes = settle(
                state.todo,
                state.memory,
                state.runs.by_task,
                unknown=state.runs.unknown,
                doubled=state.doubled,
                today=state.today,
            )
            answer = act(state) if act is not None else {"ok": True}
            return state.todo.text

        write_note(paths.todo, build)
        memory.save(home, state.memory)
        memory.record(home, state.changes)
        moved = [{"id": c.task, "from": _name(c.old), "to": title(c.new)} for c in state.changes]
        warnings = told(_warnings(state, only))
        return {**answer, "moved": moved, **({"warnings": warnings} if warnings else {})}


    def _name(mark: str | None) -> str | None:
        return None if mark is None else title(mark)


    def run_board(
        act: Act | None = None,
        *,
        root: Path,
        herdr: Herdr | None = None,
        only: str | None = None,
        runner: Any = subprocess.run,
    ) -> dict[str, Any] | None:
        """One pass, from the lock to the history. None: this repository has no board."""
        paths = board_paths(root.name)
        if paths is None:
            return None
        orders_dir = state_dir(root)
        home = orders_dir.parent
        # One lock for all projects: no other one gives out an id between our look and our write.
        with vault_lock(home.parent):
            # Read under the lock: whoever writes last writes the newest state.
            views = all_views(orders_dir=orders_dir, herdr=herdr)
            return update_todo(paths, views, act, root=root, home=home, only=only, runner=runner)


    def move_card(task_id: str, column: str, reason: str) -> Act:
        """`board move`: the conditions of a move by hand, but a refusal leaves the card alone."""

        def act(state: Pass) -> dict[str, Any]:
            mark = mark_of(column)
            if mark is None:
                names = ", ".join(title(m) for m in COLUMNS.values())
                return {"ok": False, "error": f"unknown_column: {column!r} is none of {names}"}
            if task_id.startswith(DECISION):
                return {"ok": False, "error": f"decision: {task_id} is the human's to move"}
            card = state.todo.cards.get(task_id)
            if card is None or task_id in state.runs.unknown:
                code = "unknown_task" if card is None else "run_unknown"
                return {"ok": False, "error": f"{code}: {task_id}"}
            if task_id in state.doubled:
                return {"ok": False, "error": _double(state, task_id)}
            run = state.runs.by_task.get(task_id)
            lack = None if mark == DROPPED else missing(card, mark, state.todo.cards, run)
            if lack is not None:
                return {
                    "ok": False,
                    "id": task_id,
                    "column": title(card.mark),
                    "error": f"not_yet: {lack}",
                }
            entry, before = state.memory[task_id], card.mark
            if mark == DROPPED and not card.dropped:
                state.todo.add_line(task_id, f"{texts()['todo']['dropped']} {clean(reason)}")
            if mark != before:
                move(state.todo, task_id, mark, today=state.today)
                trigger = texts()["trigger"]["command"]
                state.changes.append(Change(task_id, before, mark, trigger, clean(reason)))
                # What sent the card back earlier no longer matters: it stands somewhere else.
                back = [] if entry["back"] is None else entry["lines"][-1:]
                lines = [line for line in entry["lines"] if line not in back]
                state.todo.put_lines(task_id, entry["lines"], lines)
                entry.update(mark=mark, back=None, lines=lines)
            return {"ok": True, "id": task_id, "column": title(mark)}

        return act


    def add_card(section: str, name: str, done_when: str, prefix: str | None = None) -> Act:
        """`board add`: an open task with the next id that is free in the whole vault."""

        def act(state: Pass) -> dict[str, Any]:
            if state.ids.problems:
                # An id in there could be given out twice.
                return {"ok": False, "error": "; ".join(state.ids.problems)}
            try:
                task_id = state.todo.next_id(section, (*state.ids.taken, *state.memory), prefix)
                state.todo.add(section, task_id, name, done_when)
            except TodoError as exc:
                return {"ok": False, "error": str(exc)}
            state.memory[task_id] = entry_of(OPEN)
            words = texts()
            reason = words["reason"]["added"]
            state.changes.append(Change(task_id, None, OPEN, words["trigger"]["command"], reason))
            return {"ok": True, "id": task_id, "column": title(OPEN)}

        return act


    def show_card(task_id: str, *, root: Path, runner: Any = subprocess.run) -> dict[str, Any]:
        """`board show`: column, run and history of one task. Writes nothing."""
        paths = board_paths(root.name)
        if paths is None:
            return {"ok": False, "error": NO_BOARD}
        try:
            todo = Todo(paths.todo.read_text(encoding="utf-8"))
        except OSError as exc:
            return {"ok": False, "error": f"todo_unreadable: {exc}"}
        card = todo.cards.get(task_id)
        if card is None or task_id in todo.duplicates:
            code = "unknown_task" if card is None else "duplicate_id"
            return {"ok": False, "error": f"{code}: {task_id}"}
        orders_dir = state_dir(root)
        runs = read_runs(
            all_views(orders_dir=orders_dir), project_settings(root), root=root, runner=runner
        )
        run = runs.by_task.get(task_id)
        return {
            "ok": True,
            "id": task_id,
            "title": card.title,
            "column": title(card.mark),
            "run": None
            if run is None
            else {
                "slug": run.slug,
                "phase": run.phase,
                "question": run.question,
                "trouble": run.trouble,
            },
            "history": memory.history(orders_dir.parent, task_id),
        }


    def build_parser() -> argparse.ArgumentParser:
        p = _Parser(prog="lean-herdr board", description="The vault's todo as a kanban board.")
        commands = p.add_subparsers(dest="command", required=True)
        commands.add_parser("sync", help="bring every task of this repository up to date")
        show = commands.add_parser("show", help="column, run and history of one task")
        show.add_argument("id")
        to = commands.add_parser("move", help="move a task, under the conditions of its column")
        to.add_argument("id")
        to.add_argument("column", help=", ".join(COLUMNS))
        to.add_argument("--reason", required=True)
        add = commands.add_parser("add", help="a new open task with the next free id")
        add.add_argument("--section", required=True, help="the heading it goes under, as it stands")
        add.add_argument("--title", required=True)
        add.add_argument("--done-when", required=True)
        add.add_argument("--prefix", help="the letters of the id, if the section's tasks do not tell")
        return p


    def _plain(flag: str, text: str) -> str:
        """The text of a new task on one line, or a UsageError."""
        line = " ".join(text.split())
        refused = next((sign for sign in _REFUSED if sign in line), None)
        if not line or refused is not None:
            raise UsageError(f"{flag} is empty" if not line else f"{flag} must not carry {refused!r}")
        return line


    def _run(args: argparse.Namespace) -> dict[str, Any]:
        root = canonical_root()
        if args.command == "show":
            return show_card(args.id, root=root)
        act: Act | None = None
        if args.command == "move":
            if not args.reason.strip():
                raise UsageError("--reason is empty")
            act = move_card(args.id, args.column, args.reason)
        elif args.command == "add":
            name, done_when = _plain("--title", args.title), _plain("--done-when", args.done_when)
            if args.prefix is not None and not re.fullmatch(r"[A-Za-z]+", args.prefix):
                raise UsageError("--prefix takes letters alone")
            act = add_card(args.section, name, done_when, args.prefix)
        answer = run_board(act, root=root)
        if answer is not None:
            return answer
        # Without a board there is nothing to bring up to date, which is no error (spec 5.4).
        return {"ok": True, "moved": []} if act is None else {"ok": False, "error": NO_BOARD}


    def main(argv: list[str] | None = None) -> int:
        """Output: one JSON line on stdout. Exit ALWAYS 0."""
        result: dict[str, Any]
        try:
            result = _run(build_parser().parse_args(argv))
        except UsageError as exc:
            result = {"ok": False, "error": f"usage_error: {exc}"}
        except SettingsError as exc:
            result = {"ok": False, "error": f"config_error: {exc}"}
        except (BusError, OrderLogError, VaultError) as exc:
            result = {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 -- never abort the caller
            result = {"ok": False, "error": f"board_crashed: {exc}"}
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0

### Step 4 — the verb

`lean_herdr/cli.py`, diff:

    ~~ line 1 before this task
    -"""One binary, ten verbs: `lean-herdr dispatch | llm | mirror | models | overview | plan | plugin | providers | report | workspace`.
    +"""One binary, ten verbs: `lean-herdr board | dispatch | llm | models | overview | plan | plugin | providers | report | workspace`.

     A router, nothing more. Every verb hands off to a `main(argv) -> int` that
    ~~ line 36 before this task
     #: test_cli.py imports every value to keep that impossible.
     VERBS = {
    +    "board": "lean_herdr.board.board",
         "dispatch": "lean_herdr.workers.dispatch",
         "llm": "lean_herdr.llm.llm",
    -    "mirror": "lean_herdr.mirror.mirror",
         "models": "lean_herdr.llm.catalog",
         "overview": "lean_herdr.board.overview",
    ~~ line 55 before this task
     USAGE = (
         "usage: lean-herdr "
    -    "{dispatch|llm|mirror|models|overview|plan|plugin|providers|report|workspace} ...\n"
    -    "  dispatch, mirror, models, overview, plan, providers, report, workspace: "
    +    "{board|dispatch|llm|models|overview|plan|plugin|providers|report|workspace} ...\n"
    +    "  board, dispatch, models, overview, plan, providers, report, workspace: "
         "one JSON line on stdout, exit 0\n"
         "  llm generate: the commit message on stdout, exit 0\n"

`INSTALL.md`, diff:

    ~~ line 12 before this task
     | What | What for | Installation |
     |---|---|---|
    -| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with ten verbs (dispatch, llm, mirror, models, overview, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
    +| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with ten verbs (board, dispatch, llm, models, overview, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
     | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
     | `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |

Run: `uv run pytest -q tests/test_board.py tests/test_board_columns.py tests/test_cli.py tests/test_config_files.py` —
Expected: PASS.

@call verify(INSTALL.md lean_herdr/board/board.py lean_herdr/cli.py lean_herdr/templates/notes/de.toml tests/test_board.py)
@call gate(lean_herdr/board/board.py lean_herdr/cli.py tests/test_board.py)
4. Run: `uv run ruff format --check` — Expected: clean.
5. Run: `uv run ty check` — Expected: `All checks passed!`
6. Stage the paths of the commit below, then run `uv run pytest -q tests/test_language.py` — Expected:
   PASS. It reads only files git knows, so a new file counts only once it is staged.
7. Run: `uv run python .lean-ctx/lean-herdr/.tmp-loc.py` (from the constraints; create it if it is not
   there) — Expected: no number above 800.
@call commit("INSTALL.md lean_herdr/board/board.py lean_herdr/cli.py lean_herdr/templates/notes/de.toml tests/test_board.py", "feat(board): add the commands sync, show, move and add")
@phase-end

@phase "task-4"
@call route(implement, core, "lean_herdr/board/board.py lean_herdr/board/hooks.py lean_herdr/board/overview.py lean_herdr/board/solo.py lean_herdr/board/vaultfs.py lean_herdr/mirror/__init__.py lean_herdr/mirror/mirror.py lean_herdr/mirror/notes.py lean_herdr/orders/ordercmd.py lean_herdr/orders/report.py lean_herdr/plan/plancmd.py lean_herdr/templates/notes/de.toml lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py tests/test_board_hooks.py tests/test_manifest.py tests/test_mirror.py tests/test_mirror_hooks.py tests/test_mirror_notes.py tests/test_vaultfs.py tests/test_workspace.py")
## Task 4: Call sites and single orders, the mirror goes

**Files:** create `solo.py`, `hooks.py` and a test file, delete `lean_herdr/mirror/` and its three test
files, modify the rest of the route line.

**Interfaces — Consumes:** `run_board` of task 3, `board_paths`, `question_of`, `trouble_of`. The warnings
`duplicate_id` and `ids_unreadable` come with `run_board` and pass through unchanged.

**Interfaces — Produces:**
- `board/hooks.py`: `after_write(task_id, *, root, herdr, runner) -> list[str]`,
  `refresh(*, root, only, herdr) -> list[str]`, `sync(*, root, herdr) -> dict | None`
- `ordercmd.written(result, *, root)` in place of `mirrored`, and `ordercmd.refreshed(result, *, root, only="")`
- `write_solo(path, views) -> bool` in `board/solo.py`

Blocks marked "diff" show `-` lines to replace, `+` lines to write and unmarked lines as context.
A `~~` line only says where the next change sits; neither it nor the first column goes into the file.
Blocks marked "new" are the whole file, indented by four spaces here.

### Step 1 — the mirror goes

    git rm lean_herdr/mirror/__init__.py lean_herdr/mirror/mirror.py lean_herdr/mirror/notes.py
    git rm tests/test_mirror.py tests/test_mirror_hooks.py tests/test_mirror_notes.py

These six are staged now. Leave them out of `git add` below: it fails on a path that is gone.

### Step 2 — failing tests

`tests/test_board_hooks.py`, new:

    """Every command that moves a run reaches the board, and the board holds up none of them."""

    import json
    import subprocess
    from concurrent.futures import ThreadPoolExecutor

    import pytest

    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.board import hooks
    from lean_herdr.board.columns import DONE, DROPPED, WORKING
    from lean_herdr.board.solo import FINISHED_MAX
    from lean_herdr.board.texts import texts
    from lean_herdr.orders.ordercmd import OrderRequest, answer_order, create_order, refreshed, written
    from lean_herdr.orders.orderlog import append, state_dir
    from lean_herdr.orders.report import main as report_main
    from lean_herdr.plan import plancmd
    from lean_herdr.workers.dispatch import AGENT_ENV
    from lean_herdr.workers.dispatch import main as dispatch_main
    from tests.doubles import FakeProc, which_stub, write_vault

    ME = "builder-plan-x"
    WORDS = texts()
    TABLE = """\
    [board.repo]
    todo = "Lean/Todo.md"
    archive = "Lean/Archive.md"
    solo = "Lean/Solo.md"
    """


    @pytest.fixture
    def root(tmp_path, monkeypatch):
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setattr("shutil.which", which_stub(False))
        repo = tmp_path / "repo"
        repo.mkdir()
        for name in ("workers.dispatch", "orders.report", "plan.plancmd"):
            monkeypatch.setattr(f"lean_herdr.{name}.canonical_root", lambda: repo)
        monkeypatch.setattr("lean_herdr.orders.report.worktree_stamp", dict)
        monkeypatch.setenv(AGENT_ENV, ME)
        return repo


    @pytest.fixture
    def lean(tmp_path, monkeypatch, root):
        """The folder of the board's notes, in a vault under tmp_path."""
        folder = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
        folder.mkdir()
        (folder / "Todo.md").write_text("- [ ] Build it  [id:: b-1]\n", encoding="utf-8")
        (folder / "Archive.md").write_text("", encoding="utf-8")
        return folder


    @pytest.fixture
    def notices(monkeypatch):
        """Every notice, instead of the real obs-herdr."""
        calls = []
        monkeypatch.setattr(hooks, "_notice", lambda kind, task_id, runner: calls.append(kind))
        return calls


    def solo(lean):
        return (lean / "Solo.md").read_text(encoding="utf-8").splitlines()[2:]


    def created(root, task, text="build it", **payload):
        body = {"to_agent": ME, "description": text, **payload}
        append(task, "created", "orch", body, orders=state_dir(root), at="2026-12-30T10:00:00Z")


    def ended(root, task, kind, at="2026-12-30T11:00:00Z", message="said"):
        append(task, kind, ME, {"message": message}, orders=state_dir(root), at=at)


    def said(capsys, main, *argv):
        assert main(list(argv)) == 0
        return json.loads(capsys.readouterr().out)


    def test_the_four_writers_all_reach_the_note_of_single_orders(capsys, root, lean, notices):
        task = said(capsys, dispatch_main, "order", "--to", ME, "--message", "build it")["task_id"]
        title = f"{WORDS['solo']['no_step']}: build it #lh  [id:: {task}]"
        question = "\t- " + WORDS["line"]["question"].format(text="which?")
        seen = [solo(lean)]
        for main, argv in (
            (report_main, ("ask", "--message", "which?", "--task", task)),
            (dispatch_main, ("answer", "--message", "this", "--task-id", task)),
            (dispatch_main, ("cancel", "--message", "stop", "--task-id", task)),
        ):
            answer = said(capsys, main, *argv)
            assert answer["ok"] is True and "warnings" not in answer
            seen.append(solo(lean))
        assert seen == [
            [f"- [{WORKING}] {title}"],
            [f"- [{WORKING}] {title}", question],
            [f"- [{WORKING}] {title}"],
            [f"- [{DROPPED}] {title}"],
        ]
        assert notices == ["created", "input-required", "answered", "canceled"]


    def test_without_a_board_nothing_is_written_and_nobody_is_told(monkeypatch, tmp_path, root):
        calls = []
        created(root, "o-1")
        ended(root, "o-1", "failed")
        for text in (None, ""):
            if text is not None:
                write_vault(monkeypatch, tmp_path, text)
            assert hooks.after_write("o-1", root=root, runner=lambda *a, **k: calls.append(a)) == []
            assert hooks.refresh(root=root) == [] and hooks.sync(root=root) is None
        assert calls == [] and not list((tmp_path / "vault").rglob("*.md"))


    def test_the_note_keeps_every_open_order_and_the_newest_finished_ones(root, lean):
        for number in range(FINISHED_MAX + 2):
            created(root, f"o-a{number:02}")
            ended(root, f"o-a{number:02}", "completed", at=f"2026-12-30T11:{number:02}:00Z")
        created(root, "o-b1", "still\nopen", step="review")
        created(root, "o-b2", plan="x", step="plan")
        assert hooks.refresh(root=root) == []
        rows = solo(lean)
        assert rows[0] == f"- [{WORKING}] review: still open #lh  [id:: o-b1]"
        newest = f"o-a{FINISHED_MAX + 1}"
        assert rows[1].endswith(f"#lh  [id:: {newest}]  [completion:: 2026-12-30]")
        assert len(rows) == 1 + FINISHED_MAX and "o-a01" not in "".join(rows)


    def test_a_failed_and_a_deserted_order_carry_their_trouble(monkeypatch, root, lean):
        monkeypatch.setattr("shutil.which", which_stub(True))
        herdr = Herdr(runner=FakeProc(replies={("agent", "list"): {"result": {"agents": []}}}))
        created(root, "o-1")
        created(root, "o-2")
        ended(root, "o-1", "failed", message="no [[disk]]")
        hooks.refresh(root=root, herdr=herdr)
        trouble, line = WORDS["trouble"], WORDS["line"]["trouble"]
        rows = solo(lean)
        assert rows[1] == "\t- " + line.format(text=trouble["gone"].format(agent=ME))
        assert rows[2].startswith(f"- [{DROPPED}] ") and "completion" not in rows[2]
        assert rows[3] == "\t- " + line.format(text=trouble["failed"].format(text="no ((disk))"))


    def test_a_note_that_is_not_ours_survives_and_the_todo_is_still_written(root, lean):
        created(root, "o-1")
        (lean / "Solo.md").write_text("my note\n", encoding="utf-8")
        (warning,) = hooks.refresh(root=root)
        assert warning.startswith("solo_failed: not_our_note: ")
        assert (lean / "Solo.md").read_text(encoding="utf-8") == "my note\n"
        assert "#lh" in (lean / "Todo.md").read_text(encoding="utf-8")


    def test_a_write_warns_about_the_run_of_its_own_order_alone(root, lean, notices):
        created(root, "o-1", plan="x", step="plan")
        created(root, "o-2", plan="y", step="plan")
        created(root, "o-3")
        lacks = "no order of this run names a spec"
        assert hooks.after_write("o-1", root=root) == [f"no_tasks: x: {lacks}"]
        assert hooks.after_write("o-2", root=root) == [f"no_tasks: y: {lacks}"]
        assert hooks.after_write("o-3", root=root) == []
        sync = hooks.sync(root=root)
        assert sync is not None and "warnings" not in sync


    def test_an_order_that_was_written_warns_of_a_doubled_id(root, lean, notices):
        (lean / "Archive.md").write_text("- [x] old  [id:: b-1]\n", encoding="utf-8")
        answer = written(create_order(OrderRequest(to_agent=ME, message="x"), root=root), root=root)
        assert answer["ok"] is True
        assert answer["warnings"] == ["duplicate_id: b-1: Lean/Todo, Lean/Archive"]


    def test_whatever_fails_is_a_warning_beside_the_others(monkeypatch, root, lean, notices):
        (lean / "Todo.md").unlink()
        answer = written(create_order(OrderRequest(to_agent=ME, message="x"), root=root), root=root)
        assert answer["ok"] is True
        assert answer["warnings"][0].startswith("board_failed: todo_missing: ")
        assert notices == ["created"], "the notice does not depend on the note"

        def boom(*args, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(hooks, "refresh", boom)
        assert refreshed({"ok": False, "warnings": ["a"]}, root=root) == {
            "ok": False,
            "warnings": ["a", "board_failed: boom"],
        }
        sync = hooks.sync(root=root)
        assert sync is not None and sync["error"].startswith("board_failed: todo_missing: ")


    def test_a_refused_write_reaches_no_note(root, lean):
        refused = answer_order("o-9", "yes", root=root)
        assert written(refused, root=root) == refused
        assert not (lean / "Solo.md").exists()


    def test_a_notice_only_for_a_new_question_and_a_failure(root, lean):
        """A progress note behind the question leaves it open and must not ring again."""
        calls = []

        def runner(argv, **kwargs):
            calls.append((argv[:3], kwargs["timeout"]))
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

        created(root, "o-1")
        told = []
        for kind in ("working", "input-required", "note", "answered", "failed"):
            ended(root, "o-1", kind)
            assert hooks.after_write("o-1", root=root, runner=runner) == []
            told.append(len(calls))
        assert told == [0, 1, 1, 1, 2]
        assert calls[0] == (["obs-herdr", "workspace", "notice"], 2.0)


    def test_concurrent_writes_end_on_the_newest_state(root, lean, notices):
        tasks = [f"o-{number}" for number in range(8)]
        for task in tasks:
            created(root, task)

        def finish(task):
            ended(root, task, "completed")
            return hooks.after_write(task, root=root)

        with ThreadPoolExecutor(len(tasks)) as pool:
            assert list(pool.map(finish, tasks)) == [[]] * len(tasks)
        assert [row[:5] for row in solo(lean)] == [f"- [{DONE}]"] * len(tasks)


    @pytest.fixture
    def passes(monkeypatch):
        """Every pass another command asks for, by the run whose warnings it wants."""
        seen = []
        monkeypatch.setattr(hooks, "refresh", lambda *, root, only: (seen.append(only), ["w"])[1])
        return seen


    def test_plan_next_and_close_refresh_the_board(monkeypatch, capsys, root, passes):
        monkeypatch.setattr(plancmd, "next_result", lambda *a, **k: {"ok": True, "step": "merge"})
        answer = said(capsys, plancmd.main, "next", "shop")
        assert answer == {"ok": True, "step": "merge", "warnings": ["w"]}
        closed = {"ok": True, "closed": []}
        monkeypatch.setattr("lean_herdr.workers.dispatch.close_worktree", lambda *a, **k: closed)
        answer = said(capsys, dispatch_main, "close", "--worktree", "plan/shop")
        assert answer == {**closed, "warnings": ["w"]}
        assert passes == ["shop", "shop"]


    @pytest.mark.parametrize(("error", "count"), [("agent_gone", 1), ("no_reply", 0)])
    def test_only_a_worker_that_is_gone_refreshes_after_a_wait(
        monkeypatch, capsys, root, passes, notices, error, count
    ):
        """And without the notice: nothing new came into the log."""
        monkeypatch.setattr(
            "lean_herdr.workers.awaiting.await_task", lambda *a, **k: {"ok": False, "error": error}
        )
        argv = ("builder", "--kind", "claude", "--await", "--task-id", "o-1")
        assert said(capsys, dispatch_main, *argv)["error"] == error
        assert len(passes) == count and notices == []

`tests/test_manifest.py`, diff:

    ~~ line 24 before this task
         "herdrplugin",
         "llm",
    -    "mirror",
         "orders",
         "plan",

`tests/test_vaultfs.py`, diff:

    ~~ line 4 before this task

     from lean_herdr.board import vaultfs
    -from lean_herdr.board.vaultfs import VaultError, create_once, inside, vault_lock, write_note
    +from lean_herdr.board.vaultfs import VaultError, inside, vault_lock, write_note


    ~~ line 92 before this task


    -def test_the_board_is_created_once(vault):
    -    path = vault / "A" / "b.base"
    -    assert create_once(path, "first") is True
    -    assert create_once(path, "second") is False
    -    assert path.read_text(encoding="utf-8") == "first"
    -
    -
     def test_the_lock_is_given_up_on(tmp_path, monkeypatch):
         monkeypatch.setattr(vaultfs, "LOCK_TIMEOUT_S", 0.0)

`tests/test_workspace.py`, diff:

    ~~ line 1372 before this task


    -def test_up_brings_the_notes_up_to_date_at_the_end(monkeypatch, tmp_path):
    -    """After the start, additively, and not at all without a vault."""
    +def test_up_brings_the_board_up_to_date_at_the_end(monkeypatch, tmp_path):
    +    """After the start, additively, and not at all without a board."""
         _write_config(tmp_path, CONFIG)
         herdr, _ = herdr_with(monkeypatch, {})
    ~~ line 1384 before this task
         def sync(**kwargs):
             done.append("sync")
    -        return {"ok": False, "error": "mirror_failed: x"}
    +        return {"ok": False, "error": "board_failed: x"}

    -    monkeypatch.setattr("lean_herdr.mirror.mirror.sync", sync)
    +    monkeypatch.setattr("lean_herdr.board.hooks.sync", sync)
         answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    -    assert answer == {"ok": True, "mirror": {"ok": False, "error": "mirror_failed: x"}}
    +    assert answer == {"ok": True, "board": {"ok": False, "error": "board_failed: x"}}
         assert done == ["start", "start", "sync"]

Run: `uv run pytest -q tests/test_board_hooks.py tests/test_workspace.py` — Expected: FAIL, 1 error
(`ImportError`: `hooks`); the error stops the run before `test_workspace.py`.

### Step 3 — the note of single orders

`lean_herdr/templates/notes/de.toml`, diff:

    ~~ line 1 before this task
     # Every German text of the notes in the vault, and nothing else. The one file
    -# tests/test_language.py exempts. `{...}` is filled in by lean_herdr/board/ and lean_herdr/mirror/.
    +# tests/test_language.py exempts. `{...}` is filled in by lean_herdr/board/.

     # What the todo itself says. A line below a task starts with these words.
    ~~ line 64 before this task
     added = "angelegt"

    -[names]
    -folder = "Lean-Herdr/Läufe"
    -base = "Läufe.base"
    -solo = "Einzelaufträge"
    -run = "Lauf {run}"
    -done = "Lauf {run} Erledigt"
    -
    -[order]
    -facts = "## Angaben"
    -text = "## Auftrag"
    -last = "## Letzte Meldung"
    -history = "## Verlauf"
    -none = "Noch keine Meldung."
    -status = "Status"
    -state = "Zustand im Log"
    -to = "Agent"
    -from = "Auftraggeber"
    -after = "Nach Auftrag"
    -spec = "Spec"
    -verdict = "Urteil"
    -
    -[run]
    -spec = "## Spec"
    -no_spec = "Keine Spec im Log."
    -counts = "## Stand"
    -questions = "## Offene Rückfragen"
    -no_questions = "Keine offenen Rückfragen."
    -open = "## Nicht abgeschlossene Aufträge"
    -no_open = "Alle Aufträge sind abgeschlossen."
    -done = "## Abgeschlossene Aufträge"
    +# The note of the orders without a plan.
    +[solo]
    +intro = "Diese Notiz schreibt lean-herdr aus dem Auftragslog, Änderungen von Hand gehen verloren."
    +no_step = "Auftrag"

     [notice]
     input-required = "lean-herdr: Auftrag {task_id} hat eine Rückfrage."
     failed = "lean-herdr: Auftrag {task_id} ist fehlgeschlagen."
    -
    -[base]
    -text = """
    -filters:
    -  and:
    -    - file.inFolder("Lean-Herdr/Läufe")
    -    - file.hasProperty("task_id")
    -views:
    -  - type: herdr-agent-board
    -    name: Offen
    -    filters:
    -      and:
    -        - state != "completed"
    -        - state != "failed"
    -        - state != "canceled"
    -    sort:
    -      - property: updated_at
    -        direction: DESC
    -  - type: herdr-agent-board
    -    name: Alle
    -    sort:
    -      - property: updated_at
    -        direction: DESC
    -"""

`lean_herdr/board/solo.py`, new:

    """The orders without a plan, one card each, in a note of their own (spec 6).

    The note comes whole from the log. Moving a card in it changes nothing and is overwritten.
    """

    from __future__ import annotations

    from collections.abc import Sequence
    from pathlib import Path

    from lean_herdr.board.columns import DONE, DROPPED, WORKING
    from lean_herdr.board.overview import OrderView
    from lean_herdr.board.runs import question_of, trouble_of
    from lean_herdr.board.texts import clean, texts
    from lean_herdr.board.todo import TAG
    from lean_herdr.board.vaultfs import VaultError, write_note

    #: How much of an order's text its card shows.
    TITLE_MAX = 100
    #: Finished orders that stay in the note, the newest. Open ones all stay.
    FINISHED_MAX = 20


    def _card(view: OrderView) -> list[str]:
        order, line = view.order, texts()["line"]
        # A failed order is dropped like a canceled one; the trouble below it tells them apart.
        mark = WORKING if order.is_open else DONE if order.state == "completed" else DROPPED
        step = clean(order.step or texts()["solo"]["no_step"])
        date = f"  [completion:: {view.events[-1].at[:10]}]" if mark == DONE else ""
        rows = [
            f"- [{mark}] {step}: {clean(order.description, TITLE_MAX)} {TAG}  [id:: {order.id}]{date}"
        ]
        question, trouble = question_of(view), trouble_of(view)
        if question is not None:
            rows.append(f"\t- {line['question'].format(text=question)}")
        if trouble is not None:
            rows.append(f"\t- {line['trouble'].format(text=trouble)}")
        return rows


    def solo_note(views: Sequence[OrderView]) -> str:
        """The whole note. `views` newest first, as `overview.all_views` hands them."""
        mine = [view for view in views if view.events and view.order.plan is None]
        finished = [view for view in mine if not view.order.is_open]
        finished.sort(key=lambda view: view.events[-1].at, reverse=True)
        shown = [view for view in mine if view.order.is_open] + finished[:FINISHED_MAX]
        rows = [row for view in shown for row in _card(view)]
        return "\n".join([texts()["solo"]["intro"], "", *rows, ""])


    def write_solo(path: Path, views: Sequence[OrderView]) -> bool:
        """Bring the note up to date. True: written.

        A note that does not start with our first line is somebody else's: a wrong `solo` in the
        vault's config.toml must not cost it.
        """
        text = solo_note(views)

        def build(old: str | None) -> str:
            if old is not None and old.strip() and not old.startswith(texts()["solo"]["intro"]):
                raise VaultError(f"not_our_note: {path} was not written by lean-herdr")
            return text

        return write_note(path, build)

`lean_herdr/board/board.py`, diff:

    ~~ line 1 before this task
    -"""`lean-herdr board sync | show | move | add`: the todo in the vault as a kanban board.
    +"""`lean-herdr board sync | show | move | add`: the vault's todo as a kanban board.

     One JSON line with `ok`, exit ALWAYS 0. Every command but `show` is one pass over the whole
    ~~ line 38 before this task
     from lean_herdr.board.overview import OrderView, all_views
     from lean_herdr.board.runs import Runs, read_runs
    +from lean_herdr.board.solo import write_solo
     from lean_herdr.board.texts import clean, texts
     from lean_herdr.board.todo import Todo, TodoError
    ~~ line 169 before this task
             # Read under the lock: whoever writes last writes the newest state.
             views = all_views(orders_dir=orders_dir, herdr=herdr)
    -        return update_todo(paths, views, act, root=root, home=home, only=only, runner=runner)
    +        try:
    +            write_solo(paths.solo, views)
    +            failed = []
    +        except (VaultError, OSError, UnicodeError) as exc:
    +            failed = [f"solo_failed: {exc}"]
    +        answer = update_todo(paths, views, act, root=root, home=home, only=only, runner=runner)
    +    return {**answer, "warnings": [*failed, *answer.get("warnings", [])]} if failed else answer



### Step 4 — the call sites

`lean_herdr/board/hooks.py`, new:

    """The board from inside other commands: after a write into the log, and wherever a run moves.

    Without a board for the repository nothing happens here. `ordercmd.written` and
    `ordercmd.refreshed` turn whatever goes wrong into a warning on their answer.
    """

    from __future__ import annotations

    import subprocess
    from pathlib import Path
    from typing import Any

    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.board.board import run_board
    from lean_herdr.board.config import board_paths
    from lean_herdr.board.texts import texts
    from lean_herdr.orders.orderlog import read_events, state_dir
    from lean_herdr.orders.orders import fold

    #: How long a report may wait for Obsidian to show its notice.
    NOTICE_TIMEOUT_S = 2.0


    def _notice(kind: str, task_id: str, runner: Any) -> None:
        """A hint in Obsidian. An Obsidian that does not answer shows none."""
        text = texts()["notice"].get(kind)
        if text is None:
            return
        try:
            runner(
                ["obs-herdr", "workspace", "notice", text.format(task_id=task_id)],
                capture_output=True,
                timeout=NOTICE_TIMEOUT_S,
                check=False,
            )
        except OSError, subprocess.SubprocessError:
            return


    def refresh(*, root: Path, only: str | None = None, herdr: Herdr | None = None) -> list[str]:
        """One pass over the board. Answers its warnings; `only` is the run they may be about."""
        answer = run_board(root=root, herdr=herdr, only=only)
        return [] if answer is None else answer.get("warnings", [])


    def after_write(
        task_id: str,
        *,
        root: Path,
        herdr: Herdr | None = None,
        runner: Any = subprocess.run,
    ) -> list[str]:
        """A pass after a write into this order's log, and a notice for a question or a failure."""
        if board_paths(root.name) is None:
            return []
        events = read_events(task_id, orders=state_dir(root))
        try:
            return refresh(root=root, only=fold(events).plan or "", herdr=herdr)
        finally:
            # The event, not the state: a progress note leaves a question open and asks nothing new.
            for event in events[-1:]:
                _notice(event.kind, task_id, runner)


    def sync(*, root: Path, herdr: Herdr | None = None) -> dict[str, Any] | None:
        """The whole answer of a pass, for `workspace up`. None: no board. Never raises: a running
        orchestrator stands behind that call."""
        try:
            return run_board(root=root, herdr=herdr)
        except Exception as exc:  # noqa: BLE001 -- never abort the caller
            return {"ok": False, "error": f"board_failed: {exc}"}

`lean_herdr/orders/ordercmd.py`, diff:

    ~~ line 26 before this task
     from __future__ import annotations

    +from collections.abc import Callable
     from dataclasses import dataclass
     from pathlib import Path
    ~~ line 47 before this task


    -def mirrored(result: dict[str, Any], *, root: Path) -> dict[str, Any]:
    -    """`result` of a write into the log, once the vault's notes show it.
    +def _warned(result: dict[str, Any], tell: Callable[[], list[str]]) -> dict[str, Any]:
    +    """`result` with what `tell` warns of. The board never turns an answer into a failure."""
    +    try:
    +        warnings = tell()
    +    except Exception as exc:  # noqa: BLE001 -- the board never holds up an order
    +        warnings = [f"board_failed: {exc}"]
    +    return {**result, "warnings": [*result.get("warnings", []), *warnings]} if warnings else result
    +

    -    The event is written by now, so nothing in here may turn the answer into a failure:
    -    whatever goes wrong becomes an entry in `warnings`. Imported on the call, inside the
    -    `try`: the mirror reaches awaiting and dispatch, and dispatch imports this module.
    +def written(result: dict[str, Any], *, root: Path) -> dict[str, Any]:
    +    """`result` of a write into the log, once the vault's board shows it.
    +
    +    The hooks are imported on the call, inside the `try`: they reach awaiting and dispatch,
    +    and dispatch imports this module.
         """
    -    if not result.get("ok"):
    -        return result
    -    try:
    -        from lean_herdr.mirror.mirror import after_write

    -        warnings = after_write(result["task_id"], root=root)
    -    except Exception as exc:  # noqa: BLE001 -- a note never holds up an order
    -        warnings = [f"mirror_failed: {exc}"]
    -    return {**result, "warnings": warnings} if warnings else result
    +    def tell() -> list[str]:
    +        from lean_herdr.board.hooks import after_write
    +
    +        return after_write(result["task_id"], root=root)
    +
    +    return _warned(result, tell) if result.get("ok") else result
    +
    +
    +def refreshed(result: dict[str, Any], *, root: Path, only: str = "") -> dict[str, Any]:
    +    """`result` of a command that wrote nothing into the log but may have moved a run.
    +
    +    `only` names the run whose warnings belong into this answer.
    +    """
    +
    +    def tell() -> list[str]:
    +        from lean_herdr.board.hooks import refresh
    +
    +        return refresh(root=root, only=only)
    +
    +    return _warned(result, tell)



`lean_herdr/orders/report.py`, diff:

    ~~ line 26 before this task

     from lean_herdr.adapters.bus import BusError, canonical_root
    -from lean_herdr.orders.ordercmd import mirrored
    +from lean_herdr.orders.ordercmd import written
     from lean_herdr.orders.orderlog import (
         OrderLogError,
    ~~ line 382 before this task
                         stamper=worktree_stamp,
                     )
    -                result = mirrored(result, root=root)
    +                result = written(result, root=root)
         except UsageError as exc:
             result = {"ok": False, "error": f"usage_error: {exc}"}

`lean_herdr/workers/dispatch.py`, diff:

    ~~ line 54 before this task
         cancel_order,
         create_order,
    -    mirrored,
         plan_flag_problem,
    +    refreshed,
    +    written,
     )
     from lean_herdr.orders.orderlog import (
    ~~ line 968 before this task
                         root=root,
                     )
    -                result = mirrored(result, root=root)
    +                result = written(result, root=root)
                 elif args.command == "answer":
                     result = answer_order(args.task_id, args.message, root=root, actor=sender)
    -                result = mirrored(result, root=root)
    +                result = written(result, root=root)
                 elif args.command == "cancel":
                     result = cancel_order(args.task_id, args.message, root=root, actor=sender)
    -                result = mirrored(result, root=root)
    +                result = written(result, root=root)
                 elif args.command == "remember":
                     result = remember_branch(args.key, args.message, root=root)
    ~~ line 981 before this task
                         args.worktree, herdr=Herdr(), root=root, raw=raw, work=args.work
                     )
    +                result = refreshed(result, root=root, only=args.worktree.removeprefix("plan/"))
                 elif args.waiting:
                     # Imported on the call: awaiting imports this module (spec A0 §5).
    ~~ line 1000 before this task
                         await_cfg=await_settings(raw),
                     )
    +                if result.get("error") == "agent_gone":
    +                    # No event tells the board: the worker that would write it is gone.
    +                    result = refreshed(result, root=root)
                 else:
                     result = _build(args, root, raw, settings)

`lean_herdr/plan/plancmd.py`, diff:

    ~~ line 21 before this task
     from lean_herdr.adapters.bus import BusError, canonical_root
     from lean_herdr.adapters.worktree import find_worktree
    +from lean_herdr.orders.ordercmd import refreshed
     from lean_herdr.orders.orderlog import OrderLogError, read_events, state_dir, task_ids
     from lean_herdr.orders.orders import PLAN_SLUG_RE, Order, fold
    ~~ line 420 before this task
             return check_result(root, args.slug, data)
         if args.command == "next":
    -        return next_result(root, args.slug, data, orders_dir=state_dir(root))
    +        result = next_result(root, args.slug, data, orders_dir=state_dir(root))
    +        return refreshed(result, root=root, only=args.slug)
         return show_result(root, args.slug, data, orders_dir=state_dir(root))


`lean_herdr/workspace/workspace.py`, diff:

    ~~ line 382 before this task

             result = {**result, "providers_llm": refresh_llm(base, providers)}
    -    # Last, and only with a vault: an order whose agent did not survive shows up as
    -    # `interrupted`. `sync` never raises, and `ok` belongs to the start alone.
    -    from lean_herdr.mirror.mirror import sync
    +    # Last, and only with a board: an order whose agent did not survive shows up below its
    +    # task. `sync` never raises, and `ok` belongs to the start alone.
    +    from lean_herdr.board.hooks import sync

    -    notes = sync(root=base, herdr=herdr)
    -    return result if notes is None else {**result, "mirror": notes}
    +    board = sync(root=base, herdr=herdr)
    +    return result if board is None else {**result, "board": board}



### Step 5 — what only the mirror used

`lean_herdr/board/vaultfs.py`, diff:

    ~~ line 32 before this task
         now: Callable[[], float] = time.monotonic,
     ) -> Generator[None]:
    -    """One writer per project: the log is read and the notes are written under this lock."""
    +    """One writer at a time: the log is read and the notes are written under this lock."""
         with (directory / LOCK_FILE).open("a") as handle:
             deadline = now() + LOCK_TIMEOUT_S
    ~~ line 92 before this task
                 tmp.unlink(missing_ok=True)
         raise VaultError(f"note_busy: {path.name} changed twice while it was written")
    -
    -
    -def create_once(path: Path, text: str) -> bool:
    -    """Write `text` unless something is there already. True: created."""
    -    path.parent.mkdir(parents=True, exist_ok=True)
    -    try:
    -        with path.open("x", encoding="utf-8") as handle:
    -            handle.write(text)
    -    except FileExistsError:
    -        return False
    -    return True

`lean_herdr/board/overview.py`, diff:

    ~~ line 1 before this task
     """`lean-herdr overview`: every order of the project in one JSON line. Writes nothing.

    -The rows are also what the notes in the vault are made of, so the command and the mirror
    -cannot disagree about an order.
    +The rows are also what the vault's board is made of, so the command and the board cannot
    +disagree about an order.
     """

    ~~ line 33 before this task
     @dataclass(frozen=True)
     class OrderView:
    -    """One order: the row `overview` prints, and what a note needs besides it."""
    +    """One order: the row `overview` prints, and what the board needs besides it."""

         row: dict[str, Any]

Run: `uv run pytest -q tests/test_board_hooks.py tests/test_board.py tests/test_vaultfs.py tests/test_manifest.py tests/test_workspace.py tests/test_plancmd.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_report.py tests/test_ordercmd.py` —
Expected: PASS.

@call verify(lean_herdr/board/board.py lean_herdr/board/hooks.py lean_herdr/board/overview.py lean_herdr/board/solo.py lean_herdr/board/vaultfs.py lean_herdr/orders/ordercmd.py lean_herdr/orders/report.py lean_herdr/plan/plancmd.py lean_herdr/templates/notes/de.toml lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py tests/test_board_hooks.py tests/test_manifest.py tests/test_vaultfs.py tests/test_workspace.py)
@call gate(lean_herdr/board/board.py lean_herdr/board/hooks.py lean_herdr/board/overview.py lean_herdr/board/solo.py lean_herdr/board/vaultfs.py lean_herdr/orders/ordercmd.py lean_herdr/orders/report.py lean_herdr/plan/plancmd.py lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py tests/test_board_hooks.py tests/test_manifest.py tests/test_vaultfs.py tests/test_workspace.py)
4. Run: `uv run ruff format --check` — Expected: clean.
5. Run: `uv run ty check` — Expected: `All checks passed!`
6. Stage the paths of the commit below, then run `uv run pytest -q tests/test_language.py` — Expected:
   PASS. It reads only files git knows, so a new file counts only once it is staged.
7. Run: `uv run python .lean-ctx/lean-herdr/.tmp-loc.py` (from the constraints; create it if it is not
   there) — Expected: no number above 800.
@call commit("lean_herdr/board/board.py lean_herdr/board/hooks.py lean_herdr/board/overview.py lean_herdr/board/solo.py lean_herdr/board/vaultfs.py lean_herdr/orders/ordercmd.py lean_herdr/orders/report.py lean_herdr/plan/plancmd.py lean_herdr/templates/notes/de.toml lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py tests/test_board_hooks.py tests/test_manifest.py tests/test_vaultfs.py tests/test_workspace.py", "feat(board)!: replace the order notes by the board")
@phase-end

@phase "task-5"
@call route(implement, core, ".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/lite.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/orchestrator.md lean_herdr/templates/roles/plan-reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/reviewer.md opencode.jsonc tests/test_roles.py tests/test_worker_permissions.py")
## Task 5: Role prompts and docs

**Files:** modify the files of the route line. The copies of the role prompts, of `claude/orchestrator.json`
and of `opencode.jsonc`, and the lock, follow by command.

**Interfaces — Consumes:** the commands of task 3, the behaviour of task 4.

Blocks marked "diff" show `-` lines to replace, `+` lines to write and unmarked lines as context.
A `~~` line only says where the next change sits; neither it nor the first column goes into the file.
Blocks marked "new" are the whole file, indented by four spaces here.

### Step 1 — failing tests

`tests/test_roles.py`, diff:

    ~~ line 240 before this task
         assert "Do not open a note named `* Erledigt.md`, and do not follow a link or an embed" in text
         assert "unless the human explicitly asks for it" in text
    +
    +
    +@pytest.mark.parametrize("path", [*(ROLES / f"{name}.md" for name in ALL_ROLES), LITE], ids=str)
    +def test_every_role_leaves_the_board_to_lean_herdr(path):
    +    text = " ".join(path.read_text(encoding="utf-8").split())
    +    assert "mirrors" not in text and "`interrupted`" not in text
    +    if path.stem == "orchestrator":
    +        for part in (
    +            "Never change the mark of a task in the note.",
    +            'lean-herdr board move <id> <column> --reason "<why>"',
    +            "Move a task to `done` only when the human says so in as many words.",
    +            "A moved card approves nothing:",
    +            "Never give a task another id.",
    +            "`tasks: [b-12, e-5]`",
    +        ):
    +            assert part in text, part
    +    else:
    +        assert "lean-herdr moves its cards. Leave the todo alone." in text

`tests/test_worker_permissions.py`, diff:

    ~~ line 242 before this task


    -@pytest.mark.parametrize("verb", ["providers", "mirror"])
    -def test_no_gate_names_an_operators_verb(gate_root, verb):
    -    """The operator's alone: no agent ranks providers (spec 6.6) or rewrites the vault's notes."""
    -    call = f"lean-herdr {verb}"
    +def test_no_worker_may_touch_the_board(gate_root):
    +    """lean-herdr moves a run's cards itself; everything else about the todo goes through the
    +    orchestrator."""
    +    for role in WORKERS:
    +        for command in ("sync", "show b-1", "move b-1 done --reason x", "add --title x"):
    +            assert not may(role, f"lean-herdr board {command}", gate_root), f"{role}: {command}"
    +        named = [rule for rule in claude_rules(role, "allow", gate_root) if "board" in rule]
    +        assert not named, f"claude/{role}.json: {named}"
    +    assert not [rule for rule in claude_allow(gate_root) if "board" in rule]
    +
    +
    +def test_no_gate_names_an_operators_verb(gate_root):
    +    """The operator's alone: no agent ranks providers (spec 6.6)."""
    +    call = "lean-herdr providers"
         for role, block in opencode(gate_root)["agents"].items():
             named = [p for p in shell_patterns(block["permissions"]) if call in p]
    ~~ line 587 before this task
             "lean-herdr plan check *",
             "lean-herdr overview *",
    +        "lean-herdr board show *",
    +        "lean-herdr board move *",
    +        "lean-herdr board add *",
         ):
             for command in samples(pattern):
    ~~ line 674 before this task
         "Bash(lean-herdr plan check:*)",
         "Bash(lean-herdr overview:*)",
    +    "Bash(lean-herdr board show:*)",
    +    "Bash(lean-herdr board move:*)",
    +    "Bash(lean-herdr board add:*)",
         "Bash(herdr worktree list:*)",
         "Bash(herdr workspace report-metadata:*)",

Run: `uv run pytest -q tests/test_roles.py tests/test_worker_permissions.py` — Expected: FAIL, 10 failed.

### Step 2 — the role prompts

`lean_herdr/templates/roles/orchestrator.md`, diff:

    ~~ line 380 before this task

     `lean-herdr overview` lists every order of the project with its state, its newest message and
    -whether its agent is alive. The Obsidian vault mirrors the same as notes, for the human: never
    -read a state out of a note. Do not open a note named `* Erledigt.md`, and do not follow a link
    -or an embed to one, unless the human explicitly asks for it.
    +whether its agent is alive. An open order with `agent_alive: false` has lost its agent: only the
    +human decides whether you continue such an order or cancel it.

    -A note may say `interrupted`: the order is open and its agent is gone. Only the human decides
    -whether you continue such an order or cancel it.
    +The todo in the Obsidian vault is a board for the human: never read the state of an order out of
    +it. Do not open a note named `* Erledigt.md`, and do not follow a link or an embed to one, unless
    +the human explicitly asks for it.
    +
    +lean-herdr moves the cards of a run by itself. It knows them from the frontmatter of the run's
    +spec on `main`, `tasks: [b-12, e-5]`. A warning `no_tasks` or `unknown_task` stops nothing: tell the
    +human which spec or id it names. The same goes for every other warning about the board.
    +
    +Never change the mark of a task in the note. For a task without a run you have:
    +
    +    lean-herdr board show <id>
    +    lean-herdr board move <id> <column> --reason "<why>"
    +    lean-herdr board add --section "<heading>" --title "<text>" --done-when "<text>" [--prefix <letters>]
    +
    +`add` finds the id itself. It asks for `--prefix` when the section's tasks do not tell the letters: take
    +them from the human. Never give a task another id. On `duplicate_id` the human decides which of the two
    +tasks gets a new one.
    +
    +The columns are `open`, `ready`, `working`, `prepush`, `acceptance`, `done` and `dropped`. Move a
    +task to `done` only when the human says so in as many words. `ent-` tasks are the human's
    +decisions.
    +
    +A moved card approves nothing: the human approves a merge, a push and every `ent-` decision in the
    +chat or in your terminal.

     ## Language

`lean_herdr/templates/roles/builder.md`, diff:

    ~~ line 142 before this task
     ## Notes in the vault

    -The Obsidian vault mirrors the orders as notes, for the human. Read an order through
    -`lean-herdr report`, never out of a note. Do not open a note named `* Erledigt.md`, and do
    -not follow a link or an embed to one, unless the human explicitly asks for it.
    +The todo in the Obsidian vault is a board for the human, and lean-herdr moves its cards. Leave
    +the todo alone. Read an order through `lean-herdr report`, never out of a note. Do not open a
    +note named `* Erledigt.md`, and do not follow a link or an embed to one, unless the human
    +explicitly asks for it.

     ## Language

The same replacement, word for word, under `## Notes in the vault` in these four files:
`lean_herdr/templates/roles/plan-reviewer.md`, `lean_herdr/templates/roles/plan-writer.md`,
`lean_herdr/templates/roles/reviewer.md` and `.lean-ctx/lean-herdr/roles/lite.md`. The last one is this
repository's own role: it has no template and no lock entry.

### Step 3 — the orchestrator's grants

`lean_herdr/templates/claude/orchestrator.json`, diff:

    ~~ line 8 before this task
           "Bash(lean-herdr plan check:*)",
           "Bash(lean-herdr overview:*)",
    +      "Bash(lean-herdr board show:*)",
    +      "Bash(lean-herdr board move:*)",
    +      "Bash(lean-herdr board add:*)",
           "Bash(herdr worktree list:*)",
           "Bash(herdr workspace report-metadata:*)",

`lean_herdr/templates/opencode.jsonc`, diff:

    ~~ line 64 before this task
             {"action": "shell", "resource": "lean-herdr plan check *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr overview *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board show *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board move *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board add *", "effect": "allow"},
             // Of herdr only what the teardown and the escalation need: no `herdr agent`,
             // no `herdr pane` -- a keystroke into a worker's pane would answer its dialog.

### Step 4 — copies and lock

Create `.lean-ctx/lean-herdr/.tmp-refresh.py` with exactly this content (git ignores it; overwrite one
that exists):

    import sys
    from pathlib import Path

    from lean_herdr.workspace.templating import (
        LAYOUT,
        digest,
        read_lock,
        render,
        resolve_values,
        write_lock,
    )

    root = Path.cwd()
    lock = read_lock(root)
    for name in sys.argv[1:]:
        body = render(name, resolve_values(lock["values"]))
        (root / LAYOUT[name]).write_bytes(body)
        lock["files"][LAYOUT[name]] = digest(body)
        print("refreshed", LAYOUT[name])
    write_lock(root, values=lock["values"], files=lock["files"])

Run in this worktree's root:

    uv run python .lean-ctx/lean-herdr/.tmp-refresh.py roles/orchestrator.md roles/builder.md roles/reviewer.md roles/plan-writer.md roles/plan-reviewer.md claude/orchestrator.json opencode.jsonc

Expected: seven lines `refreshed …`. In `templates.lock.json` only the lines of these seven files change,
and `git diff` shows in each copy the same change as in its template.

### Step 5 — README

`README.md`: replace everything from the heading `## The notes in the vault` up to, not including, the
heading `## Keeping the model current` by this text, written without the four spaces in front:

    ## The board in the vault

    On a machine that names a vault (see [Configuration](#configuration)) the tasks of a todo note are
    the cards of a kanban board, and lean-herdr moves them along with the plan runs. A card is a task on
    the top level of the note with an id. The vault's `config.toml` names the notes, one table per
    repository, by the name of its directory:

        # <vault>/.lean-ctx/lean-herdr/config.toml
        [board.<repo>]
        todo = "Project/Todo.md"            # the board
        archive = "Project/Archive.md"      # read for its ids alone
        solo = "Project/Single orders.md"   # written whole by lean-herdr

    All three keys are required, and all three paths lie in the vault. A repository without a table has
    no board, and that is no error. A run names its tasks in the frontmatter of its spec, as `main`
    carries it: `tasks: [b-12, e-5]`. When it names none, or one the todo does not have, the answers about
    that run say so (`no_tasks`, `unknown_task`): a write to one of its orders, `plan next` and `dispatch
    close`.

    | Column | Mark | Asks for | Moved by |
    |---|---|---|---|
    | `open` | `[ ]` | nothing | you |
    | `ready` | `[>]` | a done-when line below the task, every `dependsOn` done | you |
    | `working` | `[/]` | nothing | lean-herdr, or you without a run |
    | `prepush` | `[p]` | `plan next` answers `merge` | lean-herdr |
    | `acceptance` | `[a]` | `main` carries the plan, `origin/main` does not | lean-herdr |
    | `done` | `[x]` | `origin/main` carries the plan; without a run nothing | lean-herdr, or you without a run |
    | `dropped` | `[-]` | a line with the reason below the task | you |

    `lean_herdr/templates/notes/de.toml` holds the German words of all this: the titles of the columns,
    which `board move` takes as well (`[columns]`), and how the done-when line and the line with the
    reason start (`[todo]`).

    `origin/main` is read as this machine knows it, without the network. Your push is the acceptance: the
    next pass moves the card to `done` and dates it. In a repository without an `origin/main` you move it
    yourself.

    A pass runs after each write into the order log, with `plan next`, `dispatch close` and `workspace
    up`, and when a wait ends with `agent_gone`. A card you moved stays if its column asks for nothing
    more. Otherwise it comes back, and a line below it says what is missing. Below a task lean-herdr keeps
    at most four lines of its own: the run, a question, a trouble and that reason. Every other line is
    yours, and so are tasks without an id, subtasks and `ent-` tasks. It also sets the tag `#lh`, which
    the board filters on.

        lean-herdr board sync                               # one pass by hand
        lean-herdr board show <id>                          # column, run and history
        lean-herdr board move <id> <column> --reason "…"    # refused when something is missing
        lean-herdr board add --section "<heading>" --title "…" --done-when "…" [--prefix <letters>]

    An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
    archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
    next number that is free everywhere. A section without tasks, or with mixed letters, needs `--prefix`. It
    refuses while one of those notes cannot be read (`ids_unreadable`). A pass warns of an id that is used
    twice (`duplicate_id`) and says so below the task. Until you give one of the two another id, nobody moves
    that task; lean-herdr never changes an id itself.

    Orders without a plan stand in the note `solo`, all open ones and the last 20 finished. A failed one
    stands in `dropped` like a canceled one, with the reason below it. That note comes whole from the log,
    so a change by hand is overwritten.

    The board never holds up an order: whatever goes wrong becomes an entry in `warnings`, and the answer
    stays what it was. A question and a failure also show a notice in Obsidian, if it answers within two
    seconds. What the board remembers, `board.json` and `board-history.jsonl`, lies beside the order log
    under `lean-herdr/<repo>/` in lean-ctx's data directory.

    In Obsidian the plugin "Tasks Kanban" shows the board, on top of the Tasks plugin. Add `>`, `p` and
    `a` as custom statuses there, and filter the board on the two notes and on `tag includes #lh`.

And under `## Configuration`:

    -    # <vault>/.lean-ctx/lean-herdr/config.toml -- nothing but role tables
    +    # <vault>/.lean-ctx/lean-herdr/config.toml -- role tables, and the boards

    -A role takes `kind`, `model`, `profile` and `shares_reviewed_model` from there; any other key is
    -`config_error`. So is a vault that is named but whose file is missing or broken, and
    +`[board.<repo>]` is described under [The board in the vault](#the-board-in-the-vault). A role takes
    +`kind`, `model`, `profile` and `shares_reviewed_model` from there; any other key is
    +`config_error`. So is a vault that is named but whose file is missing or broken, and

Run: `uv run pytest -q tests/test_roles.py tests/test_worker_permissions.py tests/test_templates.py tests/test_config_files.py tests/test_orchestrator_role.py tests/test_lite_role.py tests/test_role_prohibitions.py` —
Expected: PASS.

@call verify(.lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/lite.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/orchestrator.md lean_herdr/templates/roles/plan-reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/reviewer.md opencode.jsonc tests/test_roles.py tests/test_worker_permissions.py)
@call gate(tests/test_roles.py tests/test_worker_permissions.py)
4. Run: `uv run ruff format --check` — Expected: clean.
5. Run: `uv run ty check` — Expected: `All checks passed!`
6. Stage the paths of the commit below, then run `uv run pytest -q tests/test_language.py` — Expected:
   PASS. It reads only files git knows, so a new file counts only once it is staged.
7. Run: `uv run python .lean-ctx/lean-herdr/.tmp-loc.py` (from the constraints; create it if it is not
   there) — Expected: no number above 800.
@call commit(".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/lite.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/orchestrator.md lean_herdr/templates/roles/plan-reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/reviewer.md opencode.jsonc tests/test_roles.py tests/test_worker_permissions.py", "docs(roles): hand the board to the human, drop the mirror")
@phase-end

@phase "acceptance"
## Acceptance (human, after the merge)

1. Install the new version, then add `[board.lean-herdr]` with `todo`, `archive` and `solo` to the vault's
   `config.toml`. In the other order the installed version answers `config_error` to every dispatch.
2. In Obsidian: the plugin "Tasks Kanban", the statuses `>`, `p` and `a`, a board filtered on the two notes
   and on `tag includes #lh`.
3. Points 1 to 6 of the spec's section 11 on the real vault. `task-board` itself will be merged by then:
   its cards stay in the column they are found in, so watch the next run.
4. Look at the warnings of the first `board sync`: `duplicate_id` names ids to be settled by you, and
   `ids_unreadable` a note that is missing.
5. Change the rules on state, ticking off, changing and new tasks in the todo (section 9).
@phase-end
