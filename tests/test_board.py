"""`lean-herdr board`: one pass from the log to the todo, and the four commands."""

import json
import subprocess
from datetime import datetime

import pytest

from lean_herdr.board import board as module
from lean_herdr.board import memory, vaultfs
from lean_herdr.board.board import run_board
from lean_herdr.board.choosing import SPECS_TIMEOUT_S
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
from lean_herdr.board.overview import AGENTS_TIMEOUT_S
from lean_herdr.board.runs import RUNS_TIMEOUT_S
from lean_herdr.board.texts import texts
from lean_herdr.board.todo import Todo
from lean_herdr.orders.orderlog import state_dir
from tests.doubles import which_stub, write_vault
from tests.gitrepo import GitRepo
from tests.test_plancmd import CLEAN, PLAN_FILE, Repo, order

SPEC = "docs/specs/shop-design.md"
AGENT_NAMES = ("LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE")
WORDS = texts()
#: How a refusal names the open b-1.
B_1 = f"b-1 ({title(OPEN)})"
DONE_WHEN, GONE = WORDS["todo"]["done_when"], WORDS["todo"]["dropped"]
TODO = f"""\
## B Surface

- [ ] Build it  [id:: b-1]
\t- {DONE_WHEN} it runs
\t- mine
- [ ] After it  [id:: b-2]  [dependsOn:: b-1]

## Decisions

- [ ] Hooks  [id:: ent-4]
"""
TABLE = """\
[board.repo]
todo = "Lean/Todo.md"
archive = "Lean/Archive.md"
solo = "Lean/Solo.md"
"""


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A repository with a board in a vault under tmp_path, and a herdr that is silent."""
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    # A worker's pane sets them, and only the human releases a card.
    for name in AGENT_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("shutil.which", which_stub(False))
    lean = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
    lean.mkdir()
    (lean / "Todo.md").write_text(TODO, encoding="utf-8")
    (lean / "Archive.md").write_text("- [x] secret  [id:: b-7]\n", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(module, "canonical_root", lambda: repo)
    return repo


@pytest.fixture
def todo(tmp_path):
    return tmp_path / "vault" / "Lean" / "Todo.md"


@pytest.fixture
def say(root, capsys):
    """One command, its one JSON line."""

    def run(*argv):
        assert module.main(list(argv)) == 0
        out = capsys.readouterr().out
        assert out.count("\n") == 1, out
        return json.loads(out)

    return run


def waits_for(blocker):
    """The note behind the title of a card with this one dependency."""
    return WORDS["waits"]["note"].format(blockers=blocker, settled=0, total=1)


def git(tasks="[b-1, b-9]", **files):
    text = f"---\ntasks: {tasks}\n---\n"
    plan = {f"plan/shop:{PLAN_FILE}": "clean", f"main:{SPEC}": text}
    return Repo({**plan, **files}, {"clean": CLEAN})


def cards(path):
    return Todo(path.read_text(encoding="utf-8")).cards


def test_a_pass_moves_the_card_of_a_run_and_answers_what_it_did(root, todo):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    answer = run_board(root=root, runner=git())
    assert answer == {
        "ok": True,
        "moved": [{"id": "b-1", "from": title(OPEN), "to": title(WORKING)}],
    }
    line = WORDS["line"]["run"].format(run="shop", phase=WORDS["phase"]["plan"])
    expected = TODO.replace("- [ ] Build it  [id", f"- [/] Build it {'#lh'}  [id")
    expected = expected.replace(f"\t- {DONE_WHEN}", f"\t- {line}\n\t- {DONE_WHEN}")
    expected = expected.replace("Hooks  [", "Hooks #lh  [")
    blocker = WORDS["waits"]["blocker"].format(id="b-1", column=title(WORKING))
    waits = WORDS["waits"]["note"].format(blockers=blocker, settled=0, total=1)
    expected = expected.replace("After it  [", f"After it {waits} #lh  [")
    assert todo.read_text(encoding="utf-8") == expected
    before = todo.stat().st_mtime_ns
    again = run_board(root=root, runner=git())
    assert again is not None and again["moved"] == []
    assert todo.stat().st_mtime_ns == before, "nothing new, nothing written"


def test_a_board_with_a_tag_of_its_own_sets_it_everywhere(monkeypatch, tmp_path, root, todo, say):
    archive, solo = todo.with_name("Archive.md"), todo.with_name("Solo.md")
    archive.write_text("- [x] secret #lh  [id:: b-7]\n", encoding="utf-8")
    order(state_dir(root), "o-1", None, plan=None)
    say("sync")
    before = todo.read_text(encoding="utf-8")
    assert before.count("#lh  [") == 3 and " #lh  [id:: o-1]" in solo.read_text(encoding="utf-8")
    write_vault(monkeypatch, tmp_path, f'{TABLE}tag = "#lh/repo"\n')
    assert say("sync")["moved"] == []
    text = todo.read_text(encoding="utf-8")
    assert text == before.replace("#lh  [", "#lh/repo  [")
    assert " #lh/repo  [id:: o-1]" in solo.read_text(encoding="utf-8")
    written = todo.stat().st_mtime_ns
    say("sync")
    assert todo.stat().st_mtime_ns == written, "a second pass writes nothing"
    assert archive.read_text(encoding="utf-8") == "- [x] secret #lh  [id:: b-7]\n"
    added = say("add", "--section", "B Surface", "--title", "New", "--done-when", "it runs")
    assert f"- [ ] New #lh/repo  [id:: {added['id']}]\n" in todo.read_text(encoding="utf-8")
    assert say("show", added["id"])["title"] == "New"


def test_only_an_answer_about_the_run_says_what_its_spec_lacks(root):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    merged = {f"main:{PLAN_FILE}": "clean"}
    for files in ({}, merged):
        for only in (None, "", "other"):
            for tasks in ("[b-1, b-9]", "[]"):
                answer = run_board(root=root, only=only, runner=git(tasks, **files))
                assert answer is not None and "warnings" not in answer, (only, tasks)
        answer = run_board(root=root, only="shop", runner=git(**files))
        assert answer is not None and answer["warnings"] == ["unknown_task: shop: b-9"]
        answer = run_board(root=root, only="shop", runner=git(tasks="[]", **files))
        assert answer is not None and len(answer["warnings"]) == 1
        assert answer["warnings"][0].startswith("no_tasks: shop: ")


def test_a_run_that_cannot_be_read_is_told_by_a_pass_over_all(root):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    broken = git(**{f"plan/shop:{PLAN_FILE}": "x"})
    for only, count in ((None, 1), ("shop", 1), ("other", 0)):
        answer = run_board(root=root, only=only, runner=broken)
        assert answer is not None
        told = [w for w in answer.get("warnings", []) if w.startswith("run_unknown: shop: ")]
        assert len(told) == count, only


def test_a_pass_that_runs_out_of_time_moves_nothing(root, todo):
    """The spec could not be read, so the run may be about any card."""
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    assert run_board(root=root, runner=git()) is not None
    text = todo.read_text(encoding="utf-8")
    assert cards(todo)["b-1"].mark == WORKING

    def hangs(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    act = module.move_card("b-1", "open", "x")
    answer = run_board(act, root=root, runner=hangs)
    assert answer is not None and answer["error"] == "run_unknown: b-1"
    late = "run_unknown: shop: git and lean-md took longer than 4 s"
    assert (answer["moved"], answer["warnings"]) == ([], [late])
    assert todo.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("only", [None, "", "shop"])
def test_a_damaged_order_is_told_and_hides_no_other(root, todo, only):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    order(state_dir(root), "o-2", "plan", plan="other")
    (event,) = (state_dir(root) / "o-2" / "events").glob("*.json")
    event.write_bytes(event.read_bytes() + b" ")
    answer = run_board(root=root, only=only, runner=git("[b-1]"))
    assert answer is not None and answer["warnings"] == ["order_damaged: o-2"]
    assert cards(todo)["b-1"].mark == WORKING


def test_an_order_without_an_event_yet_is_not_damaged(root, todo):
    """Its directory comes before its first event; a pass in between must not warn."""
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    (state_dir(root) / "o-2" / "events").mkdir(parents=True)
    answer = run_board(root=root, runner=git("[b-1]"))
    assert answer is not None and answer["ok"] is True and "warnings" not in answer


def test_two_failures_at_once_are_both_told(todo, say):
    todo.unlink()
    (todo.parent / "Solo.md").mkdir()
    error = say("sync")["error"]
    assert error.startswith("todo_missing: ") and "; solo_failed: " in error


def test_the_lock_waits_longer_than_its_holder_may():
    # `board take` is the longest holder: herdr's list of agents, the runs, then the specs.
    held = (AGENTS_TIMEOUT_S, RUNS_TIMEOUT_S, SPECS_TIMEOUT_S)
    assert vaultfs.LOCK_TIMEOUT_S > sum(held)


def test_a_card_goes_all_the_way_with_real_git(root, todo):
    """Open, working, prepush, acceptance, done: only lean-md and herdr are replaced."""
    repo, log = GitRepo(root), state_dir(root)
    head = repo.git("rev-parse", "plan/shop")

    def column():
        answer = run_board(root=root, runner=repo)
        assert answer is not None and answer["ok"] is True and "warnings" not in answer
        return cards(todo)["b-1"].mark

    assert column() == OPEN
    order(log, "o-1", "plan", spec=SPEC, done=head)
    assert column() == WORKING
    passed = "VERDIKT: result\nfine"
    order(log, "o-2", "plan-review", done=head, message=passed)
    for number, task in ((3, "1"), (5, "2")):
        start, head = head, repo.on_branch(f"task-{task}.txt", "built")
        order(log, f"o-{number}", "implement", task=task, start=start, done=head)
        order(log, f"o-{number + 1}", "review", task=task, done=head, message=passed)
    assert column() == WORKING, "the review of the whole branch is missing"
    order(log, "o-7", "review", task="branch", done=head, message=passed)
    assert column() == PREPUSH
    repo.git("merge", "-q", "--ff-only", "plan/shop")
    assert column() == ACCEPTANCE
    # What a push leaves behind on this machine.
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    assert column() == DONE
    names = [title(mark) for mark in (OPEN, WORKING, PREPUSH, ACCEPTANCE, DONE)]
    assert [h["to"] for h in memory.history(log.parent, "b-1")][-4:] == names[1:]


def test_without_a_table_there_is_no_board_and_no_error(monkeypatch, tmp_path, root, todo, say):
    write_vault(monkeypatch, tmp_path, "")
    assert say("sync") == {"ok": True, "moved": []}
    for argv in (("show", "b-1"), ("move", "b-1", "done", "--reason", "x")):
        assert say(*argv)["error"].startswith("no_board: ")
    assert todo.read_text(encoding="utf-8") == TODO
    assert not (tmp_path / "data" / "lean-herdr" / "repo" / memory.MEMORY_FILE).exists()


def test_a_missing_todo_is_an_error_and_is_not_created(todo, say):
    todo.unlink()
    assert say("sync")["error"].startswith("todo_missing: ")
    assert not todo.exists()


def test_add_move_and_show(todo, say):
    added = say("add", "--section", "B Surface", "--title", "New", "--done-when", "it `runs`")
    assert (added["ok"], added["id"], added["column"]) == (True, "b-8", title(OPEN))
    assert "secret" not in json.dumps(added)
    new = f"- [ ] New #lh  [id:: b-8]\n\t- {DONE_WHEN} it `runs`\n"
    assert new in todo.read_text(encoding="utf-8")
    moved = say("move", "b-8", title(DONE), "--reason", "tried by hand")
    assert moved["ok"] is True and moved["column"] == title(DONE)
    today = datetime.now().astimezone().date().isoformat()
    assert f"[id:: b-8]  [completion:: {today}]\n" in todo.read_text(encoding="utf-8")
    shown = say("show", "b-8")
    assert (shown["title"], shown["column"], shown["run"]) == ("New", title(DONE), None)
    command = WORDS["trigger"]["command"]
    assert [(h["from"], h["to"], h["trigger"], h["reason"]) for h in shown["history"]] == [
        (None, title(OPEN), command, WORDS["reason"]["added"]),
        (title(OPEN), title(DONE), command, "tried by hand"),
    ]
    assert say("sync")["moved"] == [], "our own move is no move by hand"
    assert say("move", "b-8", "open", "--reason", "not yet")["ok"] is True
    assert new in todo.read_text(encoding="utf-8"), "the date goes with the column"


def test_a_refused_move_names_what_is_missing_and_moves_nothing(todo, say):
    before = say("sync") and todo.read_text(encoding="utf-8")
    lack = WORDS["missing"]
    for argv, error in (
        (("b-2", "ready"), f"not_yet: {lack['done_when']}"),
        (("b-1", "acceptance"), f"not_yet: {lack['run']}"),
        (("ent-4", "done"), "decision: ent-4 is the human's to move"),
        (("b-9", "done"), "unknown_task: b-9"),
    ):
        answer = say("move", *argv, "--reason", "x")
        assert (answer["ok"], answer["error"]) == (False, error)
    assert say("move", "b-1", "nowhere", "--reason", "x")["error"].startswith("unknown_column: ")
    assert todo.read_text(encoding="utf-8") == before


def test_dropping_a_task_writes_the_reason_below_it(todo, say):
    assert say("move", "b-1", "dropped", "--reason", "too\nlate [[x]]")["ok"] is True
    text = todo.read_text(encoding="utf-8")
    assert f"\t- mine\n\t- {GONE} too late ((x))\n- [ ] After it" in text
    assert say("sync")["moved"] == [] and cards(todo)["b-1"].mark == DROPPED


def test_a_command_takes_the_send_back_line_away(root, todo, say):
    say("sync")
    text = todo.read_text(encoding="utf-8")
    todo.write_text(text.replace("- [ ] Build", f"- [{PREPUSH}] Build"), encoding="utf-8")
    assert [m["to"] for m in say("sync")["moved"]] == [title(PREPUSH), title(OPEN)]
    lack = WORDS["missing"]["run"]
    line = WORDS["line"]["back"].format(column=title(OPEN), missing=lack)
    assert line in todo.read_text(encoding="utf-8")
    assert say("move", "b-1", "working", "--reason", "by hand")["ok"] is True
    assert line not in todo.read_text(encoding="utf-8")


def test_a_whole_chain_is_released_at_once_and_says_what_it_waits_for(todo, say):
    done_when = f"\t- {DONE_WHEN} it runs\n"
    last = f"- [>] Last  [id:: b-3]  [dependsOn:: b-2]\n{done_when}"
    todo.write_text(
        f"- [>] First  [id:: b-1]\n{done_when}"
        f"- [ ] Next  [id:: b-2]  [dependsOn:: b-1]\n{done_when}{last}",
        encoding="utf-8",
    )
    say("sync")
    assert say("move", "b-2", "ready", "--reason", "x")["ok"] is True
    assert say("sync")["moved"] == [] and {c.mark for c in cards(todo).values()} == {READY}
    text = todo.read_text(encoding="utf-8")
    for name, other in (("Next", "b-1"), ("Last", "b-2")):
        assert f"- [>] {name} {waits_for(f'{other} ({title(READY)})')} #lh" in text


@pytest.mark.parametrize("name", AGENT_NAMES)
def test_only_the_human_releases_a_card(monkeypatch, todo, say, name):
    say("sync")
    monkeypatch.setenv(name, "orchestrator")
    before = todo.read_text(encoding="utf-8")
    for column in ("ready", title(READY)):
        refused = say("move", "b-1", column, "--reason", "x")
        assert (refused["ok"], refused["error"].partition(":")[0]) == (False, "human_only")
    assert todo.read_text(encoding="utf-8") == before
    assert say("move", "b-1", "working", "--reason", "x")["ok"] is True, "the rest stays allowed"
    monkeypatch.delenv(name)
    assert say("move", "b-1", "ready", "--reason", "x")["ok"] is True


def test_a_card_that_went_to_the_archive_meanwhile_holds_nobody_back(
    monkeypatch, tmp_path, root, todo
):
    """The other notes are read before the runs, and those take seconds."""
    done_when = f"\t- {WORDS['todo']['done_when']} it runs\n"
    gone, waits = "- [x] First  [id:: b-1]\n", f"  [id:: b-2]  [dependsOn:: b-1]\n{done_when}"
    todo.write_text(f"{gone}- [ ] Next{waits}", encoding="utf-8")
    run_board(root=root)
    real = module.read_runs

    def slow(*args, **kwargs):
        todo.write_text(f"- [>] Next{waits}", encoding="utf-8")
        (tmp_path / "vault/Lean/Archive.md").write_text(gone, encoding="utf-8")
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "read_runs", slow)
    answer = run_board(root=root)
    assert answer is not None and answer["moved"] == [
        {"id": "b-2", "from": title(OPEN), "to": title(READY)}
    ]
    assert WORDS["waits"]["missing"] not in todo.read_text(encoding="utf-8")


def test_show_names_the_run_and_writes_nothing(monkeypatch, root, todo, say):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    runner = git(**{f"main:{PLAN_FILE}": "clean"})
    real = module.read_runs
    monkeypatch.setattr(module, "read_runs", lambda *a, **k: real(*a, **{**k, "runner": runner}))
    shown = say("show", "b-1")
    phase = WORDS["phase"]["merged"]
    assert shown["run"] == {
        "slug": "shop",
        "phase": phase,
        "question": None,
        "trouble": None,
        "target": "main",
    }
    assert todo.read_text(encoding="utf-8") == TODO
    assert say("move", "b-1", title(ACCEPTANCE), "--reason", "merged")["ok"] is True


def test_a_run_that_cannot_be_read_is_not_shown_as_no_run(monkeypatch, root, todo, say):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    broken = git(**{f"plan/shop:{PLAN_FILE}": "x"})
    real = module.read_runs
    monkeypatch.setattr(module, "read_runs", lambda *a, **k: real(*a, **{**k, "runner": broken}))
    unknown = {"ok": False, "error": "run_unknown: b-1"}
    assert say("show", "b-1") == unknown
    moved = say("move", "b-1", "working", "--reason", "x")
    assert (moved["ok"], moved["error"]) == (False, unknown["error"])
    assert say("show", "ent-4")["run"] is None, "another task has none"


def test_a_line_with_two_ids_is_told_and_left_alone(root, todo, say):
    line = "- [ ] Quotes [id:: b-1]  [id:: b-3]\n"
    todo.write_text(TODO + line, encoding="utf-8")
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    told_twice = "ambiguous_id: b-1, b-3 stand on one task line"
    answer = run_board(root=root, only="shop", runner=git("[b-3]"))
    # Either id of that line may be meant, so the clean b-1 is not the only one of its kind.
    double = "duplicate_id: b-1: Lean/Todo"
    assert answer == {"ok": True, "moved": [], "warnings": [double, told_twice]}
    for argv in (("show", "b-3"), ("move", "b-3", "done", "--reason", "x")):
        refused = say(*argv)
        assert (refused["ok"], refused["error"]) == (False, told_twice)
    assert line in todo.read_text(encoding="utf-8")


@pytest.mark.parametrize("tail", ["later", "📅 2027-01-01"])
def test_an_id_with_text_behind_it_is_told_and_left_alone(root, todo, say, tail):
    line = f"- [ ] Build it  [id:: b-1] {tail}\n"
    todo.write_text(TODO.replace("- [ ] Build it  [id:: b-1]\n", line), encoding="utf-8")
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    reason = "id_not_at_end: b-1, line 3"
    answer = run_board(root=root, only="shop", runner=git("[b-1]"))
    assert answer == {"ok": True, "moved": [], "warnings": [reason]}
    assert say("sync")["warnings"] == [reason], "every pass says it, not only the run's"
    for argv in (("show", "b-1"), ("move", "b-1", "done", "--reason", "x")):
        refused = say(*argv)
        assert (refused["ok"], refused["error"]) == (False, reason)
    assert f"- [ ] After it {waits_for(B_1)} #lh  [id:: b-2]" in todo.read_text(encoding="utf-8")
    assert line in todo.read_text(encoding="utf-8")


def test_add_counts_an_id_with_text_behind_it(todo, say):
    todo.write_text(TODO + "- [ ] stray [id:: b-20] later\n", encoding="utf-8")
    assert say("add", "--section", "B Surface", "--title", "t", "--done-when", "d")["id"] == "b-21"


@pytest.mark.parametrize("note", ["Lean/Todo", "Lean/Archive", "Noo/Todo"])
def test_a_clean_task_is_not_unique_beside_a_stray_one(root, todo, other, say, note):
    path = todo.parents[1] / f"{note}.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "- [ ] same [id:: b-1] later\n", encoding="utf-8")
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    double = f"duplicate_id: b-1: {', '.join(dict.fromkeys(['Lean/Todo', note]))}"
    answer = run_board(root=root, runner=git())
    assert answer is not None and answer["moved"] == [] and double in answer["warnings"]
    assert say("move", "b-1", "working", "--reason", "x")["error"] == double
    assert cards(todo)["b-1"].mark == OPEN


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        ((), "usage_error: "),
        (("move", "b-1", "done"), "usage_error: "),
        (("move", "b-1", "done", "--reason", " "), "usage_error: --reason is empty"),
        (("add", "--section", "Z", "--title", "t", "--done-when", "d"), "unknown_section: "),
        (
            ("add", "--section", "B Surface", "--title", "t [id:: b-1]", "--done-when", "d"),
            "usage_error: --title must not carry '::'",
        ),
        (
            ("add", "--section", "B Surface", "--title", "t", "--done-when", "\n"),
            "usage_error: --done-when is empty",
        ),
    ],
)
def test_a_wrong_call_is_one_json_line(say, argv, error):
    answer = say(*argv)
    assert answer["ok"] is False and answer["error"].startswith(error)


OTHER = TABLE.replace("repo", "other").replace("Lean/", "Noo/")
NEW = ("add", "--section", "B Surface", "--title", "t", "--done-when", "d")


@pytest.fixture
def other(monkeypatch, tmp_path, root):
    """A second project's todo in the same vault."""
    write_vault(monkeypatch, tmp_path, TABLE + OTHER)
    folder = tmp_path / "vault" / "Noo"
    folder.mkdir()
    (folder / "Todo.md").write_text("- [ ] theirs  [id:: b-11]\n", encoding="utf-8")
    (folder / "Archive.md").write_text("- [x] secret  [id:: b-12]\n", encoding="utf-8")
    return folder / "Todo.md"


