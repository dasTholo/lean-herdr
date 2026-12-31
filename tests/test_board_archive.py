"""`lean-herdr board archive`: what is done goes into the archive note, and nothing gets lost."""

import json

import pytest

from lean_herdr.board import archive as archive_module
from lean_herdr.board import board as module
from lean_herdr.board.board import run_board
from lean_herdr.board.texts import texts
from lean_herdr.board.todo import Todo
from lean_herdr.board.vaultfs import VaultError, vault_lock, write_note
from lean_herdr.orders.orderlog import state_dir
from tests.doubles import which_stub, write_vault
from tests.test_board import OTHER, SPEC, TABLE, git
from tests.test_plancmd import CLEAN, PLAN_FILE, Repo, order

A_1 = "- [x] One [[Note]] #lh  [id:: a-1]  [completion:: 2026-12-30]\n\t- why\n\n\t\t> quoted  \n"
A_2 = "* [x] Two  [id:: a-2]\n    - [X] below\n    - [-] not needed\n"
B_1 = "- [x] Three  [id:: b-1]\n"
TODO = f"""\
---
kind: board
---

![[Head]]

## A Runtime

{A_1}- [ ] Stays  [id:: a-3]  [dependsOn:: a-1]
{A_2}
### Deeper

{B_1}
%% settings
{{"x": 1}}
%%
"""
ARCHIVE = """\
# Finished

## a runtime

- [x] secret  [id:: a-9]

### Below

- [x] secret  [id:: a-8]

%% settings
{"y": 2}
%%
"""


@pytest.fixture
def lean(tmp_path, monkeypatch):
    """The board's folder in a vault under tmp_path, of the repository `tmp_path / "repo"`."""
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", which_stub(False))
    folder = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
    folder.mkdir()
    (tmp_path / "repo").mkdir()
    monkeypatch.setattr(module, "canonical_root", lambda: tmp_path / "repo")
    write(folder, TODO, ARCHIVE)
    return folder


@pytest.fixture
def root(lean, tmp_path):
    return tmp_path / "repo"


@pytest.fixture
def say(lean, capsys):
    """One command, its one JSON line."""

    def run(*argv):
        assert module.main(list(argv)) == 0
        out = capsys.readouterr().out
        assert out.count("\n") == 1, out
        assert "secret" not in out, "a text of the archive"
        return json.loads(out)

    return run


def write(lean, todo=None, archive=None):
    for name, text in (("Todo", todo), ("Archive", archive)):
        if text is not None:
            (lean / f"{name}.md").write_bytes(text.encode("utf-8"))


def notes(lean):
    """The todo and the archive, as they stand on disk."""
    return tuple((lean / f"{name}.md").read_bytes().decode("utf-8") for name in ("Todo", "Archive"))


def ids(answer):
    return [entry["id"] for entry in answer["archived"]]


def reasons(answer):
    return {entry["id"]: entry["reason"] for entry in answer["kept"]}


def test_done_cards_go_under_their_heading_and_no_other_line_changes(lean, say):
    answer = say("archive")
    assert answer == {
        "ok": True,
        "archived": [
            {"id": "a-1", "section": "A Runtime"},
            {"id": "a-2", "section": "A Runtime"},
            {"id": "b-1", "section": "Deeper"},
        ],
        "kept": [],
        "dry_run": False,
    }
    todo, archive = notes(lean)
    assert todo == TODO.replace(A_1, "").replace(A_2, "").replace(B_1, "")
    old = "- [x] secret  [id:: a-9]\n"
    expected = ARCHIVE.replace(old, old + A_1 + A_2)
    assert archive == expected.replace("\n%% settings", f"\n### Deeper\n\n{B_1}\n%% settings")
    assert ids(say("archive")) == [] and notes(lean) == (todo, archive), "nothing is left to move"


