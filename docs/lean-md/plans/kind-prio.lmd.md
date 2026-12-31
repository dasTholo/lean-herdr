@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# Type and priority per task, blockers on the card — lean-herdr plan

Spec: `docs/specs/2026-12-31-art-prioritaet-design.md`

## Goal

lean-herdr knows the type, the priority and the areas of every card and names one order of what comes
next (`board list --ranked`). A card that waits for others says on the board for which ones and in which
column they stand, and a dependency that no note of the vault has is no longer taken for done. A card on
"Done" with a doubled id blocks nothing. A git that fails while a plan is approved or checked is told as
`git_failed` with git's own words, never as a missing file or an unchanged plan.

## Architecture

- Task 1 (`c-6`): `board/config.py` reads `type_tag`, `types` and `area_tag`; the new
  `board/ranking.py` reads a card's traits; `board/todo.py` keeps those tags out of the titles.
- Task 2 (`c-6`): `board/ranking.py` ranks, `board/listing.py` prints and filters, `board/board.py`
  carries the options of `board list` and `board add`. The orchestrator's role prompt names `--ranked`.
- Task 3 (`c-12`, `c-7`): the new `board/blockers.py` holds the words on the card. `columns.waiting`
  stays the one function that says what is open; `settle` moves all cards first and then writes.
- Task 4 (`e-9`): `plan/plan.py` gets `object_at` and `read_at`, which tell "not there" from "git
  failed"; `plan/adopt.py`, `plan/target.py` and `plan/plancmd.py` ask them.

The code below was built and tested as a whole on the commit this branch starts from, each task on the
state the task before left. New files stand here complete, changes to existing files as diffs.

This run changes protected paths (`lean_herdr/templates/**`, `.lean-ctx/**`, `lean_herdr/plan/land.py`,
`release.py` and `target.py`): `plan land` asks for the human's approval before it lands it.

@phase "constraints"
## Global Constraints

Safety, for every implementer and every reviewer:

- The target branch is `dev`. `main` is not touched. Nobody pushes, nobody merges, nobody uses `--force`.
- Nobody runs `lean-herdr workspace up` by hand.
- Nobody but lean-herdr itself writes into the Obsidian vault; workers do not open it. The tests write
  to a vault in a temporary directory only. Do not run `lean-herdr board …` to try something out: it
  works on the real todo.
- Never run `lean-herdr workspace init` inside a worktree: it writes into the main checkout (card
  `e-15`). After a change of a template call `workspace_init(root=<worktree>, update=True)` from a
  scratch script; task 2 shows it. If a command changes the main checkout anyway, report it before you
  revert anything there.
- A test gate of the project Noo-Kugel can block test runs on this machine for up to an hour. Waiting
  for it is not being stuck: write a progress note that names the gate and repeat it every 10 minutes.
  Nobody bypasses the gate.

From the spec:

- Not part of this plan: picking cards and working through them (`b-14`), defining or checking areas
  (`c-13`), the form (`c-8`).
- lean-herdr changes neither type, priority nor area on a card that is there.
- A card without a type is no warning.
- The German words on the card stand in `lean_herdr/templates/notes/de.toml` and nowhere else.
  Everything else is English.
- No file under `lean_herdr/` goes above 800 production lines, 600 is the target (blank, comment and
  docstring lines do not count). The largest file this plan touches is `plan/land.py` with 522, which
  gains none; the largest under `board/` ends at 376. Nobody has to measure again unless the code
  differs from the one below.
- Every point has a test that fails without the change, documentation excepted.

How to work:

- Take the code over exactly, all of it; do not retype it from memory. This script copies the blocks of
  one step out of this file. Save it as `take_over.py` in a directory outside the repository and call it
  in the root of your worktree: `python3 <dir>/take_over.py docs/lean-md/plans/kind-prio.lmd.md <task> <step>`.

      import re, subprocess, sys
      from pathlib import Path

      plan, task, step = sys.argv[1:]
      text = Path(plan).read_text(encoding="utf-8")
      body = text.split(f'\n@phase "task-{task}"\n')[1].split("\n@phase-end")[0]
      body = re.split(r"(?m)^### Step \d.*\n", body)[int(step)]
      for name, block in re.findall(r"(?m)^New file `(.+)`:\n\n((?:    .*\n|\n)+)", body):
          lines = [line[4:] for line in block.rstrip("\n").split("\n")]
          Path(name).write_text("\n".join(lines) + "\n", encoding="utf-8")
          print("wrote", name)
      for diff in re.findall(r"(?ms)^```diff\n(.*?)^```$", body):
          subprocess.run(["git", "apply", "-"], input=diff, text=True, check=True)
          print("changed", diff.split("\n")[1][6:])

- By hand: a new file stands here indented by four spaces, take these four off every line. In a diff the
  lines around a change are the anchor, the line numbers are only a hint.
- If a block does not fit or a test contradicts it, do not work around it: fix an obvious slip and name
  it in your report, otherwise `lean-herdr report ask`.
- Do not touch `.lean-ctx/lean-md/` or `.lean-ctx/lean-herdr/briefs/`, and never edit
  `.lean-ctx/lean-herdr/roles/` or `templates.lock.json` by hand.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "README.md lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py lean_herdr/templates/config.toml tests/test_ranking.py")
## Task 1: read type, priority and area (spec section 2)

**Interfaces — Produces:** `BoardPaths.type_tag`, `.types`, `.area_tag` and `.read_tags`;
`Todo(text, read_tags=())`, `Todo.tag_names(card, prefix)`, `Card.priorities`; in the new
`board/ranking.py` `NORMAL`, `PRIORITIES`, `Traits(type, priority, areas)` and
`read_traits(todo, paths) -> (traits by id, warnings)`.

Decisions that are easy to undo by accident:

- `board list` alone tells the four warnings, not every pass: a pass runs after every order.
- `[priority:: normal]` is `unknown_priority`: the Tasks plugin has no such value, a card without the
  field is what it calls normal.
- Two tags overlap when they are the same or one lies below the other, and the case does not count:
  Obsidian ignores it. All three tags that are read are checked against each other and against `#lh`.
- One pattern (`_below`) finds a tag and skips a code span. The branch tag goes through it, too.
- `Todo` leaves the tags out of a title only where `read_tags` is given: `board list` and `board show`.
  A pass writes the line, not the title.
- `lean_herdr/templates/config.toml` changes in comments alone, and this repository's own
  `.lean-ctx/lean-herdr/config.toml` is the operator's. There is nothing to copy in this task.

### Step 1 — tests

New file `tests/test_ranking.py`:

    """Type, priority and areas of a card: what is read, what is told, and which one comes next."""

    import pytest

    from lean_herdr.board.config import TYPES, board_paths
    from lean_herdr.board.ranking import NORMAL, Traits, read_traits
    from lean_herdr.board.todo import Todo
    from lean_herdr.settings import SettingsError
    from tests.doubles import write_vault
    from tests.test_board_config import TABLE
    from tests.test_board_list import lean, say  # noqa: F401 -- fixtures


    def read(monkeypatch, tmp_path, line, table=TABLE):
        """The traits and the warnings of one card."""
        write_vault(monkeypatch, tmp_path, table)
        paths = board_paths("repo")
        assert paths is not None
        found, warnings = read_traits(Todo(f"- [ ] {line}\n", paths.read_tags), paths)
        return found["c-6"], warnings


    @pytest.mark.parametrize(
        ("line", "traits"),
        [
            ("t  [id:: c-6]", Traits(None, NORMAL, ())),
            ("t #typ/bug #lh  [id:: c-6]  [priority:: high]", Traits("bug", "high", ())),
            ("t [id:: c-6] [priority:: lowest] #typ/docs", Traits("docs", "lowest", ())),
            ("#teil/b t #teil/a/x #teil/b  [id:: c-6]", Traits(None, NORMAL, ("b", "a/x"))),
            ("see `#typ/bug #teil/a` x#typ/bug #typo/bug #typ  [id:: c-6]", Traits(None, NORMAL, ())),
            ("on `[priority:: high]` and [priority:: low] too  [id:: c-6]", Traits(None, NORMAL, ())),
        ],
    )
    def test_a_card_names_its_traits_on_its_own_line(monkeypatch, tmp_path, line, traits):
        assert read(monkeypatch, tmp_path, line) == (traits, [])


    @pytest.mark.parametrize(
        ("line", "warning"),
        [
            ("t #typ/foo  [id:: c-6]", "unknown_type: c-6: #typ/foo"),
            ("t #typ/bug #typ/docs  [id:: c-6]", "ambiguous_type: c-6: bug, docs"),
            ("t  [id:: c-6]  [priority:: urgent]", "unknown_priority: c-6: urgent"),
            ("t  [id:: c-6]  [priority:: normal]", "unknown_priority: c-6: normal"),
            (
                "t  [priority:: low]  [id:: c-6]  [priority:: high]",
                "ambiguous_priority: c-6: low, high",
            ),
        ],
    )
    def test_what_cannot_be_told_is_a_warning_and_counts_for_nothing(
        monkeypatch, tmp_path, line, warning
    ):
        assert read(monkeypatch, tmp_path, line) == (Traits(None, NORMAL, ()), [warning])


    def test_the_table_names_the_tags_and_the_types(monkeypatch, tmp_path):
        table = f'{TABLE}type_tag = "#is"\ntypes = ["idea"]\narea_tag = "#in/part"\n'
        line = "t #is/idea #in/part/ui #typ/bug  [id:: c-6]"
        assert read(monkeypatch, tmp_path, line, table) == (Traits("idea", NORMAL, ("ui",)), [])
        paths = board_paths("repo")
        assert paths is not None and paths.types == ("idea",) != TYPES


    @pytest.mark.parametrize(
        ("text", "named"),
        [
            ("types = []", "types: []"),
            ('types = ["bug", "bug"]', "types: ['bug', 'bug']"),
            ('types = ["bug", 1]', "types: ['bug', 1]"),
            ('types = ["a/b"]', "types: ['a/b']"),
            ('types = "bug"', "types: 'bug'"),
            ('type_tag = "typ"', "type_tag: 'typ' is no tag"),
            ("area_tag = 5", "area_tag: 5 is no tag"),
            ('area_tag = "#lh/x"', "area_tag: '#lh/x' is no tag, or one of #lh"),
            ('type_tag = "#teil"', "area_tag: '#teil' and type_tag '#teil' overlap"),
            ('area_tag = "#Typ/part"', "area_tag: '#Typ/part' and type_tag '#typ' overlap"),
            ('type_tag = "#branch/is"', "type_tag: '#branch/is' and branch_tag '#branch' overlap"),
        ],
    )
    def test_a_wrong_key_is_an_error_of_the_settings(monkeypatch, tmp_path, text, named):
        write_vault(monkeypatch, tmp_path, f"{TABLE}{text}\n")
        with pytest.raises(SettingsError) as caught:
            board_paths("repo")
        assert f"board.repo.{named}" in str(caught.value)


    def test_no_answer_carries_a_tag_that_is_read_in_a_title(lean, say):  # noqa: F811
        line = "Fix #typ/foo `#typ/bug` now #teil/ui #own #branch/dev #lh  [id:: a-1]"
        (lean / "Todo.md").write_text(f"- [ ] {line}\n", encoding="utf-8")
        (lean / "Archive.md").write_text("- [x] Old #typ/bug #lh  [id:: a-9]\n", encoding="utf-8")
        answer = say("--archive")
        assert answer["tasks"][0]["title"] == "Fix `#typ/bug` now #own"
        assert answer["archived"][0]["title"] == "Old"
        assert answer["warnings"] == ["unknown_type: a-1: #typ/foo"]

Run: `uv run pytest -q tests/test_ranking.py` — Expected: FAIL (`ModuleNotFoundError:
lean_herdr.board.ranking`).

### Step 2 — implementation

`README.md`:

```diff
--- a/README.md
+++ b/README.md
@@ -475,9 +475,14 @@ repository, by the name of its directory:
     solo = "Project/Single orders.md"   # written whole by lean-herdr
     tag = "#lh/<name>"                  # optional; without it `#lh`
     branch_tag = "#branch"              # optional; see The work branch
+    type_tag = "#typ"                   # optional; `#typ/bug` on a card is its type
+    types = ["bug", "feature", "deps", "docs", "chore", "research"]    # optional
+    area_tag = "#teil"                  # optional; `#teil/<name>` is an area
 
 The three paths are required, and all of them lie in the vault. `tag` is `#lh` or exactly one level
-below it, `#lh/<name>`: letters, digits, `-` and `_`, and not digits alone. Create the archive note before you
+below it, `#lh/<name>`: letters, digits, `-` and `_`, and not digits alone. The optional keys stand here
+with their defaults. `types` are the types a card may have, and their order ranks the cards. No two of the
+four tags may be the same or lie one below the other. Create the archive note before you
 enter the table; it may be empty. While it is missing, every pass warns (`ids_unreadable`) and `board
 add` refuses. A repository without a table has
 no board, and that is no error. A run names its tasks in the frontmatter of its spec:
@@ -494,6 +499,15 @@ tags and a block link may follow it. A task line that names an id with other tex
 The answers of a pass warn of both, and `board show` and `board move` refuse such a task. An id in
 backticks or double quotes is only quoted and counts for neither; single quotes do not quote.
 
+A card may name one type (`#typ/bug`), any number of areas (`#teil/<name>`) and a priority, the field
+`[priority:: …]` of the Tasks plugin: `highest`, `high`, `medium`, `low` or `lowest`. Without the field it
+is `normal`, between `medium` and `low`. All of them stand on the task's own line, and a code span only
+quotes. A card without a type is fine. `board list` warns of a type that is not in `types`
+(`unknown_type`), of another priority (`unknown_priority`) and of more than one (`ambiguous_type`,
+`ambiguous_priority`); such a card counts as one without a type, or as `normal`. Areas are only read.
+lean-herdr changes none of this on a card that is there, and the titles in its answers leave these tags
+out, the branch tag too.
+
 | Column | Mark | Asks for | Moved by |
 |---|---|---|---|
 | `open` | `[ ]` | nothing | you |
```

`lean_herdr/board/board.py`:

```diff
--- a/lean_herdr/board/board.py
+++ b/lean_herdr/board/board.py
@@ -333,7 +333,7 @@ def show_card(task_id: str, *, root: Path, runner: Any = subprocess.run) -> dict
     if paths is None:
         return {"ok": False, "error": NO_BOARD}
     try:
-        todo = Todo(paths.todo.read_text(encoding="utf-8"))
+        todo = Todo(paths.todo.read_text(encoding="utf-8"), paths.read_tags)
     except OSError as exc:
         return {"ok": False, "error": f"todo_unreadable: {exc}"}
     card = todo.cards.get(task_id)
```

`lean_herdr/board/config.py`:

```diff
--- a/lean_herdr/board/config.py
+++ b/lean_herdr/board/config.py
@@ -4,6 +4,7 @@ from __future__ import annotations
 
 import re
 from dataclasses import dataclass
+from itertools import combinations
 from pathlib import Path
 from typing import Any
 
@@ -11,7 +12,8 @@ from lean_herdr.board.todo import TAG
 from lean_herdr.board.vaultfs import VaultError, inside
 from lean_herdr.settings import SettingsError, vault_dir, vault_tables
 
-BRANCH_TAG = "#branch"
+BRANCH_TAG, TYPE_TAG, AREA_TAG = "#branch", "#typ", "#teil"
+TYPES = ("bug", "feature", "deps", "docs", "chore", "research")
 
 
 @dataclass(frozen=True)
@@ -24,15 +26,28 @@ class BoardPaths:
     tag: str = TAG
     #: `<branch_tag>/<branch>` on a card names the branch its run is merged into.
     branch_tag: str = BRANCH_TAG
+    #: `<type_tag>/<type>` names what a card is, one of `types`; their order ranks the cards.
+    type_tag: str = TYPE_TAG
+    types: tuple[str, ...] = TYPES
+    #: `<area_tag>/<area>` names a part of the project a card touches.
+    area_tag: str = AREA_TAG
+
+    @property
+    def read_tags(self) -> tuple[str, ...]:
+        """The tags that are read off a card and stand in no title."""
+        return self.branch_tag, self.type_tag, self.area_tag
 
 
 #: The keys every table needs, and those that may stand beside them.
 KEYS = ("todo", "archive", "solo")
-EXTRA = ("tag", "branch_tag")
+EXTRA = ("tag", "branch_tag", "type_tag", "types", "area_tag")
+#: The tags a name stands below, and what they are without a key.
+_READ_TAGS = {"branch_tag": BRANCH_TAG, "type_tag": TYPE_TAG, "area_tag": AREA_TAG}
 #: One level below `#lh` at most: `tag includes #lh` finds every project, `#lh/<name>` one. Digits
 #: alone are no tag to Obsidian.
 _TAG = re.compile(rf"{TAG}(?:/(?=.*[^\d])[\w-]+)?")
-_BRANCH_TAG = re.compile(r"#(?=[^/]*[^\d/])[\w-]+(?:/[\w-]+)*")
+_READ_TAG = re.compile(r"#(?=[^/]*[^\d/])[\w-]+(?:/[\w-]+)*")
+_TYPE = re.compile(r"[\w-]+")
 
 
 def _boards() -> tuple[Path, Path, dict[str, Any]] | None:
@@ -47,6 +62,34 @@ def _boards() -> tuple[Path, Path, dict[str, Any]] | None:
     return vault, path, boards
 
 
