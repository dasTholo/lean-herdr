"""What a column asks, how a card follows its run, and what a move by hand meets."""

import json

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
    lack = f"{asked['done_when']}, {asked['depends'].format(ids=f'a-2 ({title(OPEN)})')}"
    assert board.mark() == OPEN and back(OPEN, lack) in board.text
    board.drag(DONE, "a-2")
    board.settle()
    assert back(OPEN, asked["done_when"]) in board.text, "only what is still missing"
    board.text += f"\t- {WORDS['todo']['done_when']} it runs\n"
    board.settle()
    assert back(OPEN, "").rstrip() not in board.text
    board.drag(READY)
    assert board.settle() == [("b-1", OPEN, READY, HAND)]


def test_the_reason_stays_when_the_blocker_is_done_in_the_same_pass():
    """Gone at once, it would leave a card that jumped back without a word."""
    done_when = f"{WORDS['todo']['done_when']} it runs"
    waits = card(OPEN, "b-1", done_when, fields="  [dependsOn:: a-1]")
    board = Board(waits + card(PREPUSH, "a-1"))
    board.settle({"a-1": run(PREPUSH)})
    board.drag(READY)
    board.settle({"a-1": run(DONE)})
    lack = WORDS["missing"]["depends"].format(ids=f"a-1 ({title(PREPUSH)})")
    assert (board.mark(), board.mark("a-1")) == (OPEN, DONE)
    assert back(OPEN, lack) in board.text
    board.memory = json.loads(json.dumps(board.memory))
    board.settle({"a-1": run(DONE)})
    assert back(OPEN, lack) in board.text, "until the card moves again"
    board.drag(READY)
    assert board.settle({"a-1": run(DONE)}) == [("b-1", OPEN, READY, HAND)]
    assert back(OPEN, lack) not in board.text


def test_a_dependency_on_an_open_subtask_still_waits():
    """A subtask is no card, but its id is in the todo: not settled before its box is ticked."""
    parent = "- [ ] Parent #lh  [id:: a-1]\n\t- [ ] part  [id:: a-2]\n"
    done_when = f"{WORDS['todo']['done_when']} it runs"
    board = Board(parent + card(OPEN, "b-1", done_when, fields="  [dependsOn:: a-2]"))
    board.settle()
    board.drag(READY)
    board.settle()
    lack = WORDS["missing"]["depends"].format(ids=f"a-2 ({title(OPEN)})")
    assert board.mark() == OPEN and back(OPEN, lack) in board.text
    board.text = board.text.replace("[ ] part", "[x] part")
    board.settle()
    assert back(OPEN, lack) not in board.text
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
    # A line of the human's that starts like our run line.
    mine = (f"{WORDS['line']['run'].partition(':')[0]} by hand", "mine")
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


def test_a_doubled_id_is_told_even_while_the_run_gives_no_answer():
    board = Board(card(PREPUSH, "b-1", "mine"))
    board.settle({"b-1": run(PREPUSH, trouble="gone")})
    before = board.text
    for note in ("Noo/Todo", "Lean/Todo"):
        assert board.settle(unknown={"b-1"}, doubled={"b-1": [note]}) == []
        told = double(note, trouble="gone; ")
        assert board.text == card(PREPUSH, "b-1", ran(), told, "mine")
    assert board.settle(unknown={"b-1"}) == [] and board.text == before


def test_the_line_of_a_doubled_id_comes_alone_and_goes_while_the_run_is_unread():
    """A card never seen, and one sent back: the line stands before the reason."""
    both = {"b-1": ["Noo/Todo"]}
    new = Board(card(OPEN))
    new.settle(unknown={"b-1"}, doubled=both)
    assert new.text == card(OPEN, "b-1", double("Noo/Todo"))
    new.settle(unknown={"b-1"})
    assert new.text == card(OPEN)

    board = Board(card(OPEN))
    board.settle()
    board.drag(PREPUSH)
    board.settle()
    before = board.text
    reason = back(OPEN, WORDS["missing"]["run"])
    board.settle(unknown={"b-1"}, doubled=both)
    assert board.text == card(OPEN, "b-1", double("Noo/Todo"), reason)
    board.settle(unknown={"b-1"})
    assert board.text == before


def test_a_run_that_gives_no_answer_leaves_its_cards_alone():
    board = Board(card(PREPUSH))
    board.settle({"b-1": run(PREPUSH)})
    before = board.text
    assert board.settle(unknown={"b-1"}) == [] and board.text == before
    assert board.settle({"b-1": run(PREPUSH)}) == [] and board.text == before


def test_a_task_the_human_accepts_stays_in_acceptance_after_the_push():
    by_hand = WORDS["todo"]["by_hand"]
    board = Board(card(PREPUSH, "b-1", by_hand))
    board.settle({"b-1": run(PREPUSH)})
    assert board.settle({"b-1": run(DONE)}) == [("b-1", PREPUSH, ACCEPTANCE, SELF)]
    assert board.settle({"b-1": run(DONE)}) == [], "and it is not sent back either"
    board.drag(DONE)
    assert board.settle({"b-1": run(DONE)}) == [("b-1", ACCEPTANCE, DONE, HAND)]


def test_the_line_counts_for_its_own_task_alone():
    by_hand = WORDS["todo"]["by_hand"]
    cards = Todo(card(OPEN, "b-1", by_hand) + card(OPEN, "b-2", "x")).cards
    assert (cards["b-1"].by_hand, cards["b-2"].by_hand) == (True, False)