def test_a_dry_run_names_the_same_cards_and_writes_nothing(lean, say, tmp_path):
    before = notes(lean)
    planned = say("archive", "--dry-run")
    assert planned.pop("dry_run") is True and notes(lean) == before
    assert not (tmp_path / "data").exists(), "not even the lock"
    done = say("archive")
    assert done.pop("dry_run") is False and done == planned


def test_what_stays_is_named_with_the_reason(lean, say):
    todo = """\
- [x] Decided  [id:: ent-1]
- [x] Half done  [id:: a-1]
\t- [x] below
\t\t1. [ ] further below
- [x] Twin  [id:: a-2]
- [x] Twin  [id:: a-2]
- [x] No id
- [-] Dropped  [id:: a-3]
- [x] Changed  [id:: a-9]
- [ ] Open  [id:: a-4]
"""
    write(lean, todo)
    answer = say("archive")
    assert answer["ok"] is True and answer["archived"] == []
    assert reasons(answer) == {
        "ent-1": "decision",
        "a-1": "open_subtask",
        "a-2": "duplicate_id",
        "a-9": "other_text",
    }
    assert notes(lean) == (todo, ARCHIVE)


def test_an_id_another_project_has_too_stays(monkeypatch, tmp_path, lean, say):
    write_vault(monkeypatch, tmp_path, TABLE + OTHER)
    other = tmp_path / "vault" / "Noo"
    other.mkdir()
    write(other, "- [ ] theirs  [id:: b-1]\n", "- [x] secret  [id:: a-2]\n")
    answer = say("archive")
    assert ids(answer) == ["a-1"]
    assert reasons(answer) == {"a-2": "duplicate_id", "b-1": "duplicate_id"}


def test_while_another_projects_note_is_unread_nothing_moves(monkeypatch, tmp_path, lean, say):
    write_vault(monkeypatch, tmp_path, TABLE + OTHER)
    unread = [f"ids_unreadable: Noo/{name}: FileNotFoundError" for name in ("Todo", "Archive")]
    for argv in (("archive",), ("archive", "--dry-run")):
        answer = say(*argv)
        assert (answer["ok"], answer["error"]) == (False, "; ".join(unread))
    assert notes(lean) == (TODO, ARCHIVE)


@pytest.fixture
def killed(monkeypatch, say):
    """`board archive` breaks off between the two notes."""
    calls = []

    def once(path, build):
        calls.append(path)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return write_note(path, build)

    with monkeypatch.context() as patch:
        patch.setattr(archive_module, "write_note", once)
        with pytest.raises(KeyboardInterrupt):
            module.main(["archive"])


def test_a_call_killed_between_the_notes_is_ended_by_the_next_one(lean, say, killed):
    todo, archive = notes(lean)
    assert todo == TODO, "no card is missing"
    assert {"a-1", "a-2", "b-1"} <= Todo(archive).cards.keys()
    assert ids(say("archive", "--dry-run")) == ["a-1", "a-2", "b-1"]
    assert ids(say("archive")) == ["a-1", "a-2", "b-1"]
    left, after = Todo(notes(lean)[0]), Todo(notes(lean)[1])
    assert after.text == archive and not after.duplicates, "no card stands there twice"
    assert set(left.cards) == {"a-3"}


def test_a_pass_after_the_kill_leaves_the_half_moved_cards_alone(root, lean, say, killed):
    """It would write its own lines below them, and nobody could tell them from other cards."""
    answer = run_board(root=root, runner=git())
    assert answer is not None and answer["warnings"] == [
        f"duplicate_id: {task_id}: Lean/Todo, Lean/Archive" for task_id in ("a-1", "a-2", "b-1")
    ]
    todo = Todo(notes(lean)[0])
    assert all("".join(f"{line}\n" for line in todo.block(i)) == text for i, text in CARDS.items())
    assert say("move", "a-1", "open", "--reason", "x")["error"].startswith("duplicate_id: a-1: ")
    assert ids(say("archive")) == ["a-1", "a-2", "b-1"]


CARDS = {"a-1": A_1, "a-2": A_2, "b-1": B_1}


