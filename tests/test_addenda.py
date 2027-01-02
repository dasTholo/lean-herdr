"""`dispatch add`: what comes in later for an order, and how it reaches worker and reviewer."""

import json

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders import report as report_module
from lean_herdr.orders.orderlog import append, read_events, state_dir
from lean_herdr.orders.orders import counted, fold
from lean_herdr.orders.report import AGENT_ENV, ROLE_ENV, next_order, report, show_order
from lean_herdr.plan import plancmd
from lean_herdr.workers import dispatch
from lean_herdr.workers.addendum import add_addendum
from lean_herdr.workers.awaiting import AwaitRequest, await_task
from tests.doubles import Completed, FakeProc, which_stub
from tests.test_plancmd import CLEAN, PLAN_FILE, ROOT, WORKER, Repo, brief, order

TASK = "o-1"


@pytest.fixture(autouse=True)
def no_worker_here(monkeypatch):
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))


def herdr_with(*, status="working", name=WORKER, prompt=None):
    agents = [{"name": name, "pane_id": "w1:p6", "agent_status": status}]
    listed = {("agent", "list"): {"result": {"agents": agents}}, ("agent", "prompt"): prompt or {}}
    return Herdr(runner=FakeProc(replies=listed))


def add(orders, text="use utf-8", *, herdr=None, task=TASK):
    return add_addendum(
        task, text, root=ROOT, herdr=herdr if herdr is not None else herdr_with(), orders_dir=orders
    )


def kinds(orders, task=TASK):
    return [event.kind for event in read_events(task, orders=orders)]


def say(orders, command, text="a word"):
    return report(WORKER, command, TASK, text, orders_dir=orders)


# -- the event


@pytest.mark.parametrize("state", ["created", "working", "input-required"])
def test_an_open_order_takes_an_addendum_and_stays_where_it_is(tmp_path, state):
    order(tmp_path, TASK, "implement", task="1", start=None if state == "created" else "aaa1111")
    if state == "input-required":
        append(TASK, "input-required", WORKER, {"message": "which branch?"}, orders=tmp_path)
    answer = add(tmp_path)
    assert (answer["ok"], answer["state"], answer["message"]) == (True, state, "use utf-8")
    events = read_events(TASK, orders=tmp_path)
    assert (events[-1].kind, events[-1].actor) == ("addendum", "orch") and events[-1].at
    folded = fold(events)
    assert folded.state == state
    assert folded.addenda == ((events[-1].at, "orch", "use utf-8"),)
    assert "use utf-8" not in [text for _who, text in folded.messages], "it answers no question"


@pytest.mark.parametrize("state", ["completed", "failed", "canceled"])
def test_an_ended_order_takes_none_and_the_error_names_its_state(tmp_path, state):
    order(tmp_path, TASK, "implement", task="1", start="aaa1111")
    append(TASK, state, WORKER, {"message": "over"}, orders=tmp_path)
    answer = add(tmp_path)
    assert answer["ok"] is False and answer["state"] == state
    assert answer["error"] == f"usage_error: {TASK} is already {state}"
    assert kinds(tmp_path)[-1] == state


def test_an_unknown_order_and_a_worker_that_adds_are_refused(tmp_path, monkeypatch):
    assert add(tmp_path)["error"] == "task_not_found"
    order(tmp_path, TASK, "implement", task="1")
    monkeypatch.setenv(ROLE_ENV, "builder")
    assert add(tmp_path)["error"].startswith("not_yours: ")
    monkeypatch.setenv(ROLE_ENV, "orchestrator")
    assert add(tmp_path)["ok"] is True


# -- the bell


def rings(herdr):
    return [call[3:] for call in herdr._runner.calls if call[1:3] == ["agent", "prompt"]]