+def _nested(one: str, other: str) -> bool:
+    """Whether two tags are the same or one lies below the other. Obsidian ignores their case."""
+    a, b = f"{one}/".casefold(), f"{other}/".casefold()
+    return a.startswith(b) or b.startswith(a)
+
+
+def _read_tags(where: str, table: dict[str, Any]) -> dict[str, str]:
+    """`branch_tag`, `type_tag` and `area_tag`: a card's tag must never count as two of them."""
+    tags = {key: table.get(key, default) for key, default in _READ_TAGS.items()}
+    for key, tag in tags.items():
+        if not isinstance(tag, str) or not _READ_TAG.fullmatch(tag) or _nested(tag, TAG):
+            raise SettingsError(f"{where}.{key}: {tag!r} is no tag, or one of {TAG}")
+    for (key, tag), (other, second) in combinations(tags.items(), 2):
+        if _nested(tag, second):
+            raise SettingsError(f"{where}.{other}: {second!r} and {key} {tag!r} overlap")
+    return tags
+
+
+def _types(where: str, table: dict[str, Any]) -> tuple[str, ...]:
+    types = table.get("types", list(TYPES))
+    named = isinstance(types, list) and all(
+        isinstance(t, str) and _TYPE.fullmatch(t) for t in types
+    )
+    if not named or not types or len(set(types)) != len(types):
+        raise SettingsError(f"{where}.types: {types!r} is no list of different names")
+    return tuple(types)
+
+
 def _paths(vault: Path, path: Path, repo: str, table: object) -> BoardPaths:
     if not isinstance(table, dict) or set(table) - set(EXTRA) != set(KEYS):
         raise SettingsError(f"{path}: board.{repo} needs exactly the keys {list(KEYS)}")
@@ -60,14 +103,11 @@ def _paths(vault: Path, path: Path, repo: str, table: object) -> BoardPaths:
     tag = table.get("tag", TAG)
     if not isinstance(tag, str) or not _TAG.fullmatch(tag):
         raise SettingsError(f"{path}: board.{repo}.tag: {tag!r} is neither {TAG} nor {TAG}/<name>")
-    branch_tag = table.get("branch_tag", BRANCH_TAG)
-    of_family = isinstance(branch_tag, str) and f"{branch_tag}/".startswith(f"{TAG}/")
-    if not isinstance(branch_tag, str) or not _BRANCH_TAG.fullmatch(branch_tag) or of_family:
-        raise SettingsError(
-            f"{path}: board.{repo}.branch_tag: {branch_tag!r} is no tag, or one of {TAG}"
-        )
+    where = f"{path}: board.{repo}"
+    tags, types = _read_tags(where, table), _types(where, table)
     found = {key: inside(vault, "", value.split("/")) for key, value in notes.items()}
-    return BoardPaths(**found, tag=tag, branch_tag=branch_tag)
+    notes_of = (found["todo"], found["archive"], found["solo"])
+    return BoardPaths(*notes_of, tag=tag, types=types, **tags)
 
 
 def board_paths(repo: str) -> BoardPaths | None:
```

`lean_herdr/board/listing.py`:

```diff
--- a/lean_herdr/board/listing.py
+++ b/lean_herdr/board/listing.py
@@ -13,8 +13,9 @@ from typing import Any
 
 from lean_herdr.board.board import NO_BOARD, Pass, all_warnings, look, no_column, run_json, told
 from lean_herdr.board.columns import COLUMNS, mark_of, title, waiting
-from lean_herdr.board.config import board_paths
+from lean_herdr.board.config import BoardPaths, board_paths
 from lean_herdr.board.overview import all_views
+from lean_herdr.board.ranking import read_traits
 from lean_herdr.board.todo import Todo, TodoError, ids_in, task_ids
 from lean_herdr.board.vaultfs import VaultError
 from lean_herdr.orders.orderlog import state_dir
@@ -23,10 +24,10 @@ from lean_herdr.orders.orderlog import state_dir
 Steps = Mapping[str, Sequence[str]]
 
 
-def _note(name: str, path: Path) -> Todo:
+def _note(name: str, path: Path, paths: BoardPaths) -> Todo:
     """A note of the board. The error names no text of it: a decoding error would quote some."""
     try:
-        return Todo(path.read_text(encoding="utf-8"))
+        return Todo(path.read_text(encoding="utf-8"), paths.read_tags)
     except (OSError, UnicodeError) as exc:
         raise VaultError(f"{name}_unreadable: {type(exc).__name__}") from exc
 