def test_an_open_card_somebody_copied_into_the_archive_is_a_doubled_one(root, lean):
    card = "- [ ] Open #lh  [id:: a-1]\n"
    write(lean, card, card)
    run_board(root=root)
    text = texts()["trouble"]["double"].format(notes="Lean/Archive")
    assert text in notes(lean)[0], "only a done card can be on its way"


def test_a_card_changed_after_the_kill_stays_and_is_named(lean, say, killed):
    archive = notes(lean)[1]
    write(lean, TODO.replace("\t- why", "\t- why not"))
    answer = say("archive")
    assert ids(answer) == ["a-2", "b-1"] and reasons(answer) == {"a-1": "other_text"}
    assert "\t- why not\n" in notes(lean)[0] and notes(lean)[1] == archive


@pytest.mark.parametrize("at", ["Archive", "Todo"])
def test_what_the_human_types_meanwhile_survives_in_both_notes(monkeypatch, lean, say, at):
    typed = []

    def slow(path, build):
        def meanwhile(old):
            new = build(old)
            if path.stem == at and not typed:
                typed.append(path.write_bytes(path.read_bytes().replace(b"%%\n", b"%%\nmine\n")))
            return new

        return write_note(path, meanwhile)

    monkeypatch.setattr(archive_module, "write_note", slow)
    assert ids(say("archive")) == ["a-1", "a-2", "b-1"] and typed
    todo, archive = notes(lean)
    assert "mine\n" in (todo if at == "Todo" else archive)
    assert set(Todo(todo).cards) == {"a-3"} and set(CARDS) <= Todo(archive).cards.keys()


def test_a_card_changed_between_the_two_writes_is_not_lost(monkeypatch, lean, say):
    def slow(path, build):
        if path.stem == "Todo":
            write(lean, TODO.replace("\t- why", "\t- new thought"))
        return write_note(path, build)

    monkeypatch.setattr(archive_module, "write_note", slow)
    answer = say("archive")
    assert ids(answer) == ["a-2", "b-1"] and reasons(answer) == {"a-1": "other_text"}
    assert "\t- new thought\n" in notes(lean)[0]


def test_line_ends_and_the_missing_last_one_stay(lean, say):
    write(lean, "## A\r\n\r\n- [ ] Stays  [id:: a-3]\r\n- [x] Goes  [id:: a-1]", "## A\n\nmine")
    assert ids(say("archive")) == ["a-1"]
    assert notes(lean) == (
        "## A\r\n\r\n- [ ] Stays  [id:: a-3]\r\n",
        "## A\n\nmine\n\n- [x] Goes  [id:: a-1]",
    )
    write(lean, "- [x] Goes  [id:: a-2]\r\n\t- below\r\n", "")
    assert ids(say("archive")) == ["a-2"]
    assert notes(lean) == ("", "- [x] Goes  [id:: a-2]\r\n\t- below\r\n")


@pytest.mark.parametrize(
    ("archive", "expected"),
    [
        ("", "### A\n\n{card}"),
        ("## A\n", "## A\n\n{card}"),
        ("## A\n\nx\n\n### a\n\n- y\n\n## B\n", "## A\n\nx\n\n### a\n\n- y\n{card}\n## B\n"),
        ("## A\n## B\n", "## A\n\n{card}\n## B\n"),
        ("text\n\n\n", "text\n\n### A\n\n{card}\n\n"),
        ("%% one line %%\n", "### A\n\n{card}\n%% one line %%\n"),
        ("50 %%\n", "50 %%\n\n### A\n\n{card}"),
    ],
)
def test_where_a_card_goes(lean, say, archive, expected):
    card = "- [x] Goes  [id:: a-1]\n"
    write(lean, f"### A\n\n{card}", archive)
    assert ids(say("archive")) == ["a-1"]
    assert notes(lean) == ("### A\n\n", expected.format(card=card))


