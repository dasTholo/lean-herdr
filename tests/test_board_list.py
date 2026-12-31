"""`lean-herdr board list`: the tasks, their chains and warnings, and that it only reads."""

import json
import subprocess
from itertools import pairwise

import pytest

from lean_herdr.board import board as module
from lean_herdr.board.columns import ACCEPTANCE, COLUMNS, DONE, DROPPED, OPEN, WORKING, title
from lean_herdr.board.listing import list_tasks
from lean_herdr.board.texts import texts
from lean_herdr.orders.orderlog import state_dir
from tests.doubles import which_stub, write_vault
from tests.test_board import OTHER, SPEC, TABLE, git
from tests.test_plancmd import PLAN_FILE, order

TODO = """\
- [ ] Above  [id:: z-1]

## A Runtime

- [ ] one `#lh` #lh  [id:: a-1]
- [ ] two #lh  [id:: a-2]  [dependsOn:: a-1, a-9]
- [x] three #lh  [id:: a-3]  [dependsOn:: a-1]
\t- [ ] below  [id:: a-30]  [dependsOn:: a-1]

### Deeper

- [/] four #lh  [id:: a-4]  [dependsOn:: b-2, a-30, a-2, a-3]

## B Surface

- [-] five #lh  [id:: b-1]
- [ ] six #lh  [id:: b-2]  [dependsOn:: b-1]
- [ ] Hooks #lh  [id:: ent-4]  [dependsOn:: a-4]
"""
ARCHIVE = """\
# Private words

- [x] Old #lh  [id:: a-9]  [completion:: 2026-12-01]
\t- private words
- [x] Older  [id:: a-8]  [completion:: private words]
- [-] private words without an id
"""


@pytest.fixture
def lean(tmp_path, monkeypatch):
    """The board's folder in a vault under tmp_path, of the repository `tmp_path / "repo"`."""
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", which_stub(False))
    folder = write_vault(monkeypatch, tmp_path, TABLE).parents[2] / "Lean"
    folder.mkdir()
    (folder / "Todo.md").write_text(TODO, encoding="utf-8")
    (folder / "Archive.md").write_text(ARCHIVE, encoding="utf-8")
    (tmp_path / "repo").mkdir()
    monkeypatch.setattr(module, "canonical_root", lambda: tmp_path / "repo")
    return folder


@pytest.fixture
def root(lean, tmp_path):
    return tmp_path / "repo"


@pytest.fixture
def say(lean, capsys):
    def run(*argv):
        assert module.main(["list", *argv]) == 0
        out = capsys.readouterr().out
        assert out.count("\n") == 1, out
        return json.loads(out)

    return run


def write(lean, *lines):
    """A todo of these tasks: `a-1` alone, or `a-1 a-2` for one that depends on a-2."""
    rows = [line.split() for line in lines]
    text = [f"- [ ] t  [id:: {i}]  [dependsOn:: {', '.join(deps)}]\n" for i, *deps in rows]
    (lean / "Todo.md").write_text("".join(text), encoding="utf-8")


def chains(answer):
    return {t["id"]: (t["waits_for"], t["waits_for_all"], t["blocks_all"]) for t in answer["tasks"]}


def test_every_card_stands_there_with_its_section_and_its_chains(say):
    answer = say()
    assert list(answer) == ["ok", "counts", "tasks"], "no warning, and not a word on the archive"
    rows = [(t["id"], t["title"], t["column"], t["section"], t["run"]) for t in answer["tasks"]]
    assert rows == [
        ("z-1", "Above", title(OPEN), None, None),
        ("a-1", "one `#lh`", title(OPEN), "A Runtime", None),
        ("a-2", "two", title(OPEN), "A Runtime", None),
        ("a-3", "three", title(DONE), "A Runtime", None),
        ("a-4", "four", title(WORKING), "Deeper", None),
        ("b-1", "five", title(DROPPED), "B Surface", None),
        ("b-2", "six", title(OPEN), "B Surface", None),
        ("ent-4", "Hooks", title(OPEN), "B Surface", None),
    ]
    # a-3 is done and a-9 in the archive: settled. The subtask a-30 ends its chain, and the
    # dropped b-1 still holds up b-2.
    assert chains(answer) == {
        "z-1": ([], [], []),
        "a-1": ([], [], ["a-2", "a-4", "ent-4"]),
        "a-2": (["a-1"], ["a-1"], ["a-4", "ent-4"]),
        "a-3": ([], [], []),
        "a-4": (["a-2", "a-30", "b-2"], ["a-2", "a-1", "a-30", "b-2", "b-1"], ["ent-4"]),
        "b-1": ([], [], ["b-2", "a-4", "ent-4"]),
        "b-2": (["b-1"], ["b-1"], ["a-4", "ent-4"]),
        "ent-4": (["a-4"], ["a-4", "a-2", "a-1", "a-30", "b-2", "b-1"], []),
    }


