"""`lean-herdr plan adopt`: an approved plan starts at task 1. Git is real here."""

import json
import subprocess

import pytest

from lean_herdr.board.overview import view_of
from lean_herdr.orders.orderlog import append, read_events, state_dir, task_ids
from lean_herdr.orders.orders import fold
from lean_herdr.plan import plancmd
from lean_herdr.plan.adopt import HUMAN, adopt
from lean_herdr.plan.plancmd import main, next_result, plan_orders, show_result
from tests.doubles import Completed
from tests.gitrepo import SPEC, GitRepo
from tests.test_plancmd import PLAN_FILE, order

TASK_1 = {
    "ok": True,
    "target": "main",
    "step": "implement",
    "task": 1,
    "work": "implement",
    "round": 1,
}


@pytest.fixture
def repo(tmp_path):
    return GitRepo(tmp_path / "repo")


@pytest.fixture(autouse=True)
def a_human(monkeypatch):
    """Adopt is the human's, and this suite may itself run in an agent's pane."""
    for name in ("LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def log(tmp_path):
    return tmp_path / "orders"


def approve(repo, log, spec=SPEC):
    orders = plan_orders("shop", orders_dir=log)
    return adopt(repo.root, "shop", spec, {}, orders, orders_dir=log, runner=repo)


def following(repo, log):
    return next_result(repo.root, "shop", {}, orders_dir=log, runner=repo)


def test_an_approved_plan_starts_at_task_1(repo, log):
    head = repo.git("rev-parse", "plan/shop")
    answer = approve(repo, log)
    (task_id,) = task_ids(orders=log)
    given = {"task_id": task_id, "slug": "shop", "spec": SPEC, "head": head}
    assert answer == {"ok": True, **given, "target": "main"}
    assert following(repo, log) == TASK_1
    approval = fold(read_events(task_id, orders=log))
    assert approval.approved is True and approval.state == "completed"
    assert (approval.from_agent, approval.to_agent) == (HUMAN, HUMAN)
    assert (approval.step, approval.spec, approval.done_head) == ("plan", SPEC, head)


def test_the_approval_is_shown_like_any_other_order(repo, log):
    task_id = approve(repo, log)["task_id"]
    shown = show_result(repo.root, "shop", {}, orders_dir=log, runner=repo)
    assert shown["planning"] == [{"task_id": task_id, "step": "plan", "state": "completed"}]
    row = view_of(task_id, orders_dir=log, agents=frozenset()).row
    assert (row["run"], row["step"], row["to_agent"]) == ("shop", "plan", HUMAN)
    assert (row["state"], row["verdict"]) == ("completed", None)


def test_an_approved_plan_is_not_checked_again(repo, log):
    """The board asks `plan next` with every pass: one call of lean-md has to do."""
    approve(repo, log)
    calls = []

    def counting(cmd, **kwargs):
        calls.append(cmd[0])
        return repo(cmd, **kwargs)

    assert next_result(repo.root, "shop", {}, orders_dir=log, runner=counting) == TASK_1
    assert calls.count("lean-md") == 1


def test_a_plan_order_of_an_agent_is_no_approval(repo, log):
    order(log, "o-1", "plan", spec=SPEC, done=repo.git("rev-parse", "plan/shop"))
    answer = {"step": "plan-review", "work": "plan-review"}
    assert following(repo, log) == {"ok": True, "target": "main", **answer}


def refusal(repo, log, code, spec=SPEC):
    before = task_ids(orders=log)
    answer = approve(repo, log, spec)
    assert answer["ok"] is False and answer["error"].startswith(f"{code}: "), answer
    assert task_ids(orders=log) == before, "a refusal writes nothing"
    return answer


def test_without_the_branch_or_the_plan_there_is_nothing_to_approve(repo, log):
    repo.on_branch(PLAN_FILE, None)
    refusal(repo, log, "no_plan")
    repo.git("branch", "-D", "plan/shop")
    refusal(repo, log, "no_branch")


def test_the_errors_of_plan_check_stand_in_the_answer(repo, log):
    repo.on_branch(PLAN_FILE, "broken")
    answer = refusal(repo, log, "check_failed")
    assert [error["kind"] for error in answer["errors"]] == ["unknown_macro"]


def test_a_plan_with_a_phase_nobody_can_render_is_refused(repo, log):
    def runner(cmd, **kwargs):
        if cmd[:2] == ["lean-md", "render"]:
            return Completed(stdout="Rules\n<!-- lmd: unterminated @define x -->\n")
        return repo(cmd, **kwargs)

    answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=log, runner=runner)
    assert answer["ok"] is False and answer["error"].startswith("check_failed: "), answer
    assert {error["kind"] for error in answer["errors"]} == {"render_failed"}
    assert task_ids(orders=log) == []


