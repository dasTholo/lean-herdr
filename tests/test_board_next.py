"""`lean-herdr board next`: which card comes next, what goes along with it, and why not another."""

import json

import pytest

from lean_herdr.board import board as module
from lean_herdr.board import memory
from lean_herdr.board.board import NO_BOARD, run_board
from lean_herdr.board.choosing import Desk, next_card
from lean_herdr.board.columns import (
    ACCEPTANCE,
    DONE,
    DROPPED,
    OPEN,
    PREPUSH,
    READY,
    WORKING,
    title,
)
from lean_herdr.board.config import board_paths
from lean_herdr.board.overview import all_views
from lean_herdr.board.texts import texts
from lean_herdr.orders.orderlog import append
from lean_herdr.orders.orders import TAKE
from lean_herdr.plan.plan import PlanError
from tests.doubles import Completed, write_vault
from tests.gitrepo import SPEC
from tests.test_target import world  # noqa: F401 -- a fixture

WORDS = texts()
DONE_WHEN = f"{WORDS['todo']['done_when']} it runs"
BY_HAND = WORDS["todo"]["by_hand"]
APPROVED = WORDS["spec"]["approved"]


def card(task_id, mark=READY, *below, line="", fields="", after=""):
    """A card. `below`: its lines, a done-when line unless the caller says what stands there."""
    wait = f"  [dependsOn:: {after}]" if after else ""
    rows = "".join(f"\t- {row}\n" for row in below or (DONE_WHEN,))
    return f"- [{mark}] Task {task_id}{line}  [id:: {task_id}]{fields}{wait}\n{rows}"


def put(world, *cards):  # noqa: F811
    (world.vault / "Todo.md").write_text("# Shop\n" + "".join(cards), encoding="utf-8")


def spec(world, path="docs/specs/x.md", tasks="[b-1]", status=APPROVED, branch="dev"):  # noqa: F811
    world.repo.git("switch", "-q", branch)
    world.repo.write(path, f"---\nstatus: {status}\ntasks: {tasks}\n---\n")
    world.repo.commit()
    world.repo.git("switch", "-q", "main")


def take(world, *ids, slug="run", target="dev"):  # noqa: F811
    """The order `board take` writes."""
    rows = [{"id": i, "title": i, "text": ""} for i in ids]
    given = {"to_agent": "orch", "description": "x", "plan": slug, "step": TAKE}
    append(
        f"t-{slug}", "created", "orch", {**given, "target": target, "cards": rows}, orders=world.log
    )


def merged(world, target="dev"):  # noqa: F811
    """The run `shop` took b-1, and `target` carries its plan."""
    take(world, "b-1", slug="shop", target=target)
    world.repo.git("branch", "-f", target, "plan/shop")


def ask(world):  # noqa: F811
    answer = next_card(root=world.root, runner=world.repo)
    assert answer["ok"] is True, answer
    return answer


def reasons(answer):
    return {row["id"]: row["reason"] for row in answer["skipped"]}


def waits(task_id, *others, code="waits_for"):
    named = ", ".join(f"{i} ({title(mark)})" for i, mark in others)
    return f"{code}: {task_id} waits for {named}"


def test_the_first_ranked_card_that_waits_for_nothing_comes_next(world):  # noqa: F811
    put(
        world,
        card("b-1"),
        card("b-2", after="b-1", fields="  [priority:: highest]"),
        card("b-3", OPEN, fields="  [priority:: highest]"),
        card("b-4"),
        card("b-5", READY, DONE_WHEN, "more\n\t\t- deeper", line=" #typ/bug #teil/ui #lh"),
    )
    before = (world.vault / "Todo.md").read_bytes()
    answer = ask(world)
    assert answer["next"] == {
        "id": "b-1",
        "title": "Task b-1",
        "text": f"- {DONE_WHEN}",
        "section": "Shop",
        "type": None,
        "priority": "normal",
        "priority_effective": "highest",
        "areas": [],
        "target": "dev",
        "spec": None,
        "with": [],
        "companions": [
            {
                "id": "b-2",
                "title": "Task b-2",
                "text": f"- {DONE_WHEN}",
                "why": "successor",
                "needs": [],
            }
        ],
    }
    assert reasons(answer) == {"b-2": waits("b-2", ("b-1", READY))}
    assert answer["running"] == [] and "held" not in answer
    assert (world.vault / "Todo.md").read_bytes() == before and not world.log.exists()
    put(world, card("b-5", READY, DONE_WHEN, "more\n\t\t- deeper", line=" #typ/bug #teil/ui #lh"))
    found = ask(world)["next"]
    assert found["text"] == f"- {DONE_WHEN}\n- more\n\t- deeper"
    assert (found["title"], found["type"], found["areas"]) == ("Task b-5", "bug", ["ui"])