@@ -128,7 +129,7 @@ def list_tasks(
     paths = board_paths(root.name)
     if paths is None:
         return {"ok": False, "error": NO_BOARD}
-    todo = _note("todo", paths.todo)
+    todo = _note("todo", paths.todo, paths)
     mark = None if column is None else mark_of(column)
     if column is not None and mark is None:
         return {"ok": False, "error": no_column(column)}
@@ -136,10 +137,11 @@ def list_tasks(
         cards = list(todo.cards.values()) if section is None else todo.inside(section)
     except TodoError as exc:
         return {"ok": False, "error": str(exc)}
-    archived = _note("archive", paths.archive).cards.values() if archive else ()
+    archived = _note("archive", paths.archive, paths).cards.values() if archive else ()
 
     state = look(paths, all_views(orders_dir=state_dir(root)), root=root, runner=runner)
     state.todo, state.doubled = todo, state.ids.doubled(todo)
+    unclear = read_traits(todo, paths)[1]
     waits = _waits(todo)
     blocks = _blocks(waits)
     counts = dict.fromkeys(map(title, COLUMNS.values()), 0)
@@ -169,5 +171,5 @@ def list_tasks(
             {"id": card.id, "title": card.title, "done": card.completion} for card in archived
         ]
     cycles = [f"dependency_cycle: {' -> '.join(way)}" for way in _cycles(waits, blocks)]
-    warnings = told([*cycles, *all_warnings(state, None), *_unknown(state)])
+    warnings = told([*cycles, *all_warnings(state, None), *_unknown(state), *unclear])
     return {**answer, **({"warnings": warnings} if warnings else {})}
```

New file `lean_herdr/board/ranking.py`:

    """Type, priority and areas of a card, as its own line names them.

    Pure and read-only: no card's type, priority or area is ever changed here.
    """

    from __future__ import annotations

    from dataclasses import dataclass

    from lean_herdr.board.config import BoardPaths
    from lean_herdr.board.todo import Todo

    #: What a card without a priority field has. The Tasks plugin has no word for it in a field.
    NORMAL = "normal"
    #: The Tasks plugin's priorities, the highest first.
    PRIORITIES = ("highest", "high", "medium", NORMAL, "low", "lowest")


    @dataclass(frozen=True)
    class Traits:
        #: None: the card names no type, or none that can be told.
        type: str | None
        priority: str
        areas: tuple[str, ...]


    def read_traits(todo: Todo, paths: BoardPaths) -> tuple[dict[str, Traits], list[str]]:
        """The traits of every card by its id, and what is wrong with them. No type is no mistake."""
        found: dict[str, Traits] = {}
        warnings: list[str] = []
        for card in todo.cards.values():
            kinds = todo.tag_names(card, paths.type_tag)
            kind = kinds[0] if len(kinds) == 1 else None
            if len(kinds) > 1:
                warnings.append(f"ambiguous_type: {card.id}: {', '.join(kinds)}")
            elif kind is not None and kind not in paths.types:
                warnings.append(f"unknown_type: {card.id}: {paths.type_tag}/{kind}")
                kind = None
            priority = card.priorities[0] if len(card.priorities) == 1 else NORMAL
            if len(card.priorities) > 1:
                warnings.append(f"ambiguous_priority: {card.id}: {', '.join(card.priorities)}")
            elif card.priorities and (priority == NORMAL or priority not in PRIORITIES):
                warnings.append(f"unknown_priority: {card.id}: {priority}")
                priority = NORMAL
            found[card.id] = Traits(kind, priority, todo.tag_names(card, paths.area_tag))
        return found, warnings

`lean_herdr/board/todo.py`:

```diff
--- a/lean_herdr/board/todo.py
+++ b/lean_herdr/board/todo.py
@@ -10,6 +10,7 @@ import re
 from collections import Counter
 from collections.abc import Iterable, Iterator, Mapping, Sequence
 from dataclasses import dataclass
+from functools import cache
 
 from lean_herdr.board.texts import texts
 
@@ -27,6 +28,7 @@ _ID = re.compile(r"\[id:: *([A-Za-z0-9-]+) *\]")
 _DEPENDS = re.compile(r"\[dependsOn:: *([^\]]*)\]")
 #: A date and nothing else: an archive gives no other text away.
 _COMPLETION = re.compile(r"\[completion:: *(\d{4}-\d{2}-\d{2}) *\]")
+_PRIORITY = re.compile(r"\[priority:: *([^\[\]]*?) *\]")
 #: One `[name:: value]`; the value may hold a wiki link.
 _ONE_FIELD = r"\[[A-Za-z][\w-]*:: *(?:[^\[\]]|\[\[[^\[\]]*\]\])*\]"
 _FIELD = re.compile(rf"\s*{_ONE_FIELD},?")
@@ -64,6 +66,8 @@ class Card:
     by_hand: bool
     #: The day it was done, if the line says so.
     completion: str | None
+    #: The value of every priority field of the line, as it stands there.
+    priorities: tuple[str, ...]
     #: The task's own line, and the first line behind everything indented below it.
     start: int
     end: int
@@ -86,9 +90,13 @@ class _Section:
 
 
 class Todo:
-    """The lines of one note. `cards` is current after every change."""
+    """The lines of one note. `cards` is current after every change.
 
-    def __init__(self, text: str) -> None:
+    `read_tags`: a title leaves out the tags below these, `<tag>/<name>`.
+    """
+
+    def __init__(self, text: str, read_tags: Sequence[str] = ()) -> None:
+        self._read_tags = tuple(read_tags)
         # Each line keeps its own end: a note may mix them.
         parts = _LINE_END.split(text)
         self._lines = parts[::2]
@@ -145,7 +153,7 @@ class Todo:
         return Card(
             id=task_id,
             mark=mark,
-            title=" ".join(untagged(body[:at] + _FIELD.sub("", body[at:])).split()),
+            title=self._title(body[:at] + _FIELD.sub("", body[at:])),
             depends=tuple(filter(None, re.split(r"[,\s]+", depends[1]))) if depends else (),
             done_when=self._behind(words["done_when"], start + 1, end),
             dropped=self._behind(words["dropped"], start + 1, end),
@@ -154,10 +162,16 @@ class Todo:
                 for line in self._lines[start + 1 : end]
             ),
             completion=completion[1] if completion else None,
+            priorities=tuple(_PRIORITY.findall(body, at)),
             start=start,
             end=end,
         )
 
+    def _title(self, text: str) -> str:
+        if self._read_tags:
+            text = _below(*self._read_tags).sub(lambda tag: tag[0] if tag[1] else "", text)
+        return " ".join(untagged(text).split())
+
     def _behind(self, prefix: str, start: int, end: int) -> str:
         """The text of the first line of a block that starts with `- <prefix>`."""
         lead = f"- {prefix}"
@@ -167,22 +181,16 @@ class Todo:
     # -- changes of one card -------------------------------------------------------
 
     def branch_tags(self, prefix: str) -> dict[str, tuple[str, ...]]:
-        """The branches each card's tags `<prefix>/<branch>` name. A code span only quotes."""
-        tag = re.compile(rf"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)|(?<!\S){re.escape(prefix)}/([\w/-]+)")
+        """The branches each card's tags `<prefix>/<branch>` name."""
         return {
-            task_id: tuple(
-                sorted(
-                    {
-                        name
-                        for card in twins
-                        for found in tag.finditer(self._lines[card.start])
-                        if found[2] and (name := found[2].strip("/"))
-                    }
-                )
-            )
+            task_id: tuple(sorted({n for card in twins for n in self.tag_names(card, prefix)}))
             for task_id, twins in self._twins.items()
         }
 
+    def tag_names(self, card: Card, prefix: str) -> tuple[str, ...]:
+        """What the tags `<prefix>/<name>` of a card name, each once, in the line's order."""
+        return tag_names(self._lines[card.start], prefix)
+
     def _line(self, task_id: str) -> str:
         return self._lines[self.cards[task_id].start]
 
@@ -355,6 +363,19 @@ def untagged(text: str) -> str:
     return _retagged(text, None)
 
 
+@cache
+def _below(*prefixes: str) -> re.Pattern[str]:
+    """A code span, which only quotes, or a tag `<prefix>/<name>` with the space before it."""
+    any_of = "|".join(map(re.escape, prefixes))
+    return re.compile(rf"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)|\s*(?<!\S)(?:{any_of})/([\w/-]+)")
+
+
+def tag_names(text: str, prefix: str) -> tuple[str, ...]:
+    """What the tags `<prefix>/<name>` in `text` name, each once. A code span only quotes."""
+    names = (found[2].strip("/") for found in _below(prefix).finditer(text) if found[2])
+    return tuple(dict.fromkeys(filter(None, names)))
+
+
 def _fields_at(body: str) -> int:
     """Where the task's own fields start: the run of fields, tags and a block link that ends
     the line. What has words or a backtick behind it is quoted text, not a field."""
```

`lean_herdr/templates/config.toml`:

```diff
--- a/lean_herdr/templates/config.toml
+++ b/lean_herdr/templates/config.toml
@@ -106,6 +106,15 @@
 # [workspace]
 # label = "{repo}"     # herdr workspace label; {repo} = directory name, optional
 
+# The board of a repository stands in the vault's config.toml alone, under
+# [board.<repo>] (README, The board in the vault): the notes todo, archive and solo,
+# and optional, with these defaults:
+#   tag = "#lh"
+#   branch_tag = "#branch"
+#   type_tag = "#typ"            # `#typ/bug` on a card is its type
+#   types = ["bug", "feature", "deps", "docs", "chore", "research"]   # in this order
+#   area_tag = "#teil"           # `#teil/<name>` on a card is an area
+
 # What `lean-herdr plan land` may do stands in the vault's config.toml alone, under
 # [land.<repo>] (README, Landing a plan). No agent pushes `main`, even where it is
 # the work branch: with push = true its landing then stops before the merge with
```

Run: `uv run pytest -q tests/test_ranking.py tests/test_board_config.py tests/test_board_list.py tests/test_board.py`
— Expected: PASS.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(README.md lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py lean_herdr/templates/config.toml tests/test_ranking.py)
@call gate(lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py tests/test_ranking.py)
@call commit("README.md lean_herdr/board/board.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py lean_herdr/templates/config.toml tests/test_ranking.py", "feat(board): read type, priority and areas of a card")
@phase-end

@phase "task-2"
@call route(implement, core, ".lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/board.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py lean_herdr/templates/roles/orchestrator.md tests/test_ranking.py tests/test_roles.py")
## Task 2: order and output (spec section 3)

**Interfaces — Consumes:** `Traits`, `read_traits`, `PRIORITIES`, `NORMAL`, `BoardPaths.types` of task 1.

**Interfaces — Produces:** in `board/ranking.py` `refusal(kind, priority, types) -> str | None`,
`Rank(priority, holds_up)`, `read_ranks(todo, traits, blocks_all)` and `order_key(rank, traits, types)`;
`list_tasks(..., kind=None, priority=None, ranked=False)` with the row fields `type`, `priority`,
`priority_effective` and `areas`; `add_card(..., *, kind=None, priority=None)`;
`Todo.add(..., priority=None)`. `Pass.paths` replaces `Pass.tag` and `Pass.branch_tag`.

Decisions that are easy to undo by accident:

- `priority_effective` and the number of waiting cards come from `blocks_all`, the whole chain. A done or
  dropped card in it hands nothing on itself, but the chain runs through a dropped one: what stands
  behind it still waits.
- Filters choose rows after everything is computed over the whole todo.
- `--ranked` sorts with a stable sort: equal cards keep the todo's order, so there is no fourth key.
- `--archive` goes with no other option at all, the old message named two of them.
- `board add` refuses before it looks for an id. A title that already names the same type gets no second
  tag, one that names another type is `ambiguous_type`.
- `--priority normal` writes no field.

### Step 1 — tests

`tests/test_ranking.py`:

```diff
--- a/tests/test_ranking.py
+++ b/tests/test_ranking.py
@@ -1,7 +1,10 @@
 """Type, priority and areas of a card: what is read, what is told, and which one comes next."""
 
+import json
+
 import pytest
 
+from lean_herdr.board import board as module
 from lean_herdr.board.config import TYPES, board_paths
 from lean_herdr.board.ranking import NORMAL, Traits, read_traits
 from lean_herdr.board.todo import Todo
@@ -93,3 +96,147 @@ def test_no_answer_carries_a_tag_that_is_read_in_a_title(lean, say):  # noqa: F8
     assert answer["tasks"][0]["title"] == "Fix `#typ/bug` now #own"
     assert answer["archived"][0]["title"] == "Old"
     assert answer["warnings"] == ["unknown_type: a-1: #typ/foo"]
+
+
+RANKED = """\
+- [ ] plain  [id:: a-1]
+- [ ] holds up #typ/docs  [id:: a-2]  [priority:: low]
+- [ ] in between  [id:: a-3]  [dependsOn:: a-2]
+- [ ] urgent #typ/bug  [id:: a-4]  [priority:: highest]  [dependsOn:: a-3]
+- [-] dropped  [id:: a-5]  [priority:: highest]  [dependsOn:: a-1]
+- [x] done  [id:: a-6]  [priority:: highest]  [dependsOn:: a-1]
+- [ ] a bug #typ/bug #teil/ui  [id:: a-7]
+- [ ] a feature #typ/feature  [id:: a-8]
+- [ ] holds up one  [id:: a-9]
+- [ ] waits #typ/research  [id:: a-10]  [priority:: lowest]  [dependsOn:: a-9]
+- [ ] behind the dropped one  [id:: b-1]  [priority:: high]  [dependsOn:: b-2]
+- [-] dropped too  [id:: b-2]  [dependsOn:: b-3]
+- [ ] last  [id:: b-3]  [priority:: lowest]
+"""
+
+
+@pytest.fixture
+def ranked(lean):  # noqa: F811
+    (lean / "Todo.md").write_text(RANKED, encoding="utf-8")
+    (lean / "Archive.md").write_text("", encoding="utf-8")
+
+
+def ids(answer):
+    return [task["id"] for task in answer["tasks"]]
+
+
+def test_a_priority_reaches_everything_the_card_waits_for(ranked, say):  # noqa: F811
+    tasks = {task["id"]: task for task in say()["tasks"]}
+    assert {i: task["priority_effective"] for i, task in tasks.items()} == {
+        "a-1": "normal",
+        "a-2": "highest",
+        "a-3": "highest",
+        "a-4": "highest",
+        "a-5": "highest",
+        "a-6": "highest",
+        "a-7": "normal",
+        "a-8": "normal",
+        "a-9": "normal",
+        "a-10": "lowest",
+        "b-1": "high",
+        "b-2": "high",
+        "b-3": "high",
+    }
+    said = [tasks["a-2"][key] for key in ("type", "priority", "areas")]
+    assert said == ["docs", "low", []] and tasks["a-7"]["areas"] == ["ui"]
+
+
+def test_ranked_sorts_by_priority_type_what_waits_and_the_todo(ranked, lean, say):  # noqa: F811
+    assert ids(say()) == [f"a-{n}" for n in range(1, 11)] + ["b-1", "b-2", "b-3"]
+    # The types of the first rank: bug, docs, then none -- there a-3 holds up one card.
+    first = ["a-4", "a-2", "a-3", "a-5", "a-6"]
+    # b-3 and b-2 both hold up b-1 alone: the dropped b-2 does not count for b-3.
+    second = ["b-2", "b-3", "b-1"]
+    # a-1 holds up a dropped card and a done one, so it stands behind a-9.
+    third = ["a-7", "a-8", "a-9", "a-1"]
+    assert ids(say("--ranked")) == [*first, *second, *third, "a-10"]
+    assert (lean / "Todo.md").read_text(encoding="utf-8") == RANKED
+
+
+def test_a_circle_hands_its_highest_priority_round_and_ends(lean, say):  # noqa: F811
+    lines = (
+        "- [ ] one  [id:: c-1]  [dependsOn:: c-2]  [priority:: high]\n"
+        "- [ ] two  [id:: c-2]  [dependsOn:: c-1]\n"
+    )
+    (lean / "Todo.md").write_text(lines, encoding="utf-8")
+    assert [task["priority_effective"] for task in say("--ranked")["tasks"]] == ["high", "high"]
+
+
+@pytest.mark.parametrize(
+    ("argv", "found"),
+    [
+        (("--type", "bug"), ["a-4", "a-7"]),
+        (("--priority", "normal"), ["a-1", "a-3", "a-7", "a-8", "a-9", "b-2"]),
+        (("--priority", "highest", "--column", "open", "--type", "bug"), ["a-4"]),
+        (("--priority", "low", "--ranked"), ["a-2"]),
+    ],
+)
+def test_the_filters_ask_for_the_cards_own_values(ranked, say, argv, found):  # noqa: F811
+    answer, whole = say(*argv), say()
+    assert ids(answer) == found and answer["counts"] == whole["counts"]
+    rows = {task["id"]: task for task in whole["tasks"]}
+    assert all(task == rows[task["id"]] for task in answer["tasks"]), "ranked over the whole todo"
+
+
+@pytest.mark.parametrize(
+    ("argv", "error"),
+    [
+        (("--type", "foo"), f"unknown_type: 'foo' is none of {', '.join(TYPES)}"),
+        (
+            ("--priority", "urgent"),
+            "unknown_priority: 'urgent' is none of highest, high, medium, normal, low, lowest",
+        ),
+        *(
+            (("--archive", *option), "usage_error: --archive takes no other option")
+            for option in (("--ranked",), ("--type", "bug"), ("--priority", "low"))
+        ),
+    ],
+)
+def test_a_wrong_option_is_named(ranked, say, argv, error):  # noqa: F811
+    assert say(*argv) == {"ok": False, "error": error}
+
+
+def add(capsys, title, *argv):
+    given = ["--section", "A Runtime", "--title", title, "--done-when", "it runs", "--prefix", "a"]
+    assert module.main(["add", *given, *argv]) == 0
+    return json.loads(capsys.readouterr().out)
+
+
+@pytest.mark.parametrize(
+    ("title", "argv", "line"),
+    [
+        (
+            "New",
+            ("--type", "bug", "--priority", "high"),
+            "New #typ/bug #lh  [id:: a-31]  [priority:: high]",
+        ),
+        ("New", ("--priority", "normal"), "New #lh  [id:: a-31]"),
+        ("New #typ/docs", ("--type", "docs"), "New #typ/docs #lh  [id:: a-31]"),
+    ],
+)
+def test_add_writes_tags_before_the_fields(lean, say, capsys, title, argv, line):  # noqa: F811
+    assert add(capsys, title, *argv)["id"] == "a-31"
+    assert f"- [ ] {line}\n" in (lean / "Todo.md").read_text(encoding="utf-8")
+    task = next(task for task in say()["tasks"] if task["id"] == "a-31")
+    assert task["title"] == "New"
+    assert task["priority"] == ("high" if "high" in argv else NORMAL)
+
+
+@pytest.mark.parametrize(
+    ("title", "argv", "error"),
+    [
+        ("New", ("--type", "foo"), "unknown_type: 'foo' is none of "),
+        ("New #typ/foo", (), "unknown_type: 'foo' is none of "),
+        ("New", ("--priority", "urgent"), "unknown_priority: 'urgent' is none of "),
+        ("New #typ/docs", ("--type", "bug"), "ambiguous_type: docs, bug"),
+    ],
+)
+def test_add_with_a_wrong_value_makes_no_card(lean, capsys, title, argv, error):  # noqa: F811
+    answer = add(capsys, title, *argv)
+    assert answer["ok"] is False and answer["error"].startswith(error)
+    assert "New" not in (lean / "Todo.md").read_text(encoding="utf-8")
```

`tests/test_roles.py`:

```diff
--- a/tests/test_roles.py
+++ b/tests/test_roles.py
@@ -255,6 +255,8 @@ def test_orchestrator_answers_about_tasks_from_board_list():
     for part in (
         "answer from this command and not from the todo: lean-herdr board list",
         "only when the human explicitly asks for finished tasks",
+        "Asked what comes next, answer from lean-herdr board list --ranked",
+        "Choosing and starting a task stays with the human.",
     ):
         assert part in text, part
 
```

Run: `uv run pytest -q tests/test_ranking.py tests/test_roles.py` — Expected: 20 failed: the new tests of
the ranking, the filters and `add`, and the one of the role prompt. The tests of task 1 pass.

### Step 2 — implementation

`README.md`:

```diff
--- a/README.md
+++ b/README.md
@@ -539,23 +539,32 @@ place, and several of them become one; every other tag is yours, and so is what
 archive note is never rewritten.
 
     lean-herdr board sync                               # one pass by hand
-    lean-herdr board list [--column <column>] [--section "<heading>"] [--archive]
+    lean-herdr board list [--column <column>] [--section "<heading>"] [--type <type>]
+                          [--priority <priority>] [--ranked]
+    lean-herdr board list --archive                     # the finished tasks as well
     lean-herdr board show <id>                          # column, run and history
     lean-herdr board move <id> <column> --reason "…"    # refused when something is missing
     lean-herdr board add --section "<heading>" --title "…" --done-when "…" [--prefix <letters>]
+                         [--type <type>] [--priority <priority>]
 
 `board list` changes nothing. `counts` has the number of tasks per column, `tasks` one entry per task in
 the order of the todo: its heading (`section`), its run, the dependencies that are not done (`waits_for`),
 the same with everything those wait for (`waits_for_all`), and every task that waits for this one
-(`blocks_all`). A run that cannot be read is `run_unknown: true` in place of `run`. `--column` and
-`--section` choose the entries; the counts and chains stay those of the whole todo. `--archive` adds
-`archived`, the id, title and date of the tasks in the archive note, and goes with neither of the two.
+(`blocks_all`). A run that cannot be read is `run_unknown: true` in place of `run`. `type`, `priority` and
+`areas` are the card's own; `priority_effective` is the highest priority among it and all open tasks in
+`blocks_all`, so what holds up an urgent task is urgent, too. `--column`, `--section`, `--type` and
+`--priority` (the task's own) choose the entries and go together; counts, chains and ranks stay those of
+the whole todo. `--ranked` puts first what comes next: by `priority_effective`, then by the order of
+`types`, a task without a type last, then by how many open tasks stand in `blocks_all`, then by the order
+of the todo. `--archive` adds `archived`, the id, title and date of the tasks in the archive note, and
+goes with no other option.
 Beside the warnings of a pass it tells of tasks that wait for each other (`dependency_cycle`, one shortest
 cycle per group) and of a dependency on an id no note of the vault has (`unknown_dependency`).
 
 An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
 archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
-next number that is free everywhere. A section without tasks, or with mixed letters, needs `--prefix`. It
+next number that is free everywhere. A section without tasks, or with mixed letters, needs `--prefix`.
+`--type` and `--priority` go onto the new card's line; an unknown value makes no card. It
 refuses while one of those notes cannot be read (`ids_unreadable`). A pass warns of an id that is used
 twice (`duplicate_id`) and says so below the task. Until you give one of the two another id, nobody moves
 that task; lean-herdr never changes an id itself.
```

`lean_herdr/board/board.py`:

```diff
--- a/lean_herdr/board/board.py
+++ b/lean_herdr/board/board.py
@@ -37,10 +37,11 @@ from lean_herdr.board.columns import (
 from lean_herdr.board.config import BoardPaths, board_paths
 from lean_herdr.board.ids import VaultIds, vault_ids
 from lean_herdr.board.overview import OrderView, all_views
+from lean_herdr.board.ranking import NORMAL, PRIORITIES, refusal
 from lean_herdr.board.runs import Runs, read_runs
 from lean_herdr.board.solo import write_solo
 from lean_herdr.board.texts import clean, texts
-from lean_herdr.board.todo import Todo, TodoError
+from lean_herdr.board.todo import Todo, TodoError, tag_names
 from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
 from lean_herdr.orders.orderlog import OrderLogError, state_dir
 from lean_herdr.plan.landcfg import land_settings
@@ -64,10 +65,9 @@ class Pass:
     ids: VaultIds
     runs: Runs
     today: str
-    #: The tag every card of this board carries.
-    tag: str
-    #: What a card's tag for its branch starts with, and the branch of a card without one.
-    branch_tag: str
+    #: The board's table: its tags and types.
+    paths: BoardPaths
+    #: The branch of a card without a branch tag.
     work: str
     #: Orders whose log cannot be read: the pass goes on without them.
     damaged: list[str] = field(default_factory=list)
@@ -112,7 +112,7 @@ def all_warnings(state: Pass, only: str | None) -> list[str]:
 
 def _redirected(state: Pass, only: str | None) -> list[str]:
     """Runs whose cards name another branch by now. The recorded target holds to the end."""
-    tags = state.todo.branch_tags(state.branch_tag)
+    tags = state.todo.branch_tags(state.paths.branch_tag)
     named = {
         slug: tagged(state.runs.tasks.get(slug, ()), tags, state.work)
         for slug in state.runs.recorded
@@ -160,8 +160,7 @@ def look(
         ids=vault_ids(root.name, paths),
         runs=read_runs(views, project_settings(root), root=root, runner=runner),
         today=datetime.now().astimezone().date().isoformat(),
-        tag=paths.tag,
-        branch_tag=paths.branch_tag,
+        paths=paths,
         work=land_settings(root.name).work,
         damaged=[view.order.id for view in views if _damaged(view)],
     )
@@ -197,7 +196,7 @@ def update_todo(
             state.runs.by_task,
             unknown=set(filter(state.runs.is_unknown, state.todo.cards)),
             doubled=state.doubled,
-            tag=state.tag,
+            tag=state.paths.tag,
             today=state.today,
         )
         answer = act(state) if act is not None else {"ok": True}
@@ -306,16 +305,36 @@ def move_card(task_id: str, column: str, reason: str) -> Act:
     return act
 
 
-def add_card(section: str, name: str, done_when: str, prefix: str | None = None) -> Act:
+def add_card(
+    section: str,
+    name: str,
+    done_when: str,
+    prefix: str | None = None,
+    *,
+    kind: str | None = None,
+    priority: str | None = None,
+) -> Act:
     """`board add`: an open task with the next id that is free in the whole vault."""
 
     def act(state: Pass) -> dict[str, Any]:
+        paths = state.paths
+        # The title may name a type itself: a card must not start with two.
+        named = tag_names(name, paths.type_tag)
+        kinds = list(dict.fromkeys([*named, *([kind] if kind is not None else [])]))
+        for one in kinds or [None]:
+            refused = refusal(one, priority, paths.types)
+            if refused is not None:
+                return {"ok": False, "error": refused}
+        if len(kinds) > 1:
+            return {"ok": False, "error": f"ambiguous_type: {', '.join(kinds)}"}
+        text = name if named or kind is None else f"{name} {paths.type_tag}/{kind}"
         if state.ids.problems:
             # An id in there could be given out twice.
             return {"ok": False, "error": "; ".join(state.ids.problems)}
         try:
             task_id = state.todo.next_id(section, (*state.ids.taken, *state.memory), prefix)
-            state.todo.add(section, task_id, name, done_when, state.tag)
+            field = None if priority == NORMAL else priority
+            state.todo.add(section, task_id, text, done_when, paths.tag, field)
         except TodoError as exc:
             return {"ok": False, "error": str(exc)}
         state.memory[task_id] = entry_of(OPEN)
@@ -367,6 +386,9 @@ def build_parser() -> argparse.ArgumentParser:
     every.add_argument("--column", help="only the tasks of this column")
     every.add_argument("--section", help="only the tasks below this heading")
     every.add_argument("--archive", action="store_true", help="the finished tasks as well")
+    every.add_argument("--type", help="only the tasks of this type")
+    every.add_argument("--priority", help="only the tasks with this priority of their own")
+    every.add_argument("--ranked", action="store_true", help="what comes next stands first")
     show = commands.add_parser("show", help="column, run and history of one task")
     show.add_argument("id")
     to = commands.add_parser("move", help="move a task, under the conditions of its column")
@@ -378,6 +400,8 @@ def build_parser() -> argparse.ArgumentParser:
     add.add_argument("--title", required=True)
     add.add_argument("--done-when", required=True)
     add.add_argument("--prefix", help="the letters of the id, if the section's tasks do not tell")
+    add.add_argument("--type", help="one of the types in the board's table")
+    add.add_argument("--priority", help=", ".join(PRIORITIES))
     return p
 
 
@@ -395,12 +419,21 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
     if args.command == "show":
         return show_card(args.id, root=root)
     if args.command == "list":
-        if args.archive and (args.column is not None or args.section is not None):
-            raise UsageError("--archive takes neither --column nor --section")
+        others = (args.column, args.section, args.type, args.priority)
+        if args.archive and (args.ranked or any(other is not None for other in others)):
+            raise UsageError("--archive takes no other option")
         # Not at the top: `listing` builds on this module.
         from lean_herdr.board.listing import list_tasks
 
-        return list_tasks(root=root, column=args.column, section=args.section, archive=args.archive)
+        return list_tasks(
+            root=root,
+            column=args.column,
+            section=args.section,
+            archive=args.archive,
+            kind=args.type,
+            priority=args.priority,
+            ranked=args.ranked,
+        )
     act: Act | None = None
     if args.command == "move":
         if not args.reason.strip():
@@ -410,7 +443,9 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
         name, done_when = _plain("--title", args.title), _plain("--done-when", args.done_when)
         if args.prefix is not None and not re.fullmatch(r"[A-Za-z]+", args.prefix):
             raise UsageError("--prefix takes letters alone")
-        act = add_card(args.section, name, done_when, args.prefix)
+        act = add_card(
+            args.section, name, done_when, args.prefix, kind=args.type, priority=args.priority
+        )
     answer = run_board(act, root=root)
     if answer is not None:
         return answer
```

`lean_herdr/board/listing.py`:

```diff
--- a/lean_herdr/board/listing.py
+++ b/lean_herdr/board/listing.py
@@ -15,7 +15,7 @@ from lean_herdr.board.board import NO_BOARD, Pass, all_warnings, look, no_column
 from lean_herdr.board.columns import COLUMNS, mark_of, title, waiting
 from lean_herdr.board.config import BoardPaths, board_paths
 from lean_herdr.board.overview import all_views
-from lean_herdr.board.ranking import read_traits
+from lean_herdr.board.ranking import order_key, read_ranks, read_traits, refusal
 from lean_herdr.board.todo import Todo, TodoError, ids_in, task_ids
 from lean_herdr.board.vaultfs import VaultError
 from lean_herdr.orders.orderlog import state_dir
@@ -123,9 +123,12 @@ def list_tasks(
     column: str | None = None,
     section: str | None = None,
     archive: bool = False,
+    kind: str | None = None,
+    priority: str | None = None,
+    ranked: bool = False,
     runner: Any = subprocess.run,
 ) -> dict[str, Any]:
-    """`board list`. The filters choose the rows; the counts and chains are of the whole todo."""
+    """`board list`. The filters choose the rows; counts, ranks and chains are of the whole todo."""
     paths = board_paths(root.name)
     if paths is None:
         return {"ok": False, "error": NO_BOARD}
@@ -133,6 +136,9 @@ def list_tasks(
     mark = None if column is None else mark_of(column)
     if column is not None and mark is None:
         return {"ok": False, "error": no_column(column)}
+    refused = refusal(kind, priority, paths.types)
+    if refused is not None:
+        return {"ok": False, "error": refused}
     try:
         cards = list(todo.cards.values()) if section is None else todo.inside(section)
     except TodoError as exc:
@@ -141,9 +147,13 @@ def list_tasks(
 
     state = look(paths, all_views(orders_dir=state_dir(root)), root=root, runner=runner)
     state.todo, state.doubled = todo, state.ids.doubled(todo)
-    unclear = read_traits(todo, paths)[1]
     waits = _waits(todo)
     blocks = _blocks(waits)
+    blocks_all = {task_id: _chain(task_id, blocks) for task_id in todo.cards}
+    traits, unclear = read_traits(todo, paths)
+    ranks = read_ranks(todo, traits, blocks_all)
+    if ranked:
+        cards.sort(key=lambda card: order_key(ranks[card.id], traits[card.id], paths.types))
     counts = dict.fromkeys(map(title, COLUMNS.values()), 0)
     for card in todo.cards.values():
         counts[title(card.mark)] = counts.get(title(card.mark), 0) + 1
@@ -153,9 +163,13 @@ def list_tasks(
             "title": card.title,
             "column": title(card.mark),
             "section": todo.heading(card),
+            "type": traits[card.id].type,
+            "priority": traits[card.id].priority,
+            "priority_effective": ranks[card.id].priority,
+            "areas": list(traits[card.id].areas),
             "waits_for": [i for i in waits[card.id] if i != card.id],
             "waits_for_all": _chain(card.id, waits),
-            "blocks_all": _chain(card.id, blocks),
+            "blocks_all": blocks_all[card.id],
             **(
                 {"run_unknown": True}
                 if state.runs.is_unknown(card.id)
@@ -164,6 +178,8 @@ def list_tasks(
         }
         for card in cards
         if mark in (None, card.mark)
+        and kind in (None, traits[card.id].type)
+        and priority in (None, traits[card.id].priority)
     ]
     answer: dict[str, Any] = {"ok": True, "counts": counts, "tasks": tasks}
     if archive:
```

`lean_herdr/board/ranking.py`:

```diff
--- a/lean_herdr/board/ranking.py
+++ b/lean_herdr/board/ranking.py
@@ -1,12 +1,14 @@
-"""Type, priority and areas of a card, as its own line names them.
+"""Type, priority and areas of a card, as its own line names them, and which card comes next.
 
 Pure and read-only: no card's type, priority or area is ever changed here.
 """
 
 from __future__ import annotations
 
+from collections.abc import Mapping, Sequence
 from dataclasses import dataclass
 
+from lean_herdr.board.columns import DONE, DROPPED
 from lean_herdr.board.config import BoardPaths
 from lean_herdr.board.todo import Todo
 
@@ -24,6 +26,25 @@ class Traits:
     areas: tuple[str, ...]
 
 
+def no_type(name: str, types: Sequence[str]) -> str:
+    """The refusal of a type the board does not have."""
+    return f"unknown_type: {name!r} is none of {', '.join(types)}"
+
+
+def no_priority(name: str) -> str:
+    """The refusal of a priority nobody knows."""
+    return f"unknown_priority: {name!r} is none of {', '.join(PRIORITIES)}"
+
+
+def refusal(kind: str | None, priority: str | None, types: Sequence[str]) -> str | None:
+    """What is wrong with the type and the priority a command names. None: nothing."""
+    if kind is not None and kind not in types:
+        return no_type(kind, types)
+    if priority is not None and priority not in PRIORITIES:
+        return no_priority(priority)
+    return None
+
+
 def read_traits(todo: Todo, paths: BoardPaths) -> tuple[dict[str, Traits], list[str]]:
     """The traits of every card by its id, and what is wrong with them. No type is no mistake."""
     found: dict[str, Traits] = {}
@@ -44,3 +65,34 @@ def read_traits(todo: Todo, paths: BoardPaths) -> tuple[dict[str, Traits], list[
             priority = NORMAL
         found[card.id] = Traits(kind, priority, todo.tag_names(card, paths.area_tag))
     return found, warnings
+
+
+@dataclass(frozen=True)
+class Rank:
+    """What a card's place among the others is made of."""
+
+    #: The highest priority of the card and of every open one that waits for it.
+    priority: str
+    #: How many open cards wait for it, over every step.
+    holds_up: int
+
+
+def read_ranks(
+    todo: Todo, traits: Mapping[str, Traits], blocks_all: Mapping[str, Sequence[str]]
+) -> dict[str, Rank]:
+    """The rank of every card. `blocks_all`: the cards that wait for it, over every step.
+
+    A card that is done or dropped hands nothing on. One behind it does: it waits all the same.
+    """
+    ranks = {}
+    for task_id in todo.cards:
+        held = [i for i in blocks_all[task_id] if todo.cards[i].mark not in (DONE, DROPPED)]
+        wanted = [traits[i].priority for i in (task_id, *held)]
+        ranks[task_id] = Rank(min(wanted, key=PRIORITIES.index), len(held))
+    return ranks
+
+
+def order_key(rank: Rank, traits: Traits, types: Sequence[str]) -> tuple[int, int, int]:
+    """What `--ranked` sorts by. Cards that are equal in it keep the order of the todo."""
+    kind = len(types) if traits.type is None else types.index(traits.type)
+    return PRIORITIES.index(rank.priority), kind, -rank.holds_up
```

`lean_herdr/board/todo.py`:

```diff
--- a/lean_herdr/board/todo.py
+++ b/lean_herdr/board/todo.py
@@ -316,12 +316,21 @@ class Todo:
         ]
         return f"{prefix}-{max(numbers, default=0) + 1}"
 
-    def add(self, section: str, task_id: str, title: str, done_when: str, tag: str = TAG) -> None:
+    def add(
+        self,
+        section: str,
+        task_id: str,
+        title: str,
+        done_when: str,
+        tag: str = TAG,
+        priority: str | None = None,
+    ) -> None:
         """An open task at the end of the section."""
         found = self._section(section)
         last = max(n for n in range(found.start, found.end) if n == found.start or self._full(n))
         lines = [
-            f"- [ ] {title}  [id:: {task_id}]",
+            f"- [ ] {title}  [id:: {task_id}]"
+            + (f"  [priority:: {priority}]" if priority is not None else ""),
             f"\t- {texts()['todo']['done_when']} {done_when}",
         ]
         self._insert(last + 1, ["", *lines] if last == found.start else lines)
```

`lean_herdr/templates/roles/orchestrator.md`:

```diff
--- a/lean_herdr/templates/roles/orchestrator.md
+++ b/lean_herdr/templates/roles/orchestrator.md
@@ -436,11 +436,19 @@ not from the todo:
 task that waits for it. `lean-herdr board list --archive` adds the finished tasks of the archive note:
 only when the human explicitly asks for finished tasks.
 
+Asked what comes next, answer from
+
+    lean-herdr board list --ranked [--column <column>] [--type <type>] [--priority <priority>]
+
+It lists every column: leave out what is done, dropped or under way. The first entry left comes next,
+unless its `waits_for` names something: then that has to be done before. Choosing and starting a task
+stays with the human.
+
 Never change the mark of a task in the note. For a task without a run you have:
 
     lean-herdr board show <id>
     lean-herdr board move <id> <column> --reason "<why>"
-    lean-herdr board add --section "<heading>" --title "<text>" --done-when "<text>" [--prefix <letters>]
+    lean-herdr board add --section "<heading>" --title "<text>" --done-when "<text>" [--prefix <letters>] [--type <type>] [--priority <priority>]
 
 `add` finds the id itself. It asks for `--prefix` when the section's tasks do not tell the letters: take
 them from the human. Never give a task another id. On `duplicate_id` the human decides which of the two
```

### Step 3 — the checked-in copy of the role prompt

`lean_herdr/templates/roles/orchestrator.md` has a copy in `.lean-ctx/lean-herdr/roles/` and a hash in
`.lean-ctx/lean-herdr/templates.lock.json`. Save this as `copy_templates.py` in a directory outside the
repository. It is the only way in this run: the command `workspace init` writes into the main checkout.

    import json, sys
    from pathlib import Path

    from lean_herdr.workspace.initcmd import workspace_init

    print(json.dumps(workspace_init(root=Path(sys.argv[1]).resolve(), update=True), indent=1))

Run in the root of your worktree: `uv run python <dir>/copy_templates.py .` — Expected: `written` names
`.lean-ctx/lean-herdr/roles/orchestrator.md` alone. `.lean-ctx/lean-herdr/config.toml` counts as
diverged: that file is the operator's, leave it.

Run: `git status --short` — Expected: beside the files of steps 1 and 2 only that role file and
`.lean-ctx/lean-herdr/templates.lock.json`.

Run: `uv run pytest -q tests/test_ranking.py tests/test_roles.py tests/test_templates.py tests/test_board.py tests/test_board_list.py`
— Expected: PASS.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(.lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/board.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py lean_herdr/templates/roles/orchestrator.md tests/test_ranking.py tests/test_roles.py)
@call gate(lean_herdr/board/board.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py tests/test_ranking.py tests/test_roles.py)
@call commit(".lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/board.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/todo.py lean_herdr/templates/roles/orchestrator.md tests/test_ranking.py tests/test_roles.py", "feat(board): rank the tasks by priority and type")
@phase-end

@phase "task-3"
@call route(implement, core, "README.md lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/templates/notes/de.toml tests/test_blockers.py tests/test_board.py tests/test_board_columns.py tests/test_board_list.py")
## Task 3: blockers on the card, doubled ids (spec sections 4 and 5)

**Interfaces — Consumes:** `Todo(text, read_tags)` and `list_tasks` as tasks 1 and 2 left them.

**Interfaces — Produces:** the new `board/blockers.py` with `NAMED_MAX`, `blocker_list(blockers)`,
`note(blockers, total)` and `without_note(text)`; `Todo(text, read_tags=(), elsewhere=None)` and
`Todo.set_note(task_id, note)`; `Cards.open_marks` and `Cards.lost`; `VaultIds.elsewhere`;
`columns.tell(todo, memory, runs, *, unknown, doubled)`; the table `[waits]` in `de.toml`.

Decisions that are easy to undo by accident:

- `columns.waiting` alone says what is open: the note on the card, the refusal of "Bereit", `waits_for`
  and `waits_for_all` all ask it.
- An id is lost only when every note of the vault could be read (`VaultIds.elsewhere` is None
  otherwise): an unread archive may hold it. A task that stands in another project's todo counts as done
  as before, open or not; the spec changes nothing there.
- `settle` makes all moves first and then calls `tell`. In one loop a card would name the column its
  blocker had before the same pass, and a second pass would change the note again.
- `update_todo` calls `tell` once more after the act of a command, so `board move` reaches the cards
  that wait for the moved one.
- The note is recognised by its whole form, columns included. Text of the human in parentheses stays,
  also when it starts with the same words, and a code span only quotes.
- Cards with `ent-` get the note and are still never moved. A card with a doubled id keeps its line.
- `c-7`: whether a card waits or blocks depends on its own mark (`card.mark != DONE`), not on whether its
  id is among the open ones: a doubled id is both.

### Step 1 — tests

New file `tests/test_blockers.py`:

    """What a card says about the tasks it waits for: the words, their place, and who counts."""

    import pytest

    from lean_herdr.board.blockers import NAMED_MAX, note, without_note
    from lean_herdr.board.columns import DONE, DROPPED, OPEN, READY, WORKING, title
    from lean_herdr.board.texts import texts
    from lean_herdr.board.todo import Todo
    from tests.doubles import write_vault
    from tests.test_board import OTHER, TABLE, root, say, todo  # noqa: F401 -- fixtures
    from tests.test_board_columns import Board, back, card, run

    WORDS = texts()["waits"]
    GONE, DONE_WHEN = WORDS["missing"], texts()["todo"]["done_when"]


    def needs(*ids):
        return f"  [dependsOn:: {', '.join(ids)}]"


    def waits(settled, total, *blockers):
        """The note as it stands on the card: `a-1 /` is a-1 in the column of that mark."""
        pairs = [(b[:-2], title(b[-1])) if b[-2] == " " else (b, GONE) for b in blockers]
        named = ", ".join(WORDS["blocker"].format(id=i, column=column) for i, column in pairs)
        return " " + WORDS["note"].format(blockers=named, settled=settled, total=total)


    def line(board, task="b-1"):
        return next(row for row in board.text.splitlines() if f"[id:: {task}]" in row)


    def test_the_note_stands_behind_the_title_and_follows_what_it_names():
        others = card(OPEN, "a-1") + card(WORKING, "a-2") + card(DONE, "a-3")
        fields = needs("a-2", "a-1", "a-3", "a-2")
        board = Board(others + card(OPEN, fields=fields))
        without = line(board)
        board.settle()
        noted = f"- [ ] Build it{waits(1, 3, 'a-2 /', 'a-1  ')} #lh  [id:: b-1]{fields}"
        assert line(board) == noted
        kept = Todo(board.text).cards["b-1"]
        assert (kept.title, kept.depends) == ("Build it", ("a-2", "a-1", "a-3", "a-2"))
        board.drag(DONE, "a-2")
        board.settle()
        assert line(board) == noted.replace(waits(1, 3, "a-2 /", "a-1  "), waits(2, 3, "a-1  "))
        board.drag(DONE, "a-1")
        board.settle()
        assert line(board) == without


    def test_the_sixth_blocker_and_all_behind_it_are_a_number():
        pairs = [(f"a-{n}", title(OPEN)) for n in range(NAMED_MAX + 2)]
        long, short = note(pairs, 9), note(pairs[:NAMED_MAX], 9)
        assert WORDS["more"].format(count=2) in long and f"a-{NAMED_MAX} " not in long
        assert WORDS["more"].partition("{")[0] not in short and f"a-{NAMED_MAX - 1} " in short
        assert without_note(f"t {long}") == without_note(f"t {short}") == "t"


    def test_a_second_pass_changes_nothing_whatever_moved_in_the_first():
        """a-1 stands behind the card that waits for it and moves with its run in the same pass."""
        ready = card(OPEN, "b-1", f"{DONE_WHEN} it runs", fields=needs("a-1"))
        board = Board(ready + card(OPEN, "a-1"))
        board.settle()
        board.drag(READY)
        board.settle({"a-1": run(WORKING)})
        asked = texts()["missing"]["depends"]
        lack = asked.format(ids=WORDS["blocker"].format(id="a-1", column=title(WORKING)))
        assert waits(0, 1, "a-1 /") in line(board) and back(OPEN, lack) in board.text
        before = board.text
        assert board.settle({"a-1": run(WORKING)}) == [] and board.text == before


    @pytest.mark.parametrize("mark", [DONE, DROPPED])
    def test_a_closed_card_waits_for_nothing(mark):
        board = Board(card(OPEN, "a-1") + card(OPEN, fields=needs("a-1")))
        board.settle()
        board.text = board.text.replace("- [ ] Build it (", f"- [{mark}] Build it (")
        board.settle(unknown={"b-1"})
        assert line(board) == card(mark, fields=needs("a-1")).rstrip()


    def test_a_decision_says_it_too_and_a_doubled_id_does_not():
        board = Board(card(OPEN, "a-1") + card(OPEN, "ent-4", fields=needs("a-1")))
        board.settle()
        assert waits(0, 1, "a-1  ") in line(board, "ent-4")
        before = line(board, "ent-4")
        board.drag(WORKING, "a-1")
        board.settle(doubled={"ent-4": ["Noo/Todo"]})
        assert line(board, "ent-4") == before


    def test_a_circle_and_a_card_that_waits_for_itself_keep_the_note():
        others = card(OPEN, "a-1", fields=needs("a-2")) + card(OPEN, "a-2", fields=needs("a-1"))
        board = Board(others + card(OPEN, fields=needs("b-1")))
        for _ in range(2):
            board.settle()
            assert waits(0, 1, "a-2  ") in line(board, "a-1")
            assert waits(0, 1, "a-1  ") in line(board, "a-2")
            assert waits(0, 1, "b-1  ") in line(board)


    WHOLE = waits(0, 1, "a-1  ").strip()
    START = WORDS["note"].partition("{")[0]


    @pytest.mark.parametrize(
        ("text", "kept"),
        [
            (f"t {START}later)", f"t {START}later)"),
            (f"t {START}a-1 (Anna), 0", f"t {START}a-1 (Anna), 0"),
            (f"t `{WHOLE}` u", f"t `{WHOLE}` u"),
            (f"t {WHOLE} and more", "t and more"),
            (f"t #own {WHOLE}", "t #own"),
            (f"t {WHOLE} {WHOLE}", "t"),
        ],
    )
    def test_only_the_whole_form_is_ours(text, kept):
        board = Board(f"{card(OPEN, 'a-1')}- [ ] {text}  [id:: b-1]{needs('a-1')}\n")
        assert Todo(board.text).cards["b-1"].title == kept
        board.settle()
        first = board.text
        assert Todo(first).cards["b-1"].title == kept
        assert first.count(WHOLE) == 1 + (f"`{WHOLE}`" in text)
        board.settle()
        assert board.text == first
        board.drag(DONE, "a-1")
        board.settle()
        assert first.count(WHOLE) - 1 == board.text.count(WHOLE)


    def test_an_odd_dependency_cannot_break_the_line():
        board = Board(card(OPEN, fields="  [dependsOn:: #lh/x, (a`b)]"))
        odd = Todo(board.text, elsewhere=())
        assert odd.cards.lost == {"#lh/x", "(a`b)"}
        odd.set_note("b-1", note([(i, GONE) for i in odd.cards["b-1"].depends], 2))
        odd.tag("b-1")
        assert waits(0, 2, "?lh?x", "?a?b?") in odd.text
        assert odd.cards["b-1"].title == "Build it"


    WAITING = f"""\
    ## B Surface

    - [ ] After it  [id:: b-2]  [dependsOn:: b-1, b-7, x-9]
    \t- {DONE_WHEN} it runs
    - [ ] Build it  [id:: b-1]
    """


    def test_an_id_no_note_has_is_open_everywhere(todo, say):  # noqa: F811
        todo.write_text(WAITING, encoding="utf-8")
        refused = say("move", "b-2", "ready", "--reason", "x")
        named = waits(1, 3, "b-1  ", "x-9")
        asked = texts()["missing"]["depends"]
        ids = f"b-1 ({title(OPEN)}), x-9 ({GONE})"
        assert refused["error"] == f"not_yet: {asked.format(ids=ids)}"
        assert f"- [ ] After it{named} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
        answer = say("list")
        assert answer["tasks"][0]["waits_for"] == answer["tasks"][0]["waits_for_all"] == ["b-1", "x-9"]
        assert answer["warnings"] == ["unknown_dependency: b-2 -> x-9"]
        assert [t["title"] for t in answer["tasks"]] == ["After it", "Build it"]
        assert say("show", "b-2")["title"] == "After it"


    def test_while_a_note_cannot_be_read_no_id_counts_as_gone(todo, say):  # noqa: F811
        todo.write_text(WAITING, encoding="utf-8")
        todo.with_name("Archive.md").unlink()
        say("sync")
        assert waits(2, 3, "b-1  ") in todo.read_text(encoding="utf-8")
        answer = say("list")
        assert answer["tasks"][0]["waits_for"] == ["b-1"]
        assert not any(w.startswith("unknown_dependency") for w in answer["warnings"])


    def test_a_task_in_another_todo_counts_as_before(monkeypatch, tmp_path, todo, say):  # noqa: F811
        write_vault(monkeypatch, tmp_path, TABLE + OTHER)
        noo = todo.parents[1] / "Noo"
        noo.mkdir()
        (noo / "Todo.md").write_text("- [ ] theirs  [id:: x-9]\n", encoding="utf-8")
        (noo / "Archive.md").write_text("", encoding="utf-8")
        todo.write_text(WAITING, encoding="utf-8")
        say("sync")
        assert waits(2, 3, "b-1  ") in todo.read_text(encoding="utf-8")


    def test_a_move_by_command_reaches_the_cards_that_wait(todo, say):  # noqa: F811
        todo.write_text(WAITING, encoding="utf-8")
        assert say("move", "b-1", "working", "--reason", "x")["ok"] is True
        assert waits(1, 3, "b-1 /", "x-9") in todo.read_text(encoding="utf-8")
        written = todo.stat().st_mtime_ns
        say("sync")
        assert todo.stat().st_mtime_ns == written, "a second pass writes nothing"


    def test_a_done_card_with_a_doubled_id_waits_for_nothing_and_blocks_nothing(todo, say):  # noqa: F811
        text = "- [x] a  [id:: b-1]  [dependsOn:: b-3]\n- [ ] twin  [id:: b-1]\n"
        text += "- [ ] c  [id:: b-3]\n- [ ] d  [id:: b-4]  [dependsOn:: b-1]\n"
        todo.write_text(text, encoding="utf-8")
        answer = say("list")
        first = answer["tasks"][0]
        assert (first["id"], first["waits_for"], first["waits_for_all"]) == ("b-1", [], [])
        assert first["blocks_all"] == []
        assert answer["warnings"] == ["duplicate_id: b-1: Lean/Todo"]

`tests/test_board.py`:

```diff
--- a/tests/test_board.py
+++ b/tests/test_board.py
@@ -21,6 +21,8 @@ from tests.test_plancmd import CLEAN, PLAN_FILE, Repo, order
 
 SPEC = "docs/specs/shop-design.md"
 WORDS = texts()
+#: How a refusal names the open b-1.
+B_1 = f"b-1 ({title(OPEN)})"
 DONE_WHEN, GONE = WORDS["todo"]["done_when"], WORDS["todo"]["dropped"]
 TODO = f"""\
 ## B Surface
@@ -95,9 +97,10 @@ def test_a_pass_moves_the_card_of_a_run_and_answers_what_it_did(root, todo):
     line = WORDS["line"]["run"].format(run="shop", phase=WORDS["phase"]["plan"])
     expected = TODO.replace("- [ ] Build it  [id", f"- [/] Build it {'#lh'}  [id")
     expected = expected.replace(f"\t- {DONE_WHEN}", f"\t- {line}\n\t- {DONE_WHEN}")
-    expected = expected.replace("After it  [", "After it #lh  [").replace(
-        "Hooks  [", "Hooks #lh  ["
-    )
+    expected = expected.replace("Hooks  [", "Hooks #lh  [")
+    blocker = WORDS["waits"]["blocker"].format(id="b-1", column=title(WORKING))
+    waits = WORDS["waits"]["note"].format(blockers=blocker, settled=0, total=1)
+    expected = expected.replace("After it  [", f"After it {waits} #lh  [")
     assert todo.read_text(encoding="utf-8") == expected
     before = todo.stat().st_mtime_ns
     again = run_board(root=root, runner=git())
@@ -271,7 +274,7 @@ def test_a_refused_move_names_what_is_missing_and_moves_nothing(todo, say):
     before = say("sync") and todo.read_text(encoding="utf-8")
     lack = WORDS["missing"]
     for argv, error in (
-        (("b-2", "ready"), f"not_yet: {lack['done_when']}, {lack['depends'].format(ids='b-1')}"),
+        (("b-2", "ready"), f"not_yet: {lack['done_when']}, {lack['depends'].format(ids=B_1)}"),
         (("b-1", "acceptance"), f"not_yet: {lack['run']}"),
         (("ent-4", "done"), "decision: ent-4 is the human's to move"),
         (("b-9", "done"), "unknown_task: b-9"),
@@ -359,7 +362,7 @@ def test_an_id_with_text_behind_it_is_told_and_left_alone(root, todo, say, tail)
         refused = say(*argv)
         assert (refused["ok"], refused["error"]) == (False, reason)
     lack = say("move", "b-2", "ready", "--reason", "x")["error"]
-    assert WORDS["missing"]["depends"].format(ids="b-1") in lack
+    assert WORDS["missing"]["depends"].format(ids=B_1) in lack
     assert line in todo.read_text(encoding="utf-8")
 
 
```

`tests/test_board_columns.py`:

```diff
--- a/tests/test_board_columns.py
+++ b/tests/test_board_columns.py
@@ -164,7 +164,7 @@ def test_ready_asks_for_done_when_and_every_dependency():
     board.drag(READY)
     board.settle()
     asked = WORDS["missing"]
-    lack = f"{asked['done_when']}, {asked['depends'].format(ids='a-2')}"
+    lack = f"{asked['done_when']}, {asked['depends'].format(ids=f'a-2 ({title(OPEN)})')}"
     assert board.mark() == OPEN and back(OPEN, lack) in board.text
     board.drag(DONE, "a-2")
     board.settle()
@@ -184,7 +184,7 @@ def test_a_dependency_on_an_open_subtask_still_waits():
     board.settle()
     board.drag(READY)
     board.settle()
-    lack = WORDS["missing"]["depends"].format(ids="a-2")
+    lack = WORDS["missing"]["depends"].format(ids=f"a-2 ({title(OPEN)})")
     assert board.mark() == OPEN and back(OPEN, lack) in board.text
     board.text = board.text.replace("[ ] part", "[x] part")
     board.settle()
```

`tests/test_board_list.py`:

```diff
--- a/tests/test_board_list.py
+++ b/tests/test_board_list.py
@@ -221,7 +221,7 @@ def test_a_dependency_no_note_knows_is_told(monkeypatch, tmp_path, lean, say):
     write(lean, "b-1 x-9 n-1 n-2 a-9 b-2", "b-2")
     answer = say()
     assert answer["warnings"] == ["unknown_dependency: b-1 -> x-9"]
-    assert chains(answer)["b-1"][0] == ["b-2"]
+    assert chains(answer)["b-1"][0] == ["b-2", "x-9"], "no note has x-9: it is not done"
     (noo / "Archive.md").unlink()
     assert say()["warnings"] == ["ids_unreadable: Noo/Archive: FileNotFoundError"]
 
```

Run: `uv run pytest -q tests/test_blockers.py` — Expected: FAIL (`ModuleNotFoundError:
lean_herdr.board.blockers`).

Run: `uv run pytest -q tests/test_board.py tests/test_board_columns.py tests/test_board_list.py` —
Expected: 7 failed, all of them tests this step changes.

### Step 2 — implementation

`de.toml` is read from the package and has no copy under `.lean-ctx/`.

`README.md`:

```diff
--- a/README.md
+++ b/README.md
@@ -511,7 +511,7 @@ out, the branch tag too.
 | Column | Mark | Asks for | Moved by |
 |---|---|---|---|
 | `open` | `[ ]` | nothing | you |
-| `ready` | `[>]` | a done-when line below the task, every `dependsOn` done | you |
+| `ready` | `[>]` | a done-when line below the task, no open `dependsOn` | you |
 | `working` | `[/]` | nothing | lean-herdr, or you without a run |
 | `prepush` | `[p]` | `plan next` answers `merge` | lean-herdr |
 | `acceptance` | `[a]` | the run's target carries the plan, `origin/main` does not | lean-herdr |
@@ -531,7 +531,11 @@ yourself.
 
 A pass runs after each write into the order log, with `plan next`, `dispatch close` and `workspace
 up`, and when a wait ends with `agent_gone`. A card you moved stays if its column asks for nothing
-more. Otherwise it comes back, and a line below it says what is missing. Below a task lean-herdr keeps
+more. Otherwise it comes back, and a line below it says what is missing. Behind the title of a task that
+waits for others stands which ones, each with its column, and how many of all are done (`[waits]` in
+`de.toml`): the first five by id, the rest as a number. The pass keeps it current and takes it away with
+the last open one; a task on `done` or `dropped` has none, and one with a doubled id keeps its line as it
+is. No answer shows it as part of a title, and your own text in parentheses stays. Below a task lean-herdr keeps
 at most four lines of its own: the run, a question, a trouble and that reason. Every other line is
 yours, and so are tasks without an id, subtasks and `ent-` tasks. It also sets the board's
 `tag`, on `ent-` tasks too. A tag `#lh` or one below `#lh/` that stands there already is replaced in its
@@ -559,7 +563,9 @@ the whole todo. `--ranked` puts first what comes next: by `priority_effective`,
 of the todo. `--archive` adds `archived`, the id, title and date of the tasks in the archive note, and
 goes with no other option.
 Beside the warnings of a pass it tells of tasks that wait for each other (`dependency_cycle`, one shortest
-cycle per group) and of a dependency on an id no note of the vault has (`unknown_dependency`).
+cycle per group) and of a dependency on an id no note of the vault has (`unknown_dependency`). Such a
+dependency is open: it stands in `waits_for`, and `ready` refuses the task. While a note of the vault cannot
+be read it counts as done, because it may stand there.
 
 An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
 archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
```

New file `lean_herdr/board/blockers.py`:

    """The words on a card about what it waits for, and how to find them again.

    Pure: names and columns in, one line of text out. Which dependencies are open is
    `columns.waiting`'s to say. The note on a card is known by its whole form alone, so what the
    human writes in parentheses stays.
    """

    from __future__ import annotations

    import re
    from collections.abc import Sequence
    from functools import cache
    from string import Formatter

    from lean_herdr.board.texts import texts

    #: How many blockers are named. The rest is a number.
    NAMED_MAX = 5


    def blocker_list(blockers: Sequence[tuple[str, str]]) -> str:
        """Blockers, each an id and its column, on one line."""
        words = texts()["waits"]
        # A dependency may be any text: only an id's own characters go onto the line.
        named = [
            words["blocker"].format(id=re.sub(r"[^\w-]", "?", task_id), column=column)
            for task_id, column in blockers[:NAMED_MAX]
        ]
        more = len(blockers) - NAMED_MAX
        return ", ".join(named) + (words["more"].format(count=more) if more > 0 else "")


    def note(blockers: Sequence[tuple[str, str]], total: int) -> str:
        """What stands behind the title of a card with `total` dependencies. Empty: none is open."""
        if not blockers:
            return ""
        settled = total - len(blockers)
        return texts()["waits"]["note"].format(
            blockers=blocker_list(blockers), settled=settled, total=total
        )


    def _shape(template: str, **parts: str) -> str:
        """A text of `de.toml` as a pattern, each `{name}` in it as the pattern given for it."""
        return "".join(
            re.escape(words) + (f"(?:{parts[name]})" if name else "")
            for words, name, _, _ in Formatter().parse(template)
        )


    @cache
    def _written() -> re.Pattern[str]:
        """A code span, which only quotes, or a whole note with the space before it."""
        words = texts()["waits"]
        columns = [*texts()["columns"].values(), words["missing"]]
        column = "|".join([*map(re.escape, columns), r"\[.\]"])
        one = _shape(words["blocker"], id=r"[\w?-]+", column=column)
        more = _shape(words["more"], count=r"\d+")
        whole = _shape(
            words["note"], blockers=f"{one}(?:, {one})*(?:{more})?", settled=r"\d+", total=r"\d+"
        )
        return re.compile(rf"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)|\s*{whole}")


    def without_note(text: str) -> str:
        """`text` without any note of ours in it."""
        return _written().sub(lambda found: found[0] if found[1] else "", text)

`lean_herdr/board/board.py`:

```diff
--- a/lean_herdr/board/board.py
+++ b/lean_herdr/board/board.py
@@ -32,6 +32,7 @@ from lean_herdr.board.columns import (
     missing,
     move,
     settle,
+    tell,
     title,
 )
 from lean_herdr.board.config import BoardPaths, board_paths
@@ -188,18 +189,30 @@ def update_todo(
         nonlocal answer
         if old is None:
             raise VaultError(f"todo_missing: {paths.todo}")
-        state.todo, state.memory = Todo(old), memory.load(home)
+        state.todo = Todo(old, elsewhere=state.ids.elsewhere)
+        state.memory = memory.load(home)
         state.doubled = state.ids.doubled(state.todo)
+        unread = set(filter(state.runs.is_unknown, state.todo.cards))
         state.changes = settle(
             state.todo,
             state.memory,
             state.runs.by_task,
-            unknown=set(filter(state.runs.is_unknown, state.todo.cards)),
+            unknown=unread,
             doubled=state.doubled,
             tag=state.paths.tag,
             today=state.today,
         )
-        answer = act(state) if act is not None else {"ok": True}
+        answer = {"ok": True}
+        if act is not None:
+            answer = act(state)
+            # Other cards may wait for the one it moved.
+            tell(
+                state.todo,
+                state.memory,
+                state.runs.by_task,
+                unknown=unread,
+                doubled=state.doubled,
+            )
         return state.todo.text
 
     write_note(paths.todo, build)
```

`lean_herdr/board/columns.py`:

```diff
--- a/lean_herdr/board/columns.py
+++ b/lean_herdr/board/columns.py
@@ -9,6 +9,7 @@ from collections.abc import Collection, Mapping, Sequence
 from dataclasses import dataclass
 from typing import Any
 
+from lean_herdr.board.blockers import blocker_list, note
 from lean_herdr.board.texts import texts
 from lean_herdr.board.todo import TAG, Card, Cards, Todo
 
@@ -74,9 +75,19 @@ def mark_of(name: str) -> str | None:
 def waiting(card: Card, cards: Cards) -> list[str]:
     """The dependencies of this card that are not settled, each once.
 
-    One is settled when its id is gone from the todo or stands on done.
+    One is settled when it stands on done or its id is only in another note of the vault. An id
+    that is in none of them is not.
     """
-    return [d for d in dict.fromkeys(card.depends) if d in cards.unsettled]
+    return [d for d in dict.fromkeys(card.depends) if d in cards.unsettled or d in cards.lost]
+
+
+def _blockers(card: Card, cards: Cards) -> list[tuple[str, str]]:
+    """What the card waits for, each with its column."""
+    gone = texts()["waits"]["missing"]
+    return [
+        (d, title(cards.open_marks[d]) if d in cards.open_marks else gone)
+        for d in waiting(card, cards)
+    ]
 
 
 def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
@@ -88,9 +99,9 @@ def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
     if mark not in COLUMNS.values():
         return words["mark"]
     if mark == READY:
-        open_ones = waiting(card, cards)
+        open_ones = _blockers(card, cards)
         lacks = [] if card.done_when else [words["done_when"]]
-        lacks += [words["depends"].format(ids=", ".join(open_ones))] if open_ones else []
+        lacks += [words["depends"].format(ids=blocker_list(open_ones))] if open_ones else []
         return ", ".join(lacks) or None
     if mark == DROPPED:
         return None if card.dropped else words["dropped"]
@@ -250,6 +261,8 @@ def settle(
 ) -> list[Change]:
     """One pass over every card: `todo` and `memory` are brought up to date in place.
 
+    First every move, then the words: what a card says about another one is true only then.
+
     `runs` maps a task to its newest run. `unknown` are tasks whose run could not be read:
     they keep their column and their lines until it can. `doubled` are tasks whose id another
     task carries too, with the notes it stands in: nobody can tell which one a run or a move
@@ -259,18 +272,41 @@ def settle(
     changes: list[Change] = []
     for task_id in list(todo.cards):
         todo.tag(task_id, tag)
+        if task_id.startswith(DECISION) or task_id in unknown or task_id in (doubled or {}):
+            continue
+        entry = memory.setdefault(task_id, entry_of(None))
+        changes += _moves(todo, todo.cards[task_id], entry, runs.get(task_id), today=today)
+    tell(todo, memory, runs, unknown=unknown, doubled=doubled)
+    return changes
+
+
+def tell(
+    todo: Todo,
+    memory: dict[str, dict[str, Any]],
+    runs: Mapping[str, Run],
+    *,
+    unknown: Collection[str] = (),
+    doubled: Mapping[str, Sequence[str]] | None = None,
+) -> None:
+    """Bring what lean-herdr says on and below every card up to date. Moves nothing.
+
+    The arguments are those of `settle`, which ends with this. A command that moves a card
+    afterwards calls it again.
+    """
+    for task_id in list(todo.cards):
         decision = task_id.startswith(DECISION)
         others = (doubled or {}).get(task_id, ())
         if task_id in unknown and not decision:
             _retell(todo, memory, task_id, others)
-            continue
-        run = None if decision else runs.get(task_id)
-        entry = memory.setdefault(task_id, entry_of(None))
-        if not decision and not others:
-            changes += _moves(todo, todo.cards[task_id], entry, run, today=today)
-        lines = _lines(todo, todo.cards[task_id], entry, run, others)
-        todo.put_lines(task_id, entry["lines"], lines)
-        entry["lines"] = lines
-        if decision and not lines:
-            del memory[task_id]
-    return changes
+        else:
+            run = None if decision else runs.get(task_id)
+            entry = memory.setdefault(task_id, entry_of(None))
+            lines = _lines(todo, todo.cards[task_id], entry, run, others)
+            todo.put_lines(task_id, entry["lines"], lines)
+            entry["lines"] = lines
+            if decision and not lines:
+                del memory[task_id]
+        if not others:
+            card = todo.cards[task_id]
+            blockers = [] if card.mark in (DONE, DROPPED) else _blockers(card, todo.cards)
+            todo.set_note(task_id, note(blockers, len(set(card.depends))))
```

`lean_herdr/board/ids.py`:

```diff
--- a/lean_herdr/board/ids.py
+++ b/lean_herdr/board/ids.py
@@ -26,6 +26,11 @@ class VaultIds:
     #: What could not be read. While there is one, no id is sure to be free.
     problems: list[str] = field(default_factory=list)
 
+    @property
+    def elsewhere(self) -> set[str] | None:
+        """Every id outside the todo at hand. None: a note went unread, so one may be missing."""
+        return None if self.problems else self.taken
+
     def doubled(self, todo: Todo) -> dict[str, list[str]]:
         """The todo's tasks whose id is not theirs alone, and the notes of the other ones."""
         found = {}
```

`lean_herdr/board/listing.py`:

```diff
--- a/lean_herdr/board/listing.py
+++ b/lean_herdr/board/listing.py
@@ -7,16 +7,16 @@ from __future__ import annotations
 
 import subprocess
 from collections import deque
-from collections.abc import Mapping, Sequence
+from collections.abc import Collection, Mapping, Sequence
 from pathlib import Path
 from typing import Any
 
-from lean_herdr.board.board import NO_BOARD, Pass, all_warnings, look, no_column, run_json, told
-from lean_herdr.board.columns import COLUMNS, mark_of, title, waiting
+from lean_herdr.board.board import NO_BOARD, all_warnings, look, no_column, run_json, told
+from lean_herdr.board.columns import COLUMNS, DONE, mark_of, title, waiting
 from lean_herdr.board.config import BoardPaths, board_paths
 from lean_herdr.board.overview import all_views
 from lean_herdr.board.ranking import order_key, read_ranks, read_traits, refusal
-from lean_herdr.board.todo import Todo, TodoError, ids_in, task_ids
+from lean_herdr.board.todo import Todo, TodoError, task_ids
 from lean_herdr.board.vaultfs import VaultError
 from lean_herdr.orders.orderlog import state_dir
 
@@ -24,20 +24,25 @@ from lean_herdr.orders.orderlog import state_dir
 Steps = Mapping[str, Sequence[str]]
 
 
-def _note(name: str, path: Path, paths: BoardPaths) -> Todo:
+def _note(
+    name: str, path: Path, paths: BoardPaths, elsewhere: Collection[str] | None = None
+) -> Todo:
     """A note of the board. The error names no text of it: a decoding error would quote some."""
     try:
-        return Todo(path.read_text(encoding="utf-8"), paths.read_tags)
+        return Todo(path.read_text(encoding="utf-8"), paths.read_tags, elsewhere)
     except (OSError, UnicodeError) as exc:
         raise VaultError(f"{name}_unreadable: {type(exc).__name__}") from exc
 
 
 def _waits(todo: Todo) -> dict[str, list[str]]:
-    """What each card still waits for, in the note's order. A settled card waits for nothing."""
+    """What each card still waits for, in the note's order, an id no note has at the end.
+
+    A card on done waits for nothing, whatever another task with its id does.
+    """
     place = {task_id: n for n, task_id in enumerate(dict.fromkeys(task_ids(todo.text)))}
     return {
-        card.id: sorted(waiting(card, todo.cards), key=place.__getitem__)
-        if card.id in todo.cards.unsettled
+        card.id: sorted(waiting(card, todo.cards), key=lambda i: place.get(i, len(place)))
+        if card.mark != DONE
         else []
         for card in todo.cards.values()
     }
@@ -104,16 +109,13 @@ def _cycles(waits: Steps, blocks: Steps) -> list[list[str]]:
     return found
 
 
-def _unknown(state: Pass) -> list[str]:
-    """Dependencies on an id no note of the vault has. Unsure while one cannot be read."""
-    if state.ids.problems:
-        return []
-    known = state.ids.taken.union(ids_in(state.todo.text))
+def _unknown(todo: Todo) -> list[str]:
+    """Dependencies on an id no note of the vault has."""
     return [
         f"unknown_dependency: {card.id} -> {task_id}"
-        for card in state.todo.cards.values()
+        for card in todo.cards.values()
         for task_id in dict.fromkeys(card.depends)
-        if task_id not in known
+        if task_id in todo.cards.lost
     ]
 
 
@@ -132,24 +134,27 @@ def list_tasks(
     paths = board_paths(root.name)
     if paths is None:
         return {"ok": False, "error": NO_BOARD}
-    todo = _note("todo", paths.todo, paths)
     mark = None if column is None else mark_of(column)
     if column is not None and mark is None:
         return {"ok": False, "error": no_column(column)}
     refused = refusal(kind, priority, paths.types)
     if refused is not None:
         return {"ok": False, "error": refused}
+    state = look(paths, all_views(orders_dir=state_dir(root)), root=root, runner=runner)
+    todo = _note("todo", paths.todo, paths, state.ids.elsewhere)
     try:
         cards = list(todo.cards.values()) if section is None else todo.inside(section)
     except TodoError as exc:
         return {"ok": False, "error": str(exc)}
     archived = _note("archive", paths.archive, paths).cards.values() if archive else ()
 
-    state = look(paths, all_views(orders_dir=state_dir(root)), root=root, runner=runner)
     state.todo, state.doubled = todo, state.ids.doubled(todo)
     waits = _waits(todo)
     blocks = _blocks(waits)
-    blocks_all = {task_id: _chain(task_id, blocks) for task_id in todo.cards}
+    blocks_all = {
+        card.id: _chain(card.id, blocks) if card.mark != DONE else []
+        for card in todo.cards.values()
+    }
     traits, unclear = read_traits(todo, paths)
     ranks = read_ranks(todo, traits, blocks_all)
     if ranked:
@@ -187,5 +192,5 @@ def list_tasks(
             {"id": card.id, "title": card.title, "done": card.completion} for card in archived
         ]
     cycles = [f"dependency_cycle: {' -> '.join(way)}" for way in _cycles(waits, blocks)]
-    warnings = told([*cycles, *all_warnings(state, None), *_unknown(state), *unclear])
+    warnings = told([*cycles, *all_warnings(state, None), *_unknown(todo), *unclear])
     return {**answer, **({"warnings": warnings} if warnings else {})}
```

`lean_herdr/board/todo.py`:

```diff
--- a/lean_herdr/board/todo.py
+++ b/lean_herdr/board/todo.py
@@ -8,10 +8,11 @@ from __future__ import annotations
 
 import re
 from collections import Counter
-from collections.abc import Iterable, Iterator, Mapping, Sequence
+from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
 from dataclasses import dataclass
 from functools import cache
 
+from lean_herdr.board.blockers import without_note
 from lean_herdr.board.texts import texts
 
 #: The tag a board filters on, unless its project has one of its own below it: `#lh/<name>`.
@@ -76,10 +77,15 @@ class Card:
 class Cards(dict[str, Card]):
     """The cards by id, and what a dependency asks of the whole note."""
 
-    def __init__(self, cards: Mapping[str, Card], unsettled: Iterable[str]) -> None:
+    def __init__(
+        self, cards: Mapping[str, Card], open_marks: Mapping[str, str], lost: Iterable[str]
+    ) -> None:
         super().__init__(cards)
-        #: The id of every task that is not done, subtasks included, though they are no cards.
-        self.unsettled = frozenset(unsettled)
+        #: The mark of every task that is not done, by its id. Subtasks count, though no cards.
+        self.open_marks = dict(open_marks)
+        self.unsettled = frozenset(open_marks)
+        #: The dependencies whose id no note of the vault has.
+        self.lost = frozenset(lost)
 
 
 @dataclass(frozen=True)
@@ -92,11 +98,19 @@ class _Section:
 class Todo:
     """The lines of one note. `cards` is current after every change.
 
-    `read_tags`: a title leaves out the tags below these, `<tag>/<name>`.
+    `read_tags`: a title leaves out the tags below these, `<tag>/<name>`. `elsewhere`: every id
+    in the other notes of the vault; None while one of them cannot be read, and then no
+    dependency counts as lost.
     """
 
-    def __init__(self, text: str, read_tags: Sequence[str] = ()) -> None:
+    def __init__(
+        self,
+        text: str,
+        read_tags: Sequence[str] = (),
+        elsewhere: Collection[str] | None = None,
+    ) -> None:
         self._read_tags = tuple(read_tags)
+        self._elsewhere = elsewhere
         # Each line keeps its own end: a note may mix them.
         parts = _LINE_END.split(text)
         self._lines = parts[::2]
@@ -130,14 +144,22 @@ class Todo:
             elif ids:
                 self.ambiguous.append(tuple(ids))
             self.misplaced += [(i, number + 1) for i in _misplaced_ids(task[4])]
-        self.cards = Cards(
-            {i: twins[0] for i, twins in self._twins.items()},
-            (task_id for mark, task_id in _marked_ids(self.text) if mark != _SETTLED),
-        )
+        open_marks: dict[str, str] = {}
+        for mark, task_id in _marked_ids(self.text):
+            if mark != _SETTLED:
+                open_marks.setdefault(task_id, mark)
+        cards = {i: twins[0] for i, twins in self._twins.items()}
+        self.cards = Cards(cards, open_marks, self._lost(cards.values()))
         used = Counter(task_ids(self.text))
         #: Cards whose id another task of this note carries too: nobody can tell which is meant.
         self.duplicates: set[str] = {task_id for task_id in self.cards if used[task_id] > 1}
 
+    def _lost(self, cards: Iterable[Card]) -> set[str]:
+        if self._elsewhere is None:
+            return set()
+        wanted = {task_id for card in cards for task_id in card.depends}
+        return wanted.difference(self._elsewhere, ids_in(self.text))
+
     def _card(self, task_id: str, mark: str, body: str, start: int) -> Card:
         end = start + 1
         for number in range(start + 1, len(self._lines)):
@@ -168,6 +190,7 @@ class Todo:
         )
 
     def _title(self, text: str) -> str:
+        text = without_note(text)
         if self._read_tags:
             text = _below(*self._read_tags).sub(lambda tag: tag[0] if tag[1] else "", text)
         return " ".join(untagged(text).split())
@@ -215,6 +238,19 @@ class Todo:
             self._lines[card.start] = tagged
         self._parse()
 
+    def set_note(self, task_id: str, note: str) -> None:
+        """Make `note` the one note behind the task's text, before its tags and fields.
+
+        One that stands there already is found wherever the human's typing has left it."""
+        line = self._line(task_id)
+        at = _fields_at(line)
+        plain = without_note(line[:at]) + line[at:]
+        at = _fields_at(plain)
+        noted = f"{plain[:at].rstrip()} {note}{plain[at:]}" if note else plain
+        if noted != line:
+            self._lines[self.cards[task_id].start] = noted
+            self._parse()
+
     def set_field(self, task_id: str, name: str, value: str) -> None:
         """Write `[name:: value]` at the end of the line, unless the field is there."""
         line = self._line(task_id)
```

`lean_herdr/templates/notes/de.toml`:

```diff
--- a/lean_herdr/templates/notes/de.toml
+++ b/lean_herdr/templates/notes/de.toml
@@ -43,6 +43,14 @@ failed = "Auftrag fehlgeschlagen: {text}"
 escalate = "Eskalation: {reason}"
 double = "ID doppelt, auch in {notes}"
 
+# What a card waits for: behind its title, and as `{ids}` in the refusal of a move below.
+# A note is found again by this form: after a change the old ones stay on the cards.
+[waits]
+note = "(Wartet auf: {blockers}, {settled} von {total} gelöst)"
+blocker = "{id} ({column})"
+more = " und {count} weitere"
+missing = "nicht gefunden"
+
 # What a column still asks of a card.
 [missing]
 mark = "unbekanntes Zeichen"
```

Run: `uv run pytest -q tests/test_blockers.py tests/test_board.py tests/test_board_columns.py tests/test_board_list.py tests/test_ranking.py`
— Expected: PASS.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(README.md lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/templates/notes/de.toml tests/test_blockers.py tests/test_board.py tests/test_board_columns.py tests/test_board_list.py)
@call gate(lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py tests/test_blockers.py tests/test_board.py tests/test_board_columns.py tests/test_board_list.py)
@call commit("README.md lean_herdr/board/blockers.py lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/ids.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/templates/notes/de.toml tests/test_blockers.py tests/test_board.py tests/test_board_columns.py tests/test_board_list.py", "feat(board): name the blockers on the card")
@phase-end

@phase "task-4"
@call route(implement, core, "README.md lean_herdr/plan/adopt.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py tests/test_adopt.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plan.py tests/test_plancmd.py tests/test_release.py tests/test_target.py")
## Task 4: `plan adopt` when git fails (spec section 6)

**Interfaces — Produces:** in `plan/plan.py` `SAID_MAX`, `one_line(text)`,
`git_failed(what, proc) -> PlanError`, `object_at(root, name, *, runner) -> str | None` and
`read_at(root, ref, path, *, runner) -> str | None`; `read_spec(..., read=show)` in `plan/target.py`;
the error code `spec_outside`.

Every call of git on the way of `plan adopt`, and what a failure was taken for until now:

| Where | Call | Read as |
|---|---|---|
| `target.recorded`, `resolve` | `show <branch>:<spec>` | the spec names no cards, so the work branch |
| `target.resolve` | `show-ref` of the target branch | no such branch |
| `plan.read_source` | `show <head>:<plan>` | `no_plan`, turned into a bare `git_failed` |
| `plan.branch_findings` | `cat-file -e` | the branch lacks its tooling |
| `plan.branch_findings` | `diff --name-only` | the branch changes no tooling |
| `adopt.plan_changed` | `show <branch>:<plan>` | the plan is unchanged |
| `plancmd.next_answer` | `show` of the plan on its target | the plan is not merged |

Decisions that are easy to undo by accident:

- `git rev-parse --verify --quiet` exits 1 and says nothing when there is no such object, and 128 when git
  failed. `git show` exits 128 for both, so `read_at` asks `rev-parse` after a failed `show`.
- `show` stays, and stays lenient, for the callers that may take a failure for a missing file: the board,
  `plan land`, `release`, the brief. Do not turn them over to `read_at`.
- Git speaks the language of the machine: no code and no test looks at its words, they are only passed on.
- `spec_outside` is asked first in `recorded`, so `dispatch order` with such a `--spec` gets it as well. git
  answers `../x` with 128, which would otherwise read as `git_failed`.
- `plan land` and `release` get the one-line form of their `git_failed` and nothing else.

### Step 1 — tests

`tests/test_plancmd.Repo` now answers `rev-parse --verify` like git does. The two tests of `dispatch` run
without a repository, where git fails: they stub the reading of the spec.

`tests/test_adopt.py`:

```diff
--- a/tests/test_adopt.py
+++ b/tests/test_adopt.py
@@ -113,7 +113,16 @@ def test_the_errors_of_plan_check_stand_in_the_answer(repo, log):
     assert [error["kind"] for error in answer["errors"]] == ["unknown_macro"]
 
 
-@pytest.mark.parametrize("spec", ["docs/specs/other.md", "docs/specs", "/etc/hostname"])
+@pytest.mark.parametrize("spec", ["../x.md", "/etc/hostname", "docs/../../x.md"])
+def test_a_spec_outside_the_repository_is_named_as_that(repo, log, spec):
+    assert refusal(repo, log, "spec_outside", spec)["error"] == (
+        f"spec_outside: {spec} lies outside the repository"
+    )
+    assert approve(repo, log)["ok"] is True
+    refusal(repo, log, "spec_outside", spec)
+
+
+@pytest.mark.parametrize("spec", ["docs/specs/other.md", "docs/specs"])
 def test_the_spec_has_to_be_a_file_on_main(repo, log, spec):
     repo.on_branch("docs/specs/other.md", "only on the branch")
     refusal(repo, log, "no_spec", spec)
@@ -145,17 +154,19 @@ def test_a_git_that_hangs_is_git_failed_at_every_call(repo, log, tmp_path):
     assert task_ids(orders=log) == []
 
 
-def test_a_git_that_fails_itself_is_git_failed(repo, log, tmp_path):
-    """What is looked up before the check of the plan, and the plan itself."""
-    for failing in git_calls(repo, tmp_path)[:8]:
+def test_a_git_that_fails_itself_is_git_failed_at_every_call(repo, log, tmp_path):
+    calls = git_calls(repo, tmp_path)
+    assert {"show", "rev-parse", "cat-file", "diff"} == {cmd[1] for cmd in calls}
+    for failing in calls:
 
         def runner(cmd, failing=failing, **kwargs):
             if cmd == failing:
-                return Completed(returncode=128, stderr="fatal: bad object")
+                return Completed(returncode=128, stderr="fatal: bad\nobject\n")
             return repo(cmd, **kwargs)
 
         answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=log, runner=runner)
         assert answer["ok"] is False and answer["error"].startswith("git_failed: "), failing
+        assert answer["error"].endswith(": fatal: bad object"), failing
     assert task_ids(orders=log) == []
 
 
@@ -194,16 +205,19 @@ def test_a_changed_plan_can_be_approved_again(repo, log):
     assert (answer["reason"], answer["task_id"]) == ("plan_changed", second["task_id"])
 
 
+@pytest.mark.parametrize("hangs", [True, False])
 @pytest.mark.parametrize("late", [0, 1])
-def test_a_plan_git_cannot_read_is_an_error_and_no_change(repo, log, late):
-    """The plan on the branch and the approved one are read; either call may hang."""
+def test_a_plan_git_cannot_read_is_an_error_and_no_change(repo, log, late, hangs):
+    """The plan on the branch and the approved one are read; either call may hang or fail."""
     head = approve(repo, log)["head"]
-    hanging = ["git", "show", f"{('plan/shop', head)[late]}:{PLAN_FILE}"]
+    broken = ["git", "show", f"{('plan/shop', head)[late]}:{PLAN_FILE}"]
 
     def runner(cmd, **kwargs):
-        if cmd == hanging:
+        if cmd != broken:
+            return repo(cmd, **kwargs)
+        if hangs:
             raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
-        return repo(cmd, **kwargs)
+        return Completed(returncode=128, stderr="fatal: bad object")
 
     answer = next_result(repo.root, "shop", {}, orders_dir=log, runner=runner)
     assert answer["ok"] is False and answer["error"].startswith("git_failed: ")
```

`tests/test_dispatch.py`:

```diff
--- a/tests/test_dispatch.py
+++ b/tests/test_dispatch.py
@@ -1681,6 +1681,8 @@ def test_an_agent_name_over_32_characters_is_refused_before_any_pane(monkeypatch
 def test_an_agent_name_of_exactly_32_characters_still_dispatches(monkeypatch, tmp_path, capsys):
     root = tmp_path / "repo"
     write_role_fixture(root, "builder")
+    # No repository here: git finds no spec, and the target is the work branch.
+    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: None)
     seen = _spy_dispatch(monkeypatch)
     result = _line(
         [
```

`tests/test_dispatch_await.py`:

```diff
--- a/tests/test_dispatch_await.py
+++ b/tests/test_dispatch_await.py
@@ -1018,7 +1018,9 @@ def test_main_routes_from_and_after_through_to_the_event(main_root, capsys):
     assert order.after == first
 
 
-def test_main_routes_the_plan_fields_through_to_the_event(main_root, capsys):
+def test_main_routes_the_plan_fields_through_to_the_event(main_root, monkeypatch, capsys):
+    # No repository here: git finds no spec, and the target is the work branch.
+    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: None)
     code = main(
         [
             "order",
```

`tests/test_land.py`:

```diff
--- a/tests/test_land.py
+++ b/tests/test_land.py
@@ -18,10 +18,10 @@ from lean_herdr.orders.orderlog import append, read_events
 from lean_herdr.plan import land as module
 from lean_herdr.plan import landcopy
 from lean_herdr.plan.adopt import HUMAN
-from lean_herdr.plan.land import PROTECTED, hook_problem, landings, matches
+from lean_herdr.plan.land import PROTECTED, Lander, hook_problem, landings, matches
 from lean_herdr.plan.landcfg import LandSettings, land_settings
 from lean_herdr.plan.plancmd import main, next_result
-from lean_herdr.safety.scan import MARKER
+from lean_herdr.safety.scan import MARKER, ScanError
 from lean_herdr.settings import SettingsError, project_settings, settings_for
 from lean_herdr.workspace.checkcmd import workspace_check
 from tests.doubles import FakeProc, which_stub, write_vault
@@ -758,3 +758,14 @@ def test_wrong_arguments_are_answered_without_a_copy(monkeypatch, capsys, argv,
     monkeypatch.setattr(landcopy, "rerun", lambda _argv: pytest.fail("copied"))
     main(argv)
     assert says in json.loads(capsys.readouterr().out)["error"]
+
+
+@pytest.mark.parametrize(("owner", "step"), [(Lander, "land"), (Lander, "_push")])
+def test_git_failed_carries_the_words_of_git_on_one_short_line(world, monkeypatch, owner, step):
+    def broken(*_args, **_kwargs):
+        raise ScanError("git fetch exited 128: fatal: a\nfatal: b " + "x" * 999)
+
+    monkeypatch.setattr(owner, step, broken)
+    error = world.land()["error"]
+    assert error.startswith("git_failed: git fetch exited 128: fatal: a fatal: b x")
+    assert len(error) < 350
```

`tests/test_plan.py`:

```diff
--- a/tests/test_plan.py
+++ b/tests/test_plan.py
@@ -5,12 +5,14 @@ import pytest
 
 from lean_herdr.plan.plan import (
     BRANCH_FILES,
+    SAID_MAX,
     Finding,
     Plan,
     PlanError,
     Task,
     branch_findings,
     load_plan,
+    object_at,
     outline,
     plan_branch,
     plan_path,
@@ -84,6 +86,7 @@ def test_main_carries_the_plan_after_the_merge():
                 returncode=128, stderr="invalid object name"
             ),
             ("show", f"main:{PLAN_FILE}"): Completed(stdout=TEXT),
+            ("rev-parse",): Completed(returncode=1),
         }
     )
     assert read_source(ROOT, SLUG, runner=proc) == ("main", TEXT)
@@ -96,11 +99,35 @@ def test_an_explicit_ref_is_the_only_one_asked():
 
 
 def test_no_ref_carrying_the_plan_is_no_plan():
+    proc = FakeProc({("rev-parse",): Completed(returncode=1)}, default=Completed(returncode=128))
     with pytest.raises(PlanError) as caught:
-        read_source(ROOT, SLUG, runner=FakeProc(default=Completed(returncode=128)))
+        read_source(ROOT, SLUG, runner=proc)
     assert str(caught.value) == f"no_plan: plan/shop and main carry no {PLAN_FILE}"
 
 
+@pytest.mark.parametrize(
+    "looked_up",
+    [
+        Completed(stdout="b10b\n"),
+        Completed(returncode=128, stderr="fatal: bad object"),
+        Completed(returncode=1, stderr="fatal: bad object"),
+    ],
+)
+def test_a_plan_that_is_there_or_may_be_and_cannot_be_read_is_git_failed(looked_up):
+    broken = Completed(returncode=128, stderr="fatal: bad object")
+    proc = FakeProc({("rev-parse",): looked_up}, default=broken)
+    with pytest.raises(PlanError, match=r"^git_failed: .*: fatal: bad object$"):
+        read_source(ROOT, SLUG, runner=proc)
+
+
+def test_the_text_of_git_is_one_short_line():
+    broken = Completed(returncode=128, stderr="error: a\nfatal: b\n" + "x" * 999)
+    with pytest.raises(PlanError) as caught:
+        object_at(ROOT, "main:x", runner=FakeProc(default=broken))
+    said = str(caught.value).removeprefix("git_failed: cannot look up main:x: ")
+    assert said.startswith("error: a fatal: b x") and len(said) == SAID_MAX and said[-1] == "…"
+
+
 def test_outline_hands_the_plan_on_stdin_and_runs_in_the_root():
     seen = {}
 
@@ -315,7 +342,7 @@ def test_the_branch_must_carry_the_tooling():
     missing = BRANCH_FILES[1]
     proc = FakeProc(
         replies={
-            ("cat-file", "-e", f"plan/shop:{missing}"): Completed(returncode=128),
+            ("rev-parse", "--verify", "--quiet", f"plan/shop:{missing}"): Completed(returncode=1),
             ("diff", "--name-only"): Completed(stdout=""),
         }
     )
@@ -350,6 +377,13 @@ def test_a_branch_that_changes_the_tooling_is_refused():
     )
 
 
+@pytest.mark.parametrize("failing", ["rev-parse", "diff"])
+def test_a_branch_git_cannot_look_at_is_not_a_clean_one(failing):
+    broken = Completed(returncode=128, stderr="fatal: bad object")
+    with pytest.raises(PlanError, match=r"^git_failed: .*: fatal: bad object$"):
+        branch_findings(ROOT, plan_of(routed(1)), runner=FakeProc({(failing,): broken}))
+
+
 def test_a_plan_read_from_main_gets_no_branch_findings():
     proc = FakeProc()
     assert branch_findings(ROOT, plan_of(routed(1), ref="main"), runner=proc) == []
```

`tests/test_plancmd.py`:

```diff
--- a/tests/test_plancmd.py
+++ b/tests/test_plancmd.py
@@ -7,6 +7,7 @@ from lean_herdr.adapters.bus import BusError
 from lean_herdr.orders.orderlog import append, read_events
 from lean_herdr.orders.orders import Order, fold
 from lean_herdr.plan import plancmd
+from lean_herdr.plan.plan import BRANCH_FILES
 from lean_herdr.plan.plancmd import (
     PLAN_RULES_SUMMARY,
     BriefError,
@@ -71,8 +72,9 @@ class Repo:
     `files` maps `<ref>:<path>` to what `git show` prints; `outlines` maps a plan text to
     what `lean-md outline` prints for it -- a text without one gets lean-md 0.2.3's refusal.
     `lean-md render` echoes what it was asked for. `toplevel` is what `git rev-parse
-    --show-toplevel` prints; None makes it fail. Every other git call succeeds with nothing
-    on stdout: `cat-file -e` finds the file, `diff --name-only` names no change.
+    --show-toplevel` prints; None makes it fail. `git rev-parse --verify` finds what `files`
+    has and the tooling of every branch. Every other git call succeeds with nothing on
+    stdout: `diff --name-only` names no change.
     """
 
     def __init__(
@@ -105,6 +107,9 @@ class Repo:
                 if text is not None
                 else Completed(returncode=128, stderr="fatal: bad object")
             )
+        if cmd[:3] == ["git", "rev-parse", "--verify"] and ":" in cmd[-1]:
+            there = cmd[-1] in self.files or cmd[-1].partition(":")[2] in BRANCH_FILES
+            return Completed(stdout="b10b\n") if there else Completed(returncode=1)
         if cmd[:3] == ["git", "rev-parse", "--show-toplevel"]:
             if self.toplevel is None:
                 return Completed(returncode=128, stderr="fatal: not a git repository")
@@ -555,7 +560,7 @@ def test_renders_run_in_the_worktree_and_the_plan_is_read_in_the_root(tmp_path):
     assert renders == {"/wt/shop"}
     assert others == {"/repo"}
     kinds = {tuple(cmd[:2]) for cmd, _cwd in repo.calls}
-    assert {("git", "show"), ("lean-md", "outline"), ("git", "cat-file"), ("git", "diff")} <= kinds
+    assert {("git", "show"), ("lean-md", "outline"), ("git", "rev-parse"), ("git", "diff")} <= kinds
 
 
 def test_a_failing_render_names_the_file_and_the_phase(tmp_path):
```

`tests/test_release.py`:

```diff
--- a/tests/test_release.py
+++ b/tests/test_release.py
@@ -13,7 +13,8 @@ from lean_herdr.plan import release as module
 from lean_herdr.plan.land import Lander
 from lean_herdr.plan.landcfg import LandSettings
 from lean_herdr.plan.plancmd import next_result
-from lean_herdr.plan.release import main, release
+from lean_herdr.plan.release import Release, main, release
+from lean_herdr.safety.scan import ScanError
 from tests.landworld import BOTH, HOOK, World
 from tests.test_plancmd import order
 
@@ -347,3 +348,14 @@ def test_wrong_arguments_are_one_json_line(world, monkeypatch, capsys, argv, say
     assert main(argv) == 0
     answer = json.loads(capsys.readouterr().out)
     assert answer["ok"] is False and says in answer["error"]
+
+
+@pytest.mark.parametrize(("owner", "step"), [(Release, "release"), (module, "push")])
+def test_git_failed_carries_the_words_of_git_on_one_short_line(world, monkeypatch, owner, step):
+    def broken(*_args, **_kwargs):
+        raise ScanError("git fetch exited 128: fatal: a\nfatal: b " + "x" * 999)
+
+    monkeypatch.setattr(owner, step, broken)
+    error = call(world, approve=world.tip("dev"))["error"]
+    assert error.startswith("git_failed: git fetch exited 128: fatal: a fatal: b x")
+    assert len(error) < 350
```

`tests/test_target.py`:

```diff
--- a/tests/test_target.py
+++ b/tests/test_target.py
@@ -18,7 +18,7 @@ from lean_herdr.plan.plan import PlanError
 from lean_herdr.plan.plancmd import compose_brief, next_result, prereview_input
 from lean_herdr.plan.target import for_worktree, of_run, plan_orders, resolve
 from lean_herdr.settings import SettingsError, project_settings, settings_for
-from tests.doubles import write_vault
+from tests.doubles import Completed, write_vault
 from tests.gitrepo import SPEC, GitRepo
 from tests.test_plancmd import PLAN_FILE
 
@@ -145,6 +145,18 @@ def test_a_target_that_does_not_exist_is_refused_and_not_created(world):
     assert world.repo.git("branch", "--list", "gone") == ""
 
 
+def test_a_git_that_fails_names_no_target(world):
+    """Read as a missing spec, the run would go to the work branch whatever its cards say."""
+
+    def runner(cmd, **kwargs):
+        if cmd[1] == "show":
+            return Completed(returncode=128, stderr="fatal: bad object")
+        return world.repo(cmd, **kwargs)
+
+    with pytest.raises(PlanError, match=r"^git_failed: .*: fatal: bad object$"):
+        resolve(world.root, SPEC, runner=runner)
+
+
 def test_a_spec_that_stands_on_the_feature_branch_alone_is_found(world):
     world.repo.git("switch", "-q", "-c", "feat/big")
     world.repo.write("docs/specs/big.md", "---\ntasks: [b-1]\n---\n")
```

Run: `uv run pytest -q tests/test_plan.py` — Expected: FAIL (`ImportError`, `SAID_MAX`).

Run: `uv run pytest -q tests/test_adopt.py tests/test_target.py tests/test_land.py tests/test_release.py tests/test_plancmd.py tests/test_dispatch.py tests/test_dispatch_await.py`
— Expected: 13 failed: the new tests, and three that expect the new functions behind their doubles. About
45 s.

### Step 2 — implementation

`README.md`:

```diff
--- a/README.md
+++ b/README.md
@@ -80,9 +80,11 @@ The approval goes into the order log as a completed plan order, and `plan next`
 is refused while the branch or the plan on it is missing (`no_branch`, `no_plan`), `plan check` finds
 errors (`check_failed`, with the errors), neither the run's target nor the work branch carries the spec
 (`no_spec`), the slug has other orders than approvals (`orders_exist`), the target already carries the
-plan (`plan_merged`) or there is no single target (`branch_conflict`, `no_target_branch`).
-`git_failed` says nothing about any of them: git gave no answer in time or failed itself, so run the
-command again. When
+plan (`plan_merged`), there is no single target (`branch_conflict`, `no_target_branch`) or `--spec` names
+a file outside the repository (`spec_outside`).
+`git_failed` says nothing about any of them: git gave no answer in time or failed itself, and the answer
+ends with git's own words. `plan check` and `plan next` answer the same instead of taking such a plan for a
+missing or an unchanged one. When
 the plan on the branch changes before task 1 is ordered, `plan next` escalates with `plan_changed`: put
 the approved version back, or approve the new one with the same command; the newest approval counts.
 A plan is adopted by you or by your planning session; an agent of lean-herdr gets `human_only`, and
```

`lean_herdr/plan/adopt.py`:

```diff
--- a/lean_herdr/plan/adopt.py
+++ b/lean_herdr/plan/adopt.py
@@ -9,7 +9,6 @@ from __future__ import annotations
 
 import os
 import subprocess
-from collections.abc import Callable
 from pathlib import Path
 from typing import Any
 
@@ -18,13 +17,15 @@ from lean_herdr.orders.orders import Order
 from lean_herdr.plan.landcfg import land_settings
 from lean_herdr.plan.plan import (
     PlanError,
+    git_failed,
     load_plan,
+    object_at,
     plan_branch,
     plan_path,
+    read_at,
     run_git,
-    show,
 )
-from lean_herdr.plan.target import Target, of_run, read_spec, recorded
+from lean_herdr.plan.target import Target, of_run, recorded
 from lean_herdr.workers.dispatch import AGENT_ENV, ROLE_ENV
 
 #: Sender and addressee of an approval. No agent of lean-herdr runs under this name.
@@ -40,33 +41,6 @@ def _refused(code: str, why: str, **rest: Any) -> dict[str, Any]:
     return {"ok": False, "error": f"{code}: {why}", **rest}
 
 
-def _strict(runner: Any) -> Callable[..., Any]:
-    """`runner`, but a git that gives no answer is a PlanError and not a missing file."""
-
-    def run(cmd: list[str], **kwargs: Any) -> Any:
-        try:
-            return runner(cmd, **kwargs)
-        except (OSError, subprocess.SubprocessError, ValueError) as exc:
-            if cmd[0] != "git":
-                raise
-            why = f"git_failed: git {cmd[1]} gave no answer: {type(exc).__name__}"
-            raise PlanError(why) from exc
-
-    return run
-
-
-def _object(root: Path, name: str, *, runner: Any) -> str | None:
-    """The object git knows under `name`. None: there is none, which git says with exit 1.
-
-    Every other exit is git's own failure, a PlanError.
-    """
-    found = run_git(root, "rev-parse", "--verify", "--quiet", name, runner=runner)
-    if found is None or found.returncode not in (0, 1):
-        why = "" if found is None else " ".join((found.stderr or "").split())
-        raise PlanError(f"git_failed: cannot look up {name}: {why}")
-    return found.stdout.strip() if found.returncode == 0 else None
-
-
 def adopt(
     root: Path,
     slug: str,
@@ -82,12 +56,12 @@ def adopt(
     `orders` are this slug's orders. Approvals among them are no obstacle: until a task is
     ordered the human may approve a changed plan again, and the newest approval counts.
     Refusals: `plan_merged`, `orders_exist`, `no_branch`, `no_plan`, `no_spec`,
-    `check_failed` with the errors of `plan check`, `branch_conflict` and `no_target_branch`
-    from `target.resolve`, and `git_failed` when git gave no answer or failed itself: then
-    nobody knows whether anything is missing.
+    `check_failed` with the errors of `plan check`, `spec_outside`, `branch_conflict` and
+    `no_target_branch` from `target.recorded`, and `git_failed` when git gave no answer or
+    failed itself: then nobody knows whether anything is missing.
     """
     try:
-        return _adopt(root, slug, spec, data, orders, orders_dir=orders_dir, runner=_strict(runner))
+        return _adopt(root, slug, spec, data, orders, orders_dir=orders_dir, runner=runner)
     except PlanError as exc:
         return {"ok": False, "error": str(exc)}
 
@@ -108,35 +82,28 @@ def _adopt(
         Target(into, (into,), tuple(dict.fromkeys((into, cfg.work)))) if into else of_run([], cfg)
     )
     for ref in target.merged_in:
-        if _object(root, f"{ref}:{path}", runner=runner) is not None:
+        if object_at(root, f"{ref}:{path}", runner=runner) is not None:
             return _refused("plan_merged", f"{ref} already carries {path}")
     ids = [order.id for order in orders if not order.approved]
     if ids:
         return _refused("orders_exist", f"plan {slug} already has orders", task_ids=ids)
-    head = _object(root, f"refs/heads/{branch}^{{commit}}", runner=runner)
+    head = object_at(root, f"refs/heads/{branch}^{{commit}}", runner=runner)
     if head is None:
         return _refused("no_branch", f"there is no branch {branch}")
-    looked = (_object(root, f"{ref}:{spec}", runner=runner) for ref in target.spec_in)
+    looked = (object_at(root, f"{ref}:{spec}", runner=runner) for ref in target.spec_in)
     found = next(filter(None, looked), None)
-    # A directory is an object, too.
-    kind = run_git(root, "cat-file", "-t", found, runner=runner) if found else None
-    if kind is not None and kind.returncode != 0:
-        return _refused("git_failed", f"cannot read {spec}")
-    if kind is None or kind.stdout.strip() != "blob":
+    if found is not None:
+        # A directory is an object, too.
+        kind = run_git(root, "cat-file", "-t", found, runner=runner)
+        if kind is None or kind.returncode != 0:
+            raise git_failed(f"cannot read {spec}", kind)
+        found = found if kind.stdout.strip() == "blob" else None
+    if found is None:
         return _refused("no_spec", f"no {spec} on {' or '.join(target.spec_in)}")
-    if read_spec(root, spec, target.spec_in, runner=runner) is None:
-        # It is there. When the target was looked up it went unread, too, and so did its cards.
-        return _refused("git_failed", f"cannot read {spec}")
-    if _object(root, f"{head}:{path}", runner=runner) is None:
+    if object_at(root, f"{head}:{path}", runner=runner) is None:
         return _refused("no_plan", f"{branch} carries no {path}")
-    try:
-        # The commit, not the branch: what was checked is what gets approved.
-        plan = load_plan(root, slug, data, ref=head, merged=target.merged_in, runner=runner)
-    except PlanError as exc:
-        if not str(exc).startswith("no_plan:"):
-            raise
-        # The plan is there, as we just saw.
-        return _refused("git_failed", f"cannot read {path} at {head}")
+    # The commit, not the branch: what was checked is what gets approved.
+    plan = load_plan(root, slug, data, ref=head, merged=target.merged_in, runner=runner)
     if plan.errors:
         why = f"plan check finds {len(plan.errors)} errors in {path}"
         return _refused("check_failed", why, errors=[error.as_json() for error in plan.errors])
@@ -175,12 +142,11 @@ def plan_changed(
     if not plans or not plans[-1].approved or any(o.step == "implement" for o in orders):
         return False
     path, branch, head = plan_path(slug), plan_branch(slug), plans[-1].done_head
-    tip = run_git(root, "show", f"{branch}:{path}", runner=runner)
+    tip = read_at(root, branch, path, runner=runner)
     if tip is None:
-        raise PlanError(f"git_failed: cannot read {path} on {branch}")
-    if tip.returncode != 0:
         return False
-    approved = show(root, str(head), path, runner=runner)
-    if approved is None:
-        raise PlanError(f"git_failed: cannot read the approved {path} at {head}")
-    return approved != tip.stdout
+    approved = run_git(root, "show", f"{head}:{path}", runner=runner)
+    if approved is None or approved.returncode != 0:
+        # It was there when it was approved, so a missing one is a failure as well.
+        raise git_failed(f"cannot read the approved {path} at {head}", approved)
+    return approved.stdout != tip
```

`lean_herdr/plan/land.py`:

```diff
--- a/lean_herdr/plan/land.py
+++ b/lean_herdr/plan/land.py
@@ -24,7 +24,7 @@ from lean_herdr.orders.orders import COMMIT_RE, LAND, RELEASE, Order, fold, mess
 from lean_herdr.plan import landcopy
 from lean_herdr.plan.adopt import HUMAN, for_an_agent
 from lean_herdr.plan.landcfg import LandSettings
-from lean_herdr.plan.plan import plan_branch, plan_path, show
+from lean_herdr.plan.plan import one_line, plan_branch, plan_path, show
 from lean_herdr.plan.plancmd import next_answer
 from lean_herdr.plan.target import of_run, plan_orders
 from lean_herdr.safety.scan import (
@@ -604,7 +604,7 @@ class Lander:
             failed = {"ok": False, "error": str(exc), **rest, **done, **exc.rest}
             return {**failed, **self._branch_state()}
         except ScanError as exc:
-            failed = {"ok": False, "error": f"git_failed: {exc}", **rest, **done}
+            failed = {"ok": False, "error": f"git_failed: {one_line(str(exc))}", **rest, **done}
             return {**failed, **self._branch_state()}
         if landing.state != "completed":
             said = {"message": "landed" + (" and pushed" if done["pushed"] else "")}
@@ -662,4 +662,4 @@ def land(
     except LandError as exc:
         return {"ok": False, "error": str(exc), "merged": False, **exc.rest}
     except ScanError as exc:
-        return {"ok": False, "error": f"git_failed: {exc}", "merged": False}
+        return {"ok": False, "error": f"git_failed: {one_line(str(exc))}", "merged": False}
```

`lean_herdr/plan/plan.py`:

```diff
--- a/lean_herdr/plan/plan.py
+++ b/lean_herdr/plan/plan.py
@@ -25,6 +25,8 @@ REQUIRED_PHASES = ("constraints", "lanes")
 TASK_PHASE_RE = re.compile(r"task-([1-9][0-9]*)")
 
 GIT_TIMEOUT_S = 10.0
+#: The longest text of git in an answer.
+SAID_MAX = 300
 OUTLINE_TIMEOUT_S = 30.0
 
 #: What a worker renders or reads inside the plan branch's worktree (spec section 4).
@@ -118,11 +120,53 @@ def run_git(root: Path, *args: str, runner: Any) -> subprocess.CompletedProcess[
 
 
 def show(root: Path, ref: str, path: str, *, runner: Any = subprocess.run) -> str | None:
-    """`git show <ref>:<path>` -- None when the ref or the file is not there."""
+    """`git show <ref>:<path>` -- None when it is not there or git failed.
+
+    Only for a caller that may take a failure for a missing file. Others ask `read_at`.
+    """
     proc = run_git(root, "show", f"{ref}:{path}", runner=runner)
     return proc.stdout if proc is not None and proc.returncode == 0 else None
 
 
+def one_line(text: str) -> str:
+    """What git said, on one line of at most SAID_MAX characters."""
+    line = " ".join(text.split())
+    return line if len(line) <= SAID_MAX else line[: SAID_MAX - 1].rstrip() + "…"
+
+
+def git_failed(what: str, proc: subprocess.CompletedProcess[str] | None) -> PlanError:
+    """The error for a git command that failed itself, with git's own words."""
+    if proc is None:
+        return PlanError(f"git_failed: {what}: git gave no answer")
+    return PlanError(f"git_failed: {what}: {one_line(proc.stderr or f'exit {proc.returncode}')}")
+
+
+def object_at(root: Path, name: str, *, runner: Any) -> str | None:
+    """The object git knows under `name`. None: there is none, which git says with exit 1 alone.
+
+    Everything else is git's own failure, a PlanError.
+    """
+    proc = run_git(root, "rev-parse", "--verify", "--quiet", name, runner=runner)
+    if proc is not None and proc.returncode == 0:
+        return proc.stdout.strip()
+    if proc is None or proc.returncode != 1 or proc.stderr.strip():
+        raise git_failed(f"cannot look up {name}", proc)
+    return None
+
+
+def read_at(root: Path, ref: str, path: str, *, runner: Any = subprocess.run) -> str | None:
+    """`git show <ref>:<path>` -- None when it is not there, a PlanError when git failed.
+
+    `git show` ends both with the same exit code, so a second question tells them apart.
+    """
+    proc = run_git(root, "show", f"{ref}:{path}", runner=runner)
+    if proc is not None and proc.returncode == 0:
+        return proc.stdout
+    if proc is None or object_at(root, f"{ref}:{path}", runner=runner) is not None:
+        raise git_failed(f"cannot read {path} on {ref}", proc)
+    return None
+
+
 def spec_tasks(text: str) -> tuple[str, ...]:
     """`tasks` out of a spec's frontmatter: `[a-1, b-2]`, or one `- a-1` per line."""
     lines = text.removeprefix("\ufeff").splitlines()
@@ -161,7 +205,7 @@ def read_source(
     """
     refs = (ref,) if ref else (plan_branch(slug), *merged)
     for candidate in refs:
-        text = show(root, candidate, plan_path(slug), runner=runner)
+        text = read_at(root, candidate, plan_path(slug), runner=runner)
         if text is not None:
             return candidate, text
     raise PlanError(f"no_plan: {' and '.join(refs)} carry no {plan_path(slug)}")
@@ -372,13 +416,15 @@ def rule_findings(plan: Plan, data: dict[str, Any]) -> tuple[list[Finding], list
 def branch_findings(
     root: Path, plan: Plan, *, merged: Sequence[str] = MAIN, runner: Any = subprocess.run
 ) -> list[Finding]:
-    """What the plan branch lacks or changes that its workers need unchanged from its target."""
+    """What the plan branch lacks or changes that its workers need unchanged from its target.
+
+    PlanError when git cannot tell.
+    """
     if plan.ref in merged:
         return []
     errors: list[Finding] = []
     for path in BRANCH_FILES:
-        proc = run_git(root, "cat-file", "-e", f"{plan.ref}:{path}", runner=runner)
-        if proc is None or proc.returncode != 0:
+        if object_at(root, f"{plan.ref}:{path}", runner=runner) is None:
             errors.append(
                 Finding(
                     "missing_on_branch",
@@ -388,8 +434,9 @@ def branch_findings(
     proc = run_git(
         root, "diff", "--name-only", f"{merged[0]}...{plan.ref}", "--", *TOOLING_DIRS, runner=runner
     )
-    changed = proc.stdout.split() if proc is not None and proc.returncode == 0 else []
-    for path in changed:
+    if proc is None or proc.returncode != 0:
+        raise git_failed(f"cannot compare {plan.ref} with {merged[0]}", proc)
+    for path in proc.stdout.split():
         errors.append(
             Finding(
                 "branch_touches_tooling",
```

`lean_herdr/plan/plancmd.py`:

```diff
--- a/lean_herdr/plan/plancmd.py
+++ b/lean_herdr/plan/plancmd.py
@@ -36,9 +36,9 @@ from lean_herdr.plan.plan import (
     outline,
     plan_branch,
     plan_path,
+    read_at,
     read_source,
     run_git,
-    show,
     structure,
 )
 from lean_herdr.plan.planrun import next_step, task_summary
@@ -362,9 +362,9 @@ def next_answer(
     head, merged = {"ok": True, "target": target.branch}, target.merged_in
     # Origin counts as well: a human may have merged there, or pushed from another checkout.
     carriers = (*merged, f"refs/remotes/origin/{target.branch}")
-    if any(show(root, ref, plan_path(slug), runner=runner) is not None for ref in carriers):
-        return {**head, **next_step(None, orders, checks={}, merged=True)}, None
     try:
+        if any(read_at(root, ref, plan_path(slug), runner=runner) is not None for ref in carriers):
+            return {**head, **next_step(None, orders, checks={}, merged=True)}, None
         checks = _checks(root, slug, data, orders, merged=merged, runner=runner)
         changed = plan_changed(root, slug, orders, runner=runner)
     except PlanError as exc:
```

`lean_herdr/plan/release.py`:

```diff
--- a/lean_herdr/plan/release.py
+++ b/lean_herdr/plan/release.py
@@ -47,7 +47,7 @@ from lean_herdr.plan.land import (
     worktree_of,
 )
 from lean_herdr.plan.landcfg import LandSettings, land_settings
-from lean_herdr.plan.plan import plan_branch, plan_path, show, spec_tasks
+from lean_herdr.plan.plan import one_line, plan_branch, plan_path, show, spec_tasks
 from lean_herdr.safety.scan import HEADS, ScanError, _run, commit_of, git, is_ancestor, scan_range
 from lean_herdr.settings import SettingsError, project_settings
 from lean_herdr.workers.dispatch import UsageError, _Parser
@@ -312,7 +312,7 @@ class Release:
         except LandError as exc:
             return {"ok": False, "error": str(exc), **answer}
         except ScanError as exc:
-            return {"ok": False, "error": f"git_failed: {exc}", **answer}
+            return {"ok": False, "error": f"git_failed: {one_line(str(exc))}", **answer}
         if errors:
             return {"ok": False, "error": "; ".join(errors), **answer}
         if one.state != "completed":
@@ -383,7 +383,7 @@ def release(
     except LandError as exc:
         return {"ok": False, "error": str(exc), "released": False, **exc.rest}
     except ScanError as exc:
-        return {"ok": False, "error": f"git_failed: {exc}", "released": False}
+        return {"ok": False, "error": f"git_failed: {one_line(str(exc))}", "released": False}
 
 
 def build_parser() -> argparse.ArgumentParser:
```

`lean_herdr/plan/target.py`:

```diff
--- a/lean_herdr/plan/target.py
+++ b/lean_herdr/plan/target.py
@@ -7,7 +7,7 @@ run's first order records it, and from then on the log alone counts: agents neve
 from __future__ import annotations
 
 import subprocess
-from collections.abc import Iterable, Mapping, Sequence
+from collections.abc import Callable, Iterable, Mapping, Sequence
 from dataclasses import dataclass
 from pathlib import Path
 from typing import Any
@@ -18,7 +18,15 @@ from lean_herdr.board.vaultfs import VaultError
 from lean_herdr.orders.orderlog import read_events, state_dir, task_ids
 from lean_herdr.orders.orders import Order, fold
 from lean_herdr.plan.landcfg import LandSettings, land_settings
-from lean_herdr.plan.plan import PlanError, plan_branch, run_git, show, spec_tasks
+from lean_herdr.plan.plan import (
+    PlanError,
+    object_at,
+    plan_branch,
+    read_at,
+    run_git,
+    show,
+    spec_tasks,
+)
 
 #: The branch tags of every card, by its id.
 Tags = Mapping[str, tuple[str, ...]]
@@ -47,10 +55,18 @@ def of_run(orders: Iterable[Order], cfg: LandSettings) -> Target:
     return Target(branch, (branch,), tuple(dict.fromkeys((branch, cfg.work))))
 
 
-def read_spec(root: Path, spec: str, refs: Iterable[str], *, runner: Any) -> str | None:
-    """The spec out of the first of these branches that carries it."""
+def read_spec(
+    root: Path,
+    spec: str,
+    refs: Iterable[str],
+    *,
+    runner: Any,
+    read: Callable[..., str | None] = show,
+) -> str | None:
+    """The spec out of the first of these branches that carries it. `read_at` as `read`: a
+    PlanError when git fails, and not the next branch."""
     return next(
-        (text for ref in refs if (text := show(root, ref, spec, runner=runner)) is not None), None
+        (text for ref in refs if (text := read(root, ref, spec, runner=runner)) is not None), None
     )
 
 
@@ -80,17 +96,14 @@ def resolve(root: Path, spec: str, *, runner: Any = subprocess.run) -> str:
         # The name of the error alone: a decoding error would quote the note.
         raise PlanError(f"todo_unreadable: {type(exc).__name__}") from exc
     refs = dict.fromkeys([work, *sorted({name for names in tags.values() for name in names})])
-    text = read_spec(root, spec, refs, runner=runner)
+    text = read_spec(root, spec, refs, runner=runner, read=read_at)
     found = tagged(spec_tasks(text or ""), tags, work) or [work]
     if len(found) > 1:
         raise PlanError(f"branch_conflict: the cards of {spec} name {', '.join(found)}")
     (branch,) = found
-    if branch != LandSettings.main:
-        there = run_git(
-            root, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", runner=runner
-        )
-        if there is None or there.returncode != 0:
-            raise PlanError(f"no_target_branch: there is no branch {branch}; lean-herdr makes none")
+    there = branch == LandSettings.main or object_at(root, f"refs/heads/{branch}", runner=runner)
+    if not there:
+        raise PlanError(f"no_target_branch: there is no branch {branch}; lean-herdr makes none")
     return branch
 
 
@@ -106,7 +119,12 @@ def plan_orders(slug: str, *, orders_dir: str | Path) -> list[Order]:
 def recorded(
     root: Path, orders: Sequence[Order], spec: str | None, *, runner: Any = subprocess.run
 ) -> str | None:
-    """The target to write into a run's next order. None: the run is older than this record."""
+    """The target to write into a run's next order. None: the run is older than this record.
+
+    A spec outside the repository is a PlanError: git would only fail on its name.
+    """
+    if spec and not (root / spec).resolve().is_relative_to(root.resolve()):
+        raise PlanError(f"spec_outside: {spec} lies outside the repository")
     if orders:
         return next((order.target for order in orders if order.target), None)
     return resolve(root, spec, runner=runner) if spec else land_settings(root.name).work
```

Run: `uv run pytest -q tests/test_adopt.py tests/test_plan.py tests/test_plancmd.py tests/test_target.py tests/test_land.py tests/test_release.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_board_runs.py`
— Expected: PASS, about 50 s.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(README.md lean_herdr/plan/adopt.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py tests/test_adopt.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plan.py tests/test_plancmd.py tests/test_release.py tests/test_target.py)
@call gate(lean_herdr/plan/adopt.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py tests/test_adopt.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plan.py tests/test_plancmd.py tests/test_release.py tests/test_target.py)
@call commit("README.md lean_herdr/plan/adopt.py lean_herdr/plan/land.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py tests/test_adopt.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plan.py tests/test_plancmd.py tests/test_release.py tests/test_target.py", "fix(plan): tell a failing git from a missing file")
@phase-end
