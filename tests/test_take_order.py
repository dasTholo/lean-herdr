"""The order that takes a run's cards: what it means to the run, the board, and the other orders."""

import pytest

from lean_herdr.board.columns import WORKING
from lean_herdr.board.overview import view_of
from lean_herdr.board.runs import read_runs
from lean_herdr.orders.ordercmd import cancel_order
from lean_herdr.orders.orderlog import append, read_events
from lean_herdr.orders.orders import TAKE, TakenCard, fold
from lean_herdr.orders.report import order_text
from lean_herdr.plan.adopt import adopt
from lean_herdr.plan.plancmd import next_result
from lean_herdr.plan.target import for_worktree, plan_orders
from tests.gitrepo import SPEC
from tests.test_target import world  # noqa: F401 -- a fixture

TAKEN = TakenCard("b-2", "Two", "- mine\n  - deeper")


def take(world, task_id="o-0", cards=(TAKEN,), **more):  # noqa: F811
    """The order as `board take` writes it."""
    rows = [{"id": card.id, "title": card.title, "text": card.text} for card in cards]
    given = {"to_agent": "orch", "description": "take", "plan": "shop", "step": TAKE}
    created = {**given, "target": "dev", "cards": rows, **more}
    append(task_id, "created", "orch", created, orders=world.log)
    return task_id


def state(world, task_id="o-0"):  # noqa: F811
    return fold(read_events(task_id, orders=world.log)).state


def step(world):  # noqa: F811
    return next_result(world.root, "shop", {}, orders_dir=world.log, runner=world.repo)


def test_it_keeps_the_cards_and_shows_their_text(world):  # noqa: F811
    order = fold(read_events(take(world), orders=world.log))
    assert order.cards == (TAKEN,)
    text = order_text(order, orders_dir=world.log, cwd=world.root)
    assert "b-2: Two\n- mine\n  - deeper\n" in text


@pytest.mark.parametrize("cards", [None, "b-2", ["b-2"], [{"title": "x"}]])
def test_cards_nobody_can_read_are_none(world, cards):  # noqa: F811
    append("o-0", "created", "orch", {"step": TAKE, "cards": cards}, orders=world.log)
    assert fold(read_events("o-0", orders=world.log)).cards == ()


def test_the_run_begins_with_its_plan_and_its_cards_are_at_work(world):  # noqa: F811
    take(world)
    assert step(world) == {"ok": True, "target": "dev", "step": "plan", "work": "plan", "round": 1}
    runs = world.runs()
    run = runs.by_task["b-2"]
    assert (run.slug, run.target, run.trouble) == ("shop", WORKING, None)
    assert list(runs.by_task) == ["b-2"] and runs.no_tasks == {}, "no spec is named yet"


def test_an_orchestrator_that_is_gone_is_no_trouble_of_the_run(world):  # noqa: F811
    view = view_of(take(world), orders_dir=world.log, agents=frozenset())
    assert view.row["agent_alive"] is False
    runs = read_runs([view], {}, root=world.root, runner=world.repo)
    assert runs.by_task["b-2"].trouble is None


def test_the_cards_of_the_spec_join_the_ones_it_took(world):  # noqa: F811
    take(world)
    world.order()
    assert world.runs().tasks == {"shop": ("b-2", "b-1")}


def test_the_target_it_recorded_holds_for_the_run(world):  # noqa: F811
    world.repo.git("branch", "feat/big")
    take(world, target="feat/big")
    assert for_worktree(world.root, "plan/shop", None, runner=world.repo) == ("feat/big",) * 2
    assert world.order()["target"] == "feat/big"


def test_it_ends_once_the_run_has_begun(world):  # noqa: F811
    take(world)
    first = world.order()["task_id"]
    assert state(world) == "created", "nobody has begun the first order yet"
    append(first, "working", "w", orders=world.log)
    world.order("plan-review", spec=None)
    assert state(world) == "completed"
    refused = cancel_order("o-0", "x", root=world.root, orders_dir=world.log)
    assert refused["ok"] is False and "already completed" in refused["error"]


def test_canceled_before_the_run_began_it_gives_the_cards_back(world):  # noqa: F811
    take(world)
    first = world.order()["task_id"]
    for task_id in (first, "o-0"):
        assert cancel_order(task_id, "x", root=world.root, orders_dir=world.log)["ok"] is True
    runs = world.runs()
    assert runs.by_task == runs.tasks == {}


def test_the_human_may_approve_a_plan_for_cards_that_were_taken(world):  # noqa: F811
    take(world)
    orders = plan_orders("shop", orders_dir=world.log)
    answer = adopt(world.root, "shop", SPEC, {}, orders, orders_dir=world.log, runner=world.repo)
    assert answer["ok"] is True, answer
    assert step(world)["step"] == "implement"
    world.order("implement", spec=None, plan_task="1")
    assert state(world) == "completed", "the approval began the run"