def test_what_lean_herdr_wrote_below_a_card_is_not_its_text(world):  # noqa: F811
    line = WORDS["line"]["trouble"].format(text="x")
    put(world, card("b-1", READY, line, DONE_WHEN))
    home = world.log.parent
    memory.save(home, {"b-1": {"mark": READY, "run": None, "lines": [line], "back": None}})
    assert ask(world)["next"]["text"] == f"- {DONE_WHEN}"


@pytest.mark.parametrize(
    ("cards", "reason"),
    [
        (card("ent-1"), "decision: ent-1 is the human's"),
        (card("b-1") + card("b-1"), "duplicate_id: b-1: Todo"),
        (card("b-1", READY, "mine"), "no_done_when: b-1"),
        (card("b-1", line=" #branch/a #branch/b"), "branch_conflict: b-1 names a, b"),
        (card("b-1", line=" #branch/gone"), "no_target_branch: b-1 names gone"),
        (card("b-1", after="b-1"), "dependency_cycle: b-1 -> b-1"),
        (
            card("b-1", after="b-2") + card("b-2", OPEN, after="b-1"),
            "dependency_cycle: b-1 -> b-2 -> b-1",
        ),
        (card("b-1", after="b-2") + card("b-2", WORKING), waits("b-1", ("b-2", WORKING))),
        (
            card("b-1", after="b-2") + card("b-2", DROPPED),
            waits("b-1", ("b-2", DROPPED), code="not_released"),
        ),
        (
            card("b-1", after="b-2") + card("b-2", PREPUSH, after="b-3") + card("b-3", OPEN),
            waits("b-1", ("b-3", OPEN), code="not_released"),
        ),
        (
            card("b-1", after="b-9"),
            f"not_released: b-1 waits for b-9 ({WORDS['waits']['missing']})",
        ),
    ],
)
def test_a_released_card_that_cannot_start_says_why(world, cards, reason):  # noqa: F811
    put(world, cards)
    answer = ask(world)
    assert answer["next"] is None and reasons(answer)[answer["skipped"][0]["id"]] == reason


@pytest.mark.parametrize(
    ("mark", "below", "into", "line", "starts"),
    [
        (ACCEPTANCE, DONE_WHEN, "dev", "", True),
        (ACCEPTANCE, BY_HAND, "dev", "", False),
        (ACCEPTANCE, DONE_WHEN, "dev", " #branch/big", False),
        (ACCEPTANCE, DONE_WHEN, "big", " #branch/big", True),
        (WORKING, DONE_WHEN, "dev", "", False),
        (DONE, BY_HAND, "dev", " #branch/big", True),
    ],
)
def test_a_dependency_is_solved_once_it_is_merged_into_the_same_target(
    world,  # noqa: F811
    mark,
    below,
    into,
    line,
    starts,
):
    world.repo.git("branch", "big")
    merged(world, into)
    put(world, card("b-1", mark, below), card("b-2", after="b-1", line=line))
    answer = ask(world)
    if starts:
        assert answer["next"]["id"] == "b-2" and answer["skipped"] == []
    else:
        assert answer["next"] is None and reasons(answer) == {"b-2": waits("b-2", ("b-1", mark))}


def test_an_acceptance_no_run_vouches_for_solves_nothing(world):  # noqa: F811
    put(world, card("b-1", ACCEPTANCE), card("b-2", after="b-1"))
    assert reasons(ask(world)) == {"b-2": waits("b-2", ("b-1", ACCEPTANCE))}


def test_the_note_behind_the_title_still_waits_for_done(world):  # noqa: F811
    merged(world)
    put(world, card("b-1", ACCEPTANCE), card("b-2", after="b-1"))
    run_board(root=world.root, runner=world.repo)
    text = (world.vault / "Todo.md").read_text(encoding="utf-8")
    assert WORDS["waits"]["blocker"].format(id="b-1", column=title(ACCEPTANCE)) in text
    assert ask(world)["next"]["id"] == "b-2"


# -- with a spec


def test_every_card_of_an_approved_spec_runs_together(world):  # noqa: F811
    spec(world, tasks="[b-1, b-2, b-3, b-4, b-5, b-9]")
    (world.vault / "Archive.md").write_text("- [x] Old  [id:: b-9]\n", encoding="utf-8")
    put(
        world,
        card("b-1", after="b-2"),
        card("b-2", fields="  [priority:: high]"),
        card("b-3"),
        card("b-4"),
        card("b-5", DONE),
        card("b-6", line=" #teil/ui"),
    )
    found = ask(world)["next"]
    assert (found["id"], found["spec"], found["companions"]) == ("b-2", "docs/specs/x.md", [])
    assert [one["id"] for one in found["with"]] == ["b-1", "b-3", "b-4"]


