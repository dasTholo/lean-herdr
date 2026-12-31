@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# Tasks as JSON with chains, a tag per project — lean-herdr plan

Spec: `docs/specs/2026-12-30-board-liste-tag-design.md` (German; tasks c-5, b-19)

## Goal

`lean-herdr board list` answers which tasks are open, begun and done, and what waits for what, as one JSON
line and without a change to anything. Each project of a vault may have a tag of its own below `#lh`. Three
leftovers of the run `cols-adopt` are closed.

## Architecture

- Task 1 (spec 3): `board/config.py` reads the optional `tag`, `board/todo.py` knows the family of tags and
  puts one of them on a line; `board/columns.py`, `board/solo.py` and `board/board.py` hand it through.
- Task 2 (spec 2): the new `board/listing.py` builds the list. `board/board.py` gets the subcommand and
  shares what a pass and the list have in common. `board/columns.py` gets `waiting`, the one rule for a
  dependency that is not settled. Prompt and permissions of `orch` follow.
- Task 3 (spec 4): `_refocus` in `workers/layout.py`, the git calls of `plan/adopt.py`, the README.

@phase "constraints"
## Global Constraints

Limits of the order, for every worker:

- Nobody runs `lean-herdr workspace up`, `lean-herdr workspace init`, `lean-herdr board` or `lean-herdr plan
  adopt` by hand. Nobody pushes, nobody merges, nobody uses `--force`.
- No worker opens the Obsidian vault or writes into it, and nobody moves a card by hand; only lean-herdr
  itself does. Tests use temporary directories.

Rules of the project:

- No file under `lean_herdr/` goes above 800 production lines (blank, comment and docstring lines do not
  count; never measure with `wc -l`). The largest one touched here is `workers/layout.py`, 444 after task 3.
- Everything written here is English. German words of the notes stand in
  `lean_herdr/templates/notes/de.toml` alone; tests take them from `texts()`.
- Gates: `uv run pytest`, `uv run ruff check`, `uv run ruff format --check lean_herdr tests`,
  `uv run ty check`.

Invariants of the spec:

- Not part of this: picking and working off cards, other conditions for the column `ready`, merging or
  pushing by itself, several orchestrators, dependencies on tasks of another project.
- `board list` only reads: no lock, no write to the todo, the memory or the history. Exit is always 0.
- "Settled" is one rule in one function, `columns.waiting`, for the column `ready` and for the list.
- Of the archive note only id, title and the date of `completion` leave the command, in errors too. The
  archive note is never rewritten.
- Without `tag` in the vault's `config.toml` everything stays as it was, with `#lh`.
- The list keeps the limit of four seconds for git and lean-md that `read_runs` has.

How to read the code blocks:

- A block under "new file" is the whole file.
- Any other block is a unified diff against the branch as the task before left it. Lines with `-` go, lines
  with `+` come, the others are context to find the place. The indentation of four spaces before the first
  character belongs to the plan, not to the file.
- All of it ran as it stands here: every task passes the gates on its own. If a place looks different in
  your worktree, stop and ask instead of guessing.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/solo.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_config.py tests/test_board_hooks.py tests/test_board_ids.py tests/test_board_todo.py")
## Task 1: a tag per project

Spec section 3.

**Files:** Modify `README.md`, `lean_herdr/board/board.py`, `lean_herdr/board/columns.py`, `lean_herdr/board/config.py`, `lean_herdr/board/solo.py`, `lean_herdr/board/todo.py`, `tests/test_board.py`, `tests/test_board_config.py`, `tests/test_board_hooks.py`, `tests/test_board_ids.py`, `tests/test_board_todo.py`.

**Interfaces — Produces:**

- `BoardPaths.tag: str = TAG`; `config.KEYS` stays the three required keys.
- `Todo.tag(task_id, tag=TAG)`, `Todo.add(section, task_id, title, done_when, tag=TAG)`,
  `todo.untagged(text) -> str`
- `settle(..., tag: str = TAG, today)`, `solo_note(views, tag=TAG)`, `write_solo(path, views, tag=TAG)`,
  `Pass.tag: str`

What the code decides where the spec leaves room:

- Letters are letters of any language (`\w`), as in Obsidian's tags.
- Only a code span quotes a tag. A tag inside a link or a field (`]` right behind it) is left alone.
- Punctuation behind a tag stays where it is, a closing parenthesis or double quote included:
  `#lh/old, text` becomes `#lh/new, text`, and `(see #lh/old)` becomes `(see #lh/new)`.
- An order's text may name another project's tag. The note of the single orders drops it, or the card would
  show up on that project's board.

### Step 1 — failing tests

`tests/test_board.py`:

    --- a/tests/test_board.py
    +++ b/tests/test_board.py
    @@ -106,4 +106,25 @@ def test_a_pass_moves_the_card_of_a_run_and_answers_what_it_did(root, todo):


    +def test_a_board_with_a_tag_of_its_own_sets_it_everywhere(monkeypatch, tmp_path, root, todo, say):
    +    archive, solo = todo.with_name("Archive.md"), todo.with_name("Solo.md")
    +    archive.write_text("- [x] secret #lh  [id:: b-7]\n", encoding="utf-8")
    +    order(state_dir(root), "o-1", None, plan=None)
    +    say("sync")
    +    before = todo.read_text(encoding="utf-8")
    +    assert before.count("#lh  [") == 3 and " #lh  [id:: o-1]" in solo.read_text(encoding="utf-8")
    +    write_vault(monkeypatch, tmp_path, f'{TABLE}tag = "#lh/repo"\n')
    +    assert say("sync")["moved"] == []
    +    text = todo.read_text(encoding="utf-8")
    +    assert text == before.replace("#lh  [", "#lh/repo  [")
    +    assert " #lh/repo  [id:: o-1]" in solo.read_text(encoding="utf-8")
    +    written = todo.stat().st_mtime_ns
    +    say("sync")
    +    assert todo.stat().st_mtime_ns == written, "a second pass writes nothing"
    +    assert archive.read_text(encoding="utf-8") == "- [x] secret #lh  [id:: b-7]\n"
    +    added = say("add", "--section", "B Surface", "--title", "New", "--done-when", "it runs")
    +    assert f"- [ ] New #lh/repo  [id:: {added['id']}]\n" in todo.read_text(encoding="utf-8")
    +    assert say("show", added["id"])["title"] == "New"
    +
    +
     def test_only_an_answer_about_the_run_says_what_its_spec_lacks(root):
         order(state_dir(root), "o-1", "plan", spec=SPEC)

`tests/test_board_config.py`:

    --- a/tests/test_board_config.py
    +++ b/tests/test_board_config.py
    @@ -24,4 +24,29 @@ def test_the_three_notes_lie_in_the_vault(monkeypatch, tmp_path):


    +@pytest.mark.parametrize("tag", ["#lh", "#lh/noo-kugel", "#lh/lean-herdr_2", "#lh/2b", "#lh/7-"])
    +def test_a_board_may_have_a_tag_of_its_own(monkeypatch, tmp_path, tag):
    +    write_vault(monkeypatch, tmp_path, TABLE)
    +    paths = board_paths("repo")
    +    assert paths is not None and paths.tag == "#lh"
    +    write_vault(monkeypatch, tmp_path, f'{TABLE}tag = "{tag}"\n')
    +    paths = board_paths("repo")
    +    assert paths is not None and paths.tag == tag
    +
    +
    +@pytest.mark.parametrize(
    +    "tag",
    +    [
    +        *("", "lh", "#other", "#lhx", "#lh/", "#lh/2026", "#lh/a/b", "#lh/a b", "#lh/a.b", " #lh"),
    +        5,
    +    ],
    +)
    +def test_a_wrong_tag_is_named_with_its_key(monkeypatch, tmp_path, tag):
    +    # A string in single quotes reads the same in TOML and in Python.
    +    target = write_vault(monkeypatch, tmp_path, f"{TABLE}tag = {tag!r}\n")
    +    with pytest.raises(SettingsError) as caught:
    +        board_paths("repo")
    +    assert str(caught.value).startswith(f"{target}: board.repo.tag: {tag!r} is neither #lh nor ")
    +
    +
     def test_no_vault_and_no_table_mean_no_board(monkeypatch, tmp_path):
         assert board_paths("repo") is None