@pytest.mark.parametrize("note", ["Lean/Archive", "Noo/Todo", "Noo/Archive"])
def test_a_note_that_cannot_be_read_warns_a_pass_and_stops_add(tmp_path, todo, other, say, note):
    path = tmp_path / "vault" / f"{note}.md"
    path.unlink()
    problem = f"ids_unreadable: {note}: FileNotFoundError"
    synced = say("sync")
    assert synced["ok"] is True and synced["warnings"] == [problem]
    before = todo.read_text(encoding="utf-8")
    answer = say(*NEW)
    assert (answer["ok"], answer["error"]) == (False, problem)
    assert todo.read_text(encoding="utf-8") == before and not path.exists()


def test_add_counts_every_board_of_the_vault_and_takes_a_prefix(todo, other, say):
    assert say(*NEW)["id"] == "b-13"
    text = todo.read_text(encoding="utf-8")
    todo.write_text(text + "\n## Later\n", encoding="utf-8")
    later = ("add", "--section", "Later", *NEW[3:])
    assert say(*later)["error"].startswith("no_id_prefix: ")
    assert say(*later, "--prefix", "b")["id"] == "b-14"
    assert say(*later)["id"] == "b-15", "now the section tells"
    assert say(*later, "--prefix", "b-1")["error"].startswith("usage_error: --prefix ")