@pytest.mark.parametrize(
    ("second", "reason"),
    [
        (card("b-2", OPEN), f"not_ready: b-2 ({title(OPEN)})"),
        (card("b-2", DROPPED), f"not_ready: b-2 ({title(DROPPED)})"),
        (card("b-2", line=" #branch/big"), "branch_conflict: b-1 names dev, b-2 big"),
        (card("b-2", after="b-3"), waits("b-2", ("b-3", OPEN), code="not_released")),
        ("", "unknown_task: b-2"),
    ],
)
def test_one_card_of_a_spec_that_cannot_start_holds_all_of_them(world, second, reason):  # noqa: F811
    world.repo.git("branch", "big")
    spec(world, tasks="[b-1, b-2]")
    put(world, card("b-1"), second, card("b-3", OPEN))
    answer = ask(world)
    assert answer["next"] is None and reasons(answer)["b-1"] == reason


def test_a_card_of_the_spec_that_is_merged_does_not_run_again(world):  # noqa: F811
    merged(world)
    spec(world, tasks="[b-1, b-2]")
    put(world, card("b-1", ACCEPTANCE, BY_HAND), card("b-2"))
    found = ask(world)["next"]
    assert (found["id"], found["spec"], found["with"]) == ("b-2", "docs/specs/x.md", [])


def test_a_draft_is_no_spec(world):  # noqa: F811
    spec(world, tasks="[b-1, b-2]", status="draft")
    put(world, card("b-1"), card("b-2", OPEN))
    assert ask(world)["next"]["spec"] is None


def test_two_approved_specs_for_one_card_are_the_humans_to_sort_out(world):  # noqa: F811
    spec(world)
    spec(world, "docs/specs/y.md", "[b-1, b-2]")
    put(world, card("b-1"), card("b-2", DONE))
    assert reasons(ask(world)) == {"b-1": "spec_unclear: b-1: docs/specs/x.md, docs/specs/y.md"}


def test_an_id_within_another_one_names_no_spec(world):  # noqa: F811
    spec(world, tasks="[b-14]")
    put(world, card("b-1"))
    assert ask(world)["next"]["spec"] is None


def test_a_spec_on_the_cards_own_branch_is_found(world):  # noqa: F811
    world.repo.git("branch", "big", "dev")
    spec(world, branch="big")
    put(world, card("b-1", line=" #branch/big"))
    found = ask(world)["next"]
    assert (found["spec"], found["target"]) == ("docs/specs/x.md", "big")


def test_one_spec_on_two_branches_is_one_spec(world):  # noqa: F811
    spec(world)
    world.repo.git("branch", "big", "dev")
    put(world, card("b-1", line=" #branch/big"))
    assert ask(world)["next"]["spec"] == "docs/specs/x.md"


# -- what may go along


def test_neighbours_and_cards_of_the_same_area_may_go_along(world):  # noqa: F811
    world.repo.git("branch", "big")
    spec(world, tasks="[b-9]")
    area = " #teil/ui"
    put(
        world,
        card("b-1", line=area, fields="  [priority:: highest]"),
        card("b-2", after="b-1"),
        card("b-3", line=area),
        card("b-4", line=area, after="b-3"),
        card("b-5", line=area, after="b-4"),
        card("b-6", line=area, after="b-7"),
        card("b-7", line=" #teil/log"),
        card("b-8", line=f"{area} #branch/big"),
        card("b-9", line=area),
        card("b-10", OPEN, line=area),
        card("b-11", after="b-2"),
    )
    found = ask(world)["next"]
    assert found["id"] == "b-1"
    along = {one["id"]: (one["why"], one["needs"]) for one in found["companions"]}
    # b-5 needs two others, b-6 and b-11 one that may not go along or is not released for it.
    assert along == {
        "b-2": ("successor", []),
        "b-3": ("area: ui", []),
        "b-4": ("area: ui", ["b-3"]),
    }


def desk(world):  # noqa: F811
    paths = board_paths("repo")
    assert paths is not None
    views = all_views(orders_dir=world.log)
    return Desk(paths, views, root=world.root, home=world.log.parent, runner=world.repo)


