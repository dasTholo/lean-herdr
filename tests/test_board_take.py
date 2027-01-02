"""`lean-herdr board take`: what a run records when it takes its cards, and that nobody else gets them."""

import json
from threading import Barrier, Thread

import pytest

from lean_herdr.board import board as module
from lean_herdr.board import vaultfs
from lean_herdr.board.board import NO_BOARD
from lean_herdr.board.columns import OPEN, READY, WORKING, title
from lean_herdr.board.taking import take_cards
from lean_herdr.board.todo import Todo
from lean_herdr.board.vaultfs import VaultError, vault_lock
from lean_herdr.orders.ordercmd import cancel_order
from lean_herdr.orders.orderlog import read_events, task_ids
from lean_herdr.orders.orders import PLAN_SLUG_RE, TAKE, TakenCard, fold
from lean_herdr.plan.adopt import HUMAN
from lean_herdr.plan.plan import plan_path
from tests.doubles import write_vault
from tests.test_board_next import DONE_WHEN, ask, card, put, spec, waits
from tests.test_target import world  # noqa: F401 -- a fixture

AGENT, ROLE = "LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE"


@pytest.fixture(autouse=True)
def nobody(monkeypatch):
    """A worker's pane names itself, and the tests may run in one."""
    for name in (AGENT, ROLE):
        monkeypatch.delenv(name, raising=False)


def take(world, first, *others):  # noqa: F811
    return take_cards(first, others, root=world.root, runner=world.repo)


def orders(world):  # noqa: F811
    return [fold(read_events(i, orders=world.log)) for i in task_ids(orders=world.log)]


def marks(world):  # noqa: F811
    text = (world.vault / "Todo.md").read_text(encoding="utf-8")
    return {card.id: card.mark for card in Todo(text).cards.values()}


def test_it_records_the_cards_their_text_and_the_slug(world):  # noqa: F811
    put(world, card("b-1", READY, DONE_WHEN, "mine"), card("b-2", after="b-1"), card("b-3"))
    answer = take(world, "b-1", "b-2")
    taken = [
        {"id": "b-1", "title": "Task b-1", "text": f"- {DONE_WHEN}\n- mine"},
        {"id": "b-2", "title": "Task b-2", "text": f"- {DONE_WHEN}"},
    ]
    (order,) = orders(world)
    said = {"ok": True, "task_id": order.id, "slug": "b-1", "target": "dev", "spec": None}
    assert answer == {**said, "cards": taken}
    assert (order.plan, order.step, order.target, order.spec) == ("b-1", TAKE, "dev", None)
    assert order.cards == tuple(TakenCard(**one) for one in taken) and order.is_open
    assert marks(world) == {"b-1": WORKING, "b-2": WORKING, "b-3": READY}


def test_a_later_word_of_the_human_does_not_reach_the_run(world):  # noqa: F811
    put(world, card("b-1"))
    take(world, "b-1")
    path = world.vault / "Todo.md"
    path.write_text(path.read_text(encoding="utf-8").replace(DONE_WHEN, "else"), encoding="utf-8")
    assert orders(world)[0].cards[0].text == f"- {DONE_WHEN}"


def test_a_spec_brings_its_cards_and_stands_in_the_order(world):  # noqa: F811
    spec(world, tasks="[b-1, b-2, b-3, b-4]")
    put(world, card("b-1"), card("b-2"), card("b-3", after="b-1"), card("b-4"))
    answer = take(world, "b-2")
    assert [one["id"] for one in answer["cards"]] == ["b-2", "b-1", "b-3", "b-4"]
    assert answer["spec"] == orders(world)[0].spec == "docs/specs/x.md"


@pytest.mark.parametrize(
    ("first", "others", "error"),
    [
        ("b-3", (), f"not_ready: b-3 ({title(OPEN)})"),
        ("b-2", (), waits("b-2", ("b-1", READY))),
        ("b-9", (), "unknown_task: b-9"),
        ("b-1", ("b-4",), "not_a_companion: b-4 is no neighbour of b-1 and in no area of it"),
    ],
)
def test_it_checks_everything_again_and_writes_nothing(world, first, others, error):  # noqa: F811
    put(world, card("b-1"), card("b-2", after="b-1"), card("b-3", OPEN), card("b-4"))
    before = (world.vault / "Todo.md").read_bytes()
    assert take(world, first, *others) == {"ok": False, "error": error}
    assert (world.vault / "Todo.md").read_bytes() == before and orders(world) == []


def test_a_card_pulled_out_after_the_look_is_not_taken(world):  # noqa: F811
    put(world, card("b-1"))
    assert ask(world)["next"]["id"] == "b-1"
    put(world, card("b-1", OPEN))
    assert take(world, "b-1")["error"] == f"not_ready: b-1 ({title(OPEN)})"


