"""Type, priority and areas of a card: how they are read, told, asked for and written, and which card
comes next."""

import json

import pytest

from lean_herdr.board import board as module
from lean_herdr.board.config import TYPES, board_paths
from lean_herdr.board.ranking import NORMAL, Traits, read_traits
from lean_herdr.board.todo import Todo
from lean_herdr.settings import SettingsError
from tests.doubles import write_vault
from tests.test_board_config import TABLE
from tests.test_board_list import lean, say  # noqa: F401 -- fixtures


def read(monkeypatch, tmp_path, line, table=TABLE):
    """The traits and the warnings of one card."""
    write_vault(monkeypatch, tmp_path, table)
    paths = board_paths("repo")
    assert paths is not None
    found, warnings = read_traits(Todo(f"- [ ] {line}\n", paths.read_tags), paths)
    return found["c-6"], warnings


@pytest.mark.parametrize(
    ("line", "traits"),
    [
        ("t  [id:: c-6]", Traits(None, NORMAL, ())),
        ("t #typ/bug #lh  [id:: c-6]  [priority:: high]", Traits("bug", "high", ())),
        ("t [id:: c-6] [priority:: lowest] #typ/docs", Traits("docs", "lowest", ())),
        ("#teil/b t #teil/a/x #teil/b  [id:: c-6]", Traits(None, NORMAL, ("b", "a/x"))),
        ("see `#typ/bug #teil/a` x#typ/bug #typo/bug #typ  [id:: c-6]", Traits(None, NORMAL, ())),
        ("on `[priority:: high]` and [priority:: low] too  [id:: c-6]", Traits(None, NORMAL, ())),
        ("t #Typ/Bug #TEIL/Ui #teil/ui  [id:: c-6]", Traits("bug", NORMAL, ("ui",))),
        ("t #Typ/Bug #typ/bug  [id:: c-6]", Traits("bug", NORMAL, ())),
        ("t #teil/Größe #teil/größe  [id:: c-6]", Traits(None, NORMAL, ("größe",))),
    ],
)
def test_a_card_names_its_traits_on_its_own_line(monkeypatch, tmp_path, line, traits):
    assert read(monkeypatch, tmp_path, line) == (traits, [])


@pytest.mark.parametrize(
    ("line", "warning"),
    [
        ("t #typ/foo  [id:: c-6]", "unknown_type: c-6: #typ/foo"),
        ("t #Typ/Foo  [id:: c-6]", "unknown_type: c-6: #typ/Foo"),
        ("t #typ/bug #typ/docs  [id:: c-6]", "ambiguous_type: c-6: bug, docs"),
        ("t  [id:: c-6]  [priority:: urgent]", "unknown_priority: c-6: urgent"),
        ("t  [id:: c-6]  [priority:: normal]", "unknown_priority: c-6: normal"),
        (
            "t  [priority:: low]  [id:: c-6]  [priority:: high]",
            "ambiguous_priority: c-6: low, high",
        ),
    ],
)
def test_what_cannot_be_told_is_a_warning_and_counts_for_nothing(
    monkeypatch, tmp_path, line, warning
):
    assert read(monkeypatch, tmp_path, line) == (Traits(None, NORMAL, ()), [warning])


def test_the_table_names_the_tags_and_the_types(monkeypatch, tmp_path):
    table = f'{TABLE}type_tag = "#is"\ntypes = ["Idea"]\narea_tag = "#in/part"\n'
    line = "t #is/idea #in/part/ui #typ/bug  [id:: c-6]"
    assert read(monkeypatch, tmp_path, line, table) == (Traits("Idea", NORMAL, ("ui",)), [])
    paths = board_paths("repo")
    assert paths is not None and paths.types == ("Idea",) != TYPES


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("types = []", "types: []"),
        ('types = ["bug", "bug"]', "types: ['bug', 'bug']"),
        ('types = ["bug", "Bug"]', "types: ['bug', 'Bug']"),
        ('types = ["bug", 1]', "types: ['bug', 1]"),
        ('types = ["a/b"]', "types: ['a/b']"),
        ('types = "bug"', "types: 'bug'"),
        ('type_tag = "typ"', "type_tag: 'typ' is no tag"),
        ("area_tag = 5", "area_tag: 5 is no tag"),
        ('area_tag = "#lh/x"', "area_tag: '#lh/x' is no tag, or one of #lh"),
        ('type_tag = "#teil"', "area_tag: '#teil' and type_tag '#teil' overlap"),
        ('area_tag = "#Typ/part"', "area_tag: '#Typ/part' and type_tag '#typ' overlap"),
        ('type_tag = "#branch/is"', "type_tag: '#branch/is' and branch_tag '#branch' overlap"),
    ],
)
def test_a_wrong_key_is_an_error_of_the_settings(monkeypatch, tmp_path, text, named):
    write_vault(monkeypatch, tmp_path, f"{TABLE}{text}\n")
    with pytest.raises(SettingsError) as caught:
        board_paths("repo")
    assert f"board.repo.{named}" in str(caught.value)


