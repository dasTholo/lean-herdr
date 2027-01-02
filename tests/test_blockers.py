"""What a card says about the tasks it waits for: the words, their place, and who counts."""

import pytest

from lean_herdr.board.blockers import NAMED_MAX, note, without_note
from lean_herdr.board.columns import DONE, DROPPED, OPEN, READY, WORKING, title, waiting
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


@pytest.fixture
def noo(monkeypatch, tmp_path, root, todo):  # noqa: F811
    """The notes of another project in the same vault, both empty. `root` wrote its table first."""
    write_vault(monkeypatch, tmp_path, TABLE + OTHER)
    folder = todo.parents[1] / "Noo"
    folder.mkdir()
    for name in ("Todo.md", "Archive.md"):
        (folder / name).write_text("", encoding="utf-8")
    return folder


@pytest.mark.parametrize("mark", [OPEN, WORKING, DROPPED])
def test_an_open_task_in_another_todo_holds_a_card_back(noo, todo, say, mark):  # noqa: F811
    (noo / "Todo.md").write_text(f"- [{mark}] theirs  [id:: x-9]\n", encoding="utf-8")
    todo.write_text(WAITING, encoding="utf-8")
    refused = say("move", "b-2", "ready", "--reason", "x")
    ids = f"b-1 ({title(OPEN)}), x-9 ({title(mark)})"
    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
    assert waits(1, 3, "b-1  ", f"x-9 {mark}") in todo.read_text(encoding="utf-8")
    answer = say("list")
    assert answer["tasks"][0]["waits_for"] == answer["tasks"][0]["waits_for_all"] == ["b-1", "x-9"]
    assert "warnings" not in answer and "theirs" not in str(answer)
    (noo / "Todo.md").write_text("- [x] theirs  [id:: x-9]\n", encoding="utf-8")
    say("sync")
    assert waits(2, 3, "b-1  ") in todo.read_text(encoding="utf-8")


def test_a_task_in_archives_alone_is_done_whatever_its_mark_there(noo, todo, say):  # noqa: F811
    (noo / "Archive.md").write_text("- [ ] theirs  [id:: x-9]\n", encoding="utf-8")
    (noo / "Todo.md").write_text("It only names `[id:: x-9]`\n", encoding="utf-8")
    todo.write_text(WAITING, encoding="utf-8")
    say("sync")
    assert waits(2, 3, "b-1  ") in todo.read_text(encoding="utf-8")


def test_an_open_task_elsewhere_counts_beside_a_note_that_cannot_be_read(noo, todo, say):  # noqa: F811
    (noo / "Todo.md").write_text("- [/] theirs  [id:: x-9]\n", encoding="utf-8")
    (noo / "Archive.md").unlink()
    todo.write_text(WAITING, encoding="utf-8")
    say("sync")
    assert waits(1, 3, "b-1  ", "x-9 /") in todo.read_text(encoding="utf-8")


@pytest.fixture(params=["missing", "undecodable", "broken table"])
def unread(request, monkeypatch, tmp_path, noo):
    """Call it, and the todo of the other project cannot be read; once more, and it can."""
    broken = []

    def switch():
        broken.append(1)
        gone = len(broken) % 2 == 1
        if request.param == "broken table":
            table = '[board.other]\ntodo = "Noo/Todo.md"\n' if gone else OTHER
            write_vault(monkeypatch, tmp_path, TABLE + table)
        elif gone and request.param == "missing":
            (noo / "Todo.md").unlink()
        else:
            (noo / "Todo.md").write_bytes(b"\xff" if gone else b"")

    return switch


def test_an_unread_todo_leaves_open_what_the_own_archive_lacks(unread, todo, say):  # noqa: F811
    """b-7 stands in the own archive, x-9 nowhere else, b-1 in the own todo."""
    unread()
    todo.write_text(WAITING, encoding="utf-8")
    refused = say("move", "b-2", "ready", "--reason", "x")
    unclear = WORDS["unclear"]
    ids = f"b-1 ({title(OPEN)}), x-9 ({unclear})"
    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
    noted = waits(1, 3, "b-1  ", "x-9").replace(GONE, unclear)
    assert f"- [ ] After it{noted} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
    answer = say("list")
    assert answer["tasks"][0]["waits_for"] == ["b-1", "x-9"]
    assert [w.partition(":")[0] for w in answer["warnings"]] == ["ids_unreadable"]
    unread()
    say("sync")
    named = waits(1, 3, "b-1  ", "x-9")
    assert f"- [ ] After it{named} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
    unread()
    todo.write_text(WAITING.replace("b-1, b-7, x-9", "b-7"), encoding="utf-8")
    assert say("move", "b-2", "ready", "--reason", "x")["ok"] is True, "what is archived is done"


def test_beside_an_unread_own_archive_everything_missing_is_open(unread, todo, say):  # noqa: F811
    unread()
    todo.with_name("Archive.md").unlink()
    todo.write_text(WAITING, encoding="utf-8")
    refused = say("move", "b-2", "ready", "--reason", "x")
    unclear = WORDS["unclear"]
    ids = f"b-1 ({title(OPEN)}), b-7 ({unclear}), x-9 ({unclear})"
    assert refused["error"] == f"not_yet: {texts()['missing']['depends'].format(ids=ids)}"
    assert say("list")["tasks"][0]["waits_for"] == ["b-1", "b-7", "x-9"]


def test_an_unread_todo_pushes_no_card_back(unread, noo, todo, say):  # noqa: F811
    """x-7 stands in the archive of the other project: that settles it while all can be read."""
    (noo / "Archive.md").write_text("- [x] theirs  [id:: x-7]\n", encoding="utf-8")
    cards = "".join(
        f"- [{mark}] Task  [id:: b-{n}]  [dependsOn:: x-7, b-9]\n\t- {DONE_WHEN} it runs\n"
        for n, mark in enumerate((OPEN, READY, WORKING), 1)
    )
    todo.write_text(cards + "- [x] Own  [id:: b-9]\n", encoding="utf-8")
    say("sync")
    assert WORDS["unclear"] not in todo.read_text(encoding="utf-8")
    unread()
    assert say("sync")["moved"] == []
    text = todo.read_text(encoding="utf-8")
    assert all(f"- [{mark}] Task (" in text for mark in (OPEN, READY, WORKING))
    assert text.count(WORDS["unclear"]) == 3, "and each says why it would not get there now"
    todo.write_text(text.replace(f"- [{OPEN}]", f"- [{READY}]"), encoding="utf-8")
    back = [(m["from"], m["to"]) for m in say("sync")["moved"]]
    assert back == [(title(OPEN), title(READY)), (title(READY), title(OPEN))]


def test_the_mark_in_the_own_todo_counts_before_one_elsewhere():
    text = card(DONE, "a-1") + card(OPEN, fields=needs("a-1", "a-2"))
    read = Todo(text, open_elsewhere={"a-1": OPEN, "a-2": WORKING})
    assert read.cards.open_marks == {"a-2": WORKING, "b-1": OPEN}
    read.set_mark("a-1", OPEN)
    assert read.cards.open_marks["a-1"] == OPEN and read.cards.open_marks["a-2"] == WORKING


def test_an_open_mark_elsewhere_counts_before_the_own_archive():
    text = card(OPEN, fields=needs("a-1", "a-2", "a-3"))
    marks, archive = {"a-1": WORKING}, {"a-1", "a-2"}
    read = Todo(text, open_elsewhere=marks, todos_unread=True, own_archive=archive)
    assert waiting(read.cards["b-1"], read.cards) == ["a-1", "a-3"]
    assert read.cards.unclear == {"a-3"}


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
