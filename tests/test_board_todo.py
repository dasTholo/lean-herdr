"""The todo as cards: what is one, what a change touches, and that all else stays as it is."""

import pytest

from lean_herdr.board.texts import TEXT_MAX, clean, texts
from lean_herdr.board.todo import Todo, TodoError, ids_in, task_ids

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


@pytest.mark.parametrize(
    ("text", "tagged"),
    [
        ("t  [id:: a-1]", "t #lh/new  [id:: a-1]"),
        ("t #lh  [id:: a-1]", "t #lh/new  [id:: a-1]"),
        ("a #lh/old b  [id:: a-1]", "a #lh/new b  [id:: a-1]"),
        ("a #lh/old/deep, b  [id:: a-1]", "a #lh/new, b  [id:: a-1]"),
        ("(see #lh/old) b  [id:: a-1]", "(see #lh/new) b  [id:: a-1]"),
        ('say "a #lh/old" b  [id:: a-1]', 'say "a #lh/new" b  [id:: a-1]'),
        ("**see #lh/old** b  [id:: a-1]", "**see #lh/new** b  [id:: a-1]"),
        ("*a #lh* b  [id:: a-1]", "*a #lh/new* b  [id:: a-1]"),
        ("say “a #lh/old” b  [id:: a-1]", "say “a #lh/new” b  [id:: a-1]"),
        ("a #lh b #lh/old c  [id:: a-1] #lh", "a #lh/new b c  [id:: a-1]"),
        ("t  [id:: a-1] #lh/old ^b1", "t  [id:: a-1] #lh/new ^b1"),
        ("t #lhx #lh-x #own/lh  [id:: a-1]", "t #lhx #lh-x #own/lh #lh/new  [id:: a-1]"),
        ("see `#lh`  [id:: a-1]", "see `#lh` #lh/new  [id:: a-1]"),
        ("see ` #lh ` #lh  [id:: a-1]", "see ` #lh ` #lh/new  [id:: a-1]"),
        ("``a ` #lh `` b  [id:: a-1]", "``a ` #lh `` b #lh/new  [id:: a-1]"),
        ("one ` #lh tick  [id:: a-1]", "one ` #lh/new tick  [id:: a-1]"),
    ],
)
def test_a_line_carries_one_tag_of_the_family(text, tagged):
    todo = Todo(f"- [ ] {text}\n")
    todo.tag("a-1", "#lh/new")
    assert todo.text == f"- [ ] {tagged}\n"
    todo.tag("a-1", "#lh/new")
    assert todo.text == f"- [ ] {tagged}\n", "a second pass changes nothing"


def test_a_title_carries_no_tag_of_the_family():
    note = "- [ ] Fix `#lh` #lh/old, now #own #lh  [id:: a-1]\n"
    assert Todo(note).cards["a-1"].title == "Fix `#lh`, now #own"
    todo = Todo("## A\n")
    todo.add("A", "a-1", "Fix #lh/old now", "it runs", "#lh/new")
    assert "- [ ] Fix #lh/new now  [id:: a-1]\n" in todo.text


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


@pytest.mark.parametrize("quoted", ["`[id:: a-9]`", "[id:: a-9]", '"[id:: a-9]"'])
def test_an_id_quoted_in_the_title_is_not_the_tasks_id(quoted):
    note = f"- [ ] Fix {quoted} now  [id:: a-1]\n- [ ] other  [id:: a-9]\n"
    todo = Todo(note)
    assert list(todo.cards) == ["a-1", "a-9"] and todo.duplicates == set()
    assert task_ids(note) == ["a-1", "a-9"], "a quoted id is no second task"
    assert todo.cards["a-1"].title == f"Fix {quoted} now"
    todo.tag("a-1")
    assert f"- [ ] Fix {quoted} now #lh  [id:: a-1]\n" in todo.text


@pytest.mark.parametrize(
    "quoted",
    [
        "`[id:: a-1]`",
        "``a ` [id:: a-1]``",
        '"[id:: a-1]"',
        "„[id:: a-1]“",
        "“[id:: a-1]”",
        "«[id:: a-1]»",
    ],
)
def test_a_task_that_only_quotes_an_id_is_no_card(quoted):
    note = f"- [ ] see {quoted} first\n"
    todo = Todo(note)
    assert todo.cards == {} and task_ids(note) == [] and todo.misplaced == []
    assert ids_in(note) == ["a-1"], "a new id still keeps clear of it"