def test_a_worker_that_began_is_rung_and_one_that_did_not_is_not(tmp_path):
    order(tmp_path, TASK, "implement", task="1")
    herdr = herdr_with()
    answer = add(tmp_path, herdr=herdr)
    assert answer["woken"] is False and "has not begun" in answer["wake_note"]
    assert rings(herdr) == []
    append(TASK, "working", WORKER, {}, orders=tmp_path)
    answer = add(tmp_path, herdr=herdr)
    assert answer["woken"] is True and "wake_note" not in answer
    ((name, text),) = rings(herdr)
    assert name == WORKER and f"lean-herdr report show --task {TASK}" in text


@pytest.mark.parametrize(
    ("herdr", "note"),
    [
        (herdr_with(name="somebody-else"), "agent_gone"),
        (herdr_with(status="blocked"), "agent_blocked"),
        (herdr_with(), None),
        (
            Herdr(runner=FakeProc(replies={("agent", "list"): Completed(returncode=1)})),
            "no_herdr_server",
        ),
    ],
    ids=["gone", "blocked", "there", "silent"],
)
def test_a_bell_that_fails_leaves_the_addendum_valid_and_says_why(tmp_path, herdr, note):
    order(tmp_path, TASK, "implement", task="1", start="aaa1111")
    answer = add(tmp_path, herdr=herdr)
    assert answer["ok"] is True and answer.get("wake_note") == note
    assert answer["woken"] is (note is None) and kinds(tmp_path)[-1] == "addendum"


def test_a_prompt_herdr_refuses_counts_as_not_woken(tmp_path):
    order(tmp_path, TASK, "implement", task="1", start="aaa1111")
    refusal = Completed(returncode=1, stderr="agent_blocked")
    answer = add(tmp_path, herdr=herdr_with(prompt=refusal))
    assert answer["ok"] is True and answer["woken"] is False and answer["wake_note"]


# -- the worker gets it


def test_before_the_start_it_stands_in_next_and_in_the_brief(tmp_path):
    order(tmp_path, TASK, "implement", task="1")
    add(tmp_path)
    assert "use utf-8" in brief(tmp_path, TASK, Repo())
    assert "use utf-8" in next_order(WORKER, orders_dir=tmp_path)["text"]
    assert "addenda" not in say(tmp_path, "start"), "it had it already"
    assert say(tmp_path, "done")["ok"] is True


@pytest.mark.parametrize("command", ["start", "note", "ask", "fail"])
def test_every_report_hands_over_what_is_new_and_goes_through(tmp_path, command):
    order(tmp_path, TASK, "implement", task="1", start=None if command == "start" else "aaa1111")
    add(tmp_path, "first")
    add(tmp_path, "second")
    answer = say(tmp_path, command)
    assert answer["ok"] is True and answer["addenda_hint"]
    assert [(one["from"], one["message"]) for one in answer["addenda"]] == [
        ("orch", "first"),
        ("orch", "second"),
    ]
    assert all(one["at"] for one in answer["addenda"])
    if command != "fail":
        assert "addenda" not in say(tmp_path, "note"), "handed over once"


def test_done_ends_nothing_before_the_worker_has_the_addendum(tmp_path):
    order(tmp_path, TASK, "implement", task="1", start="aaa1111")
    add(tmp_path)
    answer = say(tmp_path, "done")
    assert answer["ok"] is False and answer["error"].startswith("addenda_open: ")
    assert answer["state"] == "working" and answer["addenda"][0]["message"] == "use utf-8"
    assert fold(read_events(TASK, orders=tmp_path)).state == "working"
    assert say(tmp_path, "done")["ok"] is True
    assert fold(read_events(TASK, orders=tmp_path)).state == "completed"


def test_an_addendum_that_comes_in_while_done_is_written_holds_it(tmp_path):
    """The stamp takes seconds: `wt list` runs between the look at the log and the event."""
    order(tmp_path, TASK, "implement", task="1", start="aaa1111")
    stamps = []

    def stamper():
        stamps.append(1)
        add(tmp_path)
        return {"head": "bbb1111", "changes": []}

    answer = report(WORKER, "done", TASK, "ready", orders_dir=tmp_path, stamper=stamper)
    assert answer["error"].startswith("addenda_open: ") and stamps == [1]
    assert kinds(tmp_path) == ["created", "working", "addendum", "delivered"]