@pytest.mark.parametrize("spec", ["../x.md", "/etc/hostname", "docs/../../x.md"])
def test_a_spec_outside_the_repository_is_named_as_that(repo, log, spec):
    assert refusal(repo, log, "spec_outside", spec)["error"] == (
        f"spec_outside: {spec} lies outside the repository"
    )
    assert approve(repo, log)["ok"] is True
    refusal(repo, log, "spec_outside", spec)


@pytest.mark.parametrize("spec", ["docs/specs/other.md", "docs/specs"])
def test_the_spec_has_to_be_a_file_on_main(repo, log, spec):
    repo.on_branch("docs/specs/other.md", "only on the branch")
    refusal(repo, log, "no_spec", spec)


def git_calls(repo, tmp_path):
    """Every git call of an approval that works, in order."""
    calls = []

    def runner(cmd, **kwargs):
        calls.extend([cmd] if cmd[0] == "git" else [])
        return repo(cmd, **kwargs)

    answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=tmp_path / "x", runner=runner)
    assert answer["ok"] is True and len(calls) > 5
    return calls


def test_a_git_that_hangs_is_git_failed_at_every_call(repo, log, tmp_path):
    for hanging in git_calls(repo, tmp_path):

        def runner(cmd, hanging=hanging, **kwargs):
            if cmd == hanging:
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            return repo(cmd, **kwargs)

        answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=log, runner=runner)
        assert answer["ok"] is False and answer["error"].startswith("git_failed: "), hanging
    assert task_ids(orders=log) == []


def test_a_git_that_fails_itself_is_git_failed_at_every_call(repo, log, tmp_path):
    calls = git_calls(repo, tmp_path)
    assert {"show", "rev-parse", "cat-file", "diff"} == {cmd[1] for cmd in calls}
    for failing in calls:

        def runner(cmd, failing=failing, **kwargs):
            if cmd == failing:
                return Completed(returncode=128, stderr="fatal: bad\nobject\n")
            return repo(cmd, **kwargs)

        answer = adopt(repo.root, "shop", SPEC, {}, [], orders_dir=log, runner=runner)
        assert answer["ok"] is False and answer["error"].startswith("git_failed: "), failing
        assert answer["error"].endswith(": fatal: bad object"), failing
    assert task_ids(orders=log) == []


@pytest.mark.parametrize("step", ["plan", "implement"])
def test_a_slug_with_other_orders_is_refused(repo, log, step):
    approve(repo, log)
    order(log, "o-zzzzzzzzz-1", step, task="1" if step == "implement" else None)
    assert refusal(repo, log, "orders_exist")["task_ids"] == ["o-zzzzzzzzz-1"]


def test_an_order_canceled_before_its_start_is_no_obstacle(repo, log):
    order(log, "o-1", "plan", spec=SPEC)
    assert refusal(repo, log, "orders_exist")["task_ids"] == ["o-1"]
    append("o-1", "canceled", "orch", {"message": "no"}, orders=log)
    assert approve(repo, log)["ok"] is True and following(repo, log) == TASK_1
    order(log, "o-2", "plan", spec=SPEC, start="aaa1111", plan="other")
    append("o-2", "canceled", "orch", {"message": "no"}, orders=log)
    begun = plan_orders("other", orders_dir=log)
    answer = adopt(repo.root, "other", SPEC, {}, begun, orders_dir=log, runner=repo)
    assert answer["error"].startswith("orders_exist: "), "this one began"


def test_a_merged_plan_is_refused(repo, log):
    repo.git("merge", "-q", "--ff-only", "plan/shop")
    refusal(repo, log, "plan_merged")