def test_no_answer_carries_a_tag_that_is_read_in_a_title(lean, say):  # noqa: F811
    line = "Fix #typ/foo `#typ/bug` now #teil/ui #own #branch/dev #lh  [id:: a-1]"
    (lean / "Todo.md").write_text(f"- [ ] {line}\n", encoding="utf-8")
    (lean / "Archive.md").write_text("- [x] Old #typ/bug #lh  [id:: a-9]\n", encoding="utf-8")
    answer = say("--archive")
    assert answer["tasks"][0]["title"] == "Fix `#typ/bug` now #own"
    assert answer["archived"][0]["title"] == "Old"
    assert answer["warnings"] == ["unknown_type: a-1: #typ/foo"]


def test_show_leaves_the_tags_out_whatever_their_case(lean, capsys):  # noqa: F811
    line = "- [ ] Fix #Typ/Bug now #teil/ui #own #Branch/dev #lh  [id:: a-1]\n"
    (lean / "Todo.md").write_text(line, encoding="utf-8")
    assert module.main(["show", "a-1"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Fix now #own"
    assert (lean / "Todo.md").read_text(encoding="utf-8") == line


RANKED = """\
- [ ] plain  [id:: a-1]
- [ ] holds up #typ/docs  [id:: a-2]  [priority:: low]
- [ ] in between  [id:: a-3]  [dependsOn:: a-2]
- [ ] urgent #typ/bug  [id:: a-4]  [priority:: highest]  [dependsOn:: a-3]
- [-] dropped  [id:: a-5]  [priority:: highest]  [dependsOn:: a-1]
- [x] done  [id:: a-6]  [priority:: highest]  [dependsOn:: a-1]
- [ ] a bug #typ/bug #teil/ui  [id:: a-7]
- [ ] a feature #typ/feature  [id:: a-8]
- [ ] holds up one  [id:: a-9]
- [ ] waits #typ/research  [id:: a-10]  [priority:: lowest]  [dependsOn:: a-9]
- [ ] behind the dropped one  [id:: b-1]  [priority:: high]  [dependsOn:: b-2]
- [-] dropped too  [id:: b-2]  [dependsOn:: b-3]
- [ ] last  [id:: b-3]  [priority:: lowest]
"""


@pytest.fixture
def ranked(lean):  # noqa: F811
    (lean / "Todo.md").write_text(RANKED, encoding="utf-8")
    (lean / "Archive.md").write_text("", encoding="utf-8")


def ids(answer):
    return [task["id"] for task in answer["tasks"]]


def test_a_priority_reaches_everything_the_card_waits_for(ranked, say):  # noqa: F811
    tasks = {task["id"]: task for task in say()["tasks"]}
    assert {i: task["priority_effective"] for i, task in tasks.items()} == {
        "a-1": "normal",
        "a-2": "highest",
        "a-3": "highest",
        "a-4": "highest",
        "a-5": "highest",
        "a-6": "highest",
        "a-7": "normal",
        "a-8": "normal",
        "a-9": "normal",
        "a-10": "lowest",
        "b-1": "high",
        "b-2": "high",
        "b-3": "high",
    }
    said = [tasks["a-2"][key] for key in ("type", "priority", "areas")]
    assert said == ["docs", "low", []] and tasks["a-7"]["areas"] == ["ui"]


def test_ranked_sorts_by_priority_type_what_waits_and_the_todo(ranked, lean, say):  # noqa: F811
    assert ids(say()) == [f"a-{n}" for n in range(1, 11)] + ["b-1", "b-2", "b-3"]
    # The types of the first rank: bug, docs, then none -- there a-3 holds up one card.
    first = ["a-4", "a-2", "a-3", "a-5", "a-6"]
    # b-3 and b-2 both hold up b-1 alone: the dropped b-2 does not count for b-3.
    second = ["b-2", "b-3", "b-1"]
    # a-1 holds up a dropped card and a done one, so it stands behind a-9.
    third = ["a-7", "a-8", "a-9", "a-1"]
    assert ids(say("--ranked")) == [*first, *second, *third, "a-10"]
    assert (lean / "Todo.md").read_text(encoding="utf-8") == RANKED


def test_a_circle_hands_its_highest_priority_round_and_ends(lean, say):  # noqa: F811
    lines = (
        "- [ ] one  [id:: c-1]  [dependsOn:: c-2]  [priority:: high]\n"
        "- [ ] two  [id:: c-2]  [dependsOn:: c-1]\n"
    )
    (lean / "Todo.md").write_text(lines, encoding="utf-8")
    assert [task["priority_effective"] for task in say("--ranked")["tasks"]] == ["high", "high"]


@pytest.mark.parametrize(
    ("argv", "found"),
    [
        (("--type", "bug"), ["a-4", "a-7"]),
        (("--type", "BUG"), ["a-4", "a-7"]),
        (("--priority", "normal"), ["a-1", "a-3", "a-7", "a-8", "a-9", "b-2"]),
        (("--priority", "highest", "--column", "open", "--type", "bug"), ["a-4"]),
        (("--priority", "low", "--ranked"), ["a-2"]),
    ],
)
def test_the_filters_ask_for_the_cards_own_values(ranked, say, argv, found):  # noqa: F811
    answer, whole = say(*argv), say()
    assert ids(answer) == found and answer["counts"] == whole["counts"]
    rows = {task["id"]: task for task in whole["tasks"]}
    assert all(task == rows[task["id"]] for task in answer["tasks"]), "ranked over the whole todo"


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (("--type", "foo"), f"unknown_type: 'foo' is none of {', '.join(TYPES)}"),
        (
            ("--priority", "urgent"),
            "unknown_priority: 'urgent' is none of highest, high, medium, normal, low, lowest",
        ),
        *(
            (("--archive", *option), "usage_error: --archive takes no other option")
            for option in (("--ranked",), ("--type", "bug"), ("--priority", "low"))
        ),
    ],
)
def test_a_wrong_option_is_named(ranked, say, argv, error):  # noqa: F811
    assert say(*argv) == {"ok": False, "error": error}