def test_show_hands_it_over_and_a_look_by_hand_does_not(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(report_module, "canonical_root", lambda: tmp_path)
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv(AGENT_ENV, WORKER)
    orders = state_dir(tmp_path)
    order(orders, TASK, "implement", task="1", start="aaa1111")
    add(orders)
    for argv in (["show", "--task", TASK], ["next"]):
        assert report_module.main([*argv, "--agent", WORKER]) == 0
        assert "use utf-8" in json.loads(capsys.readouterr().out)["text"]
    assert kinds(orders)[-1] == "addendum", "the worker itself has seen nothing"
    assert report_module.main(["show", "--task", TASK]) == 0
    assert "use utf-8" in json.loads(capsys.readouterr().out)["text"]
    assert kinds(orders)[-1] == "delivered"
    show_order(WORKER, TASK, orders_dir=orders)
    assert kinds(orders).count("delivered") == 1


@pytest.mark.parametrize("command", ["start", "note", "ask", "done"])
def test_a_report_by_hand_leaves_the_addenda_to_the_worker(tmp_path, monkeypatch, capsys, command):
    monkeypatch.setattr(report_module, "canonical_root", lambda: tmp_path)
    monkeypatch.setattr(report_module, "worktree_stamp", dict)
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv(AGENT_ENV, WORKER)
    orders = state_dir(tmp_path)
    order(orders, TASK, "implement", task="1", start="aaa1111")
    add(orders)

    def call(*argv):
        word = [] if argv[0] == "start" else ["--message", "a word"]
        assert report_module.main([*argv, "--task", TASK, *word]) == 0
        return json.loads(capsys.readouterr().out)

    for _ in range(2):
        answer = call(command, "--agent", WORKER)
        assert answer["ok"] is (command != "done") and answer["addenda"], "whoever asks sees them"
    assert "delivered" not in kinds(orders)
    answer = call("done")
    assert answer["error"].startswith("addenda_open: "), "the worker itself has not"
    assert call("done")["ok"] is True


def test_next_never_names_an_order_that_ended_behind_its_look(tmp_path, monkeypatch):
    order(tmp_path, TASK, "implement", task="1", start="aaa1111")
    real = report_module._folded

    def look(orders_dir):
        found = real(orders_dir)
        if found[0].is_open:
            append(TASK, "canceled", "orch", {"message": "no"}, orders=tmp_path)
        return found

    monkeypatch.setattr(report_module, "_folded", look)
    answer = next_order(WORKER, orders_dir=tmp_path)
    assert (answer["task_id"], answer["text"]) == (None, "no open order")


def test_an_addendum_behind_an_answer_does_not_hide_it_from_the_wait(tmp_path):
    """`dispatch answer` rings nobody itself: the next wait does, unless the worker runs."""
    order(tmp_path, TASK, "implement", task="1", start="aaa1111")
    append(TASK, "input-required", WORKER, {"message": "which branch?"}, orders=tmp_path)
    append(TASK, "answered", "orch", {"message": "dev"}, orders=tmp_path)
    append(TASK, "addendum", "orch", {"message": "use utf-8"}, orders=tmp_path)
    herdr, clock = herdr_with(), iter([0.0, 0.0, 99.0])
    await_task(
        AwaitRequest(role="builder", kind="claude", task_id=TASK, timeout_ms=1000),
        herdr=herdr,
        root=ROOT,
        orders_dir=tmp_path,
        sleep=lambda _s: None,
        now=lambda: next(clock, 99.0),
    )
    assert len(rings(herdr)) == 1


# -- the reviewer gets it


def test_a_task_review_shows_the_addenda_of_every_round_of_its_task_in_order(tmp_path):
    for task_id, text in (("o-1", "first"), ("o-3", "third")):
        order(tmp_path, task_id, "implement", task="1", start="aaa1111")
        add(tmp_path, text, task=task_id)
        append(task_id, "completed", WORKER, {"message": "done"}, orders=tmp_path)
    order(tmp_path, "o-4", "implement", task="2", start="ccc1111")
    add(tmp_path, "of another task", task="o-4")
    order(tmp_path, "o-5", "review", task="1")
    text = brief(tmp_path, "o-5", Repo())
    section = text[text.index("## Addenda") : text.index("## Order")]
    assert section.index("addendum to o-1") < section.index("first") < section.index("third")
    assert "of another task" not in text


def test_the_plan_review_and_the_branch_review_show_theirs(tmp_path):
    order(tmp_path, "o-1", "plan", spec="docs/specs/shop-design.md")
    add(tmp_path, "for the plan", task="o-1")
    order(tmp_path, "o-2", "plan-review")
    order(tmp_path, "o-3", "implement", task="1", start="aaa1111")
    add(tmp_path, "for task one", task="o-3")
    order(tmp_path, "o-4", "review", task="branch")
    repo = Repo({f"plan/shop:{PLAN_FILE}": "clean"}, {"clean": CLEAN})
    plan_review, branch = brief(tmp_path, "o-2", repo), brief(tmp_path, "o-4", repo)
    assert "for the plan" in plan_review and "for task one" not in plan_review
    assert "for task one" in branch and "for the plan" not in branch


def test_the_next_round_knows_the_addenda_of_the_one_before(tmp_path):
    """Its review will: the worker was reset in between and must not learn it from a reject."""
    order(tmp_path, "o-1", "implement", task="1", start="aaa1111")
    add(tmp_path, "of round one", task="o-1")
    order(tmp_path, "o-3", "implement", task="1", after="o-2")
    add(tmp_path, "of round two", task="o-3")
    text = brief(tmp_path, "o-3", Repo())
    assert text.count("of round one") == text.count("of round two") == 1
    assert text.index("## Addenda") < text.index("of round one") < text.index("## Order")


@pytest.fixture
def judged(monkeypatch):
    """What the pre-review measures the diff by, one entry per judgment."""
    texts = []
    monkeypatch.setattr(
        "lean_herdr.llm.llm.prereview_result", lambda text, **_kw: texts.append(text) or {}
    )
    monkeypatch.setattr(
        plancmd, "prereview_input", lambda *_a, **_kw: plancmd.PrereviewInput(order="the task")
    )
    return texts


def wait_for(orders, task_id):
    append(task_id, "completed", WORKER, {"message": "done"}, orders=orders)
    await_task(
        AwaitRequest(
            role="builder", kind="claude", task_id=task_id, timeout_ms=1000, prereview=True
        ),
        herdr=herdr_with(),
        root=ROOT,
        orders_dir=orders,
    )


def test_the_pre_review_judges_by_the_addenda_as_well(tmp_path, judged):
    order(tmp_path, TASK, "implement", plan=None, start="aaa1111")
    add(tmp_path)
    wait_for(tmp_path, TASK)
    assert len(judged) == 1 and judged[0].endswith("use utf-8")


@pytest.mark.parametrize("plan", ["shop", None])
def test_the_pre_review_knows_the_addenda_of_every_round_of_the_same_work(tmp_path, judged, plan):
    """Outside a plan `--after` alone tells what belongs together, across the review."""
    task = "1" if plan else None
    for task_id, after, text in (("o-1", None, "of round one"), ("o-3", "o-2", "of round two")):
        order(tmp_path, task_id, "implement", plan=plan, task=task, after=after, start="aaa1111")
        add(tmp_path, text, task=task_id)
        if task_id == "o-1":
            append("o-1", "completed", WORKER, {"message": "done"}, orders=tmp_path)
            given = {"to_agent": "reviewer", "after": "o-1", "plan": plan, "step": "review"}
            append("o-2", "created", "orch", given, orders=tmp_path)
            add(tmp_path, "for the reviewer", task="o-2")
    order(tmp_path, "o-0", "implement", plan=plan, task="2" if plan else None, start="aaa1111")
    add(tmp_path, "of other work", task="o-0")
    wait_for(tmp_path, "o-3")
    (text,) = judged
    assert 0 < text.index("of round one") < text.index("of round two")
    assert "for the reviewer" not in text and "of other work" not in text


def test_the_pre_review_of_a_round_knows_nothing_of_a_later_one(tmp_path, judged):
    for task_id, text in (("o-1", "of round one"), ("o-3", "of round two"), ("o-5", "of the next")):
        order(tmp_path, task_id, "implement", task="1", start="aaa1111")
        add(tmp_path, text, task=task_id)
    wait_for(tmp_path, "o-3")
    (text,) = judged
    assert 0 < text.index("of round one") < text.index("of round two")
    assert "of the next" not in text


def test_a_damaged_earlier_round_costs_the_pre_review_its_addenda_alone(tmp_path, judged):
    order(tmp_path, "o-1", "implement", plan=None, start="aaa1111")
    order(tmp_path, "o-3", "implement", plan=None, after="o-1", start="aaa1111")
    add(tmp_path, "of round two", task="o-3")
    min((tmp_path / "o-1" / "events").glob("*.json")).unlink()
    wait_for(tmp_path, "o-3")
    assert len(judged) == 1 and judged[0].endswith("of round two")


def test_a_review_without_an_addendum_has_no_such_section(tmp_path):
    order(tmp_path, "o-1", "implement", task="1", start="aaa1111", done="bbb1111")
    order(tmp_path, "o-2", "review", task="1")
    assert "## Addenda" not in brief(tmp_path, "o-2", Repo())


def test_outside_a_plan_the_review_gets_them_with_its_predecessor(tmp_path):
    order(tmp_path, "o-1", "implement", plan=None, start="aaa1111")
    add(tmp_path, task="o-1")
    append("o-1", "completed", WORKER, {"message": "done"}, orders=tmp_path)
    order(tmp_path, "o-2", "review", plan=None, after="o-1")
    assert "addendum to o-1" in next_order(WORKER, orders_dir=tmp_path)["text"]


# -- an order nobody began


def test_only_an_order_canceled_before_its_start_does_not_count(tmp_path):
    order(tmp_path, "o-1", "implement", task="1")
    order(tmp_path, "o-2", "implement", task="1", start="aaa1111")
    order(tmp_path, "o-3", "implement", task="1")
    for task_id in ("o-1", "o-2"):
        add(tmp_path, task=task_id)
        append(task_id, "canceled", "orch", {"message": "wrong"}, orders=tmp_path)
    folded = [fold(read_events(one, orders=tmp_path)) for one in ("o-1", "o-2", "o-3")]
    assert [one.id for one in counted(folded)] == ["o-2", "o-3"]


# -- the command


@pytest.fixture
def cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(dispatch, "canonical_root", lambda *_a, **_k: tmp_path)
    monkeypatch.setattr(dispatch, "Herdr", herdr_with)

    def run(*argv):
        assert dispatch.main(["add", *argv]) == 0
        return json.loads(capsys.readouterr().out)

    return run


def test_dispatch_add_writes_as_the_orchestrator_and_prints_one_line(tmp_path, cli):
    orders = state_dir(tmp_path)
    order(orders, TASK, "implement", task="1", start="aaa1111")
    answer = cli("--task-id", TASK, "--message", "use utf-8")
    assert answer["ok"] is True and answer["task_id"] == TASK and answer["woken"] is True
    assert read_events(TASK, orders=orders)[-1].actor == "orch"


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["--message", "x"], "add needs --task-id"),
        (["--task-id", "o-1"], "add needs --message"),
        (["--task-id", "o-1", "--message", "x", "--to", "b"], "`add` does not take --to"),
    ],
)
def test_dispatch_add_takes_the_two_flags_alone(cli, argv, says):
    assert says in cli(*argv)["error"]