def test_a_plan_that_changes_before_task_1_escalates(repo, log):
    task_id = approve(repo, log)["task_id"]
    repo.on_branch("notes.md", "another file")
    assert following(repo, log) == TASK_1, "only the plan counts"
    repo.on_branch(PLAN_FILE, "clean, but another text")
    escalation = {"escalate": True, "reason": "plan_changed", "task_id": task_id}
    assert following(repo, log) == {"ok": True, "target": "main", **escalation}
    repo.on_branch(PLAN_FILE, "clean")
    assert following(repo, log) == TASK_1


def test_a_changed_plan_can_be_approved_again(repo, log):
    first = approve(repo, log)
    repo.on_branch(PLAN_FILE, "clean, but another text")
    assert following(repo, log)["reason"] == "plan_changed"
    second = approve(repo, log)
    assert second["ok"] is True and second["head"] != first["head"]
    assert following(repo, log) == TASK_1
    repo.on_branch(PLAN_FILE, "clean")
    answer = following(repo, log)
    assert (answer["reason"], answer["task_id"]) == ("plan_changed", second["task_id"])


@pytest.mark.parametrize("hangs", [True, False])
@pytest.mark.parametrize("late", [0, 1])
def test_a_plan_git_cannot_read_is_an_error_and_no_change(repo, log, late, hangs):
    """The plan on the branch and the approved one are read; either call may hang or fail."""
    head = approve(repo, log)["head"]
    broken = ["git", "show", f"{('plan/shop', head)[late]}:{PLAN_FILE}"]

    def runner(cmd, **kwargs):
        if cmd != broken:
            return repo(cmd, **kwargs)
        if hangs:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return Completed(returncode=128, stderr="fatal: bad object")

    answer = next_result(repo.root, "shop", {}, orders_dir=log, runner=runner)
    assert answer["ok"] is False and answer["error"].startswith("git_failed: ")


def test_once_task_1_is_ordered_a_changed_plan_goes_on(repo, log):
    approve(repo, log)
    head = repo.on_branch(PLAN_FILE, "clean, but another text")
    order(log, "o-zzzzzzzzz-1", "implement", task="1", start=head, done=head)
    answer = following(repo, log)
    assert (answer["step"], answer["task"]) == ("review", 1)


def test_an_approved_plan_that_is_gone_is_no_plan(repo, log):
    approve(repo, log)
    repo.on_branch(PLAN_FILE, None)
    assert following(repo, log) == {
        "ok": True,
        "target": "main",
        "escalate": True,
        "reason": "no_plan",
    }


@pytest.fixture
def say(repo, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(plancmd, "canonical_root", lambda cwd=None: repo.root)

    def run(*argv):
        assert main(list(argv)) == 0
        return json.loads(capsys.readouterr().out)

    return run


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (("adopt", "shop"), "adopt needs --spec"),
        (("adopt", "--spec", SPEC), "adopt needs a slug"),
        (("next", "shop", "--spec", SPEC), "next does not take --spec"),
        (("adopt", "shop", "--spec", SPEC, "--task", "o-1"), "adopt does not take --task"),
    ],
)
def test_a_wrong_call_is_a_usage_error(say, argv, error):
    assert say(*argv) == {"ok": False, "error": f"usage_error: {error}"}


def test_the_command_writes_the_log_and_reaches_the_board(repo, say, monkeypatch):
    seen = []
    monkeypatch.setattr(
        "lean_herdr.board.hooks.after_write",
        lambda task_id, *, root: (seen.append(task_id), ["w"])[1],
    )
    monkeypatch.setattr(
        plancmd, "adopt", lambda *args, **kwargs: adopt(*args, **{**kwargs, "runner": repo})
    )
    answer = say("adopt", "shop", "--spec", SPEC)
    assert answer["ok"] is True and answer["warnings"] == ["w"]
    assert seen == [answer["task_id"]] == task_ids(orders=state_dir(repo.root))
    assert say("adopt", "shop", "--spec", "docs/specs/other.md")["error"].startswith("no_spec: ")
    assert len(seen) == 1, "a refusal reaches no board"


@pytest.mark.parametrize("name", ["LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE"])
def test_an_agent_is_refused_and_nothing_is_written(repo, say, monkeypatch, tmp_path, name):
    monkeypatch.setenv(name, "x")
    answer = say("adopt", "shop", "--spec", SPEC)
    assert answer["ok"] is False and answer["error"].startswith("human_only: ")
    assert not (tmp_path / "data").exists(), "not even the log's directory"
