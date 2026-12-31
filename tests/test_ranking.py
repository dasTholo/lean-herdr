"""Type, priority and areas of a card: what is read, what is told, and which one comes next."""

import pytest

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
    ],
)
def test_a_card_names_its_traits_on_its_own_line(monkeypatch, tmp_path, line, traits):
    assert read(monkeypatch, tmp_path, line) == (traits, [])


@pytest.mark.parametrize(
    ("line", "warning"),
    [
        ("t #typ/foo  [id:: c-6]", "unknown_type: c-6: #typ/foo"),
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
    table = f'{TABLE}type_tag = "#is"\ntypes = ["idea"]\narea_tag = "#in/part"\n'
    line = "t #is/idea #in/part/ui #typ/bug  [id:: c-6]"
    assert read(monkeypatch, tmp_path, line, table) == (Traits("idea", NORMAL, ("ui",)), [])
    paths = board_paths("repo")
    assert paths is not None and paths.types == ("idea",) != TYPES


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("types = []", "types: []"),
        ('types = ["bug", "bug"]', "types: ['bug', 'bug']"),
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