@pytest.mark.parametrize(
    ("archive", "expected"),
    [
        ("---\nx: 1\n---\n## A\n", "---\nx: 1\n---\n\n{card}\n## A\n"),
        ("## A\n\n- y\n\n## B\n", "{card}\n## A\n\n- y\n\n## B\n"),
    ],
    ids=["below the frontmatter", "above the first line"],
)
def test_a_card_without_a_heading_goes_before_the_first_one(lean, say, archive, expected):
    write(lean, B_1, archive)
    assert say("archive")["archived"] == [{"id": "b-1", "section": None}]
    assert notes(lean) == ("", expected.format(card=B_1))


def test_a_card_that_would_be_no_task_in_the_archive_stays(lean, say):
    write(lean, archive="```\nsecret, and nobody closed this\n")
    before = notes(lean)
    error = "archive_unclear: a-1, a-2, b-1 would be no task there"
    for argv in (("archive", "--dry-run"), ("archive",)):
        answer = say(*argv)
        assert (answer["ok"], answer["error"]) == (False, error) and notes(lean) == before


@pytest.mark.parametrize("name", ["Todo", "Archive"])
def test_a_note_that_is_missing_or_unreadable_stops_it_without_a_word_of_it(lean, say, name):
    path = lean / f"{name}.md"
    others = [note for note in lean.iterdir() if note != path]
    before = [note.read_bytes() for note in others]
    for text in (None, b"- [x] secret \xff  [id:: a-1]\n"):
        path.unlink()
        if text is not None:
            path.write_bytes(text)
        for argv in (("archive",), ("archive", "--dry-run")):
            answer = say(*argv)
            assert answer["ok"] is False and "a-1" not in answer["error"]
        assert path.exists() is (text is not None)
        path.write_bytes(b"")
    assert [note.read_bytes() for note in others] == before


def test_it_waits_for_the_lock_of_the_board(monkeypatch, root, say, lean):
    monkeypatch.setattr("lean_herdr.board.vaultfs.LOCK_TIMEOUT_S", 0.0)
    with vault_lock(state_dir(root).parent.parent):
        assert say("archive")["error"].startswith("vault_busy: ")
        assert notes(lean) == (TODO, ARCHIVE)
        assert say("archive", "--dry-run")["ok"] is True


def test_without_a_board_there_is_nothing_to_move(monkeypatch, tmp_path, say):
    write_vault(monkeypatch, tmp_path, "")
    assert say("archive") == {"ok": True, "archived": [], "kept": [], "dry_run": False}


def test_an_archived_card_settles_a_dependency_and_comes_back_through_no_pass(root, lean, say):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    runner = git("[a-1, b-1]")
    say("archive")
    for only in (None, "shop"):
        answer = run_board(root=root, only=only, runner=runner)
        assert answer == {"ok": True, "moved": []}, only
    todo = Todo(notes(lean)[0], elsewhere={"a-1"})
    assert set(todo.cards) == {"a-3"} and not todo.cards.lost and "(" not in todo.block("a-3")[0]


def test_a_run_nobody_can_read_any_more_is_told_until_its_last_card_is_archived(root, lean, say):
    """Its cards are out of the way: nobody has to look after that run."""
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    broken = Repo(
        {f"plan/shop:{PLAN_FILE}": "x", f"main:{SPEC}": "---\ntasks: [a-1, a-3]\n---\n"},
        {"clean": CLEAN},
    )
    say("archive")
    for tasks, count in (("a-1, a-3", 1), ("a-1, b-1", 0)):
        broken.files[f"main:{SPEC}"] = f"---\ntasks: [{tasks}]\n---\n"
        answer = run_board(root=root, runner=broken)
        assert answer is not None and len(answer.get("warnings", [])) == count, tasks


def test_an_error_of_the_file_system_names_its_kind_alone(monkeypatch, lean):
    def full(*_a):
        raise OSError("secret")

    monkeypatch.setattr(archive_module, "write_note", full)
    with pytest.raises(VaultError, match=r"^archive_failed: OSError$"):
        archive_module.archive_done(root=lean.parents[1] / "repo")