@pytest.mark.parametrize(
    "line",
    [
        "see [id:: a-2] first",
        "t  [id:: a-2] later",
        "t  [id:: a-2] 📅 2027-01-01",
        "t's  [id:: a-2] isn't done",
        't 5"  [id:: a-2] wide',
        "the 'old [id:: a-2] readers' list",
        "see '[id:: a-2]' first",
    ],
)
def test_an_id_with_text_behind_it_is_no_card_but_is_told(line):
    note = f"# A\n\n- [ ] {line}\n\t- [ ] below [id:: a-3] too\n"
    todo = Todo(note)
    assert todo.cards == {} and todo.text == note
    assert todo.misplaced == [("a-2", 3)], "only a top-level task would be a card"
    assert task_ids(note) == ["a-2", "a-3"] and todo.cards.unsettled == {"a-2", "a-3"}
    assert Todo(f"{note}- [ ] clean  [id:: a-2]\n").duplicates == {"a-2"}
    assert Todo(f"- [x] {line}\n").cards.unsettled == frozenset()


def test_quoted_fields_do_not_speak_for_the_task():
    note = "- [ ] on [dependsOn:: a-7] and [completion:: x]: no  [id:: a-1]\n"
    todo = Todo(note)
    assert todo.cards["a-1"].depends == ()
    todo.set_field("a-1", "completion", "2026-12-30")
    assert todo.text == note.rstrip("\n") + "  [completion:: 2026-12-30]\n"
    todo.drop_field("a-1", "completion")
    assert todo.text == note


def test_fields_tags_and_a_block_link_may_end_a_line_in_any_order():
    note = "- [ ] t [id:: a-1], #lh  [note:: see [[x]]]  [dependsOn:: a-2] ^b1\n"
    card = Todo(note).cards["a-1"]
    assert (card.title, card.depends) == ("t ^b1", ("a-2",))


def test_a_line_with_two_id_fields_is_left_alone_and_told():
    note = "- [ ] quotes [id:: a-1]  [id:: a-2]\n"
    todo = Todo(note)
    assert todo.cards == {} and todo.text == note
    assert todo.ambiguous == [("a-1", "a-2")]
    assert task_ids(note) == ["a-1", "a-2"], "either may be meant: neither is free"


def test_mixed_line_ends_hide_nothing_and_stay():
    note = "## A\r\n- [ ] one  [id:: a-1]\n\t- mine\r\n- [ ] two  [id:: a-2]\n## B\r\n"
    todo = Todo(note)
    assert list(todo.cards) == ["a-1", "a-2"] and todo.text == note
    todo.tag("a-2")
    todo.put_lines("a-1", [], ["Run: x"])
    todo.add("A", "a-3", "three", "it runs")
    one = "- [ ] one  [id:: a-1]\n\t- Run: x\n\t- mine\r\n"
    two = "- [ ] two #lh  [id:: a-2]\n- [ ] three #lh  [id:: a-3]\n"
    assert todo.text == f"## A\r\n{one}{two}\t- {DONE_WHEN} it runs\n## B\r\n"
    assert todo.next_id("B", (), "b") == "b-1"


def test_a_note_without_a_last_line_end_gets_none():
    todo = Todo("- [ ] one  [id:: a-1]\r\n\t- mine")
    todo.put_lines("a-1", [], ["Run: x"])
    todo.add_line("a-1", "more")
    assert todo.text == "- [ ] one  [id:: a-1]\r\n\t- Run: x\r\n\t- mine\r\n\t- more"


def test_an_agents_text_is_one_plain_line():
    text = "a\n\n[[Note]] ![[x]] `= 1` ```js\n[id:: a-1] (k:: v) <b> %%c%% https://x.y"
    assert clean(text) == ("a ((Note)) !((x)) '= 1' '''js (id: a-1) (k: v) ‹b› %c% https: //x.y")
    assert len(clean("x" * 500)) == TEXT_MAX and clean("x" * 500).endswith("…")
    assert clean("x" * TEXT_MAX) == "x" * TEXT_MAX


def test_a_note_that_lost_its_last_card_keeps_the_end_of_the_line_before():
    todo = Todo("- [ ] stays  [id:: a-1]\n- [x] goes  [id:: a-2]")
    todo.cut("a-2")
    assert todo.text == "- [ ] stays  [id:: a-1]\n"
    todo.add_line("a-1", "more")
    assert todo.text == "- [ ] stays  [id:: a-1]\n\t- more\n"