def test_the_counts_name_every_column_and_are_of_the_whole_todo(say):
    counts = dict.fromkeys(map(title, COLUMNS.values()), 0)
    counts |= {title(OPEN): 5, title(WORKING): 1, title(DONE): 1, title(DROPPED): 1}
    whole = say()
    assert whole["counts"] == counts and list(whole["counts"]) == list(counts)
    one = say("--column", "working")
    assert one["counts"] == counts and chains(one) == {"a-4": chains(whole)["a-4"]}


@pytest.mark.parametrize(
    ("argv", "ids"),
    [
        (("--column", "done"), ["a-3"]),
        (("--column", title(DROPPED)), ["b-1"]),
        (("--column", "ready"), []),
        (("--section", " a runtime"), ["a-1", "a-2", "a-3", "a-4"]),
        (("--section", "Deeper"), ["a-4"]),
        (("--section", "B Surface", "--column", "open"), ["b-2", "ent-4"]),
    ],
)
def test_the_filters_choose_the_entries(say, argv, ids):
    assert [task["id"] for task in say(*argv)["tasks"]] == ids


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (("--column", "nowhere"), "unknown_column: 'nowhere' is none of "),
        (("--column", ""), "unknown_column: "),
        (("--section", "Z"), "unknown_section: 'Z' "),
        (("--archive", "--column", "done"), "usage_error: --archive "),
        (("--archive", "--section", ""), "usage_error: --archive "),
    ],
)
def test_a_wrong_filter_is_named(say, argv, error):
    answer = say(*argv)
    assert answer["ok"] is False and answer["error"].startswith(error)


@pytest.mark.parametrize(
    ("lines", "cycles"),
    [
        (("b-1 b-2", "b-2 b-1"), ["b-1 -> b-2 -> b-1"]),
        (("b-1 b-1",), ["b-1 -> b-1"]),
        (("b-3 b-1", "b-1 b-2", "b-2 b-1"), ["b-1 -> b-2 -> b-1"]),
        (("b-1 b-2 b-3", "b-2 b-3", "b-3 b-1"), ["b-1 -> b-3 -> b-1"]),
        (("b-1 b-2", "b-2 b-3", "b-3 b-1 b-2"), ["b-2 -> b-3 -> b-2"]),
        (
            ("b-1 b-2 b-3", "b-2 b-1", "b-3 b-4", "b-4 b-3"),
            ["b-1 -> b-2 -> b-1", "b-3 -> b-4 -> b-3"],
        ),
        (("b-1 b-2 b-3", "b-2 b-4", "b-3 b-4", "b-4"), []),
    ],
)
def test_each_group_of_tasks_in_a_cycle_is_told_once(lean, say, lines, cycles):
    write(lean, *lines)
    answer = say()
    assert answer.get("warnings", []) == [f"dependency_cycle: {cycle}" for cycle in cycles]
    for task_id, lists in chains(answer).items():
        for ids in lists:
            assert task_id not in ids and len(ids) == len(set(ids))


def test_many_tasks_that_all_wait_for_each_other_are_one_warning(lean, say):
    names = [f"b-{n}" for n in range(30)]
    write(lean, *(" ".join([name, *(n for n in names if n != name)]) for name in names))
    assert say()["warnings"] == ["dependency_cycle: b-0 -> b-1 -> b-0"]


def test_many_ways_that_lead_back_through_one_task_come_to_an_end(lean, say):
    """Trying every way from e-1 would take about 30! steps: each one back leads through x-1."""
    names = [f"b-{n}" for n in range(30)]
    rows = (" ".join([name, "x-1", *(n for n in names if n != name)]) for name in names)
    write(lean, "e-1 x-1", " ".join(["x-1", "e-1", *names]), *rows)
    assert say()["warnings"] == ["dependency_cycle: e-1 -> x-1 -> e-1"]


def test_a_long_chain_and_a_long_cycle_come_to_an_end(lean, say):
    """Longer than Python's limit for recursion."""
    names = [f"b-{n}" for n in range(1100)]
    links = [f"{name} {after}" for name, after in pairwise(names)]
    write(lean, *links, names[-1])
    answer = say()
    assert "warnings" not in answer
    assert chains(answer)["b-0"] == (["b-1"], names[1:], [])
    write(lean, *links, f"{names[-1]} b-0")
    assert say()["warnings"] == [f"dependency_cycle: {' -> '.join([*names, 'b-0'])}"]