def test_a_doubled_id_is_told_and_moved_by_nobody(root, todo, other, say):
    theirs = other.read_text(encoding="utf-8") + "- [ ] same  [id:: b-1]\n"
    other.write_text(theirs, encoding="utf-8")
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    answer = run_board(root=root, only="other", runner=git())
    double = "duplicate_id: b-1: Lean/Todo, Noo/Todo"
    assert answer == {"ok": True, "moved": [], "warnings": [double]}
    text = WORDS["trouble"]["double"].format(notes="Noo/Todo")
    line = WORDS["line"]["trouble"].format(text=text)
    assert line in todo.read_text(encoding="utf-8") and cards(todo)["b-1"].mark == OPEN
    assert say("move", "b-1", "working", "--reason", "x")["error"] == double
    assert other.read_text(encoding="utf-8") == theirs, "only the own todo is written"
    other.write_text(theirs.replace("b-1]", "b-10]"), encoding="utf-8")
    answer = run_board(root=root, only="other", runner=git())
    assert answer is not None and [m["to"] for m in answer["moved"]] == [title(WORKING)]
    assert line not in todo.read_text(encoding="utf-8")


def test_two_projects_wait_for_the_same_lock(monkeypatch, root, other):
    second = root.with_name("other")
    second.mkdir()
    seen, real = [], module.vault_lock
    monkeypatch.setattr(module, "vault_lock", lambda path: (seen.append(path), real(path))[1])
    for repo in (root, second):
        run_board(root=repo, runner=git())
    assert len(seen) == 2 and seen[0] == seen[1]


def test_what_the_human_types_meanwhile_survives(monkeypatch, root, todo):
    """The note changes between reading and writing: the pass starts over on the new text."""
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    real, typed = module.settle, []

    def settle(*args, **kwargs):
        if not typed:
            typed.append(todo.write_text(TODO.replace("mine", "mine, longer"), encoding="utf-8"))
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "settle", settle)
    answer = run_board(root=root, runner=git())
    assert answer is not None and len(answer["moved"]) == 1
    assert "\t- mine, longer\n" in todo.read_text(encoding="utf-8")
    assert len(memory.history(state_dir(root).parent, "b-1")) == 1
