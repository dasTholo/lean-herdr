"""Every command that moves a run reaches the board, and the board holds up none of them."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.board import hooks
from lean_herdr.board.columns import DONE, DROPPED, WORKING
from lean_herdr.board.solo import FINISHED_MAX
from lean_herdr.board.texts import texts
from lean_herdr.orders.ordercmd import OrderRequest, answer_order, create_order, refreshed, written
from lean_herdr.orders.orderlog import append, state_dir
from lean_herdr.orders.report import main as report_main
from lean_herdr.plan import plancmd
from lean_herdr.workers.dispatch import AGENT_ENV
from lean_herdr.workers.dispatch import main as dispatch_main
from tests.doubles import FakeProc, which_stub, write_vault

ME = "builder-plan-x"
WORDS = texts()
TABLE = """\
[board.repo]
todo = "Lean/Todo.md"
archive = "Lean/Archive.md"
solo = "Lean/Solo.md"
"""


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", which_stub(False))
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("workers.dispatch", "orders.report", "plan.plancmd"):
        monkeypatch.setattr(f"lean_herdr.{name}.canonical_root", lambda: repo)
    monkeypatch.setattr("lean_herdr.orders.report.worktree_stamp", dict)
    monkeypatch.setenv(AGENT_ENV, ME)
    return repo


@pytest.fixture
def lean(tmp_path, monkeypatch, root):
    """The folder of the board's notes, in a vault under tmp_path."""
    folder = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
    folder.mkdir()
    (folder / "Todo.md").write_text("- [ ] Build it  [id:: b-1]\n", encoding="utf-8")
    (folder / "Archive.md").write_text("", encoding="utf-8")
    return folder


@pytest.fixture
def notices(monkeypatch):
    """Every notice, instead of the real obs-herdr."""
    calls = []
    monkeypatch.setattr(hooks, "_notice", lambda kind, task_id, runner: calls.append(kind))
    return calls


def solo(lean):
    return (lean / "Solo.md").read_text(encoding="utf-8").splitlines()[2:]


def created(root, task, text="build it", **payload):
    body = {"to_agent": ME, "description": text, **payload}
    append(task, "created", "orch", body, orders=state_dir(root), at="2026-12-30T10:00:00Z")


def ended(root, task, kind, at="2026-12-30T11:00:00Z", message="said"):
    append(task, kind, ME, {"message": message}, orders=state_dir(root), at=at)


def said(capsys, main, *argv):
    assert main(list(argv)) == 0
    return json.loads(capsys.readouterr().out)


def test_the_four_writers_all_reach_the_note_of_single_orders(capsys, root, lean, notices):
    task = said(capsys, dispatch_main, "order", "--to", ME, "--message", "build it")["task_id"]
    title = f"{WORDS['solo']['no_step']}: build it #lh  [id:: {task}]"
    question = "\t- " + WORDS["line"]["question"].format(text="which?")
    seen = [solo(lean)]
    for main, argv in (
        (report_main, ("ask", "--message", "which?", "--task", task)),
        (dispatch_main, ("answer", "--message", "this", "--task-id", task)),
        (dispatch_main, ("cancel", "--message", "stop", "--task-id", task)),
    ):
        answer = said(capsys, main, *argv)
        assert answer["ok"] is True and "warnings" not in answer
        seen.append(solo(lean))
    assert seen == [
        [f"- [{WORKING}] {title}"],
        [f"- [{WORKING}] {title}", question],
        [f"- [{WORKING}] {title}"],
        [f"- [{DROPPED}] {title}"],
    ]
    assert notices == ["created", "input-required", "answered", "canceled"]


def test_without_a_board_nothing_is_written_and_nobody_is_told(monkeypatch, tmp_path, root):
    calls = []
    created(root, "o-1")
    ended(root, "o-1", "failed")
    for text in (None, ""):
        if text is not None:
            write_vault(monkeypatch, tmp_path, text)
        assert hooks.after_write("o-1", root=root, runner=lambda *a, **k: calls.append(a)) == []
        assert hooks.refresh(root=root) == [] and hooks.sync(root=root) is None
    assert calls == [] and not list((tmp_path / "vault").rglob("*.md"))


def test_the_note_keeps_every_open_order_and_the_newest_finished_ones(root, lean):
    for number in range(FINISHED_MAX + 2):
        created(root, f"o-a{number:02}")
        ended(root, f"o-a{number:02}", "completed", at=f"2026-12-30T11:{number:02}:00Z")
    created(root, "o-b1", "still\nopen #lh/other", step="review")
    created(root, "o-b2", plan="x", step="plan")
    assert hooks.refresh(root=root) == []
    rows = solo(lean)
    assert rows[0] == f"- [{WORKING}] review: still open #lh  [id:: o-b1]"
    newest = f"o-a{FINISHED_MAX + 1}"
    assert rows[1].endswith(f"#lh  [id:: {newest}]  [completion:: 2026-12-30]")
    assert len(rows) == 1 + FINISHED_MAX and "o-a01" not in "".join(rows)