def test_a_done_task_breaks_the_cycle(lean, say):
    write(lean, "b-1 b-2", "b-2 b-1")
    text = (lean / "Todo.md").read_text(encoding="utf-8")
    (lean / "Todo.md").write_text(text.replace("[ ]", "[x]", 1), encoding="utf-8")
    answer = say()
    assert "warnings" not in answer
    assert chains(answer) == {"b-1": ([], [], []), "b-2": ([], [], [])}


def test_a_dependency_no_note_knows_is_told(monkeypatch, tmp_path, lean, say):
    write_vault(monkeypatch, tmp_path, TABLE + OTHER)
    noo = lean.with_name("Noo")
    noo.mkdir()
    (noo / "Todo.md").write_text("- [ ] theirs  [id:: n-1]\n", encoding="utf-8")
    (noo / "Archive.md").write_text("- [x] theirs  [id:: n-2]\n", encoding="utf-8")
    write(lean, "b-1 x-9 n-1 n-2 a-9 b-2", "b-2")
    answer = say()
    assert answer["warnings"] == ["unknown_dependency: b-1 -> x-9"]
    assert chains(answer)["b-1"][0] == ["b-2", "x-9", "n-1"], "n-1 is open, no note has x-9"
    (noo / "Archive.md").unlink()
    assert say()["warnings"] == ["ids_unreadable: Noo/Archive: FileNotFoundError"]


def test_the_warnings_are_those_of_a_pass_and_a_cycle_comes_first(lean, say):
    write(lean, "b-1 b-2", "b-2 b-1 x-9", "b-3", "b-3")
    with (lean / "Todo.md").open("a", encoding="utf-8") as note:
        note.write("- [ ] stray [id:: b-4] later\n- [ ] both  [id:: b-5]  [id:: b-6]\n")
    assert say()["warnings"] == [
        "dependency_cycle: b-1 -> b-2 -> b-1",
        "duplicate_id: b-3: Lean/Todo",
        "ambiguous_id: b-5, b-6 stand on one task line",
        "id_not_at_end: b-4, line 5",
        "unknown_dependency: b-2 -> x-9",
    ]


def test_the_archive_gives_id_title_and_date_and_nothing_else(lean, say):
    assert "archived" not in say() and "Old" not in json.dumps(say())
    answer = say("--archive")
    assert answer["archived"] == [
        {"id": "a-9", "title": "Old", "done": "2026-12-01"},
        {"id": "a-8", "title": "Older", "done": None},
    ]
    assert len(answer["tasks"]) == 8 and "rivate" not in json.dumps(answer)


@pytest.mark.parametrize(("note", "argv"), [("Todo", ()), ("Archive", ("--archive",))])
def test_a_note_that_cannot_be_read_gives_nothing_away(lean, say, note, argv):
    (lean / f"{note}.md").write_bytes(b"- [x] secret \xff  [id:: a-9]\n")
    assert say(*argv) == {"ok": False, "error": f"{note.lower()}_unreadable: UnicodeDecodeError"}


def test_without_a_table_there_is_no_board(monkeypatch, tmp_path, say):
    write_vault(monkeypatch, tmp_path, "")
    assert say()["error"].startswith("no_board: ")


def test_the_run_stands_beside_its_task(root):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    merged = git("[a-1]", **{f"main:{PLAN_FILE}": "clean"})
    runs = {task["id"]: task["run"] for task in list_tasks(root=root, runner=merged)["tasks"]}
    phase = texts()["phase"]["merged"]
    assert runs.pop("a-1") == {
        "slug": "shop",
        "phase": phase,
        "question": None,
        "trouble": None,
        "target": "main",
    }
    assert set(runs.values()) == {None}
    assert title(ACCEPTANCE) not in {t["column"] for t in list_tasks(root=root)["tasks"]}


def test_git_that_hangs_leaves_every_run_unknown(root):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    waited = []

    def hangs(cmd, **kwargs):
        waited.append(kwargs["timeout"])
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    answer = list_tasks(root=root, runner=hangs)
    assert answer["ok"] is True and max(waited) <= 4
    assert answer["warnings"] == ["run_unknown: shop: git and lean-md took longer than 4 s"]
    assert all(t["run_unknown"] is True and "run" not in t for t in answer["tasks"])


def test_it_only_reads(tmp_path, lean, root, say):
    order(state_dir(root), "o-1", "plan", spec=SPEC)
    files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert say()["ok"] is True and say("--archive")["ok"] is True
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == files
