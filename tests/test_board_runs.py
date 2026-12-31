"""The runs behind the cards: tasks from the spec on main, state from `plan next` and git."""

import subprocess

import pytest

from lean_herdr.board import memory
from lean_herdr.board.columns import ACCEPTANCE, DONE, OPEN, PREPUSH, WORKING, Change, title
from lean_herdr.board.overview import view_of
from lean_herdr.board.runs import RUNS_TIMEOUT_S, read_runs, spec_tasks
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
    pushed = {**merged, f"refs/remotes/origin/main:{PLAN_FILE}": "clean"}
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


def test_an_order_canceled_before_its_start_names_no_spec(tmp_path):
    order(tmp_path, "o-0", "plan", spec="docs/specs/wrong.md")
    append("o-0", "canceled", "orch", {"message": "wrong spec"}, orders=tmp_path)
    files = {"main:docs/specs/wrong.md": "---\ntasks: [z-9]\n---\n"}
    alone = read(tmp_path, repo(files))
    assert alone.tasks == alone.by_task == alone.no_tasks == {}, "nothing of the run is left"
    planned(tmp_path)
    order(tmp_path, "o-9", "plan", spec="docs/specs/wrong.md")
    append("o-9", "canceled", "orch", {"message": "wrong again"}, orders=tmp_path)
    assert read(tmp_path, repo(files)).tasks == {"shop": ("b-1", "c-2")}


@pytest.mark.parametrize(
    ("text", "why"),
    [("# no frontmatter\n", f"{SPEC} names no tasks"), (None, f"no {SPEC} on main")],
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


class Slow:
    """A runner whose clock moves by `costs[n]` seconds with call n, and by nothing after."""

    def __init__(self, inner, *costs):
        self.inner, self.costs, self.t, self.timeouts = inner, list(costs), 0.0, []

    def __call__(self, cmd, **kwargs):
        self.timeouts.append(kwargs["timeout"])
        cost = self.costs.pop(0) if self.costs else 0.0
        self.t += min(cost, kwargs["timeout"])
        if cost > kwargs["timeout"]:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return self.inner(cmd, **kwargs)


def read_slowly(orders, slow):
    views = [view_of(t, orders_dir=orders, agents=None) for t in task_ids(orders=orders)]
    return read_runs(views, {}, root=ROOT, runner=slow, now=lambda: slow.t)


LATE = "git and lean-md took longer than 4 s"


def test_every_call_gets_only_the_time_that_is_left(tmp_path):
    planned(tmp_path)
    slow = Slow(repo(), 1.5, 1.0)
    assert read_slowly(tmp_path, slow).by_task["b-1"].slug == "shop"
    assert slow.timeouts[:3] == [RUNS_TIMEOUT_S, 2.5, 1.5]
    assert max(slow.timeouts[2:]) <= 1.5


def test_a_run_whose_state_takes_too_long_is_unknown(tmp_path):
    planned(tmp_path)
    slow = Slow(repo(), 0, 0, 60)
    found = read_slowly(tmp_path, slow)
    assert found.by_task == {} and found.unknown == {"b-1", "c-2"} and not found.unsure
    assert found.unread == {"shop": f"run_unknown: shop: {LATE}"}
    assert slow.t == RUNS_TIMEOUT_S


@pytest.mark.parametrize("costs", [(60,), (0, 60)])
def test_a_run_whose_spec_takes_too_long_leaves_every_task_in_doubt(tmp_path, costs):
    """It may work on any of them, and "names no tasks" would be a guess."""
    planned(tmp_path)
    slow = Slow(repo(), *costs)
    found = read_slowly(tmp_path, slow)
    assert found.unread == {"shop": f"run_unknown: shop: {LATE}"}
    assert found.no_tasks == found.tasks == found.by_task == {}
    assert found.is_unknown("b-1") and found.is_unknown("z-9")
    assert slow.t == RUNS_TIMEOUT_S and len(slow.timeouts) == len(costs), "no call afterwards"


def test_what_was_read_in_time_counts(tmp_path):
    planned(tmp_path)
    order(tmp_path, "o-3", "plan", plan="again", spec="docs/specs/again.md")
    files = {"main:docs/specs/again.md": "---\ntasks: [b-1]\n---\n"}

    def runner(cmd, **kwargs):
        if cmd == ["git", "show", f"main:{SPEC}"]:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return repo(files)(cmd, **kwargs)

    found = read_slowly(tmp_path, Slow(runner))
    assert found.by_task["b-1"].slug == "again" and not found.is_unknown("b-1")
    assert found.is_unknown("c-2") and list(found.unread) == ["shop"]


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