def test_a_failed_and_a_deserted_order_carry_their_trouble(monkeypatch, root, lean):
    monkeypatch.setattr("shutil.which", which_stub(True))
    herdr = Herdr(runner=FakeProc(replies={("agent", "list"): {"result": {"agents": []}}}))
    created(root, "o-1")
    created(root, "o-2")
    ended(root, "o-1", "failed", message="no [[disk]]")
    hooks.refresh(root=root, herdr=herdr)
    trouble, line = WORDS["trouble"], WORDS["line"]["trouble"]
    rows = solo(lean)
    assert rows[1] == "\t- " + line.format(text=trouble["gone"].format(agent=ME))
    assert rows[2].startswith(f"- [{DROPPED}] ") and "completion" not in rows[2]
    assert rows[3] == "\t- " + line.format(text=trouble["failed"].format(text="no ((disk))"))


def test_a_note_that_is_not_ours_survives_and_the_todo_is_still_written(root, lean):
    created(root, "o-1")
    (lean / "Solo.md").write_text("my note\n", encoding="utf-8")
    (warning,) = hooks.refresh(root=root)
    assert warning.startswith("solo_failed: not_our_note: ")
    assert (lean / "Solo.md").read_text(encoding="utf-8") == "my note\n"
    assert "#lh" in (lean / "Todo.md").read_text(encoding="utf-8")


@pytest.fixture
def finished(tmp_path, monkeypatch, lean):
    """The board's note of finished orders, in a folder that is not there yet."""
    write_vault(monkeypatch, tmp_path, f'{TABLE}solo_archive = "Lean/Old/2026/Orders.md"\n')
    return lean / "Old" / "2026" / "Orders.md"


def named(rows):
    return [row.partition("[id:: ")[2].partition("]")[0] for row in rows if row.startswith("- [")]


def test_with_an_archive_the_finished_orders_leave_the_note(root, lean, finished):
    count = FINISHED_MAX + 2
    for number in range(count):
        for prefix, kind in (("a", "completed"), ("f", "failed")):
            created(root, f"o-{prefix}{number:02}")
            ended(root, f"o-{prefix}{number:02}", kind, at=f"2026-12-30T11:{number:02}:00Z")
    created(root, "o-b1")
    created(root, "o-c1")
    ended(root, "o-c1", "canceled", at="2026-12-30T11:00:30Z")
    created(root, "o-p1", plan="x", step="plan")
    ended(root, "o-p1", "completed")
    assert hooks.refresh(root=root) == []
    assert named(solo(lean)) == ["o-b1", *(f"o-f{n:02}" for n in reversed(range(count)))]
    intro, blank, *rows = finished.read_text(encoding="utf-8").splitlines()
    assert (intro, blank) == (WORDS["solo"]["archive_intro"], "")
    done = [f"o-a{n:02}" for n in reversed(range(1, count))]
    assert named(rows) == [*done, "o-c1", "o-a00"], "all of them, the newest first"
    title = f"{WORDS['solo']['no_step']}: build it #lh"
    assert rows[-2:] == [
        f"- [{DROPPED}] {title}  [id:: o-c1]",
        f"- [{DONE}] {title}  [id:: o-a00]  [completion:: 2026-12-30]",
    ]


def test_the_note_of_finished_orders_is_written_only_when_something_changed(root, finished):
    created(root, "o-1")
    ended(root, "o-1", "completed")
    hooks.refresh(root=root)
    before = finished.stat()
    created(root, "o-2")
    hooks.refresh(root=root)
    after = finished.stat()
    assert (after.st_mtime_ns, after.st_ino) == (before.st_mtime_ns, before.st_ino)


@pytest.mark.parametrize("text", ["my note\n", WORDS["solo"]["intro"] + "\n"])
def test_a_foreign_note_of_finished_orders_survives_and_none_disappears(root, lean, finished, text):
    created(root, "o-1")
    ended(root, "o-1", "completed")
    finished.parent.mkdir(parents=True)
    finished.write_text(text, encoding="utf-8")
    (warning,) = hooks.refresh(root=root)
    assert warning.startswith(f"solo_failed: not_our_note: {finished}")
    assert finished.read_text(encoding="utf-8") == text
    assert named(solo(lean)) == ["o-1"], "as without an archive"


def test_a_folder_that_leads_out_of_the_vault_is_not_followed(tmp_path, root, lean, finished):
    outside = tmp_path / "outside"
    outside.mkdir()
    (lean / "Old").symlink_to(outside)
    created(root, "o-1")
    ended(root, "o-1", "completed")
    answer = hooks.sync(root=root)
    assert answer is not None and "outside_vault: " in answer["error"]
    assert not list(outside.iterdir())


