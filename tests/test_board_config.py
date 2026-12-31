"""`[board.<repo>]` in the vault's config.toml, and that a broken one stops no dispatch."""

import pytest

from lean_herdr.board.config import BoardPaths, board_paths
from lean_herdr.board.vaultfs import VaultError
from lean_herdr.settings import SettingsError, project_settings, vault_roles
from tests.doubles import write_vault

TABLE = """\
[board.repo]
todo = "Lean/The Todo.md"
archive = "Lean/The Archive.md"
solo = "Lean/Solo.md"
"""


def test_the_three_notes_lie_in_the_vault(monkeypatch, tmp_path):
    vault = write_vault(monkeypatch, tmp_path, TABLE).parents[2]
    lean = vault / "Lean"
    assert board_paths("repo") == BoardPaths(
        todo=lean / "The Todo.md", archive=lean / "The Archive.md", solo=lean / "Solo.md"
    )


@pytest.mark.parametrize("tag", ["#lh", "#lh/noo-kugel", "#lh/lean-herdr_2", "#lh/2b", "#lh/7-"])
def test_a_board_may_have_a_tag_of_its_own(monkeypatch, tmp_path, tag):
    write_vault(monkeypatch, tmp_path, TABLE)
    paths = board_paths("repo")
    assert paths is not None and paths.tag == "#lh"
    write_vault(monkeypatch, tmp_path, f'{TABLE}tag = "{tag}"\n')
    paths = board_paths("repo")
    assert paths is not None and paths.tag == tag


@pytest.mark.parametrize(
    "tag",
    [
        *("", "lh", "#other", "#lhx", "#lh/", "#lh/2026", "#lh/a/b", "#lh/a b", "#lh/a.b", " #lh"),
        5,
    ],
)
def test_a_wrong_tag_is_named_with_its_key(monkeypatch, tmp_path, tag):
    # A string in single quotes reads the same in TOML and in Python.
    target = write_vault(monkeypatch, tmp_path, f"{TABLE}tag = {tag!r}\n")
    with pytest.raises(SettingsError) as caught:
        board_paths("repo")
    assert str(caught.value).startswith(f"{target}: board.repo.tag: {tag!r} is neither #lh nor ")


def test_no_vault_and_no_table_mean_no_board(monkeypatch, tmp_path):
    assert board_paths("repo") is None
    write_vault(monkeypatch, tmp_path, TABLE)
    assert board_paths("other") is None
    write_vault(monkeypatch, tmp_path, "")
    assert board_paths("repo") is None


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("board = 1\n", "board is not a table"),
        ("[board]\nrepo = 1\n", "board.repo needs exactly the keys"),
        (TABLE.replace("solo", "single"), "board.repo needs exactly the keys"),
        (TABLE.replace('"Lean/Solo.md"', "5"), "board.repo.solo: 5 is no path of a note"),
        (TABLE.replace("Solo.md", "Solo"), "is no path of a note"),
        (TABLE.replace("Solo.md", "The Todo.md"), "must name different notes"),
    ],
)
def test_a_wrong_table_is_named_and_costs_no_role(monkeypatch, tmp_path, text, named):
    target = write_vault(monkeypatch, tmp_path, text)
    with pytest.raises(SettingsError) as caught:
        board_paths("repo")
    assert str(target) in str(caught.value) and named in str(caught.value)
    assert vault_roles() == {} and project_settings(tmp_path / "repo") == {}


ARCHIVED = f'{TABLE}solo_archive = "Lean/Old/Orders.md"\n'
OTHER = TABLE.replace("repo", "other").replace("Lean/", "Noo/")


def test_the_note_of_the_finished_orders_is_optional(monkeypatch, tmp_path):
    write_vault(monkeypatch, tmp_path, TABLE)
    paths = board_paths("repo")
    assert paths is not None and paths.solo_archive is None
    vault = write_vault(monkeypatch, tmp_path, ARCHIVED + OTHER).parents[2]
    paths = board_paths("repo")
    assert paths is not None and paths.solo_archive == vault / "Lean" / "Old" / "Orders.md"


@pytest.mark.parametrize("note", ["The Todo", "The Archive", "Solo"])
def test_the_note_of_the_finished_orders_is_none_of_the_others(monkeypatch, tmp_path, note):
    """It is written whole: on the path of another note it would replace that one."""
    write_vault(monkeypatch, tmp_path, ARCHIVED.replace("Old/Orders", note))
    with pytest.raises(SettingsError, match="must name different notes"):
        board_paths("repo")
    text = ARCHIVED.replace("Lean/Old/Orders", f"Noo/{note}") + OTHER
    target = write_vault(monkeypatch, tmp_path, text)
    with pytest.raises(SettingsError) as caught:
        board_paths("repo")
    where = f"{target}: board.repo.solo_archive: 'Noo/{note}.md' is a note of board.other"
    assert str(caught.value) == where
    assert board_paths("other") is not None, "the other board is not to blame"


def test_two_boards_share_no_note_of_finished_orders(monkeypatch, tmp_path):
    """And a table that is wrong elsewhere still counts."""
    wrong = ARCHIVED.replace("repo", "other").replace("The Todo.md", "The Todo")
    write_vault(monkeypatch, tmp_path, ARCHIVED + wrong)
    with pytest.raises(SettingsError, match="is a note of board.other"):
        board_paths("repo")


@pytest.mark.parametrize(
    ("value", "error", "named"),
    [
        ("5", SettingsError, "board.repo.solo_archive: 5 is no path of a note"),
        ('"Lean/Orders"', SettingsError, "is no path of a note"),
        ('"../Orders.md"', VaultError, "bad_note_name"),
    ],
)
def test_a_wrong_path_of_the_finished_orders_is_refused(monkeypatch, tmp_path, value, error, named):
    write_vault(monkeypatch, tmp_path, f"{TABLE}solo_archive = {value}\n")
    with pytest.raises(error, match=named):
        board_paths("repo")


@pytest.mark.parametrize("path", ["../Todo.md", "/etc/Todo.md", "Lean/../../Todo.md", "a//b.md"])
def test_a_path_that_leads_out_of_the_vault_is_refused(monkeypatch, tmp_path, path):
    write_vault(monkeypatch, tmp_path, TABLE.replace("Lean/The Todo.md", path))
    with pytest.raises(VaultError, match="bad_note_name"):
        board_paths("repo")


def test_a_symlinked_note_is_refused(monkeypatch, tmp_path):
    vault = write_vault(monkeypatch, tmp_path, TABLE).parents[2]
    (vault / "Lean").mkdir()
    (vault / "Lean" / "The Todo.md").symlink_to(tmp_path / "elsewhere.md")
    with pytest.raises(VaultError, match="outside_vault"):
        board_paths("repo")