@pytest.mark.parametrize(
    ("first", "others", "found"),
    [
        ("b-1", ["b-2", "b-2", "b-1"], ("b-1", "b-2")),
        ("b-2", ["b-1"], ("b-2", "b-1")),
        ("b-2", [], waits("b-2", ("b-1", READY))),
        ("b-1", ["b-3"], waits("b-3", ("b-2", READY))),
        ("b-1", ["b-3", "b-2"], ("b-1", "b-3", "b-2")),
        ("b-1", ["b-2", "b-3", "b-4"], "too_many: 3 cards go along, 2 may"),
        ("b-1", ["b-4"], "not_a_companion: b-4 is no neighbour of b-1 and in no area of it"),
        ("b-1", ["b-5"], f"not_ready: b-5 ({title(OPEN)})"),
        ("b-1", ["b-6"], "has_spec: b-6 runs with docs/specs/x.md"),
        ("b-6", ["b-1"], "not_in_spec: b-1 is not in docs/specs/x.md"),
        ("b-1", ["b-8"], "unknown_task: b-8"),
    ],
)
def test_the_caller_chooses_among_the_cards_that_may_go_along(world, first, others, found):  # noqa: F811
    spec(world, tasks="[b-6]")
    area = " #teil/ui"
    put(
        world,
        card("b-1", line=area),
        card("b-2", after="b-1"),
        card("b-3", line=area, after="b-2"),
        card("b-4"),
        card("b-5", OPEN, line=area),
        card("b-6", line=area),
    )
    bundle = desk(world).bundle(first, others)
    assert (bundle if isinstance(bundle, str) else bundle.cards) == found


# -- the runs there are


def test_a_run_that_took_its_cards_goes_on_first(world):  # noqa: F811
    take(world, "b-1")
    put(world, card("b-1", WORKING), card("b-2"))
    answer = ask(world)
    assert answer["next"] is None and answer["held"].startswith("run_open: run: ")
    (run,) = answer["running"]
    assert (run["slug"], run["tasks"], run["taken"]) == ("run", ["b-1"], True)


@pytest.mark.parametrize("mark", [OPEN, DROPPED])
def test_a_run_whose_cards_the_human_pulled_back_holds_nobody_up(world, mark):  # noqa: F811
    take(world, "b-1")
    put(world, card("b-1", mark), card("b-2"))
    assert ask(world)["next"]["id"] == "b-2"


def test_a_run_that_waits_for_the_human_holds_nobody_up(world):  # noqa: F811
    take(world, "b-1")
    order = world.order(plan="run", spec=SPEC)["task_id"]
    for kind, said in (("working", {}), ("input-required", {"message": "which one?"})):
        append(order, kind, "w", said, orders=world.log)
    put(world, card("b-1", WORKING), card("b-3"))
    answer = ask(world)
    assert answer["next"]["id"] == "b-3" and answer["running"][0]["question"] == "which one?"


def test_a_run_started_by_hand_is_named_and_holds_nobody_up(world):  # noqa: F811
    world.order()
    put(world, card("b-1", WORKING), card("b-2"), card("b-3"))
    answer = ask(world)
    assert answer["next"]["id"] == "b-3" and answer["running"][0]["taken"] is False
    assert reasons(answer) == {"b-2": "run_open: b-2: shop"}


def test_an_order_nobody_can_read_holds_everything_up(world):  # noqa: F811
    take(world, "b-1")
    (event,) = (world.log / "t-run" / "events").glob("*.json")
    event.write_bytes(event.read_bytes() + b" ")
    put(world, card("b-1"))
    answer = ask(world)
    assert answer["next"] is None and answer["held"] == "order_damaged: t-run"


# -- the command


def test_the_command_answers_one_line(world, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(module, "canonical_root", lambda: world.root)
    put(world, card("b-1"))
    assert module.main(["next"]) == 0
    assert json.loads(capsys.readouterr().out)["next"]["id"] == "b-1"


def test_a_git_that_fails_is_an_error_and_no_missing_spec(world, monkeypatch, capsys):  # noqa: F811
    def runner(cmd, **kwargs):
        if cmd[1] == "grep":
            return Completed(returncode=128, stderr="fatal: bad")
        return world.repo(cmd, **kwargs)

    put(world, card("b-1"))
    with pytest.raises(
        PlanError, match=r"^git_failed: cannot search docs/specs on dev: fatal: bad$"
    ):
        next_card(root=world.root, runner=runner)

    def broken(**_):
        raise PlanError("git_failed: x")

    monkeypatch.setattr(module, "canonical_root", lambda: world.root)
    monkeypatch.setattr("lean_herdr.board.choosing.next_card", broken)
    assert module.main(["next"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": "git_failed: x"}


def test_without_a_board_there_is_no_next_card(world, monkeypatch, tmp_path):  # noqa: F811
    write_vault(monkeypatch, tmp_path, "")
    assert next_card(root=world.root, runner=world.repo) == {"ok": False, "error": NO_BOARD}