def test_a_write_warns_about_the_run_of_its_own_order_alone(root, lean, notices):
    created(root, "o-1", plan="x", step="plan")
    created(root, "o-2", plan="y", step="plan")
    created(root, "o-3")
    lacks = "no order of this run names a spec"
    assert hooks.after_write("o-1", root=root) == [f"no_tasks: x: {lacks}"]
    assert hooks.after_write("o-2", root=root) == [f"no_tasks: y: {lacks}"]
    assert hooks.after_write("o-3", root=root) == []
    sync = hooks.sync(root=root)
    assert sync is not None and "warnings" not in sync


def test_an_order_that_was_written_warns_of_a_doubled_id(root, lean, notices):
    (lean / "Archive.md").write_text("- [x] old  [id:: b-1]\n", encoding="utf-8")
    answer = written(create_order(OrderRequest(to_agent=ME, message="x"), root=root), root=root)
    assert answer["ok"] is True
    assert answer["warnings"] == ["duplicate_id: b-1: Lean/Todo, Lean/Archive"]


def test_whatever_fails_is_a_warning_beside_the_others(monkeypatch, root, lean, notices):
    (lean / "Todo.md").unlink()
    answer = written(create_order(OrderRequest(to_agent=ME, message="x"), root=root), root=root)
    assert answer["ok"] is True
    assert answer["warnings"][0].startswith("board_failed: todo_missing: ")
    assert notices == ["created"], "the notice does not depend on the note"

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(hooks, "refresh", boom)
    assert refreshed({"ok": False, "warnings": ["a"]}, root=root) == {
        "ok": False,
        "warnings": ["a", "board_failed: boom"],
    }
    sync = hooks.sync(root=root)
    assert sync is not None and sync["error"].startswith("board_failed: todo_missing: ")


def test_a_refused_write_reaches_no_note(root, lean):
    refused = answer_order("o-9", "yes", root=root)
    assert written(refused, root=root) == refused
    assert not (lean / "Solo.md").exists()


def test_a_notice_only_for_a_new_question_and_a_failure(root, lean):
    """A progress note behind the question leaves it open and must not ring again."""
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv[:3], kwargs["timeout"]))
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    created(root, "o-1")
    told = []
    for kind in ("working", "input-required", "note", "answered", "failed"):
        ended(root, "o-1", kind)
        assert hooks.after_write("o-1", root=root, runner=runner) == []
        told.append(len(calls))
    assert told == [0, 1, 1, 1, 2]
    assert calls[0] == (["obs-herdr", "workspace", "notice"], 2.0)


def test_concurrent_writes_end_on_the_newest_state(root, lean, notices):
    tasks = [f"o-{number}" for number in range(8)]
    for task in tasks:
        created(root, task)

    def finish(task):
        ended(root, task, "completed")
        return hooks.after_write(task, root=root)

    with ThreadPoolExecutor(len(tasks)) as pool:
        assert list(pool.map(finish, tasks)) == [[]] * len(tasks)
    assert [row[:5] for row in solo(lean)] == [f"- [{DONE}]"] * len(tasks)


@pytest.fixture
def passes(monkeypatch):
    """Every pass another command asks for, by the run whose warnings it wants."""
    seen = []
    monkeypatch.setattr(hooks, "refresh", lambda *, root, only: (seen.append(only), ["w"])[1])
    return seen


def test_plan_next_and_close_refresh_the_board(monkeypatch, capsys, root, passes):
    monkeypatch.setattr(plancmd, "next_result", lambda *a, **k: {"ok": True, "step": "merge"})
    answer = said(capsys, plancmd.main, "next", "shop")
    assert answer == {"ok": True, "step": "merge", "warnings": ["w"]}
    closed = {"ok": True, "closed": []}
    monkeypatch.setattr("lean_herdr.workers.dispatch.close_worktree", lambda *a, **k: closed)
    answer = said(capsys, dispatch_main, "close", "--worktree", "plan/shop")
    assert answer == {**closed, "warnings": ["w"]}
    said(capsys, dispatch_main, "close", "--worktree", "shop")
    assert passes == ["shop", "shop", ""], "a branch named like the run is not the run's"


@pytest.mark.parametrize(("error", "count"), [("agent_gone", 1), ("no_reply", 0)])
def test_only_a_worker_that_is_gone_refreshes_after_a_wait(
    monkeypatch, capsys, root, passes, notices, error, count
):
    """And without the notice: nothing new came into the log."""
    monkeypatch.setattr(
        "lean_herdr.workers.awaiting.await_task", lambda *a, **k: {"ok": False, "error": error}
    )
    argv = ("builder", "--kind", "claude", "--await", "--task-id", "o-1")
    assert said(capsys, dispatch_main, *argv)["error"] == error
    assert len(passes) == count and notices == []