`tests/test_board_hooks.py`:

    --- a/tests/test_board_hooks.py
    +++ b/tests/test_board_hooks.py
    @@ -117,5 +117,5 @@ def test_the_note_keeps_every_open_order_and_the_newest_finished_ones(root, lean
             created(root, f"o-a{number:02}")
             ended(root, f"o-a{number:02}", "completed", at=f"2026-12-30T11:{number:02}:00Z")
    -    created(root, "o-b1", "still\nopen", step="review")
    +    created(root, "o-b1", "still\nopen #lh/other", step="review")
         created(root, "o-b2", plan="x", step="plan")
         assert hooks.refresh(root=root) == []

`tests/test_board_ids.py`:

    --- a/tests/test_board_ids.py
    +++ b/tests/test_board_ids.py
    @@ -82,2 +82,5 @@ def test_what_cannot_be_read_is_named_and_the_rest_still_counts(monkeypatch, tmp
         first, second = read().problems
         assert "bad_note_name" in first and "board.third needs exactly the keys" in second
    +    write_vault(monkeypatch, tmp_path, f'{BOTH}tag = "#other"\n')
    +    (problem,) = read().problems
    +    assert problem.startswith("ids_unreadable: ") and "board.other.tag: '#other'" in problem

`tests/test_board_todo.py`:

    --- a/tests/test_board_todo.py
    +++ b/tests/test_board_todo.py
    @@ -77,7 +77,38 @@ def test_the_tag_goes_between_text_and_fields_once():
             todo.tag(task_id)
         assert todo.text == once
    -    other = Todo("- [ ] text #lh/sub  [id:: a-1]")
    -    other.tag("a-1")
    -    assert other.text == "- [ ] text #lh/sub #lh  [id:: a-1]"
    +
    +
    +@pytest.mark.parametrize(
    +    ("text", "tagged"),
    +    [
    +        ("t  [id:: a-1]", "t #lh/new  [id:: a-1]"),
    +        ("t #lh  [id:: a-1]", "t #lh/new  [id:: a-1]"),
    +        ("a #lh/old b  [id:: a-1]", "a #lh/new b  [id:: a-1]"),
    +        ("a #lh/old/deep, b  [id:: a-1]", "a #lh/new, b  [id:: a-1]"),
    +        ("(see #lh/old) b  [id:: a-1]", "(see #lh/new) b  [id:: a-1]"),
    +        ('say "a #lh/old" b  [id:: a-1]', 'say "a #lh/new" b  [id:: a-1]'),
    +        ("a #lh b #lh/old c  [id:: a-1] #lh", "a #lh/new b c  [id:: a-1]"),
    +        ("t  [id:: a-1] #lh/old ^b1", "t  [id:: a-1] #lh/new ^b1"),
    +        ("t #lhx #lh-x #own/lh  [id:: a-1]", "t #lhx #lh-x #own/lh #lh/new  [id:: a-1]"),
    +        ("see `#lh`  [id:: a-1]", "see `#lh` #lh/new  [id:: a-1]"),
    +        ("see ` #lh ` #lh  [id:: a-1]", "see ` #lh ` #lh/new  [id:: a-1]"),
    +        ("``a ` #lh `` b  [id:: a-1]", "``a ` #lh `` b #lh/new  [id:: a-1]"),
    +        ("one ` #lh tick  [id:: a-1]", "one ` #lh/new tick  [id:: a-1]"),
    +    ],
    +)
    +def test_a_line_carries_one_tag_of_the_family(text, tagged):
    +    todo = Todo(f"- [ ] {text}\n")
    +    todo.tag("a-1", "#lh/new")
    +    assert todo.text == f"- [ ] {tagged}\n"
    +    todo.tag("a-1", "#lh/new")
    +    assert todo.text == f"- [ ] {tagged}\n", "a second pass changes nothing"
    +
    +
    +def test_a_title_carries_no_tag_of_the_family():
    +    note = "- [ ] Fix `#lh` #lh/old, now #own #lh  [id:: a-1]\n"
    +    assert Todo(note).cards["a-1"].title == "Fix `#lh`, now #own"
    +    todo = Todo("## A\n")
    +    todo.add("A", "a-1", "Fix #lh/old now", "it runs", "#lh/new")
    +    assert "- [ ] Fix #lh/new now  [id:: a-1]\n" in todo.text



Run: `uv run pytest -q tests/test_board.py tests/test_board_config.py tests/test_board_hooks.py tests/test_board_ids.py tests/test_board_todo.py` — Expected: 33 failed, 106 passed.

### Step 2 — implementation

`lean_herdr/board/board.py`:

    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -62,4 +62,6 @@ class Pass:
         runs: Runs
         today: str
    +    #: The tag every card of this board carries.
    +    tag: str
         #: Orders whose log cannot be read: the pass goes on without them.
         damaged: list[str] = field(default_factory=list)
    @@ -148,4 +150,5 @@ def update_todo(
             runs=read_runs(views, project_settings(root), root=root, runner=runner),
             today=datetime.now().astimezone().date().isoformat(),
    +        tag=paths.tag,
             damaged=[view.order.id for view in views if _damaged(view)],
         )
    @@ -164,4 +167,5 @@ def update_todo(
                 unknown=set(filter(state.runs.is_unknown, state.todo.cards)),
                 doubled=state.doubled,
    +            tag=state.tag,
                 today=state.today,
             )
    @@ -200,5 +204,5 @@ def run_board(
             views = all_views(orders_dir=orders_dir, herdr=herdr)
             try:
    -            write_solo(paths.solo, views)
    +            write_solo(paths.solo, views, paths.tag)
                 failed = []
             except (VaultError, OSError, UnicodeError) as exc:
    @@ -268,5 +272,5 @@ def add_card(section: str, name: str, done_when: str, prefix: str | None = None)
             try:
                 task_id = state.todo.next_id(section, (*state.ids.taken, *state.memory), prefix)
    -            state.todo.add(section, task_id, name, done_when)
    +            state.todo.add(section, task_id, name, done_when, state.tag)
             except TodoError as exc:
                 return {"ok": False, "error": str(exc)}

`lean_herdr/board/columns.py`:

    --- a/lean_herdr/board/columns.py
    +++ b/lean_herdr/board/columns.py
    @@ -11,5 +11,5 @@ from typing import Any

     from lean_herdr.board.texts import texts
    -from lean_herdr.board.todo import Card, Cards, Todo
    +from lean_herdr.board.todo import TAG, Card, Cards, Todo

     OPEN, READY, WORKING, PREPUSH, ACCEPTANCE, DONE, DROPPED = " ", ">", "/", "p", "a", "x", "-"
    @@ -234,4 +234,5 @@ def settle(
         unknown: Collection[str] = (),
         doubled: Mapping[str, Sequence[str]] | None = None,
    +    tag: str = TAG,
         today: str,
     ) -> list[Change]:
    @@ -242,8 +243,9 @@ def settle(
         task carries too, with the notes it stands in: nobody can tell which one a run or a move
         means, so they stay where they are, and what happened meanwhile is judged afterwards.
    +    `tag` is the board's own: every card carries it.
         """
         changes: list[Change] = []
         for task_id in list(todo.cards):
    -        todo.tag(task_id)
    +        todo.tag(task_id, tag)
             decision = task_id.startswith(DECISION)
             others = (doubled or {}).get(task_id, ())

`lean_herdr/board/config.py`:

    --- a/lean_herdr/board/config.py
    +++ b/lean_herdr/board/config.py
    @@ -3,8 +3,10 @@
     from __future__ import annotations

    -from dataclasses import dataclass, fields
    +import re
    +from dataclasses import dataclass
     from pathlib import Path
     from typing import Any

    +from lean_herdr.board.todo import TAG
     from lean_herdr.board.vaultfs import VaultError, inside
     from lean_herdr.settings import SettingsError, vault_dir, vault_tables
    @@ -13,12 +15,17 @@ from lean_herdr.settings import SettingsError, vault_dir, vault_tables
     @dataclass(frozen=True)
     class BoardPaths:
    -    """The three notes of one board, each inside the vault."""
    +    """The three notes of one board, each inside the vault, and the tag of its cards."""

         todo: Path
         archive: Path
         solo: Path
    +    tag: str = TAG


    -KEYS = tuple(f.name for f in fields(BoardPaths))
    +#: The keys every table needs. `tag` may stand beside them.
    +KEYS = ("todo", "archive", "solo")
    +#: One level below `#lh` at most: `tag includes #lh` finds every project, `#lh/<name>` one. Digits
    +#: alone are no tag to Obsidian.
    +_TAG = re.compile(rf"{TAG}(?:/(?=.*[^\d])[\w-]+)?")


    @@ -36,13 +43,18 @@ def _boards() -> tuple[Path, Path, dict[str, Any]] | None:

     def _paths(vault: Path, path: Path, repo: str, table: object) -> BoardPaths:
    -    if not isinstance(table, dict) or set(table) != set(KEYS):
    +    if not isinstance(table, dict) or set(table) - {"tag"} != set(KEYS):
             raise SettingsError(f"{path}: board.{repo} needs exactly the keys {list(KEYS)}")
    -    for key, value in table.items():
    +    notes = {key: value for key, value in table.items() if key != "tag"}
    +    for key, value in notes.items():
             if not isinstance(value, str) or not value.endswith(".md"):
                 raise SettingsError(f"{path}: board.{repo}.{key}: {value!r} is no path of a note")
    -    if len(set(table.values())) != len(KEYS):
    +    if len(set(notes.values())) != len(KEYS):
             # `solo` is written whole from the log: on the todo's path it would replace the todo.
             raise SettingsError(f"{path}: board.{repo}: {list(KEYS)} must name different notes")
    -    return BoardPaths(**{key: inside(vault, "", value.split("/")) for key, value in table.items()})
    +    tag = table.get("tag", TAG)
    +    if not isinstance(tag, str) or not _TAG.fullmatch(tag):
    +        raise SettingsError(f"{path}: board.{repo}.tag: {tag!r} is neither {TAG} nor {TAG}/<name>")
    +    found = {key: inside(vault, "", value.split("/")) for key, value in notes.items()}
    +    return BoardPaths(**found, tag=tag)



`lean_herdr/board/solo.py`:

    --- a/lean_herdr/board/solo.py
    +++ b/lean_herdr/board/solo.py
    @@ -13,5 +13,5 @@ from lean_herdr.board.overview import OrderView
     from lean_herdr.board.runs import question_of, trouble_of
     from lean_herdr.board.texts import clean, texts
    -from lean_herdr.board.todo import TAG
    +from lean_herdr.board.todo import TAG, untagged
     from lean_herdr.board.vaultfs import VaultError, write_note

    @@ -22,5 +22,5 @@ FINISHED_MAX = 20


    -def _card(view: OrderView) -> list[str]:
    +def _card(view: OrderView, tag: str) -> list[str]:
         order, line = view.order, texts()["line"]
         # A failed order is dropped like a canceled one; the trouble below it tells them apart.
    @@ -28,7 +28,7 @@ def _card(view: OrderView) -> list[str]:
         step = clean(order.step or texts()["solo"]["no_step"])
         date = f"  [completion:: {view.events[-1].at[:10]}]" if mark == DONE else ""
    -    rows = [
    -        f"- [{mark}] {step}: {clean(order.description, TITLE_MAX)} {TAG}  [id:: {order.id}]{date}"
    -    ]
    +    # An order may name another project's tag: its card belongs to this board alone.
    +    text = untagged(clean(order.description, TITLE_MAX))
    +    rows = [f"- [{mark}] {step}: {text} {tag}  [id:: {order.id}]{date}"]
         question, trouble = question_of(view), trouble_of(view)
         if question is not None:
    @@ -39,5 +39,5 @@ def _card(view: OrderView) -> list[str]:


    -def solo_note(views: Sequence[OrderView]) -> str:
    +def solo_note(views: Sequence[OrderView], tag: str = TAG) -> str:
         """The whole note. `views` newest first, as `overview.all_views` hands them."""
         mine = [view for view in views if view.events and view.order.plan is None]
    @@ -45,9 +45,9 @@ def solo_note(views: Sequence[OrderView]) -> str:
         finished.sort(key=lambda view: view.events[-1].at, reverse=True)
         shown = [view for view in mine if view.order.is_open] + finished[:FINISHED_MAX]
    -    rows = [row for view in shown for row in _card(view)]
    +    rows = [row for view in shown for row in _card(view, tag)]
         return "\n".join([texts()["solo"]["intro"], "", *rows, ""])


    -def write_solo(path: Path, views: Sequence[OrderView]) -> bool:
    +def write_solo(path: Path, views: Sequence[OrderView], tag: str = TAG) -> bool:
         """Bring the note up to date. True: written.

    @@ -55,5 +55,5 @@ def write_solo(path: Path, views: Sequence[OrderView]) -> bool:
         vault's config.toml must not cost it.
         """
    -    text = solo_note(views)
    +    text = solo_note(views, tag)

         def build(old: str | None) -> str:

`lean_herdr/board/todo.py`:

    --- a/lean_herdr/board/todo.py
    +++ b/lean_herdr/board/todo.py
    @@ -14,5 +14,6 @@ from dataclasses import dataclass
     from lean_herdr.board.texts import texts

    -#: The tag the board filters on: subtasks do not carry it and are no cards (spec 3).
    +#: The tag a board filters on, unless its project has one of its own below it: `#lh/<name>`.
    +#: Subtasks do not carry it and are no cards.
     TAG = "#lh"
     #: The mark of a task that is done: what a dependency on it asks for.
    @@ -33,5 +34,10 @@ _LAST = re.compile(rf"\s*(?:{_ONE_FIELD}|(?<!\S)#[^\s#\[\]`]+|(?<!\S)\^[A-Za-z0-
     #: not: apostrophes around an id would silence the warning that its task is no card.
     _QUOTED = re.compile(r"""(`+).*?\1|(?<!\w)"[^"]*"(?!\w)|„.*?[“”]|“.*?”|«.*?»|».*?«""")
    -_TAGGED = re.compile(rf"(?<!\S){TAG}(?!\S)")
    +#: A code span, which only quotes, or a tag of our family with the space before it: `#lh` and
    +#: all below it. Punctuation behind a tag is none of it.
    +_FAMILY = re.compile(
    +    r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)"
    +    rf"|(\s*)(?<!\S){TAG}(?:/[^\s,.;:!?#\[\]()`\"]*)?(?=[,.;:!?)\"]*(?:\s|$))"
    +)
     _HEADING = re.compile(r"(#{1,6}) +(.*?)\s*")
     _FENCE = re.compile(r"(`{3,}|~{3,})")
    @@ -132,5 +138,5 @@ class Todo:
                 id=task_id,
                 mark=mark,
    -            title=" ".join(_TAGGED.sub("", body[:at] + _FIELD.sub("", body[at:])).split()),
    +            title=" ".join(untagged(body[:at] + _FIELD.sub("", body[at:])).split()),
                 depends=tuple(filter(None, re.split(r"[,\s]+", depends[1]))) if depends else (),
                 done_when=self._behind(words["done_when"], start + 1, end),
    @@ -156,15 +162,17 @@ class Todo:
             self._parse()

    -    def tag(self, task_id: str) -> None:
    -        """Set the tag behind the text and before the fields, unless the line carries it.
    +    def tag(self, task_id: str, tag: str = TAG) -> None:
    +        """Make `tag` the one tag of our family on the line.

    -        On every task with this id, like `put_lines`."""
    +        It takes the place of the first one there; without one it goes behind the text and
    +        before the fields. On every task with this id, like `put_lines`."""
             for card in self._twins[task_id]:
                 line = self._lines[card.start]
    -            if _TAGGED.search(line):
    +            if any(not found[1] for found in _FAMILY.finditer(line)):
    +                self._lines[card.start] = _retagged(line, tag)
                     continue
                 first = _FIELD.search(line, _fields_at(line))
                 at = first.start() if first is not None else len(line)
    -            tagged = f"{line[:at].rstrip()} {TAG}  {line[at:].lstrip()}".rstrip()
    +            tagged = f"{line[:at].rstrip()} {tag}  {line[at:].lstrip()}".rstrip()
                 self._lines[card.start] = tagged
             self._parse()
    @@ -262,13 +270,15 @@ class Todo:
             return f"{prefix}-{max(numbers, default=0) + 1}"

    -    def add(self, section: str, task_id: str, title: str, done_when: str) -> None:
    +    def add(self, section: str, task_id: str, title: str, done_when: str, tag: str = TAG) -> None:
             """An open task at the end of the section."""
             found = self._section(section)
             last = max(n for n in range(found.start, found.end) if n == found.start or self._full(n))
             lines = [
    -            f"- [ ] {title} {TAG}  [id:: {task_id}]",
    +            f"- [ ] {title}  [id:: {task_id}]",
                 f"\t- {texts()['todo']['done_when']} {done_when}",
             ]
             self._insert(last + 1, ["", *lines] if last == found.start else lines)
    +        # Not written above: the title may carry a tag of the family already.
    +        self.tag(task_id, tag)

         def _full(self, number: int) -> bool:
    @@ -290,4 +300,21 @@ def _outside_code(lines: Iterable[str]) -> Iterator[tuple[int, str]]:


    +def _retagged(text: str, tag: str | None) -> str:
    +    """`text` with `tag` in the place of the first tag of our family and without any other."""
    +    left = [] if tag is None else [tag]
    +
    +    def put(found: re.Match[str]) -> str:
    +        if found[1]:
    +            return found[0]
    +        return found[2] + left.pop() if left else ""
    +
    +    return _FAMILY.sub(put, text)
    +
    +
    +def untagged(text: str) -> str:
    +    """`text` without any tag of our family. What a code span quotes stays."""
    +    return _retagged(text, None)
    +
    +
     def _fields_at(body: str) -> int:
         """Where the task's own fields start: the run of fields, tags and a block link that ends

Run: `uv run pytest -q tests/test_board.py tests/test_board_config.py tests/test_board_hooks.py tests/test_board_ids.py tests/test_board_todo.py` — Expected: PASS.

### Step 3 — README

`README.md`:

    --- a/README.md
    +++ b/README.md
    @@ -346,6 +346,8 @@ repository, by the name of its directory:
         archive = "Project/Archive.md"      # read for its ids alone
         solo = "Project/Single orders.md"   # written whole by lean-herdr
    +    tag = "#lh/<name>"                  # optional; without it `#lh`

    -All three keys are required, and all three paths lie in the vault. Create the archive note before you
    +The three paths are required, and all of them lie in the vault. `tag` is `#lh` or exactly one level
    +below it, `#lh/<name>`: letters, digits, `-` and `_`, and not digits alone. Create the archive note before you
     enter the table; it may be empty. While it is missing, every pass warns (`ids_unreadable`) and `board
     add` refuses. A repository without a table has
    @@ -386,6 +388,8 @@ up`, and when a wait ends with `agent_gone`. A card you moved stays if its colum
     more. Otherwise it comes back, and a line below it says what is missing. Below a task lean-herdr keeps
     at most four lines of its own: the run, a question, a trouble and that reason. Every other line is
    -yours, and so are tasks without an id, subtasks and `ent-` tasks. It also sets the tag `#lh`, which
    -the board filters on.
    +yours, and so are tasks without an id, subtasks and `ent-` tasks. It also sets the board's
    +`tag`, on `ent-` tasks too. A tag `#lh` or one below `#lh/` that stands there already is replaced in its
    +place, and several of them become one; every other tag is yours, and so is what a code span quotes. The
    +archive note is never rewritten.

         lean-herdr board sync                               # one pass by hand
    @@ -411,5 +415,7 @@ under `lean-herdr/<repo>/` in lean-ctx's data directory.

     In Obsidian the plugin "Tasks Kanban" shows the board, on top of the Tasks plugin. Add `>`, `p` and
    -`a` as custom statuses there, and filter the board on the two notes and on `tag includes #lh`.
    +`a` as custom statuses there, and filter the board on the two notes and on the tag.
    +`tag includes #lh/<name>` shows one project, `tag includes #lh` every project of the vault, whatever
    +tag each one has: for a board of all of them, filter on the notes of all of them.

     ## Keeping the model current

### Step 4 — gates

Run: `uv run ty check` — Expected: `All checks passed!`

@call verify(lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/solo.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_config.py tests/test_board_hooks.py tests/test_board_ids.py tests/test_board_todo.py)
@call gate(lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/solo.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_config.py tests/test_board_hooks.py tests/test_board_ids.py tests/test_board_todo.py)
@call commit("README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/solo.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_config.py tests/test_board_hooks.py tests/test_board_ids.py tests/test_board_todo.py", "feat(board): give each project a tag of its own")
@phase-end

@phase "task-2"
@call route(implement, core, ".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc tests/test_board_list.py tests/test_roles.py tests/test_worker_permissions.py")
## Task 2: `lean-herdr board list`

Spec section 2.

**Files:** Create `lean_herdr/board/listing.py`, `tests/test_board_list.py`. Modify
`.lean-ctx/lean-herdr/claude/orchestrator.json`, `.lean-ctx/lean-herdr/roles/orchestrator.md`, `.lean-ctx/lean-herdr/templates.lock.json`, `README.md`, `lean_herdr/board/board.py`, `lean_herdr/board/columns.py`, `lean_herdr/board/todo.py`, `lean_herdr/templates/claude/orchestrator.json`, `lean_herdr/templates/opencode.jsonc`, `lean_herdr/templates/roles/orchestrator.md`, `opencode.jsonc`, `tests/test_roles.py`, `tests/test_worker_permissions.py`.

**Interfaces — Consumes (task 1):** `Pass.tag`, `BoardPaths.tag`.

**Interfaces — Produces:**

- `listing.list_tasks(*, root, column=None, section=None, archive=False, runner=subprocess.run) -> dict`
- `columns.waiting(card, cards) -> list[str]`
- `Card.completion: str | None`, `Todo.inside(section) -> list[Card]`, `Todo.heading(card) -> str | None`
- `board.look(paths, views, *, root, runner) -> Pass`, `board.all_warnings(state, only)` (was `_warnings`),
  `board.no_column(name) -> str`, `board.run_json(run) -> dict | None`

`listing` builds on `board`, so `board` imports it inside `_run` and not at the top.

What the code decides where the spec leaves room:

- Order in a chain: every task is followed by its own chain before the next one comes. That is the order of
  the spec's example (`c-2`, `c-1`, `c-3`, `e-7`); a list level by level would put `c-1` last.
- An id that stands on two cards has one entry, that of the first card, and the warning `duplicate_id`.
- A mark that is no column is counted under its own name, `[?]`, as `board show` prints it.
- Cycles are not listed one by one: there can be more of them than any search gets through. Each group of
  tasks that all depend on each other has one warning with one shortest cycle of the group, and so has a
  task that depends on itself. The design session put this in place of "jeder Kreis einmal" (spec section
  2, rule 5); the spec is corrected on main after this run. Review the code against this line.
- Every walk along the dependencies is a loop and no recursion, so a long chain does not end it.
- A todo or archive note that cannot be read is `todo_unreadable` or `archive_unreadable` with the kind of
  the error alone: the text of a decoding error quotes the note.

### Step 1 — failing tests

`tests/test_board_list.py` (new file):

    """`lean-herdr board list`: the tasks, their chains and warnings, and that it only reads."""

    import json
    import subprocess
    from itertools import pairwise

    import pytest

    from lean_herdr.board import board as module
    from lean_herdr.board.columns import ACCEPTANCE, COLUMNS, DONE, DROPPED, OPEN, WORKING, title
    from lean_herdr.board.listing import list_tasks
    from lean_herdr.board.texts import texts
    from lean_herdr.orders.orderlog import state_dir
    from tests.doubles import which_stub, write_vault
    from tests.test_board import OTHER, SPEC, TABLE, git
    from tests.test_plancmd import PLAN_FILE, order

    TODO = """\
    - [ ] Above  [id:: z-1]

    ## A Runtime

    - [ ] one `#lh` #lh  [id:: a-1]
    - [ ] two #lh  [id:: a-2]  [dependsOn:: a-1, a-9]
    - [x] three #lh  [id:: a-3]  [dependsOn:: a-1]
    \t- [ ] below  [id:: a-30]  [dependsOn:: a-1]

    ### Deeper

    - [/] four #lh  [id:: a-4]  [dependsOn:: b-2, a-30, a-2, a-3]

    ## B Surface

    - [-] five #lh  [id:: b-1]
    - [ ] six #lh  [id:: b-2]  [dependsOn:: b-1]
    - [ ] Hooks #lh  [id:: ent-4]  [dependsOn:: a-4]
    """
    ARCHIVE = """\
    # Private words

    - [x] Old #lh  [id:: a-9]  [completion:: 2026-12-01]
    \t- private words
    - [x] Older  [id:: a-8]  [completion:: private words]
    - [-] private words without an id
    """


    @pytest.fixture
    def lean(tmp_path, monkeypatch):
        """The board's folder in a vault under tmp_path, of the repository `tmp_path / "repo"`."""
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setattr("shutil.which", which_stub(False))
        folder = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
        folder.mkdir()
        (folder / "Todo.md").write_text(TODO, encoding="utf-8")
        (folder / "Archive.md").write_text(ARCHIVE, encoding="utf-8")
        (tmp_path / "repo").mkdir()
        monkeypatch.setattr(module, "canonical_root", lambda: tmp_path / "repo")
        return folder


    @pytest.fixture
    def root(lean, tmp_path):
        return tmp_path / "repo"


    @pytest.fixture
    def say(lean, capsys):
        def run(*argv):
            assert module.main(["list", *argv]) == 0
            out = capsys.readouterr().out
            assert out.count("\n") == 1, out
            return json.loads(out)

        return run


    def write(lean, *lines):
        """A todo of these tasks: `a-1` alone, or `a-1 a-2` for one that depends on a-2."""
        rows = [line.split() for line in lines]
        text = [f"- [ ] t  [id:: {i}]  [dependsOn:: {', '.join(deps)}]\n" for i, *deps in rows]
        (lean / "Todo.md").write_text("".join(text), encoding="utf-8")


    def chains(answer):
        return {t["id"]: (t["waits_for"], t["waits_for_all"], t["blocks_all"]) for t in answer["tasks"]}


    def test_every_card_stands_there_with_its_section_and_its_chains(say):
        answer = say()
        assert list(answer) == ["ok", "counts", "tasks"], "no warning, and not a word on the archive"
        rows = [(t["id"], t["title"], t["column"], t["section"], t["run"]) for t in answer["tasks"]]
        assert rows == [
            ("z-1", "Above", title(OPEN), None, None),
            ("a-1", "one `#lh`", title(OPEN), "A Runtime", None),
            ("a-2", "two", title(OPEN), "A Runtime", None),
            ("a-3", "three", title(DONE), "A Runtime", None),
            ("a-4", "four", title(WORKING), "Deeper", None),
            ("b-1", "five", title(DROPPED), "B Surface", None),
            ("b-2", "six", title(OPEN), "B Surface", None),
            ("ent-4", "Hooks", title(OPEN), "B Surface", None),
        ]
        # a-3 is done and a-9 in the archive: settled. The subtask a-30 ends its chain, and the
        # dropped b-1 still holds up b-2.
        assert chains(answer) == {
            "z-1": ([], [], []),
            "a-1": ([], [], ["a-2", "a-4", "ent-4"]),
            "a-2": (["a-1"], ["a-1"], ["a-4", "ent-4"]),
            "a-3": ([], [], []),
            "a-4": (["a-2", "a-30", "b-2"], ["a-2", "a-1", "a-30", "b-2", "b-1"], ["ent-4"]),
            "b-1": ([], [], ["b-2", "a-4", "ent-4"]),
            "b-2": (["b-1"], ["b-1"], ["a-4", "ent-4"]),
            "ent-4": (["a-4"], ["a-4", "a-2", "a-1", "a-30", "b-2", "b-1"], []),
        }


    def test_the_counts_name_every_column_and_are_of_the_whole_todo(say):
        counts = dict.fromkeys(map(title, COLUMNS.values()), 0)
        counts |= {title(OPEN): 5, title(WORKING): 1, title(DONE): 1, title(DROPPED): 1}
        whole = say()
        assert whole["counts"] == counts and list(whole["counts"]) == list(counts)
        one = say("--column", "working")
        assert one["counts"] == counts and chains(one) == {"a-4": chains(whole)["a-4"]}


    @pytest.mark.parametrize(
        ("argv", "ids"),
        [
            (("--column", "done"), ["a-3"]),
            (("--column", title(DROPPED)), ["b-1"]),
            (("--column", "ready"), []),
            (("--section", " a runtime"), ["a-1", "a-2", "a-3", "a-4"]),
            (("--section", "Deeper"), ["a-4"]),
            (("--section", "B Surface", "--column", "open"), ["b-2", "ent-4"]),
        ],
    )
    def test_the_filters_choose_the_entries(say, argv, ids):
        assert [task["id"] for task in say(*argv)["tasks"]] == ids


    @pytest.mark.parametrize(
        ("argv", "error"),
        [
            (("--column", "nowhere"), "unknown_column: 'nowhere' is none of "),
            (("--column", ""), "unknown_column: "),
            (("--section", "Z"), "unknown_section: 'Z' "),
            (("--archive", "--column", "done"), "usage_error: --archive "),
            (("--archive", "--section", ""), "usage_error: --archive "),
        ],
    )
    def test_a_wrong_filter_is_named(say, argv, error):
        answer = say(*argv)
        assert answer["ok"] is False and answer["error"].startswith(error)


    @pytest.mark.parametrize(
        ("lines", "cycles"),
        [
            (("b-1 b-2", "b-2 b-1"), ["b-1 -> b-2 -> b-1"]),
            (("b-1 b-1",), ["b-1 -> b-1"]),
            (("b-3 b-1", "b-1 b-2", "b-2 b-1"), ["b-1 -> b-2 -> b-1"]),
            (("b-1 b-2 b-3", "b-2 b-3", "b-3 b-1"), ["b-1 -> b-3 -> b-1"]),
            (("b-1 b-2", "b-2 b-3", "b-3 b-1 b-2"), ["b-2 -> b-3 -> b-2"]),
            (
                ("b-1 b-2 b-3", "b-2 b-1", "b-3 b-4", "b-4 b-3"),
                ["b-1 -> b-2 -> b-1", "b-3 -> b-4 -> b-3"],
            ),
            (("b-1 b-2 b-3", "b-2 b-4", "b-3 b-4", "b-4"), []),
        ],
    )
    def test_each_group_of_tasks_in_a_cycle_is_told_once(lean, say, lines, cycles):
        write(lean, *lines)
        answer = say()
        assert answer.get("warnings", []) == [f"dependency_cycle: {cycle}" for cycle in cycles]
        for task_id, lists in chains(answer).items():
            for ids in lists:
                assert task_id not in ids and len(ids) == len(set(ids))


    def test_many_tasks_that_all_wait_for_each_other_are_one_warning(lean, say):
        names = [f"b-{n}" for n in range(30)]
        write(lean, *(" ".join([name, *(n for n in names if n != name)]) for name in names))
        assert say()["warnings"] == ["dependency_cycle: b-0 -> b-1 -> b-0"]


    def test_many_ways_that_lead_back_through_one_task_come_to_an_end(lean, say):
        """Trying every way from e-1 would take about 30! steps: each one back leads through x-1."""
        names = [f"b-{n}" for n in range(30)]
        rows = (" ".join([name, "x-1", *(n for n in names if n != name)]) for name in names)
        write(lean, "e-1 x-1", " ".join(["x-1", "e-1", *names]), *rows)
        assert say()["warnings"] == ["dependency_cycle: e-1 -> x-1 -> e-1"]


    def test_a_long_chain_and_a_long_cycle_come_to_an_end(lean, say):
        """Longer than Python's limit for recursion."""
        names = [f"b-{n}" for n in range(1100)]
        links = [f"{name} {after}" for name, after in pairwise(names)]
        write(lean, *links, names[-1])
        answer = say()
        assert "warnings" not in answer
        assert chains(answer)["b-0"] == (["b-1"], names[1:], [])
        write(lean, *links, f"{names[-1]} b-0")
        assert say()["warnings"] == [f"dependency_cycle: {' -> '.join([*names, 'b-0'])}"]


    def test_a_done_task_breaks_the_cycle(lean, say):
        write(lean, "b-1 b-2", "b-2 b-1")
        text = (lean / "Todo.md").read_text(encoding="utf-8")
        (lean / "Todo.md").write_text(text.replace("[ ]", "[x]", 1), encoding="utf-8")
        answer = say()
        assert "warnings" not in answer
        assert chains(answer) == {"b-1": ([], [], []), "b-2": ([], [], [])}


    def test_a_dependency_no_note_knows_is_told(monkeypatch, tmp_path, lean, say):
        write_vault(monkeypatch, tmp_path, TABLE + OTHER)
        noo = lean.with_name("Noo")
        noo.mkdir()
        (noo / "Todo.md").write_text("- [ ] theirs  [id:: n-1]\n", encoding="utf-8")
        (noo / "Archive.md").write_text("- [x] theirs  [id:: n-2]\n", encoding="utf-8")
        write(lean, "b-1 x-9 n-1 n-2 a-9 b-2", "b-2")
        answer = say()
        assert answer["warnings"] == ["unknown_dependency: b-1 -> x-9"]
        assert chains(answer)["b-1"][0] == ["b-2"]
        (noo / "Archive.md").unlink()
        assert say()["warnings"] == ["ids_unreadable: Noo/Archive: FileNotFoundError"]


    def test_the_warnings_are_those_of_a_pass_and_a_cycle_comes_first(lean, say):
        write(lean, "b-1 b-2", "b-2 b-1 x-9", "b-3", "b-3")
        with (lean / "Todo.md").open("a", encoding="utf-8") as note:
            note.write("- [ ] stray [id:: b-4] later\n- [ ] both  [id:: b-5]  [id:: b-6]\n")
        assert say()["warnings"] == [
            "dependency_cycle: b-1 -> b-2 -> b-1",
            "duplicate_id: b-3: Lean/Todo",
            "ambiguous_id: b-5, b-6 stand on one task line",
            "id_not_at_end: b-4, line 5",
            "unknown_dependency: b-2 -> x-9",
        ]


    def test_the_archive_gives_id_title_and_date_and_nothing_else(lean, say):
        assert "archived" not in say() and "Old" not in json.dumps(say())
        answer = say("--archive")
        assert answer["archived"] == [
            {"id": "a-9", "title": "Old", "done": "2026-12-01"},
            {"id": "a-8", "title": "Older", "done": None},
        ]
        assert len(answer["tasks"]) == 8 and "rivate" not in json.dumps(answer)


    @pytest.mark.parametrize(("note", "argv"), [("Todo", ()), ("Archive", ("--archive",))])
    def test_a_note_that_cannot_be_read_gives_nothing_away(lean, say, note, argv):
        (lean / f"{note}.md").write_bytes(b"- [x] secret \xff  [id:: a-9]\n")
        assert say(*argv) == {"ok": False, "error": f"{note.lower()}_unreadable: UnicodeDecodeError"}


    def test_without_a_table_there_is_no_board(monkeypatch, tmp_path, say):
        write_vault(monkeypatch, tmp_path, "")
        assert say()["error"].startswith("no_board: ")


    def test_the_run_stands_beside_its_task(root):
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        merged = git("[a-1]", **{f"main:{PLAN_FILE}": "clean"})
        runs = {task["id"]: task["run"] for task in list_tasks(root=root, runner=merged)["tasks"]}
        phase = texts()["phase"]["merged"]
        assert runs.pop("a-1") == {"slug": "shop", "phase": phase, "question": None, "trouble": None}
        assert set(runs.values()) == {None}
        assert title(ACCEPTANCE) not in {t["column"] for t in list_tasks(root=root)["tasks"]}


    def test_git_that_hangs_leaves_every_run_unknown(root):
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        waited = []

        def hangs(cmd, **kwargs):
            waited.append(kwargs["timeout"])
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

        answer = list_tasks(root=root, runner=hangs)
        assert answer["ok"] is True and max(waited) <= 4
        assert answer["warnings"] == ["run_unknown: shop: git and lean-md took longer than 4 s"]
        assert all(t["run_unknown"] is True and "run" not in t for t in answer["tasks"])


    def test_it_only_reads(tmp_path, lean, root, say):
        order(state_dir(root), "o-1", "plan", spec=SPEC)
        files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
        assert say()["ok"] is True and say("--archive")["ok"] is True
        assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == files

`tests/test_roles.py`:

    --- a/tests/test_roles.py
    +++ b/tests/test_roles.py
    @@ -251,4 +251,13 @@ def test_no_role_approves_a_plan(path):


    +def test_orchestrator_answers_about_tasks_from_board_list():
    +    text = _text("orchestrator")
    +    for part in (
    +        "answer from this command and not from the todo: lean-herdr board list",
    +        "only when the human explicitly asks for finished tasks",
    +    ):
    +        assert part in text, part
    +
    +
     def test_orchestrator_knows_a_plan_the_human_approved():
         text = _text("orchestrator")

`tests/test_worker_permissions.py`:

    --- a/tests/test_worker_permissions.py
    +++ b/tests/test_worker_permissions.py
    @@ -618,4 +618,5 @@ def test_the_orchestrator_steers_a_plan_and_fetches_no_brief(gate_root):
             "lean-herdr plan check *",
             "lean-herdr overview *",
    +        "lean-herdr board list *",
             "lean-herdr board show *",
             "lean-herdr board move *",
    @@ -708,4 +709,5 @@ CLAUDE_ORCHESTRATOR_ALLOW = [
         "Bash(lean-herdr plan check:*)",
         "Bash(lean-herdr overview:*)",
    +    "Bash(lean-herdr board list:*)",
         "Bash(lean-herdr board show:*)",
         "Bash(lean-herdr board move:*)",

Run: `uv run pytest -q tests/test_board_list.py` — Expected: a collection error (`ModuleNotFoundError`).
Run: `uv run pytest -q tests/test_roles.py tests/test_worker_permissions.py` — Expected: 5 failed, 225 passed.

### Step 2 — implementation

`lean_herdr/board/listing.py` (new file):

    """`lean-herdr board list`: every task with its section, its run and the chains it stands in.

    Reads alone: the todo, the memory and the history stay as they are, so it takes no lock.
    """

    from __future__ import annotations

    import subprocess
    from collections import deque
    from collections.abc import Mapping, Sequence
    from pathlib import Path
    from typing import Any

    from lean_herdr.board.board import NO_BOARD, Pass, all_warnings, look, no_column, run_json, told
    from lean_herdr.board.columns import COLUMNS, mark_of, title, waiting
    from lean_herdr.board.config import board_paths
    from lean_herdr.board.overview import all_views
    from lean_herdr.board.todo import Todo, TodoError, ids_in, task_ids
    from lean_herdr.board.vaultfs import VaultError
    from lean_herdr.orders.orderlog import state_dir

    #: A task's id, and the ids one step further along the chain.
    Steps = Mapping[str, Sequence[str]]


    def _note(name: str, path: Path) -> Todo:
        """A note of the board. The error names no text of it: a decoding error would quote some."""
        try:
            return Todo(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError) as exc:
            raise VaultError(f"{name}_unreadable: {type(exc).__name__}") from exc


    def _waits(todo: Todo) -> dict[str, list[str]]:
        """What each card still waits for, in the note's order. A settled card waits for nothing."""
        place = {task_id: n for n, task_id in enumerate(dict.fromkeys(task_ids(todo.text)))}
        return {
            card.id: sorted(waiting(card, todo.cards), key=place.__getitem__)
            if card.id in todo.cards.unsettled
            else []
            for card in todo.cards.values()
        }


    def _blocks(waits: Steps) -> dict[str, list[str]]:
        """The other way round: the cards that wait for a task, in the note's order."""
        found: dict[str, list[str]] = {}
        for task_id, others in waits.items():
            for other in others:
                found.setdefault(other, []).append(task_id)
        return found


    def _chain(start: str, steps: Steps) -> list[str]:
        """Everything `start` leads to, each id once and `start` itself never.

        Every task is followed by its own chain before the next one comes.
        """
        found: dict[str, None] = {}
        stack = [*reversed(steps.get(start, ()))]
        while stack:
            task_id = stack.pop()
            if task_id != start and task_id not in found:
                found[task_id] = None
                stack += reversed(steps.get(task_id, ()))
        return list(found)


    def _round(start: str, waits: Steps) -> list[str] | None:
        """A shortest way from `start` back to it, both ends named. None: there is none."""
        came: dict[str, str] = {}
        queue = deque([start])
        while queue:
            task_id = queue.popleft()
            for other in waits.get(task_id, ()):
                if other == start:
                    way = [start]
                    while task_id != start:
                        way.append(task_id)
                        task_id = came[task_id]
                    return [start, *reversed(way)]
                if other not in came:
                    came[other] = task_id
                    queue.append(other)
        return None


    def _cycles(waits: Steps, blocks: Steps) -> list[list[str]]:
        """One shortest cycle of each group of tasks that all depend on each other.

        Not every cycle: a few dozen tasks can form more of them than any search gets through.
        """
        found: list[list[str]] = []
        seen: set[str] = set()
        for start in waits:
            if start in seen:
                continue
            group = {start, *_chain(start, waits)} & {start, *_chain(start, blocks)}
            seen |= group
            rounds = [way for i in waits if i in group and (way := _round(i, waits))]
            if rounds:
                found.append(min(rounds, key=len))
        return found


    def _unknown(state: Pass) -> list[str]:
        """Dependencies on an id no note of the vault has. Unsure while one cannot be read."""
        if state.ids.problems:
            return []
        known = state.ids.taken.union(ids_in(state.todo.text))
        return [
            f"unknown_dependency: {card.id} -> {task_id}"
            for card in state.todo.cards.values()
            for task_id in dict.fromkeys(card.depends)
            if task_id not in known
        ]


    def list_tasks(
        *,
        root: Path,
        column: str | None = None,
        section: str | None = None,
        archive: bool = False,
        runner: Any = subprocess.run,
    ) -> dict[str, Any]:
        """`board list`. The filters choose the rows; the counts and chains are of the whole todo."""
        paths = board_paths(root.name)
        if paths is None:
            return {"ok": False, "error": NO_BOARD}
        todo = _note("todo", paths.todo)
        mark = None if column is None else mark_of(column)
        if column is not None and mark is None:
            return {"ok": False, "error": no_column(column)}
        try:
            cards = list(todo.cards.values()) if section is None else todo.inside(section)
        except TodoError as exc:
            return {"ok": False, "error": str(exc)}
        archived = _note("archive", paths.archive).cards.values() if archive else ()

        state = look(paths, all_views(orders_dir=state_dir(root)), root=root, runner=runner)
        state.todo, state.doubled = todo, state.ids.doubled(todo)
        waits = _waits(todo)
        blocks = _blocks(waits)
        counts = dict.fromkeys(map(title, COLUMNS.values()), 0)
        for card in todo.cards.values():
            counts[title(card.mark)] = counts.get(title(card.mark), 0) + 1
        tasks = [
            {
                "id": card.id,
                "title": card.title,
                "column": title(card.mark),
                "section": todo.heading(card),
                "waits_for": [i for i in waits[card.id] if i != card.id],
                "waits_for_all": _chain(card.id, waits),
                "blocks_all": _chain(card.id, blocks),
                **(
                    {"run_unknown": True}
                    if state.runs.is_unknown(card.id)
                    else {"run": run_json(state.runs.by_task.get(card.id))}
                ),
            }
            for card in cards
            if mark in (None, card.mark)
        ]
        answer: dict[str, Any] = {"ok": True, "counts": counts, "tasks": tasks}
        if archive:
            answer["archived"] = [
                {"id": card.id, "title": card.title, "done": card.completion} for card in archived
            ]
        cycles = [f"dependency_cycle: {' -> '.join(way)}" for way in _cycles(waits, blocks)]
        warnings = told([*cycles, *all_warnings(state, None), *_unknown(state)])
        return {**answer, **({"warnings": warnings} if warnings else {})}

`lean_herdr/board/board.py`:

    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -1,5 +1,5 @@
    -"""`lean-herdr board sync | show | move | add`: the vault's todo as a kanban board.
    +"""`lean-herdr board sync | list | show | move | add`: the vault's todo as a kanban board.

    -One JSON line with `ok`, exit ALWAYS 0. Every command but `show` is one pass over the whole
    +One JSON line with `ok`, exit ALWAYS 0. Every command but `list` and `show` is one pass over the whole
     todo, with the command's own change on top: read and written under one lock.
     """
    @@ -27,4 +27,5 @@ from lean_herdr.board.columns import (
         OPEN,
         Change,
    +    Run,
         entry_of,
         mark_of,
    @@ -82,5 +83,5 @@ def told(warnings: list[str]) -> list[str]:


    -def _warnings(state: Pass, only: str | None) -> list[str]:
    +def all_warnings(state: Pass, only: str | None) -> list[str]:
         """What this answer says about the ids and the runs. `only`: the run it is about.

    @@ -131,4 +132,17 @@ def _damaged(view: OrderView) -> bool:


    +def look(
    +    paths: BoardPaths, views: list[OrderView], *, root: Path, runner: Any = subprocess.run
    +) -> Pass:
    +    """A pass before it has read the todo: the ids of the vault and the runs."""
    +    return Pass(
    +        ids=vault_ids(root.name, paths),
    +        runs=read_runs(views, project_settings(root), root=root, runner=runner),
    +        today=datetime.now().astimezone().date().isoformat(),
    +        tag=paths.tag,
    +        damaged=[view.order.id for view in views if _damaged(view)],
    +    )
    +
    +
     def update_todo(
         paths: BoardPaths,
    @@ -146,11 +160,5 @@ def update_todo(
         the note says, and the next pass takes it for a move by hand that lacks nothing.
         """
    -    state = Pass(
    -        ids=vault_ids(root.name, paths),
    -        runs=read_runs(views, project_settings(root), root=root, runner=runner),
    -        today=datetime.now().astimezone().date().isoformat(),
    -        tag=paths.tag,
    -        damaged=[view.order.id for view in views if _damaged(view)],
    -    )
    +    state = look(paths, views, root=root, runner=runner)
         answer: dict[str, Any] = {}

    @@ -177,5 +185,5 @@ def update_todo(
         memory.record(home, state.changes)
         moved = [{"id": c.task, "from": _name(c.old), "to": title(c.new)} for c in state.changes]
    -    warnings = told(_warnings(state, only))
    +    warnings = told(all_warnings(state, only))
         return {**answer, "moved": moved, **({"warnings": warnings} if warnings else {})}

    @@ -219,4 +227,17 @@ def run_board(


    +def no_column(name: str) -> str:
    +    """The refusal of a column nobody knows."""
    +    names = ", ".join(title(m) for m in COLUMNS.values())
    +    return f"unknown_column: {name!r} is none of {names}"
    +
    +
    +def run_json(run: Run | None) -> dict[str, Any] | None:
    +    """A task's run, as `show` and `list` answer it."""
    +    if run is None:
    +        return None
    +    return {key: getattr(run, key) for key in ("slug", "phase", "question", "trouble")}
    +
    +
     def move_card(task_id: str, column: str, reason: str) -> Act:
         """`board move`: the conditions of a move by hand, but a refusal leaves the card alone."""
    @@ -225,6 +246,5 @@ def move_card(task_id: str, column: str, reason: str) -> Act:
             mark = mark_of(column)
             if mark is None:
    -            names = ", ".join(title(m) for m in COLUMNS.values())
    -            return {"ok": False, "error": f"unknown_column: {column!r} is none of {names}"}
    +            return {"ok": False, "error": no_column(column)}
             if task_id.startswith(DECISION):
                 return {"ok": False, "error": f"decision: {task_id} is the human's to move"}
    @@ -306,5 +326,4 @@ def show_card(task_id: str, *, root: Path, runner: Any = subprocess.run) -> dict
             # "No run" would be a guess: there is one, and it cannot be read.
             return {"ok": False, "error": f"run_unknown: {task_id}"}
    -    run = runs.by_task.get(task_id)
         return {
             "ok": True,
    @@ -312,12 +331,5 @@ def show_card(task_id: str, *, root: Path, runner: Any = subprocess.run) -> dict
             "title": card.title,
             "column": title(card.mark),
    -        "run": None
    -        if run is None
    -        else {
    -            "slug": run.slug,
    -            "phase": run.phase,
    -            "question": run.question,
    -            "trouble": run.trouble,
    -        },
    +        "run": run_json(runs.by_task.get(task_id)),
             "history": memory.history(orders_dir.parent, task_id),
         }
    @@ -328,4 +340,8 @@ def build_parser() -> argparse.ArgumentParser:
         commands = p.add_subparsers(dest="command", required=True)
         commands.add_parser("sync", help="bring every task of this repository up to date")
    +    every = commands.add_parser("list", help="every task with its run and what it waits for")
    +    every.add_argument("--column", help="only the tasks of this column")
    +    every.add_argument("--section", help="only the tasks below this heading")
    +    every.add_argument("--archive", action="store_true", help="the finished tasks as well")
         show = commands.add_parser("show", help="column, run and history of one task")
         show.add_argument("id")
    @@ -355,4 +371,11 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
         if args.command == "show":
             return show_card(args.id, root=root)
    +    if args.command == "list":
    +        if args.archive and (args.column is not None or args.section is not None):
    +            raise UsageError("--archive takes neither --column nor --section")
    +        # Not at the top: `listing` builds on this module.
    +        from lean_herdr.board.listing import list_tasks
    +
    +        return list_tasks(root=root, column=args.column, section=args.section, archive=args.archive)
         act: Act | None = None
         if args.command == "move":

`lean_herdr/board/columns.py`:

    --- a/lean_herdr/board/columns.py
    +++ b/lean_herdr/board/columns.py
    @@ -70,9 +70,16 @@ def mark_of(name: str) -> str | None:


    +def waiting(card: Card, cards: Cards) -> list[str]:
    +    """The dependencies of this card that are not settled, each once.
    +
    +    One is settled when its id is gone from the todo or stands on done.
    +    """
    +    return [d for d in dict.fromkeys(card.depends) if d in cards.unsettled]
    +
    +
     def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
         """What the column behind `mark` still asks of this card -- None when it may stand there.

    -    A dependency is settled when its id is gone from the todo or stands on done. A task
    -    without a run may go to `working` and `done` by hand.
    +    A task without a run may go to `working` and `done` by hand.
         """
         words = texts()["missing"]
    @@ -80,7 +87,7 @@ def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
             return words["mark"]
         if mark == READY:
    -        waiting = [d for d in card.depends if d in cards.unsettled]
    +        open_ones = waiting(card, cards)
             lacks = [] if card.done_when else [words["done_when"]]
    -        lacks += [words["depends"].format(ids=", ".join(waiting))] if waiting else []
    +        lacks += [words["depends"].format(ids=", ".join(open_ones))] if open_ones else []
             return ", ".join(lacks) or None
         if mark == DROPPED:

`lean_herdr/board/todo.py`:

    --- a/lean_herdr/board/todo.py
    +++ b/lean_herdr/board/todo.py
    @@ -26,4 +26,6 @@ _LINE_END = re.compile(r"(\r?\n)")
     _ID = re.compile(r"\[id:: *([A-Za-z0-9-]+) *\]")
     _DEPENDS = re.compile(r"\[dependsOn:: *([^\]]*)\]")
    +#: A date and nothing else: an archive gives no other text away.
    +_COMPLETION = re.compile(r"\[completion:: *(\d{4}-\d{2}-\d{2}) *\]")
     #: One `[name:: value]`; the value may hold a wiki link.
     _ONE_FIELD = r"\[[A-Za-z][\w-]*:: *(?:[^\[\]]|\[\[[^\[\]]*\]\])*\]"
    @@ -57,4 +59,6 @@ class Card:
         done_when: str
         dropped: str
    +    #: The day it was done, if the line says so.
    +    completion: str | None
         #: The task's own line, and the first line behind everything indented below it.
         start: int
    @@ -134,5 +138,5 @@ class Todo:
             words = texts()["todo"]
             at = _fields_at(body)
    -        depends = _DEPENDS.search(body, at)
    +        depends, completion = _DEPENDS.search(body, at), _COMPLETION.search(body, at)
             return Card(
                 id=task_id,
    @@ -142,4 +146,5 @@ class Todo:
                 done_when=self._behind(words["done_when"], start + 1, end),
                 dropped=self._behind(words["dropped"], start + 1, end),
    +            completion=completion[1] if completion else None,
                 start=start,
                 end=end,
    @@ -251,4 +256,14 @@ class Todo:
             raise TodoError(f"unknown_section: {title!r} is no heading of the todo")

    +    def inside(self, section: str) -> list[Card]:
    +        """The cards below this heading, those below its deeper headings included."""
    +        found = self._section(section)
    +        return [c for c in self.cards.values() if found.start < c.start < found.end]
    +
    +    def heading(self, card: Card) -> str | None:
    +        """The nearest heading above a card."""
    +        above = (name for _, name, start in reversed(self._sections) if start < card.start)
    +        return next(above, None)
    +
         def next_id(self, section: str, taken: Iterable[str], prefix: str | None = None) -> str:
             """The next free id of a section. `taken`: every id in use outside this note.
    @@ -256,8 +271,7 @@ class Todo:
             The section's own tasks name the prefix, unless the caller does.
             """
    -        found = self._section(section)
    +        inside = self.inside(section)
             if prefix is None:
    -            inside = (c.id for c in self.cards.values() if found.start < c.start < found.end)
    -            named = {task_id.rpartition("-")[0] for task_id in inside}
    +            named = {card.id.rpartition("-")[0] for card in inside}
                 if len(named) != 1 or "" in named:
                     raise TodoError(f"no_id_prefix: the ids of {section!r} name no single one")

Run: `uv run pytest -q tests/test_board_list.py tests/test_board.py tests/test_board_todo.py tests/test_board_columns.py`
— Expected: PASS.

### Step 3 — prompt and permissions of `orch`

`lean_herdr/templates/claude/orchestrator.json`:

    --- a/lean_herdr/templates/claude/orchestrator.json
    +++ b/lean_herdr/templates/claude/orchestrator.json
    @@ -8,4 +8,5 @@
           "Bash(lean-herdr plan check:*)",
           "Bash(lean-herdr overview:*)",
    +      "Bash(lean-herdr board list:*)",
           "Bash(lean-herdr board show:*)",
           "Bash(lean-herdr board move:*)",

`lean_herdr/templates/opencode.jsonc`:

    --- a/lean_herdr/templates/opencode.jsonc
    +++ b/lean_herdr/templates/opencode.jsonc
    @@ -67,4 +67,5 @@
             {"action": "shell", "resource": "lean-herdr plan check *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr overview *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr board list *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board show *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr board move *", "effect": "allow"},

`lean_herdr/templates/roles/orchestrator.md`:

    --- a/lean_herdr/templates/roles/orchestrator.md
    +++ b/lean_herdr/templates/roles/orchestrator.md
    @@ -397,4 +397,13 @@ spec on `main`, `tasks: [b-12, e-5]`. A warning `no_tasks` or `unknown_task` sto
     human which spec or id it names. The same goes for every other warning about the board.

    +Asked which tasks are open, begun or done, or what a task waits for, answer from this command and
    +not from the todo:
    +
    +    lean-herdr board list [--column <column>] [--section "<heading>"]
    +
    +`waits_for` are the direct dependencies of a task, `waits_for_all` the whole chain, `blocks_all` every
    +task that waits for it. `lean-herdr board list --archive` adds the finished tasks of the archive note:
    +only when the human explicitly asks for finished tasks.
    +
     Never change the mark of a task in the note. For a task without a run you have:


The rendered copies of the templates and their digests are written by a script, never by hand. Create
`.lean-ctx/lean-herdr/.tmp-refresh.py` (git ignores it, and it deletes itself at the end):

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
    Path(__file__).unlink()

Run, in the root of your worktree, as one line:

    uv run python .lean-ctx/lean-herdr/.tmp-refresh.py roles/orchestrator.md claude/orchestrator.json opencode.jsonc

Expected: three lines `refreshed …`, and `.lean-ctx/lean-herdr/.tmp-refresh.py` is gone. If the script broke
off, delete the file yourself before you commit: `workspace check` reports a leftover `.tmp-*` there.
Run: `git diff --stat -- .lean-ctx opencode.jsonc` — Expected: 4 files, among them `templates.lock.json` with
exactly 3 changed digests.
Run: `uv run pytest -q tests/test_roles.py tests/test_worker_permissions.py` — Expected: PASS.

### Step 4 — README

`README.md`:

    --- a/README.md
    +++ b/README.md
    @@ -394,8 +394,18 @@ archive note is never rewritten.

         lean-herdr board sync                               # one pass by hand
    +    lean-herdr board list [--column <column>] [--section "<heading>"] [--archive]
         lean-herdr board show <id>                          # column, run and history
         lean-herdr board move <id> <column> --reason "…"    # refused when something is missing
         lean-herdr board add --section "<heading>" --title "…" --done-when "…" [--prefix <letters>]

    +`board list` changes nothing. `counts` has the number of tasks per column, `tasks` one entry per task in
    +the order of the todo: its heading (`section`), its run, the dependencies that are not done (`waits_for`),
    +the same with everything those wait for (`waits_for_all`), and every task that waits for this one
    +(`blocks_all`). A run that cannot be read is `run_unknown: true` in place of `run`. `--column` and
    +`--section` choose the entries; the counts and chains stay those of the whole todo. `--archive` adds
    +`archived`, the id, title and date of the tasks in the archive note, and goes with neither of the two.
    +Beside the warnings of a pass it tells of tasks that wait for each other (`dependency_cycle`, one shortest
    +cycle per group) and of a dependency on an id no note of the vault has (`unknown_dependency`).
    +
     An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
     archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
    @@ -654,5 +664,5 @@ worktree. The orchestrator's file denies `herdr agent send`, `herdr agent send-k
     pane, and pushing stays with you. It grants the commands of its job:
     `lean-herdr dispatch`, `lean-herdr plan next`, `show` and `check`, `lean-herdr overview`,
    -`lean-herdr board show`, `move` and `add`,
    +`lean-herdr board list`, `show`, `move` and `add`,
     `herdr worktree list`, `herdr workspace report-metadata`, `wt`, `git status`,
     `git log` and lean-ctx's other tools.

### Step 5 — gates

Run: `uv run ty check` — Expected: `All checks passed!`

@call verify(lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/todo.py tests/test_board_list.py tests/test_roles.py tests/test_worker_permissions.py)
@call gate(lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/todo.py tests/test_board_list.py tests/test_roles.py tests/test_worker_permissions.py)
@call commit(".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/listing.py lean_herdr/board/todo.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md opencode.jsonc tests/test_board_list.py tests/test_roles.py tests/test_worker_permissions.py", "feat(board): list every task with its chains")
@phase-end

@phase "task-3"
@call route(implement, core, "README.md lean_herdr/plan/adopt.py lean_herdr/workers/layout.py tests/test_adopt.py tests/test_layout.py")
## Task 3: leftovers of `cols-adopt`

Spec section 4.

**Files:** Modify `README.md`, `lean_herdr/plan/adopt.py`, `lean_herdr/workers/layout.py`, `tests/test_adopt.py`, `tests/test_layout.py`.

**Interfaces — Produces:** nothing new outside the modules. `adopt()` keeps its signature; its answers may
now carry `git_failed: …`.

How git tells a missing object from its own failure: `git rev-parse --verify --quiet <name>` ends with 1 when
there is no such object and with 128 when git fails itself (measured on 2026-12-30). `git show` and
`git cat-file` end with 128 for both, so the lookups before the check of the plan use `rev-parse`. A call that
does not come back at all is caught in `_strict`, those inside `load_plan` included. A path outside the
repository (`--spec ../x.md`) is a failure of git as well, and the message says why.

### Step 1 — failing tests

`tests/test_adopt.py`:

    --- a/tests/test_adopt.py
    +++ b/tests/test_adopt.py
    @@ -12,4 +12,5 @@ from lean_herdr.plan import plancmd
     from lean_herdr.plan.adopt import HUMAN, adopt
     from lean_herdr.plan.plancmd import main, next_result, plan_orders, show_result
    +from tests.doubles import Completed
     from tests.gitrepo import SPEC, GitRepo
     from tests.test_plancmd import PLAN_FILE, order
    @@ -103,4 +104,44 @@ def test_the_spec_has_to_be_a_file_on_main(repo, log, spec):


    +def git_calls(repo, tmp_path):
    +    """Every git call of an approval that works, in order."""
    +    calls = []
    +
    +    def runner(cmd, **kwargs):
    +        calls.extend([cmd] if cmd[0] == "git" else [])
    +        return repo(cmd, **kwargs)
    +
    +    answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=tmp_path / "x", runner=runner)
    +    assert answer["ok"] is True and len(calls) > 5
    +    return calls
    +
    +
    +def test_a_git_that_hangs_is_git_failed_at_every_call(repo, log, tmp_path):
    +    for hanging in git_calls(repo, tmp_path):
    +
    +        def runner(cmd, hanging=hanging, **kwargs):
    +            if cmd == hanging:
    +                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
    +            return repo(cmd, **kwargs)
    +
    +        answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=log, runner=runner)
    +        assert answer["ok"] is False and answer["error"].startswith("git_failed: "), hanging
    +    assert task_ids(orders=log) == []
    +
    +
    +def test_a_git_that_fails_itself_is_git_failed(repo, log, tmp_path):
    +    """What is looked up before the check of the plan, and the plan itself."""
    +    for failing in git_calls(repo, tmp_path)[:6]:
    +
    +        def runner(cmd, failing=failing, **kwargs):
    +            if cmd == failing:
    +                return Completed(returncode=128, stderr="fatal: bad object")
    +            return repo(cmd, **kwargs)
    +
    +        answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=log, runner=runner)
    +        assert answer["ok"] is False and answer["error"].startswith("git_failed: "), failing
    +    assert task_ids(orders=log) == []
    +
    +
     @pytest.mark.parametrize("step", ["plan", "implement"])
     def test_a_slug_with_other_orders_is_refused(repo, log, step):

`tests/test_layout.py`:

    --- a/tests/test_layout.py
    +++ b/tests/test_layout.py
    @@ -407,4 +407,23 @@ def test_a_focus_that_does_not_come_back_is_a_note_and_not_degraded(monkeypatch)


    +def test_a_tab_that_cannot_be_read_afterwards_is_a_note(monkeypatch):
    +    """Without `pane layout` nobody knows where the focus went."""
    +    herdr, _, fake = world(monkeypatch)
    +    run, orch, middle, right = run_of(fake)
    +    with_agents(fake, middle, "builder-a")
    +    fake.close(right)
    +    fake.focused = orch
    +    real, seen = herdr.pane_layout, []
    +
    +    def once_unreadable(pane):
    +        seen.append(pane)
    +        return None if len(seen) == 2 else real(pane)
    +
    +    monkeypatch.setattr(herdr, "pane_layout", once_unreadable)
    +    placed = place(herdr, run, RIGHT, cwd="/wt", env={}, columns_of=columns_of)
    +    note = f"the focus could not be given back to {orch}"
    +    assert placed == PlaceResult(placed.pane, note=note) and placed.pane is not None
    +
    +
     def test_a_focus_in_another_tab_is_left_there(monkeypatch):
         herdr, proc, fake = world(monkeypatch)

Run: `uv run pytest -q tests/test_adopt.py tests/test_layout.py` — Expected: 3 failed, 106 passed, 1 deselected.

### Step 2 — implementation

`lean_herdr/plan/adopt.py`:

    --- a/lean_herdr/plan/adopt.py
    +++ b/lean_herdr/plan/adopt.py
    @@ -9,4 +9,5 @@ from __future__ import annotations

     import subprocess
    +from collections.abc import Callable
     from pathlib import Path
     from typing import Any
    @@ -31,4 +32,31 @@ def _refused(code: str, why: str, **rest: Any) -> dict[str, Any]:


    +def _strict(runner: Any) -> Callable[..., Any]:
    +    """`runner`, but a git that gives no answer is a PlanError and not a missing file."""
    +
    +    def run(cmd: list[str], **kwargs: Any) -> Any:
    +        try:
    +            return runner(cmd, **kwargs)
    +        except (OSError, subprocess.SubprocessError, ValueError) as exc:
    +            if cmd[0] != "git":
    +                raise
    +            why = f"git_failed: git {cmd[1]} gave no answer: {type(exc).__name__}"
    +            raise PlanError(why) from exc
    +
    +    return run
    +
    +
    +def _object(root: Path, name: str, *, runner: Any) -> str | None:
    +    """The object git knows under `name`. None: there is none, which git says with exit 1.
    +
    +    Every other exit is git's own failure, a PlanError.
    +    """
    +    found = run_git(root, "rev-parse", "--verify", "--quiet", name, runner=runner)
    +    if found is None or found.returncode not in (0, 1):
    +        why = "" if found is None else " ".join((found.stderr or "").split())
    +        raise PlanError(f"git_failed: cannot look up {name}: {why}")
    +    return found.stdout.strip() if found.returncode == 0 else None
    +
    +
     def adopt(
         root: Path,
    @@ -46,26 +74,49 @@ def adopt(
         ordered the human may approve a changed plan again, and the newest approval counts.
         Refusals: `plan_merged`, `orders_exist`, `no_branch`, `no_plan`, `no_spec`,
    -    `check_failed` with the errors of `plan check`.
    +    `check_failed` with the errors of `plan check`, and `git_failed` when git gave no answer
    +    or failed itself: then nobody knows whether anything is missing.
         """
    +    try:
    +        return _adopt(root, slug, spec, data, orders, orders_dir=orders_dir, runner=_strict(runner))
    +    except PlanError as exc:
    +        return {"ok": False, "error": str(exc)}
    +
    +
    +def _adopt(
    +    root: Path,
    +    slug: str,
    +    spec: str,
    +    data: dict[str, Any],
    +    orders: list[Order],
    +    *,
    +    orders_dir: str | Path,
    +    runner: Any,
    +) -> dict[str, Any]:
         branch, path = plan_branch(slug), plan_path(slug)
    -    if show(root, "main", path, runner=runner) is not None:
    +    if _object(root, f"main:{path}", runner=runner) is not None:
             return _refused("plan_merged", f"main already carries {path}")
         ids = [order.id for order in orders if not order.approved]
         if ids:
             return _refused("orders_exist", f"plan {slug} already has orders", task_ids=ids)
    -    ref = f"refs/heads/{branch}^{{commit}}"
    -    tip = run_git(root, "rev-parse", "--verify", "--quiet", ref, runner=runner)
    -    if tip is None or tip.returncode != 0:
    +    head = _object(root, f"refs/heads/{branch}^{{commit}}", runner=runner)
    +    if head is None:
             return _refused("no_branch", f"there is no branch {branch}")
    -    head = tip.stdout.strip()
    -    # A blob: `git show main:<directory>` would succeed, too.
    -    found = run_git(root, "cat-file", "blob", f"main:{spec}", runner=runner)
    -    if found is None or found.returncode != 0:
    +    found = _object(root, f"main:{spec}", runner=runner)
    +    # A directory is an object, too.
    +    kind = run_git(root, "cat-file", "-t", found, runner=runner) if found else None
    +    if kind is not None and kind.returncode != 0:
    +        return _refused("git_failed", f"cannot read {spec} on main")
    +    if kind is None or kind.stdout.strip() != "blob":
             return _refused("no_spec", f"main carries no {spec}")
    +    if _object(root, f"{head}:{path}", runner=runner) is None:
    +        return _refused("no_plan", f"{branch} carries no {path}")
         try:
             # The commit, not the branch: what was checked is what gets approved.
             plan = load_plan(root, slug, data, ref=head, runner=runner)
         except PlanError as exc:
    -        return {"ok": False, "error": str(exc)}
    +        if not str(exc).startswith("no_plan:"):
    +            raise
    +        # The plan is there, as we just saw.
    +        return _refused("git_failed", f"cannot read {path} at {head}")
         if plan.errors:
             why = f"plan check finds {len(plan.errors)} errors in {path}"

`lean_herdr/workers/layout.py`:

    --- a/lean_herdr/workers/layout.py
    +++ b/lean_herdr/workers/layout.py
    @@ -322,7 +322,9 @@ def _refocus(herdr: Herdr, pane: str) -> bool:
         An agent's pane gets it as that agent, any other as the neighbour of a pane beside it.
         What `pane list` says afterwards counts, not the exit code. A human who went to another
    -    tab meanwhile is left there.
    +    tab meanwhile is left there. False as well when the tab cannot be read: nobody knows then.
         """
         panes = _read(herdr, pane)
    +    if not panes:
    +        return False
         if _focused(herdr, panes) in (pane, None):
             return True

Run: `uv run pytest -q tests/test_adopt.py tests/test_layout.py` — Expected: PASS.

### Step 3 — README

`README.md`:

    --- a/README.md
    +++ b/README.md
    @@ -80,5 +80,7 @@ The approval goes into the order log as a completed plan order, and `plan next`
     is refused while the branch or the plan on it is missing (`no_branch`, `no_plan`), `plan check` finds
     errors (`check_failed`, with the errors), `main` does not carry the spec (`no_spec`), the slug has
    -other orders than approvals (`orders_exist`) or `main` already carries the plan (`plan_merged`). When
    +other orders than approvals (`orders_exist`) or `main` already carries the plan (`plan_merged`).
    +`git_failed` says nothing about any of them: git gave no answer in time or failed itself, so run the
    +command again. When
     the plan on the branch changes before task 1 is ordered, `plan next` escalates with `plan_changed`: put
     the approved version back, or approve the new one with the same command; the newest approval counts.
    @@ -86,4 +88,11 @@ Only you run this command: the role prompts and the permissions of every agent f
     rule covers the Bash tool; for a command through ctx_shell only the role prompt holds.

    +An approval is two entries in the log. When `plan adopt` breaks off between them, the order stays open
    +and no worker will ever end it: `plan next <slug>` keeps answering `step: await` with `of: plan`. Cancel
    +the order with the `task_id` of that answer, then approve the plan again:
    +
    +    lean-herdr dispatch cancel --task-id o-… --message "adopt broke off"
    +    lean-herdr plan adopt <slug> --spec docs/specs/<…>.md
    +
     ### Dialogs in worker panes


### Step 4 — gates

Run: `uv run ty check` — Expected: `All checks passed!`

@call verify(lean_herdr/plan/adopt.py lean_herdr/workers/layout.py tests/test_adopt.py tests/test_layout.py)
@call gate(lean_herdr/plan/adopt.py lean_herdr/workers/layout.py tests/test_adopt.py tests/test_layout.py)
@call commit("README.md lean_herdr/plan/adopt.py lean_herdr/workers/layout.py tests/test_adopt.py tests/test_layout.py", "fix: name a git failure and a lost focus for what they are")
@phase-end
