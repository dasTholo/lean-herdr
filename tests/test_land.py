"""`lean-herdr plan land`: every condition alone, and an end after every step. All pushes stay
in a temporary directory (`tests/landworld.py`)."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from lean_herdr.adapters.bus import BusError
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.board import runs
from lean_herdr.board.overview import all_views
from lean_herdr.orders.orderlog import OrderLogError, append, read_events
from lean_herdr.plan import land as module
from lean_herdr.plan import landcopy, plancmd
from lean_herdr.plan.adopt import HUMAN
from lean_herdr.plan.land import (
    PROTECTED,
    Lander,
    hook_problem,
    is_merged,
    land,
    landings,
    matches,
)
from lean_herdr.plan.landcfg import LandSettings, land_settings
from lean_herdr.plan.plan import plan_path
from lean_herdr.plan.plancmd import main, next_result
from lean_herdr.safety.scan import MARKER, ScanError
from lean_herdr.settings import SettingsError, project_settings, settings_for
from lean_herdr.workspace.checkcmd import workspace_check
from tests.doubles import FakeProc, which_stub, write_vault
from tests.landworld import BOTH, HOOK, World, private_word
from tests.test_plancmd import order

MERGE_ONLY = LandSettings(work="dev", merge=True)
KEY = "sk-ant-" + "a1B2c3D4e5" * 4
MERGE = "merge dev --yes --no-commit --no-remove --no-rebase"
REMOVE = "remove plan/shop --yes --foreground"
REBASE = "step rebase dev"


@pytest.fixture
def clean_git(monkeypatch):
    for name in [name for name in os.environ if name.startswith(("GIT_", "LEAN_HERDR_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def world(clean_git, tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def codes(answer):
    assert answer["ok"] is False and answer["merged"] is False, answer
    found = [problem["code"] for problem in answer["problems"]]
    assert answer["error"] == f"land_refused: {', '.join(found)}"
    return found


def untouched(world, tip):
    """Nothing irreversible happened."""
    assert world.verbs() == [] and world.closed == []
    assert world.tip() == tip and world.tip("dev") != tip and world.on_origin() != tip


# -- the whole way


def test_a_finished_run_goes_to_its_target_and_to_origin(world):
    tip, main = world.tip(), world.tip("main")
    commits = world.git("rev-list", "--reverse", f"dev..{tip}").split()
    assert world.land() == {
        "ok": True,
        "slug": "shop",
        "target": "dev",
        "tip": tip,
        "commits": 3,
        "merged": True,
        "closed": True,
        "removed": True,
        "pushed": True,
        "branch": "plan/shop",
        "branch_removed": False,
    }
    assert world.tip("dev") == world.on_origin() == world.tip("origin/dev") == tip
    assert world.tip("main") == world.on_origin("main") == main, "main waits for a release"
    assert world.verbs() == [MERGE, REMOVE] and world.closed == ["plan/shop"]
    assert not world.worktree.exists()
    (landing,) = landings(world.orders)
    assert (landing.state, landing.commits) == ("completed", tuple(commits))
    assert world.land()["pushed"] is True, "a second call finds nothing left to do"
    assert world.verbs() == [MERGE, REMOVE] and len(landings(world.orders)) == 1


def test_without_push_it_ends_behind_the_merge(world):
    before = world.on_origin()
    world.hook.unlink()
    answer = world.land(MERGE_ONLY)
    assert answer["ok"] is True and answer["removed"] is True and answer["pushed"] is False
    assert world.on_origin() == before
    world.script(world.hook, HOOK)
    assert world.land()["pushed"] is True, "allowed later, the push alone is left"
    assert world.on_origin() == answer["tip"] and world.verbs() == [MERGE, REMOVE]


def test_without_the_human_s_word_nothing_happens(world):
    tip = world.tip()
    assert world.land(LandSettings())["error"].startswith("land_off: ")
    untouched(world, tip)


# -- the conditions, each alone


def not_ready(world):
    order(world.orders, "o-4", "implement", task="branch")


def unreviewed(world):
    world.work("app/1.py", "task = 'changed behind the review'\n")


def review_began_earlier(world):
    start = world.tip()
    world.work("app/1.py", "task = 'changed under the review'\n")
    world.review("o-4", start=start)


def untracked(world):
    (world.worktree / "left.txt").write_text("x")


def modified(world):
    (world.worktree / "app/1.py").write_text("x")


def key_removed_again(world):
    world.work("app/key.py", f"{KEY}\n")
    world.work("app/key.py", "\n")
    world.review("o-4")


def protected_and_put_back(world):
    world.work(".config/wt.toml", "x\n")
    (world.worktree / ".config/wt.toml").unlink()
    world.work("app/3.py", "x\n")
    world.review("o-4")


def exemption(world):
    world.work("app/key.py", f"'{KEY}'  # {MARKER}\n")
    world.review("o-4")


def no_hook(world):
    world.hook.chmod(0o644)


def origin_ahead(world):
    world.git("switch", "-q", "-c", "other")
    world.on_target("docs/x.md", "x\n")
    world.to_origin("other")
    world.git("switch", "-q", "dev")


def unchecked(world):
    world.on_target("app/by_hand.py", "x\n")


@pytest.mark.parametrize(
    ("spoil", "code"),
    [
        (not_ready, "not_ready"),
        (unreviewed, "unreviewed_commits"),
        (review_began_earlier, "unreviewed_commits"),
        (untracked, "dirty_worktree"),
        (modified, "dirty_worktree"),
        (key_removed_again, "scan_findings"),
        (protected_and_put_back, "protected_paths"),
        (exemption, "protected_paths"),
        (no_hook, "hook_missing"),
        (origin_ahead, "remote_ahead"),
        (unchecked, "unchecked_commits"),
    ],
)
def test_one_condition_alone_holds_the_merge(world, spoil, code):
    spoil(world)
    tip = world.tip()
    assert codes(world.land()) == [code]
    untouched(world, tip)


def test_every_reason_stands_in_one_answer(world):
    for spoil in (not_ready, unreviewed, untracked, no_hook, unchecked):
        spoil(world)
    assert codes(world.land()) == [
        "not_ready",
        "unreviewed_commits",
        "dirty_worktree",
        "hook_missing",
        "unchecked_commits",
    ]


def test_without_push_origin_and_the_hook_do_not_count(world):
    no_hook(world)
    unchecked(world)
    assert world.land(MERGE_ONLY)["ok"] is True


def test_the_answer_names_files_findings_and_commits(world):
    protected_and_put_back(world)
    loose = world.on_target("app/by_hand.py", "x\n")
    protected, commits = world.land()["problems"]
    assert protected["files"] == [".config/wt.toml"] and protected["approve"] == world.tip()
    assert commits["commits"] == [loose]


def test_no_answer_names_a_file_with_a_private_word_in_it(world, tmp_path):
    private_word(tmp_path, "zebra")
    world.work(".claude/Zebra.md", "x\n")
    world.review("o-4")
    world.git("-C", str(world.worktree), "mv", "app/1.py", "app/zebra.py")
    (world.worktree / "my_zebra.txt").write_text("x")
    untracked(world)
    answer = world.land()
    files = {one["code"]: one["files"] for one in answer["problems"] if "files" in one}
    assert files == {
        "dirty_worktree": [
            "D  app/1.py",
            "A  (name withheld)",
            "?? left.txt",
            "?? (name withheld)",
        ],
        "protected_paths": ["(name withheld)"],
    }
    assert "zebra" not in json.dumps(answer).lower()


def test_a_check_that_breaks_is_a_reason_too(world):
    world.git("remote", "set-url", "origin", str(world.origin) + ".gone")
    assert codes(world.land()) == ["check_broken"]


def test_documents_on_the_target_need_no_run_unless_they_are_protected(world):
    world.on_target("docs/a/b.txt", "x\n")
    world.on_target("NOTES.md", "x\n")
    cfg = LandSettings(work="dev", merge=True, push=True, protect=("docs/a/**",))
    assert codes(world.land(cfg)) == ["unchecked_commits"]
    assert world.land()["ok"] is True


def test_the_vault_s_patterns_protect_as_well(world):
    cfg = LandSettings(work="dev", merge=True, protect=("app/2*",))
    assert codes(world.land(cfg)) == ["protected_paths"]


def test_the_code_that_checks_is_protected_itself():
    package = landcopy.PACKAGE
    checks = [*package.glob("plan/land*.py"), *package.glob("safety/*.py")]
    checks.append(package / "plan/target.py")
    assert {path.stem for path in checks} >= {"land", "landcfg", "landcopy", "scan", "guard"}
    for path in checks:
        assert matches(f"lean_herdr/{path.relative_to(package)}", PROTECTED)
    assert matches(".lean-ctx/lean-herdr/roles/x.md", PROTECTED)
    assert not matches("lean_herdr/plan/plan.py", PROTECTED)


@pytest.mark.parametrize(
    ("own", "legacy", "fine"),
    [
        (HOOK, None, True),
        ("#!/bin/sh\nexec pre-commit\n", HOOK, True),
        ("#!/bin/sh\nexec pre-commit\n", None, False),
        ("#!/bin/sh\ntrue\n", HOOK, False),
        ("#!/bin/sh\n# lean-herdr scan --push\n", None, False),
        (None, HOOK, False),
    ],
)
def test_the_hook_is_found_where_git_or_pre_commit_runs_it(world, own, legacy, fine):
    world.hook.unlink()
    for path, text in ((world.hook, own), (world.hook.with_name("pre-push.legacy"), legacy)):
        if text is not None:
            world.script(path, text)
    assert (hook_problem(world.root) is None) is fine


# -- the target


def test_a_run_for_main_waits_for_a_release(clean_git, tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, target="main")
    tip = world.tip()
    assert codes(world.land()) == ["needs_release"]
    assert world.verbs() == [] and world.tip() == tip != world.tip("main")
    assert next_result(world.root, "shop", {}, orders_dir=world.orders, runner=world, cfg=BOTH) == {
        "ok": True,
        "target": "main",
        "step": "merge",
    }
    alone = LandSettings(merge=True, push=True)
    with monkeypatch.context() as patch:
        patch.setenv("LEAN_HERDR_ROLE", "orchestrator")
        assert codes(world.land(alone)) == ["needs_release"], "no agent pushes main"
    answer = world.land(alone)
    assert answer["ok"] is True, answer
    assert world.on_origin("main") == tip
    assert answer["branch_removed"] is True, "main has it, so `wt remove` took it along"
    assert world.git("branch", "--list", "plan/shop") == ""


def test_an_agent_merges_into_main_without_a_push(clean_git, tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, target="main")
    monkeypatch.setenv("LEAN_HERDR_ROLE", "orchestrator")
    answer = world.land(LandSettings(merge=True))
    assert answer["ok"] is True and answer["pushed"] is False
    assert world.tip("main") == answer["tip"] != world.on_origin("main")


def test_no_agent_pushes_the_main_branch_after_the_merge_either(world, monkeypatch):
    """Whatever its name: here `dev` is the main branch, and `push` comes on behind the merge."""
    before = world.on_origin()
    off = LandSettings(work="dev", main="dev", merge=True)
    on = LandSettings(work="dev", main="dev", merge=True, push=True)
    with monkeypatch.context() as patch:
        patch.setenv("LEAN_HERDR_ROLE", "orchestrator")
        assert world.land(off)["ok"] is True
        answer = world.land(on)
    assert answer["error"].startswith("needs_release: ") and world.on_origin() == before
    assert steps(answer) == ["merged", "closed", "removed"]
    assert [one["code"] for one in answer["problems"]] == ["needs_release"]
    assert world.land(on)["ok"] is True, "the human may"
    assert world.on_origin() == world.tip("dev")


def test_a_target_origin_lacks_is_measured_against_main(world):
    world.git("-C", str(world.origin), "branch", "-q", "-D", "dev")
    unchecked(world)
    assert codes(world.land()) == ["unchecked_commits"]
    world.to_origin("dev", "main")
    answer = world.land()
    assert answer["ok"] is True, answer
    assert world.on_origin() == world.tip("dev")


def test_an_origin_without_either_branch_breaks_the_check(world):
    for name in ("dev", "main"):
        world.git("-C", str(world.origin), "update-ref", "-d", f"refs/heads/{name}")
    assert codes(world.land()) == ["check_broken"]


# -- the human's word


def test_an_approval_lifts_its_two_conditions_for_this_commit(world):
    protected_and_put_back(world)
    unchecked(world)
    tip = world.tip()
    answer = world.land(approve=tip[:12])
    assert answer["ok"] is True, answer
    assert world.verbs() == [REBASE, MERGE, REMOVE]
    assert answer["tip"] != tip and world.on_origin() == answer["tip"]
    approval = landings(world.orders)[-1]
    assert (approval.approved, approval.tip, approval.state) == (True, tip, "completed")
    assert read_events(approval.id, orders=world.orders)[0].actor == HUMAN


def test_an_approval_lifts_nothing_else(world):
    exemption(world)
    unreviewed(world)
    untracked(world)
    assert codes(world.land(approve=world.tip())) == ["unreviewed_commits", "dirty_worktree"]


def test_an_approval_ends_with_the_next_commit(world):
    exemption(world)
    untracked(world)
    old = world.tip()
    assert codes(world.land(approve=old)) == ["dirty_worktree"]
    world.work("app/4.py", "x\n")
    world.review("o-5")
    assert codes(world.land()) == ["protected_paths"]
    answer = world.land(approve=old)
    assert answer["error"].startswith("approve_mismatch: ") and world.tip() in answer["error"]


def test_an_approval_does_not_reach_commits_that_come_later(world):
    unchecked(world)
    untracked(world)
    world.land(approve=world.tip())
    (world.worktree / "left.txt").unlink()
    later = world.on_target("app/later.py", "x\n")
    (problem,) = world.land()["problems"]
    assert problem["commits"] == [later]


@pytest.mark.parametrize("name", ["HEAD", "plan/shop", "--all", ""])
def test_an_approval_takes_a_commit_id_alone(world, name):
    assert world.land(approve=name)["error"].startswith("usage_error: ")


@pytest.mark.parametrize("name", ["LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE"])
def test_an_approval_comes_from_no_agent(world, monkeypatch, name):
    exemption(world)
    tip = world.tip()
    with monkeypatch.context() as patch:
        patch.setenv(name, "orch")
        assert world.land(approve=tip)["error"].startswith("human_only: ")
    assert landings(world.orders) == []
    untouched(world, tip)
    assert codes(world.land()) == ["protected_paths"], "nothing was approved"


# -- the target moved


def test_a_rebase_that_changes_nothing_keeps_the_review(world):
    world.on_target("docs/x.md", "x\n")
    old = world.tip()
    answer = world.land()
    assert answer["ok"] is True, answer
    assert world.verbs() == [REBASE, MERGE, REMOVE]
    assert answer["tip"] != old and world.on_origin() == answer["tip"]


def test_a_rebase_that_changes_a_change_needs_a_new_review(world):
    base = [f"line {n}\n" for n in range(12)]
    world.on_target("docs/list.md", "".join(base))
    world.git("-C", str(world.worktree), "rebase", "-q", "dev")
    world.work("docs/list.md", "".join([*base[:6], "new\n", *base[6:]]))
    world.review("o-4")
    reviewed = world.tip()
    world.on_target("docs/list.md", "".join([*base[:4], "other\n", *base[4:]]))
    answer = world.land()
    assert answer["error"].startswith("unreviewed_commits: ") and reviewed in answer["error"]
    assert world.verbs() == [REBASE] and world.tip("dev") != world.tip()
    assert codes(world.land()) == ["unreviewed_commits"], "and it stays that way"


def test_a_rebase_with_a_conflict_leaves_the_branch_as_it_was(world):
    world.on_target("app/1.py", "other\n")
    tip = world.tip()
    answer = world.land(MERGE_ONLY)
    assert answer["ok"] is False and answer["error"].startswith("rebase_failed: ")
    assert world.tip() == tip and world.closed == []
    assert world.git("-C", str(world.worktree), "status", "--porcelain") == ""
    assert world.git("-C", str(world.worktree), "branch", "--show-current") == "plan/shop"


# -- an end after every step, then the same call again


def steps(answer):
    return [name for name in ("merged", "closed", "removed", "pushed") if answer[name]]


def test_a_failed_merge_leaves_everything_and_can_be_repeated(world):
    tip = world.tip()
    (world.bin / "break-merge").touch()
    answer = world.land()
    assert answer["error"] == "merge_failed: merge is broken" and answer["merged"] is False
    assert world.closed == [] and world.tip() == tip and world.worktree.exists()
    assert landings(world.orders)[0].state == "failed"
    (world.bin / "break-merge").unlink()
    assert world.land()["ok"] is True


@pytest.mark.parametrize("behind", ["", "x" * 1985], ids=["short", "cut within the key"])
@pytest.mark.parametrize("verb", ["merge", "rebase"])
def test_no_error_of_wt_repeats_a_key_or_a_private_word(world, tmp_path, verb, behind):
    private_word(tmp_path, "zebra")
    if verb == "rebase":
        world.on_target("docs/x.md", "x\n")
    (world.bin / f"break-{verb}").write_text(f" in app/my_zebra.py, Zebra: {KEY} {behind}")
    error = world.land()["error"]
    assert error.startswith(f"{verb}_failed: ")
    if not behind:
        said = f"{verb} is broken in app/my_(withheld).py, (withheld): (withheld)"
        assert error == f"{verb}_failed: {said}"
    log = [
        e.message for o in landings(world.orders) for e in read_events(o.id, orders=world.orders)
    ]
    told = "\n".join([error, *log])
    assert "zebra" not in told.lower() and KEY[-10:] not in told


RED, PLAIN = "\x1b[1;31m", "\x1b[0m"
MASKED = "in app/my_(withheld).py, (withheld): (withheld)"


@pytest.mark.parametrize("red", ["", RED], ids=["plain", "coloured"])
def test_no_refused_push_repeats_a_key_or_a_private_word(world, tmp_path, red):
    """A colour code ends in a letter, and behind one no rule would look for a word."""
    private_word(tmp_path, "zebra")
    end = PLAIN if red else ""
    said = f"in app/my_zebra.py, {red}Zebra{end}: {red}{KEY}{end} "
    world.script(world.hook, HOOK.replace("exec", f"echo '{said}'; exit 1; exec"))
    error = world.land()["error"]
    assert error.startswith("push_failed: ") and MASKED in error
    assert "zebra" not in error.lower() and KEY[-10:] not in error


@pytest.mark.parametrize("code", ["check_broken", "git_failed"])
def test_no_error_of_git_repeats_a_private_word(world, tmp_path, code):
    """git names the address of an origin that is gone: before the merge, or behind it."""
    private_word(tmp_path, "zebra")
    gone = f"git -C '{world.root}' remote set-url origin '{tmp_path}/my_zebra.git'\n"
    if code == "git_failed":
        (world.bin / "after-merge").write_text(gone)
    else:
        subprocess.run(["sh", "-c", gone], check=True)
    answer = world.land()
    assert code in answer["error"] and answer["merged"] is (code == "git_failed"), answer
    said = json.dumps(answer)
    assert "my_(withheld).git" in said and "zebra" not in said.lower()


def test_panes_that_do_not_close_keep_the_worktree(world):
    world.close_answer = {"ok": False, "error": "open_orders", "task_ids": ["o-9"]}
    answer = world.land()
    assert answer["error"] == "close_failed: open_orders" and steps(answer) == ["merged"]
    assert answer["close"]["task_ids"] == ["o-9"] and world.verbs() == [MERGE]
    world.close_answer = {"ok": True, "closed": []}
    assert world.land()["ok"] is True and world.verbs() == [MERGE, REMOVE]


def test_a_failed_removal_stops_before_the_push(world):
    before = world.on_origin()
    (world.bin / "break-remove").touch()
    answer = world.land()
    assert answer["error"] == "remove_failed: remove is broken"
    assert steps(answer) == ["merged", "closed"] and world.on_origin() == before
    assert answer["branch_removed"] is False
    (world.bin / "break-remove").unlink()
    assert world.land()["ok"] is True and world.verbs() == [MERGE, REMOVE, REMOVE]


def test_a_failed_push_is_repeated_alone(world):
    before = world.on_origin()
    world.script(world.hook, HOOK.replace("exec", "echo the tests fail; exit 1; exec"))
    answer = world.land()
    assert answer["error"].startswith("push_failed: ") and "the tests fail" in answer["error"]
    assert steps(answer) == ["merged", "closed", "removed"] and world.on_origin() == before
    world.script(world.hook, HOOK)
    assert world.land()["ok"] is True and world.verbs() == [MERGE, REMOVE]


def test_a_push_origin_does_not_show_is_no_success(world, monkeypatch):
    real = module.git
    monkeypatch.setattr(
        module, "git", lambda root, *cmd, **kw: b"" if cmd[0] == "push" else real(root, *cmd, **kw)
    )
    answer = world.land()
    assert answer["error"].startswith("push_unconfirmed: ") and answer["pushed"] is False


class Killed(BaseException):
    pass


def test_killed_before_the_merge_it_starts_over(world, monkeypatch):
    def killed(*_args):
        raise Killed

    monkeypatch.setattr(module, "failure", killed)
    with pytest.raises(Killed):
        world.land()
    monkeypatch.undo()
    assert landings(world.orders)[0].state == "created"
    assert next_result(world.root, "shop", {}, orders_dir=world.orders, runner=world) == {
        "ok": True,
        "target": "dev",
        "step": "merge",
    }, "nobody is waited for"


def test_a_landing_left_open_before_its_merge_is_closed_by_the_next_one(world):
    given = {"to_agent": "plan-land", "plan": "shop", "step": "land", "target": "dev"}
    append("o-5", "created", "plan-land", {**given, "tip": world.tip()}, orders=world.orders)
    assert world.land()["ok"] is True
    assert [one.state for one in landings(world.orders)] == ["completed", "failed"]


@pytest.mark.parametrize("step", ["close", "_remove", "_push"])
def test_killed_behind_the_merge_it_goes_on_there(world, monkeypatch, step):
    def killed(*_args):
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(world if step == "close" else module.Lander, step, killed)
        with pytest.raises(Killed):
            world.land()
    assert world.land()["ok"] is True
    assert world.verbs() == [MERGE, REMOVE], "one merge, one removal"
    assert [one.state for one in landings(world.orders)] == ["completed"]


def test_what_came_to_the_target_after_the_merge_is_checked_before_the_push(world):
    before = world.on_origin()
    (world.bin / "break-remove").touch()
    world.land()
    (world.bin / "break-remove").unlink()
    loose = world.on_target("app/by_hand.py", "x\n")
    answer = world.land()
    assert answer["error"].startswith("unchecked_commits: ") and world.on_origin() == before
    assert steps(answer) == ["merged", "closed", "removed"]
    assert answer["problems"][0]["commits"] == [loose]
    assert world.land(approve=answer["tip"])["ok"] is True
    assert world.on_origin() == world.tip("dev")


def test_the_push_scans_the_target_once_more(world):
    (world.bin / "break-remove").touch()
    world.land()
    (world.bin / "break-remove").unlink()
    world.on_target("docs/x.md", f"{KEY}\n")
    answer = world.land(approve=world.tip())
    assert answer["error"].startswith("scan_findings: ") and answer["findings"]


def test_two_landings_at_once_exclude_each_other(world):
    with (world.orders.parent / "land.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        assert world.land()["error"].startswith("land_running: ")
    assert world.land()["ok"] is True


def test_a_merge_that_outlives_its_landing_is_waited_for(world):
    go, left = world.bin / "go", []
    # At most ten seconds, should the test itself break off.
    (world.bin / "before-merge").write_text(
        f"n=0; while [ ! -e '{go}' ] && [ $n -lt 100 ]; do sleep 0.1; n=$((n+1)); done\n"
    )

    def killed(cmd, **kwargs):
        """`plan land` dies while `wt merge` runs."""
        if "merge" not in cmd:
            return world(cmd, **kwargs)
        mark, null = kwargs.get("preexec_fn"), subprocess.DEVNULL
        left.append(subprocess.Popen(cmd, stdin=null, stdout=null, stderr=null, preexec_fn=mark))  # noqa: PLW1509
        raise Killed

    more = {"orders_dir": world.orders, "close": world.close}
    with pytest.raises(Killed):
        land(world.root, "shop", BOTH, {}, runner=killed, **more)
    try:
        answer = world.land()
        assert answer["error"].startswith("land_running: ") and str(left[0].pid) in answer["error"]
        assert landings(world.orders)[0].state == "created", "nobody ended it"
    finally:
        go.touch()
        left[0].wait()
    assert world.land()["ok"] is True and world.verbs() == [MERGE, REMOVE]
    assert [one.state for one in landings(world.orders)] == ["completed"]


def test_a_later_process_with_the_number_of_a_merge_holds_nobody(world):
    (world.orders.parent / "land.lock").write_text(f"{os.getpid()} 1")
    assert world.land()["ok"] is True


def test_a_branch_that_moves_behind_the_checks_is_not_merged(world, monkeypatch):
    real = Lander._rebase

    def moving(lander):
        real(lander)
        world.work("docs/late.md", "x\n")

    checked, before = world.tip(), world.tip("dev")
    with monkeypatch.context() as patch:
        patch.setattr(Lander, "_rebase", moving)
        answer = world.land()
    assert answer["error"].startswith("branch_moved: ") and checked in answer["error"]
    assert answer["merged"] is False and world.verbs() == [] and world.tip("dev") == before
    assert [one.state for one in landings(world.orders)] == ["failed"]


def test_a_document_that_slips_into_the_merge_waits_for_the_human(world):
    before = world.on_origin()
    (world.bin / "before-merge").write_text(
        f"cd '{world.worktree}' && mkdir -p docs && echo x > docs/late.md\n"
        "git add -A && git commit -q -m late\n"
    )
    for _ in range(2):
        answer = world.land()
        assert answer["error"].startswith("unchecked_commits: ") and world.on_origin() == before
        assert steps(answer) == ["merged", "closed", "removed"]
        assert answer["problems"][0]["commits"] == [world.tip("dev")] != [answer["tip"]]
    assert world.land(approve=answer["tip"])["ok"] is True
    assert world.on_origin() == world.tip("dev")


def test_the_next_run_does_not_take_such_a_document_along(world):
    given = {"to_agent": "plan-land", "plan": "other", "step": "land", "target": "dev"}
    merged = world.on_target("docs/other.md", "x\n")
    tip = {"tip": merged, "commits": [merged]}
    append("o-5", "created", "plan-land", {**given, **tip}, orders=world.orders)
    late = world.on_target("docs/late.md", "x\n")
    answer = world.land()
    assert codes(answer) == ["unchecked_commits"] and answer["problems"][0]["commits"] == [late]
    append("o-5", "completed", "plan-land", {"message": "landed"}, orders=world.orders)
    assert waiting(world) == [late], "it does not say where the target stood, so nobody can tell"
    world.to_origin("dev")
    world.on_target("docs/later.md", "x\n")
    assert world.land()["ok"] is True, "origin has that landing, so nothing waits any more"


def test_what_came_during_a_landing_killed_before_its_merge_waits(world):
    """The landing of another run: the next call ends it, and that is where the line is drawn."""
    given = {"to_agent": "plan-land", "plan": "other", "step": "land", "tip": world.tip()}
    for task_id, target in (("o-5", "dev"), ("o-6", "main")):
        onto = {"target": target, "base": world.tip(target)}
        append(task_id, "created", "plan-land", {**given, **onto}, orders=world.orders)
    assert world.tip("dev") == world.on_origin(), "origin has the base, but not the landing"
    late = world.on_target("docs/late.md", "x\n")
    answer = world.land()
    assert codes(answer) == ["unchecked_commits"] and answer["problems"][0]["commits"] == [late]
    ended = {one.id: (one.state, one.end) for one in landings(world.orders)}
    assert ended == {"o-5": ("failed", late), "o-6": ("failed", world.tip("main"))}
    world.on_target("docs/later.md", "x\n")
    assert waiting(world) == [late], "the landing had ended before the other one"
    assert codes(world.land()) == ["unchecked_commits"]
    assert world.land(approve=world.tip())["ok"] is True


def test_what_came_behind_a_push_waits_until_the_next_call_ends_the_landing(world, monkeypatch):
    def killed(*_args):
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(Lander, "_end", killed)
        with pytest.raises(Killed):
            world.land()
    assert world.on_origin() == world.tip() and landings(world.orders)[0].state == "created"
    late = world.on_target("docs/late.md", "x\n")
    assert waiting(world) == [late]
    (landing,) = landings(world.orders)
    assert (landing.state, landing.end) == ("completed", late)
    last = read_events(landing.id, orders=world.orders)[-1]
    assert last.message == "broken off behind the push"
    world.on_target("docs/later.md", "x\n")
    assert waiting(world) == [late], "the landing had ended before the other one"
    assert world.land()["ok"] is True, "its own run has nothing left to do"


def waiting(world):
    """What of the target a later run, `plan/other`, asks the human for."""
    world.git("branch", "-f", "plan/other", "dev")
    later = Lander(
        world.root, "other", BOTH, {}, orders_dir=world.orders, close=world.close, runner=world
    )
    return [commit for found in later._origin() for commit in found["commits"]]


def late_document(world, hook):
    """Someone commits a document on the target while `wt merge` runs."""
    (world.bin / hook).write_text(
        f"cd '{world.root}' && mkdir -p docs && echo x > docs/late.md\n"
        "git add -A && git commit -q -m late\n"
    )


def test_a_document_that_came_during_a_landing_waits_until_origin_has_it(world):
    late_document(world, "after-merge")
    assert world.land(MERGE_ONLY)["ok"] is True
    late = world.tip("dev")
    world.on_target("docs/spec.md", "x\n")
    assert waiting(world) == [late], "the landing had ended before the other one"
    answer = world.land()
    assert answer["error"].startswith("unchecked_commits: ") and answer["merged"] is True
    assert answer["problems"][0]["commits"] == [late]
    world.to_origin("dev")
    assert waiting(world) == []


def test_a_document_committed_behind_a_landing_goes_along(world):
    assert world.land(MERGE_ONLY)["ok"] is True
    world.on_target("docs/spec.md", "x\n")
    assert waiting(world) == []
    assert world.land()["ok"] is True and world.on_origin() == world.tip("dev")


def test_a_document_that_made_the_merge_fail_waits_as_well(world):
    late_document(world, "before-merge")
    assert world.land()["error"].startswith("merge_failed: ")
    late = world.tip("dev")
    (world.bin / "before-merge").unlink()
    world.on_target("docs/spec.md", "x\n")
    assert waiting(world) == [late]
    assert codes(world.land()) == ["unchecked_commits"]
    assert world.land(approve=world.tip())["ok"] is True
    assert world.on_origin() == world.tip("dev") and waiting(world) == []


def test_a_document_that_comes_during_the_push_stays_behind_and_waits(world, monkeypatch):
    real, late = Lander._hook, []

    def hook(lander):
        if world.closed:
            late.append(world.on_target("docs/late.md", "x\n"))
        return real(lander)

    monkeypatch.setattr(Lander, "_hook", hook)
    answer = world.land()
    assert answer["ok"] is True and world.on_origin() == answer["tip"] != world.tip("dev")
    assert waiting(world) == late and len(late) == 1


# -- `merged` in every answer


def test_every_answer_about_a_merged_run_says_so(world, monkeypatch, tmp_path, capsys):
    (world.bin / "break-remove").touch()
    world.land()
    loose = world.on_target("app/by_hand.py", "x\n")
    said = {
        "land_off": world.land(LandSettings()),
        "usage_error": world.land(approve="HEAD"),
        "approve_mismatch": world.land(approve=loose),
    }
    with monkeypatch.context() as patch:
        patch.setenv("LEAN_HERDR_ROLE", "orchestrator")
        said["human_only"] = world.land(approve=loose)
    with (world.orders.parent / "land.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        said["land_running"] = world.land()
    monkeypatch.setattr(landcopy, "BIN", world.bin)
    monkeypatch.chdir(world.root)
    write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
    assert main(["land", "shop"]) == 0
    said["config_error"] = json.loads(capsys.readouterr().out)
    for code, answer in said.items():
        assert answer["ok"] is False and answer["error"].startswith(f"{code}: "), answer
        assert answer["merged"] is True, code


def test_a_run_the_human_merged_is_merged_as_well(world):
    world.git("merge", "-q", "--ff-only", "plan/shop")
    answer = world.land()
    assert answer["error"].startswith("land_refused: ") and answer["merged"] is True


def test_merged_is_unknown_when_git_does_not_answer(world, monkeypatch):
    def broken(*_args, **_kwargs):
        raise ScanError("git rev-parse: TimeoutExpired")

    (world.bin / "break-remove").touch()
    world.land()
    monkeypatch.setattr(module, "commit_of", broken)
    assert world.land()["merged"] is None


def test_merged_is_unknown_when_nobody_named_the_target(world):
    order(world.orders, "o-7", "plan", plan="other", spec="docs/specs/x.md")

    def merged(slug):
        return is_merged(world.root, slug, world.orders, BOTH)

    order(world.orders, "o-8", "plan", plan="gone", spec="docs/specs/x.md", target="dev")
    append("o-8", "canceled", "orch", {"message": "no"}, orders=world.orders)
    assert (merged("other"), merged("gone"), merged("shop")) == (None, None, False)
    world.on_target(plan_path("other"), "x\n")
    assert merged("other") is True


@pytest.mark.parametrize(
    "error",
    [OrderLogError("log_unreadable: o-9"), BusError("git exited 1"), RuntimeError("boom")],
    ids=["log", "bus", "crash"],
)
def test_a_landing_that_breaks_off_says_merged_once_the_run_is_known(
    world, monkeypatch, capsys, error
):
    def broken(*_args, **_kwargs):
        raise error

    def answer():
        assert main(["land", "shop"]) == 0
        said = json.loads(capsys.readouterr().out)
        assert said["ok"] is False and str(error) in said["error"]
        return said

    (world.bin / "break-remove").touch()
    world.land()
    monkeypatch.setattr(landcopy, "BIN", world.bin)
    monkeypatch.chdir(world.root)
    monkeypatch.setattr(module, "land", broken)
    assert answer()["merged"] is True
    monkeypatch.setattr(plancmd, "canonical_root", broken)
    assert "merged" not in answer(), "no repository, so nobody knows the run"


# -- `plan next` and the board


def test_next_says_land_until_origin_has_the_run(world):
    def step(cfg):
        answer = next_result(world.root, "shop", {}, orders_dir=world.orders, runner=world, cfg=cfg)
        assert answer.pop("target") == "dev"
        return answer

    assert step(BOTH) == {"ok": True, "step": "merge"}
    (world.bin / "break-remove").touch()
    world.land()
    assert step(BOTH) == step(MERGE_ONLY) == {"ok": True, "step": "land"}
    assert step(LandSettings()) == step(None) == {"ok": True, "done": True}
    (world.bin / "break-remove").unlink()
    world.land(MERGE_ONLY)
    assert step(MERGE_ONLY) == {"ok": True, "done": True}
    assert step(BOTH) == {"ok": True, "step": "land"}
    world.land()
    assert step(BOTH) == {"ok": True, "done": True}


def test_next_is_done_for_a_run_the_human_merged(world):
    world.git("merge", "-q", "--ff-only", "plan/shop")
    answer = next_result(world.root, "shop", {}, orders_dir=world.orders, runner=world, cfg=BOTH)
    assert answer == {"ok": True, "target": "dev", "done": True}


def test_next_is_done_once_a_human_pushed_a_landing_that_broke_off(world):
    (world.bin / "break-remove").touch()
    world.land()
    world.to_origin("dev")
    world.git("fetch", "-q", "origin")
    answer = next_result(world.root, "shop", {}, orders_dir=world.orders, runner=world, cfg=BOTH)
    assert answer == {"ok": True, "target": "dev", "done": True}


def test_a_landing_that_broke_off_at_the_cleanup_did_not_push(world):
    (world.bin / "break-remove").touch()
    world.land()
    world.to_origin("dev")
    assert waiting(world) == []
    (landing,) = landings(world.orders)
    last = read_events(landing.id, orders=world.orders)[-1]
    assert last.message == "broken off at the cleanup, pushed by somebody else"
    assert world.worktree.exists(), "the push did not come from here"


def test_a_landing_that_broke_off_is_no_trouble_of_a_worker(world, monkeypatch):
    given = {"to_agent": "plan-land", "plan": "shop", "step": "land", "tip": world.tip()}
    append("o-5", "created", "plan-land", given, orders=world.orders)
    monkeypatch.setattr("shutil.which", which_stub(True))
    herdr = Herdr(runner=FakeProc(replies={("agent", "list"): {"result": {"agents": []}}}))
    views = all_views(orders_dir=world.orders, herdr=herdr)
    run = runs.read_runs(views, {}, root=world.root, runner=world).by_task["b-1"]
    assert (run.target, run.trouble) == ("p", None)


# -- the settings


def test_the_vault_says_what_is_allowed(monkeypatch, tmp_path):
    assert land_settings("shop") == LandSettings()
    text = '[land.shop]\nmerge = true\npush = true\nprotect = ["a/**"]\n'
    write_vault(monkeypatch, tmp_path, text)
    assert land_settings("shop") == LandSettings(merge=True, push=True, protect=("a/**",))
    assert land_settings("other") == LandSettings()


@pytest.mark.parametrize(
    "text",
    [
        "land = 1",
        "[land]\nshop = 1",
        "[land.shop]\npush = true",
        "[land.shop]\nmerge = 1",
        "[land.shop]\nmerge = true\npush = 'yes'",
        "[land.shop]\nprotect = 'x'",
        "[land.shop]\nprotect = ['']",
        "[land.shop]\nmerg = true",
    ],
)
def test_a_wrong_table_is_an_error(monkeypatch, tmp_path, text):
    write_vault(monkeypatch, tmp_path, text + "\n")
    with pytest.raises(SettingsError, match="land"):
        land_settings("shop")


def test_the_repository_cannot_allow_itself_anything(tmp_path):
    path = tmp_path / ".lean-ctx/lean-herdr/config.toml"
    path.parent.mkdir(parents=True)
    path.write_text("[land.shop]\nmerge = true\n")
    with pytest.raises(SettingsError, match="vault"):
        settings_for("builder", project_settings(tmp_path))


def test_workspace_check_names_a_wrong_table(world, monkeypatch, tmp_path):
    write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
    path = world.root / ".lean-ctx/lean-herdr/config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    errors = workspace_check(root=world.root, runner=FakeProc(default=""))["errors"]
    assert any("push = true needs merge = true" in error for error in errors), errors


# -- the command itself, from an installation that its own merge takes away


@pytest.fixture
def installed(world, tmp_path):
    """`lean-herdr` as `uv tool install` leaves it: a package and a command of its own."""
    tool = tmp_path / "tool"
    shutil.copytree(landcopy.PACKAGE, tool / "lean_herdr")
    (tool / "run.py").write_text(
        f"import sys\nsys.path.insert(0, {str(tool)!r})\n"
        "from lean_herdr.cli import main\nraise SystemExit(main())\n"
    )
    world.script(
        tool / "bin/lean-herdr", f'#!/bin/sh\nexec "{sys.executable}" -I "{tool}/run.py" "$@"\n'
    )
    (world.bin / "lean-herdr").unlink()
    outline = json.dumps(world(["lean-md", "outline"], input="clean").stdout)
    world.script(world.bin / "lean-md", f"#!{sys.executable}\nprint({outline})\n")
    herdr = json.dumps({"result": {"agents": []}})
    world.script(world.bin / "herdr", f"#!/bin/sh\necho '{herdr}'\n")
    vault = tmp_path / "vault/.lean-ctx/lean-herdr/config.toml"
    vault.parent.mkdir(parents=True)
    vault.write_text("[land.repo]\nwork = 'dev'\nmerge = true\npush = true\n")
    machine = tmp_path / "xdg/lean-herdr/config.toml"
    machine.parent.mkdir(parents=True)
    machine.write_text(f'vault = "{tmp_path / "vault"}"\n')
    return tool


def call(world, tool, *argv):
    env = {**os.environ, "PATH": f"{tool}/bin:{os.environ['PATH']}"}
    cmd = [str(tool / "bin/lean-herdr"), "plan", *argv]
    done = subprocess.run(cmd, cwd=world.root, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0 and done.stdout.count("\n") == 1, done
    return json.loads(done.stdout)


def lands_without_its_installation(world, tool):
    answer = call(world, tool, "land", "shop")
    assert answer["ok"] is True and answer["pushed"] is True, answer
    assert not tool.exists(), "the merge took it away"
    assert world.on_origin() == answer["tip"]
    assert "plan/shop" in world.git("branch", "--list"), "main lacks it, so `wt remove` keeps it"
    assert (answer["branch"], answer["branch_removed"]) == ("plan/shop", False)


def snapshot(directory):
    """Every file below a directory, with its time of change and its content."""
    files = (path for path in directory.rglob("*") if path.is_file())
    return {str(path): (path.stat().st_mtime_ns, path.read_bytes()) for path in files}


def test_it_outlives_the_installation_it_was_started_from(world, installed):
    (world.bin / "after-merge").write_text(f"rm -r '{installed}'\n")
    lands_without_its_installation(world, installed)


@pytest.mark.integration
def test_it_outlives_the_installation_under_the_real_wt(world, installed, tmp_path, monkeypatch):
    """The same with worktrunk itself, whose hook runs in the background."""
    real = Path.home() / ".config/worktrunk"
    before = snapshot(real)
    try:
        lands_under_the_real_wt(world, installed, tmp_path, monkeypatch)
    finally:
        # A check that fails half-way is when it matters most.
        assert snapshot(real) == before, "nothing was written to the real config of wt"


def lands_under_the_real_wt(world, installed, tmp_path, monkeypatch):
    (world.bin / "wt").unlink()
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("NO_COLOR", "1")
    hook = world.root / ".git/info/exclude"
    hook.write_text(".config/\n")
    gone = tmp_path / "gone"
    command = f"rm -r '{installed}' && touch '{gone}'"
    for root in (world.root, world.worktree):
        world.script(root / ".config/wt.toml", f'[post-merge]\ngone = "{command}"\n')
    # With a command awaiting approval, wt names the approvals file, too.
    cmd = ["wt", "config", "show"]
    shown = subprocess.run(cmd, cwd=world.root, capture_output=True, text=True, check=True).stdout
    for name in ("config.toml", "approvals.toml"):
        assert f"@ {tmp_path}/xdg/worktrunk/{name}" in shown, "never the real ~/.config"
    pushes_to = Path(world.git("remote", "get-url", "--push", "origin"))
    assert pushes_to.resolve().is_relative_to(tmp_path.resolve()), "never to a real remote"
    lands_without_its_installation(world, installed)
    pushed = world.origin / "refs/heads/dev"
    assert gone.stat().st_mtime_ns < pushed.stat().st_mtime_ns, "gone before the push"


def test_nothing_of_the_copy_reaches_the_tests_the_merge_starts(world, installed):
    """A PYTHONPATH in there would make them test the copy and not the branch."""
    seen = world.bin / "seen"
    (world.bin / "after-merge").write_text(f"env > '{seen}'\n")
    call(world, installed, "land", "shop")
    assert "PYTHONPATH" not in seen.read_text() and "lean-herdr-land-" not in seen.read_text()


def test_a_copy_that_dies_is_still_one_json_line(world, monkeypatch, capsys):
    monkeypatch.chdir(world.root)
    monkeypatch.setattr(landcopy, "_LAUNCHER", "raise SystemExit('no {copy!r}')")
    assert main(["land", "shop"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and answer["error"].startswith("plan_crashed: plan land ended ")
    assert answer["merged"] is False


def test_a_copy_that_dies_behind_the_merge_says_merged(world, installed):
    """The installation is gone by then, so nothing of it can be imported any more."""
    (world.bin / "after-merge").write_text(f"rm -r '{installed}'\n")
    world.script(world.bin / "herdr", "#!/bin/sh\nkill -9 $PPID\n")
    answer = call(world, installed, "land", "shop")
    assert not installed.exists() and world.tip("dev") == world.tip()
    assert answer["error"].startswith("plan_crashed: ") and answer["merged"] is True


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["land"], "needs a slug"),
        (["land", "shop", "--spec", "x"], "--spec"),
        (["next", "shop", "--approve", "abc1234"], "--approve"),
    ],
)
def test_wrong_arguments_are_answered_without_a_copy(monkeypatch, capsys, argv, says):
    monkeypatch.setattr(landcopy, "rerun", lambda _argv: pytest.fail("copied"))
    main(argv)
    assert says in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize(("owner", "step"), [(Lander, "land"), (Lander, "_push")])
def test_git_failed_carries_the_words_of_git_on_one_short_line(world, monkeypatch, owner, step):
    def broken(*_args, **_kwargs):
        raise ScanError("git fetch exited 128: fatal: a\nfatal: b " + "x" * 999)

    monkeypatch.setattr(owner, step, broken)
    error = world.land()["error"]
    assert error.startswith("git_failed: git fetch exited 128: fatal: a fatal: b x")
    assert len(error) < 350
