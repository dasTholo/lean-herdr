"""`lean-herdr release`: every condition alone, and an end after every step. All pushes stay in a
temporary directory (`tests/landworld.py`)."""

import json
import os
from pathlib import Path

import pytest

from lean_herdr.orders.orderlog import OrderLogError, append, read_events, task_ids
from lean_herdr.orders.orders import fold
from lean_herdr.plan import release as module
from lean_herdr.plan.land import Lander
from lean_herdr.plan.landcfg import LandSettings
from lean_herdr.plan.plancmd import next_result
from lean_herdr.plan.release import Release, main, release
from lean_herdr.safety.scan import ScanError
from lean_herdr.settings import SettingsError
from tests.landworld import BOTH, HOOK, World, private_word
from tests.test_plancmd import order

KEY = "sk-ant-" + "a1B2c3D4e5" * 4
TITLE = "feat: the shop"
CHECKS = "hook pre-merge --yes"


@pytest.fixture
def clean_git(monkeypatch):
    for name in [name for name in os.environ if name.startswith(("GIT_", "LEAN_HERDR_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def scratch(world, tmp_path):
    """No push of these tests may leave the temporary directory; `wt` is the world's script."""
    pushes_to = Path(world.git("remote", "get-url", "--push", "origin"))
    assert pushes_to.resolve().is_relative_to(tmp_path.resolve()), "never to a real remote"
    return world


@pytest.fixture
def world(clean_git, tmp_path, monkeypatch):
    """The run is landed on `dev`, here and on origin; `main` waits."""
    world = scratch(World(tmp_path, monkeypatch), tmp_path)
    assert world.land()["ok"] is True
    (world.bin / "wt.log").unlink()
    return world


@pytest.fixture
def urgent(clean_git, tmp_path, monkeypatch):
    """A finished run whose target is `main`, beside the work branch `dev`."""
    return scratch(World(tmp_path, monkeypatch, target="main"), tmp_path)


def call(world, branch="dev", approve=None, title=TITLE, cfg=BOTH):
    return release(
        world.root, branch, title, cfg, {},
        approve=approve, orders_dir=world.orders, runner=world,
    )  # fmt: skip


def state(world):
    """Every branch here and on origin, and the order log."""
    show = ("for-each-ref", "--format=%(refname) %(objectname)")
    there = world.git("-C", str(world.origin), *show)
    return world.git(*show), there, sorted(task_ids(orders=world.orders))


def refused(world, *codes, branch="dev", approve=None):
    before = state(world)
    answer = call(world, branch, approve)
    assert answer["ok"] is False, answer
    assert [one["code"] for one in answer["problems"]] == list(codes)
    assert answer["error"] == f"release_refused: {', '.join(codes)}"
    assert state(world) == before
    return answer


# -- the look


def test_without_approval_it_names_the_state_and_changes_nothing(world):
    loose = world.on_target("docs/x.md", "x\n")
    before = state(world)
    assert call(world) == {
        "ok": True,
        "branch": "dev",
        "commit": loose,
        "title": TITLE,
        "runs": ["shop"],
        "cards": ["b-1"],
        "without_run": [f"{loose} test"],
        "problems": [],
    }
    assert state(world) == before and world.verbs() == [f"-C {world.root} {CHECKS}"]


def test_an_order_canceled_before_its_start_names_no_spec(world):
    order(world.orders, "o-0", "plan", spec="docs/specs/wrong.md")
    append("o-0", "canceled", "orch", {"message": "wrong spec"}, orders=world.orders)
    assert call(world)["cards"] == ["b-1"]


# -- the whole way


def test_a_release_is_one_commit_on_main_and_comes_back_to_the_work_branch(world):
    tip, old = world.tip("dev"), world.tip("main")
    answer = call(world, approve=tip)
    new = world.tip("main")
    assert answer == {
        "ok": True,
        "branch": "dev",
        "tip": tip,
        "commit": new,
        "released": True,
        "pushed": True,
        "merged_back": ["dev"],
    }
    assert world.git("log", "-1", "--format=%P|%s", new) == f"{old}|{TITLE}"
    assert world.tip(f"{new}^{{tree}}") == world.tip(f"{tip}^{{tree}}")
    assert world.on_origin("main") == new
    assert world.git("log", "-1", "--format=%P", "dev") == f"{tip} {new}"
    assert world.git("status", "--porcelain") == "", "the checkout moved along"
    assert world.on_origin() == tip, "main alone is pushed"


def test_the_next_release_holds_new_things_alone(world):
    first = world.tip("dev")
    call(world, approve=first)
    refused(world, "nothing_new")
    loose = world.on_target("docs/y.md", "y\n")
    answer = call(world)
    assert (answer["runs"], answer["cards"]) == ([], [])
    assert answer["without_run"] == [f"{loose} test"]
    assert call(world, approve=loose)["ok"] is True
    assert world.git("rev-list", "--count", "origin/main") == "3", "the start and two releases"
    assert call(world, approve=first)["ok"] is True, "a finished release stays finished"


def test_plan_land_knows_what_a_release_brought_back(world):
    world.git("switch", "-q", "-c", "feat/x", "main")
    assert call(world, "feat/x", world.on_target("app/x.py", "x\n"))["ok"] is True
    assert world.tip("dev") != world.on_origin(), "a merge that touches code is not pushed yet"
    lander = Lander(
        world.root, "shop", BOTH, {}, orders_dir=world.orders, close=world.close, runner=world
    )
    assert lander._origin() == []


def test_a_feature_is_released_past_the_work_branch(world):
    world.git("switch", "-q", "-c", "feat/x", "main")
    tip = world.on_target("app/x.py", "x\n")
    answer = call(world, "feat/x", tip)
    assert answer["ok"] is True and answer["merged_back"] == ["dev", "feat/x"]
    for branch in ("dev", "feat/x"):
        world.git("merge-base", "--is-ancestor", "main", branch)
    assert world.git("show", "dev:app/x.py") == "x" and world.git("show", "dev:app/1.py")


# -- the conditions, each alone


def test_a_branch_must_contain_main(world):
    world.git("switch", "-q", "main")
    world.on_target("docs/m.md", "x\n")
    world.to_origin("main", "main")
    world.git("fetch", "-q", "origin")
    world.git("switch", "-q", "dev")
    refused(world, "behind_main")


def test_main_must_stand_where_origin_has_it(world):
    world.git("branch", "-f", "main", "dev~1")
    refused(world, "main_differs")
    refused(world, "main_differs", approve=world.tip("dev"))


def test_a_key_that_is_gone_again_holds_it(world):
    world.on_target("app/key.py", f"{KEY}\n")
    world.on_target("app/key.py", "\n")
    refused(world, "scan_findings")


def test_the_title_is_scanned_too(world):
    answer = call(world, title=f"feat: {KEY}")
    assert [one["code"] for one in answer["problems"]] == ["scan_findings"]


def test_the_checks_run_on_a_clean_checkout_of_this_commit(world):
    (world.bin / "break-hook").touch()
    answer = refused(world, "checks_failed")
    assert "hook is broken" in answer["problems"][0]["message"]
    refused(world, "checks_failed", approve=world.tip("dev"))
    (world.root / "left.txt").write_text("x")
    refused(world, "dirty_worktree")
    world.git("branch", "feat/y")
    refused(world, "no_worktree", branch="feat/y")


def test_no_answer_repeats_a_private_word_of_the_checks_or_of_a_conflict(world, tmp_path):
    world.git("switch", "-q", "-c", "feat/x", "main")
    world.on_target("app/1.py", "another shop\n")
    tip = world.on_target("app/my_zebra.py", "x\n")
    world.git("switch", "-q", "dev")
    world.on_target("app/my_zebra.py", "y\n")
    world.git("switch", "-q", "feat/x")
    private_word(tmp_path, "zebra")
    broken = world.bin / "break-hook"
    broken.write_text(f": FAILED app/my_zebra.py {KEY}")
    problems = {one["code"]: one["message"] for one in call(world, "feat/x")["problems"]}
    said = "hook is broken: FAILED app/my_(withheld).py (withheld)"
    assert problems["checks_failed"] == f"checks_failed: {said}"
    broken.unlink()
    # Without the scan, which would hold the name: it is not at issue here.
    world.script(world.hook, "#!/bin/sh\n")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Release, "_scanned", lambda _self: [])
        answer = call(world, "feat/x", tip)
    assert answer["error"].startswith("merge_back_conflict: ")
    assert answer["error"].endswith("dev stays as it was: app/1.py, (name withheld)")
    assert "zebra" not in json.dumps([answer, problems]).lower()


def test_a_branch_that_moves_during_its_checks_was_not_checked(world, monkeypatch):
    real = module.failure

    def moving(*args):
        world.on_target("app/z.py", "x\n")
        return real(*args)

    monkeypatch.setattr(module, "failure", moving)
    assert [one["code"] for one in call(world)["problems"]] == ["branch_moved"]


def test_every_obstacle_stands_in_one_answer(world):
    world.git("branch", "-f", "main", "dev~1")
    world.on_target("app/key.py", f"{KEY}\n")
    (world.root / "left.txt").write_text("x")
    refused(world, "main_differs", "scan_findings", "dirty_worktree")


# -- the branch of a run


def test_a_run_for_main_is_released_from_its_own_branch(urgent):
    tip = urgent.tip()
    answer = call(urgent, "plan/shop", tip)
    assert answer["ok"] is True and answer["merged_back"] == ["dev"], answer
    assert answer["cleanup"] == [
        "lean-herdr dispatch close --worktree plan/shop",
        "wt remove plan/shop",
    ]
    assert urgent.git("status", "--porcelain") == "", "main is checked out and moved along"
    assert urgent.on_origin("main") == urgent.tip("main") != tip
    assert urgent.tip() == tip and urgent.worktree.exists(), "its branch stays as it is"
    assert next_result(
        urgent.root, "shop", {}, orders_dir=urgent.orders, runner=urgent, cfg=BOTH
    ) == {"ok": True, "target": "main", "done": True}


def test_a_run_needs_its_reviews(urgent):
    order(urgent.orders, "o-4", "implement", task="branch")
    urgent.work("app/1.py", "task = 'changed behind the review'\n")
    codes = ("not_ready", "unreviewed_commits")
    refused(urgent, *codes, branch="plan/shop")
    refused(urgent, *codes, branch="plan/shop", approve=urgent.tip())


def test_the_human_s_word_lifts_the_protected_paths_of_a_run(urgent):
    urgent.work("opencode.jsonc", "{}\n")
    urgent.review("o-4")
    refused(urgent, "protected_paths", branch="plan/shop")
    assert call(urgent, "plan/shop", urgent.tip())["ok"] is True


def test_a_run_with_another_target_goes_through_plan_land(clean_git, tmp_path, monkeypatch):
    refused(World(tmp_path, monkeypatch), "other_target", branch="plan/shop")


# -- the human's word


def test_an_approval_is_for_this_commit_and_from_no_agent(world, monkeypatch):
    before, old = state(world), world.tip("dev~1")
    assert call(world, approve=old)["error"].startswith("approve_mismatch: ")
    assert call(world, approve="dev")["error"].startswith("usage_error: ")
    monkeypatch.setenv("LEAN_HERDR_ROLE", "orchestrator")
    assert call(world, approve=world.tip("dev"))["error"].startswith("human_only: ")
    assert state(world) == before
    assert call(world)["ok"] is True, "an agent may look"


# -- an end after every step, then the same call again


def releases(world):
    """The state of every release order, newest first."""
    orders = [fold(read_events(one, orders=world.orders)) for one in task_ids(orders=world.orders)]
    return [one.state for one in orders if one.step == "release"]


def test_a_main_that_moved_since_the_check_stays(world, monkeypatch):
    tip, real = world.tip("dev"), module._advance

    def late(root, branch, old, new):
        world.git("branch", "-f", "main", "dev~1")
        real(root, branch, old, new)

    with monkeypatch.context() as patch:
        patch.setattr(module, "_advance", late)
        assert call(world, approve=tip)["error"].startswith("main_moved: ")
    assert releases(world) == ["failed"]
    assert world.tip("main") == world.tip("dev~1") and world.on_origin("main") != world.tip("main")


def test_a_git_that_fails_behind_the_move_of_main_ends_no_release(world, monkeypatch):
    real = module._advance

    def late(root, branch, old, new):
        real(root, branch, old, new)
        if branch == "main":
            raise ScanError("git merge: TimeoutExpired")

    monkeypatch.setattr(module, "_advance", late)
    assert call(world, approve=world.tip("dev"))["ok"] is True
    assert releases(world) == ["completed"]


def test_a_release_killed_before_main_moved_is_ended_by_the_next_call(world, monkeypatch):
    def killed(*_args):
        raise Killed

    tip, old = world.tip("dev"), world.tip("dev~1")
    for approve, ok in ((None, True), (old, False), (tip, True)):
        with monkeypatch.context() as patch:
            patch.setattr(module, "_advance", killed)
            with pytest.raises(Killed):
                call(world, approve=tip)
        left = task_ids(orders=world.orders)[0]
        answer = call(world, approve=approve)
        assert (answer["ok"], answer["broken_off"]) == (ok, [left]), answer
    assert releases(world) == ["completed", "failed", "failed", "failed"]
    assert "broken_off" not in call(world, approve=tip)


def left_open(world, monkeypatch):
    """The order of a release that was killed before main moved."""

    def killed(*_args):
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(module, "_advance", killed)
        with pytest.raises(Killed):
            call(world, approve=world.tip("dev"))
    return task_ids(orders=world.orders)[0]


@pytest.mark.parametrize(
    ("error", "says"),
    [
        (OrderLogError("log_unreadable: o-9"), "log_unreadable: o-9"),
        (SettingsError("scan.private is no list"), "config_error: scan.private is no list"),
        (RuntimeError("boom"), "release_crashed: boom"),
    ],
    ids=["log", "settings", "crash"],
)
def test_what_a_call_ended_stands_in_its_answer_whatever_breaks_then(
    world, monkeypatch, error, says
):
    def broken(*_args, **_kwargs):
        raise error

    left = left_open(world, monkeypatch)
    monkeypatch.setattr(Release, "problems", broken)
    assert call(world) == {"ok": False, "error": says, "broken_off": [left]}


def test_a_log_that_breaks_between_two_of_them_leaves_the_first_in_the_answer(world, monkeypatch):
    left = left_open(world, monkeypatch)
    given = read_events(left, orders=world.orders)[0].payload
    append("o-zzzzzzzzz-1", "created", "human", given, orders=world.orders)
    ended = []

    def one_only(task_id, *args, **kwargs):
        if ended:
            raise OrderLogError("log_locked: x")
        ended.append(task_id)
        return append(task_id, *args, **kwargs)

    monkeypatch.setattr(module, "append", one_only)
    assert call(world) == {"ok": False, "error": "log_locked: x", "broken_off": ended}


def test_a_failed_push_is_repeated_alone(world):
    tip = world.tip("dev")
    world.script(world.hook, HOOK.replace("exec", "echo the tests fail; exit 1; exec"))
    answer = call(world, approve=tip)
    new = world.tip("main")
    assert answer["error"].startswith("push_failed: ") and answer["released"] is True
    assert (answer["pushed"], answer["merged_back"], answer["commit"]) == (False, [], new)
    look = call(world)
    assert look["error"].startswith("release_open: ") and look["approve"] == tip
    world.script(world.hook, HOOK)
    assert call(world, approve=tip)["ok"] is True
    assert world.tip("main") == world.on_origin("main") == new, "one release, not two"


@pytest.mark.parametrize("code", ["check_broken", "push_failed", "git_failed"])
def test_no_error_of_git_repeats_a_private_word(world, tmp_path, monkeypatch, code):
    private_word(tmp_path, "zebra")
    tip, real = world.tip("dev"), module._advance

    def gone(*args):
        if args:
            real(*args)
        world.git("remote", "set-url", "origin", str(tmp_path / "my_zebra.git"))

    if code == "check_broken":
        gone()
    elif code == "git_failed":
        monkeypatch.setattr(module, "_advance", gone)
    else:
        world.script(world.hook, HOOK.replace("exec", "echo in my_zebra.git; exit 1; exec"))
    answer = call(world, approve=tip)
    assert code in answer["error"] and "my_(withheld).git" in json.dumps(answer), answer
    assert "zebra" not in json.dumps(answer).lower()


class Killed(BaseException):
    pass


@pytest.mark.parametrize("step", ["_advance", "push", "_merge_back"])
def test_killed_at_a_step_it_goes_on_there(world, monkeypatch, step):
    tip = world.tip("dev")

    def killed(*_args):
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(module.Release if step == "_merge_back" else module, step, killed)
        with pytest.raises(Killed):
            call(world, approve=tip)
    assert call(world, approve=tip)["ok"] is True
    assert world.git("rev-list", "--count", "origin/main") == "2", "the start and one release"
    world.git("merge-base", "--is-ancestor", "main", "dev")


def test_a_conflict_on_the_way_back_is_reported_and_left_alone(world):
    world.git("switch", "-q", "-c", "feat/x", "main")
    tip = world.on_target("app/1.py", "another shop\n")
    dev = world.tip("dev")
    answer = call(world, "feat/x", tip)
    assert answer["ok"] is False and answer["error"].startswith("merge_back_conflict: ")
    assert answer["error"].endswith("dev stays as it was: app/1.py"), answer
    assert (answer["pushed"], answer["merged_back"]) == (True, ["feat/x"])
    assert world.tip("dev") == dev and world.git("status", "--porcelain") == ""
    world.git("switch", "-q", "dev")
    world.git("merge", "-q", "-X", "ours", "main")
    assert call(world, "feat/x", tip)["ok"] is True, "the human merged it"
    assert releases(world) == ["completed"]


def test_a_conflict_stays_in_the_answer_when_git_fails_after_it(world, monkeypatch):
    world.git("switch", "-q", "-c", "feat/x", "main")
    tip = world.on_target("app/1.py", "another shop\n")
    real = module._line

    def broken(root, *args):
        if args[0] == "commit-tree" and args[-1].startswith("Merge branch"):
            raise ScanError("git commit-tree exited 128: fatal: no space left")
        return real(root, *args)

    monkeypatch.setattr(module, "_line", broken)
    answer = call(world, "feat/x", tip)
    conflict, failed = answer["error"].split("; git_failed: ")
    assert conflict.startswith("merge_back_conflict: ") and conflict.endswith("app/1.py")
    assert failed == "feat/x: git commit-tree exited 128: fatal: no space left"
    assert (answer["pushed"], answer["merged_back"]) == (True, [])


# -- the command


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        ([], "usage_error"),
        (["dev"], "--title"),
        (["dev", "--title", " "], "--title"),
        (["dev", "--title", "a\nb"], "--title"),
        (["main", "--title", "x"], "no branch to release"),
        (["gone", "--title", "x"], "no_branch"),
    ],
)
def test_wrong_arguments_are_one_json_line(world, monkeypatch, capsys, argv, says):
    monkeypatch.setattr(module, "canonical_root", lambda: world.root)
    monkeypatch.setattr(module, "land_settings", lambda _repo: LandSettings(work="dev"))
    assert main(argv) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and says in answer["error"]


@pytest.mark.parametrize(("owner", "step"), [(Release, "release"), (module, "push")])
def test_git_failed_carries_the_words_of_git_on_one_short_line(world, monkeypatch, owner, step):
    def broken(*_args, **_kwargs):
        raise ScanError("git fetch exited 128: fatal: a\nfatal: b " + "x" * 999)

    monkeypatch.setattr(owner, step, broken)
    error = call(world, approve=world.tip("dev"))["error"]
    assert error.startswith("git_failed: git fetch exited 128: fatal: a fatal: b x")
    assert len(error) < 350