def add(capsys, title, *argv):
    given = ["--section", "A Runtime", "--title", title, "--done-when", "it runs", "--prefix", "a"]
    assert module.main(["add", *given, *argv]) == 0
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize(
    ("title", "argv", "line"),
    [
        (
            "New",
            ("--type", "bug", "--priority", "high"),
            "New #typ/bug #lh  [id:: a-31]  [priority:: high]",
        ),
        ("New", ("--priority", "normal"), "New #lh  [id:: a-31]"),
        ("New #typ/docs", ("--type", "docs"), "New #typ/docs #lh  [id:: a-31]"),
        ("New #Typ/Docs", ("--type", "docs"), "New #Typ/Docs #lh  [id:: a-31]"),
        ("New", ("--type", "Bug"), "New #typ/bug #lh  [id:: a-31]"),
    ],
)
def test_add_writes_tags_before_the_fields(lean, say, capsys, title, argv, line):  # noqa: F811
    assert add(capsys, title, *argv)["id"] == "a-31"
    assert f"- [ ] {line}\n" in (lean / "Todo.md").read_text(encoding="utf-8")
    task = next(task for task in say()["tasks"] if task["id"] == "a-31")
    assert task["title"] == "New"
    assert task["priority"] == ("high" if "high" in argv else NORMAL)


@pytest.mark.parametrize(
    ("title", "argv", "error"),
    [
        ("New", ("--type", "foo"), "unknown_type: 'foo' is none of "),
        ("New #typ/foo", (), "unknown_type: 'foo' is none of "),
        ("New", ("--priority", "urgent"), "unknown_priority: 'urgent' is none of "),
        ("New #typ/docs", ("--type", "bug"), "ambiguous_type: docs, bug"),
    ],
)
def test_add_with_a_wrong_value_makes_no_card(lean, capsys, title, argv, error):  # noqa: F811
    answer = add(capsys, title, *argv)
    assert answer["ok"] is False and answer["error"].startswith(error)
    assert "New" not in (lean / "Todo.md").read_text(encoding="utf-8")
    # The human mends the command first: a note nobody can read is told when nothing else is wrong.
    (lean / "Archive.md").unlink()
    assert add(capsys, title, *argv)["error"].startswith(error)
    assert add(capsys, "New")["error"].startswith("ids_unreadable: ")