def test_two_calls_at_once_never_get_the_same_card(world):  # noqa: F811
    put(world, card("b-1"), card("b-2"))
    together, answers = Barrier(2), []

    def call():
        together.wait()
        answers.append(take(world, "b-1"))

    threads = [Thread(target=call) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answer["ok"] for answer in answers) == [False, True]
    assert len(orders(world)) == 1


def test_it_looks_and_writes_under_the_lock_of_the_vault(world, monkeypatch):  # noqa: F811
    put(world, card("b-1"))
    monkeypatch.setattr(vaultfs, "LOCK_TIMEOUT_S", 0.0)
    with vault_lock(world.log.parent.parent), pytest.raises(VaultError):
        take(world, "b-1")
    assert orders(world) == []


def test_the_run_goes_on_before_another_one_begins(world):  # noqa: F811
    put(world, card("b-1"), card("b-2"))
    slug = take(world, "b-1")["slug"]
    assert ask(world)["held"].startswith(f"run_open: {slug}: ")
    assert take(world, "b-2")["error"].startswith(f"run_open: {slug}: ")


def test_a_canceled_take_gives_its_cards_and_its_name_back(world):  # noqa: F811
    put(world, card("b-1"))
    first = take(world, "b-1")
    assert cancel_order(first["task_id"], "x", root=world.root)["ok"] is True
    put(world, card("b-1"))
    assert take(world, "b-1")["slug"] == first["slug"]


def test_the_first_order_of_the_run_finds_its_target(world):  # noqa: F811
    world.repo.git("branch", "big", "dev")
    put(world, card("b-1", line=" #branch/big"))
    slug = take(world, "b-1")["slug"]
    assert world.order(plan=slug)["target"] == "big"


@pytest.mark.parametrize(
    ("task_id", "slug"),
    [
        ("b-1", "b-1"),
        ("B-1", "b-1"),
        ("7-1", "c7-1"),
        ("-a--b-", "a-b"),
        ("abcdefghijk-12", "abcdefghijk"),
    ],
)
def test_the_id_of_the_first_card_names_the_run(world, task_id, slug):  # noqa: F811
    put(world, card(task_id))
    assert take(world, task_id)["slug"] == slug and PLAN_SLUG_RE.fullmatch(slug)


def test_a_name_a_run_had_before_is_not_used_again(world):  # noqa: F811
    world.repo.git("branch", "plan/b-5")
    world.repo.git("switch", "-q", "dev")
    world.repo.write(plan_path("b-5-2"), "clean")
    world.repo.commit()
    world.repo.git("switch", "-q", "main")
    world.order(plan="b-5-3")
    put(world, card("b-5"))
    assert take(world, "b-5")["slug"] == "b-5-4"


@pytest.mark.parametrize(
    ("env", "actor"),
    [({}, HUMAN), ({ROLE: "orchestrator"}, "orch"), ({AGENT: "orch-2", ROLE: "x"}, "orch-2")],
)
def test_the_log_says_who_took_the_cards(world, monkeypatch, env, actor):  # noqa: F811
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    spec(world)
    put(world, card("b-1"))
    answer = take(world, "b-1")
    assert read_events(answer["task_id"], orders=world.log)[0].actor == actor


@pytest.mark.parametrize("env", [{AGENT: "orch-2"}, {ROLE: "orchestrator"}])
def test_an_agent_takes_no_card_without_a_spec(world, monkeypatch, env):  # noqa: F811
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    put(world, card("b-1"))
    before = (world.vault / "Todo.md").read_bytes()
    assert take(world, "b-1") == {"ok": False, "error": "no_spec: b-1"}
    assert (world.vault / "Todo.md").read_bytes() == before and orders(world) == []


def test_a_human_takes_a_card_without_a_spec(world):  # noqa: F811
    put(world, card("b-1"))
    answer = take(world, "b-1")
    assert (answer["ok"], answer["spec"], marks(world)) == (True, None, {"b-1": WORKING})


def test_the_command_takes_a_card_and_its_companions(world, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(module, "canonical_root", lambda: world.root)
    put(world, card("b-1"), card("b-2", after="b-1"), card("b-3", after="b-1"))
    assert module.main(["take", "b-1", "--with", "b-2", "--with", "b-3"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert [one["id"] for one in answer["cards"]] == ["b-1", "b-2", "b-3"]


def test_without_a_board_nobody_takes_a_card(world, monkeypatch, tmp_path):  # noqa: F811
    write_vault(monkeypatch, tmp_path, "")
    assert take(world, "b-1") == {"ok": False, "error": NO_BOARD}
