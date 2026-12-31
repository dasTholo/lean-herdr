"""One id, one task in the whole vault: what counts, and what is told of it."""

import pytest

from lean_herdr.board.config import board_paths
from lean_herdr.board.ids import vault_ids
from lean_herdr.board.todo import Todo, task_ids
from tests.doubles import write_vault


def table(repo, folder, archive=None):
    archive = archive or f"{folder}/Archive.md"
    return (
        f'[board.{repo}]\ntodo = "{folder}/Todo.md"\n'
        f'archive = "{archive}"\nsolo = "{folder}/Solo.md"\n'
    )


BOTH = table("repo", "Lean") + table("other", "Noo")


@pytest.fixture
def vault(monkeypatch, tmp_path):
    root = write_vault(monkeypatch, tmp_path, BOTH).parents[2]
    for name, text in (
        ("Lean/Todo", "- [ ] mine  [id:: b-1]\n- [ ] mine  [id:: b-2]\n"),
        ("Lean/Archive", "- [x] secret  [id:: b-3]\n"),
        ("Noo/Todo", "Not like `[id:: b-2]`\n\n- [ ] theirs  [id:: b-1]\n"),
        ("Noo/Archive", "- [x] secret  [id:: b-1]\n\t- [x] below  [id:: b-9]\n"),
    ):
        path = root / f"{name}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def read():
    paths = board_paths("repo")
    assert paths is not None
    return vault_ids("repo", paths)


def test_a_task_carries_an_id_and_a_text_only_names_one():
    text = "`[id:: a-1]`\n```\n- [ ] code  [id:: a-2]\n```\n- [ ] t  [id:: a-3]\n"
    assert task_ids(text + "  - [x] below  [id:: a-4]\n> - [ ] quoted  [id:: a-5]\n") == [
        "a-3",
        "a-4",
        "a-5",
    ]


def test_every_todo_and_archive_of_the_vault_counts(vault):
    found = read()
    assert found.taken == {"b-1", "b-2", "b-3", "b-9"} and found.problems == []
    todo = Todo((vault / "Lean" / "Todo.md").read_text(encoding="utf-8"))
    assert found.doubled(todo) == {"b-1": ["Noo/Todo", "Noo/Archive"]}
    assert found.open_marks == {"b-1": " "}, "the other todo alone, not its archive"
    assert "secret" not in repr(found)


def test_an_id_twice_in_the_own_todo_names_that_todo(vault):
    todo = Todo("- [ ] one  [id:: b-3]\n- [ ] two  [id:: b-3]\n- [ ] three  [id:: b-4]\n")
    assert read().doubled(todo) == {"b-3": ["Lean/Todo", "Lean/Archive"]}


def test_a_shared_archive_is_read_once(monkeypatch, tmp_path, vault):
    text = table("repo", "Lean") + table("other", "Noo", archive="Lean/Archive.md")
    write_vault(monkeypatch, tmp_path, text)
    assert read().notes["b-3"] == ["Lean/Archive"]


def test_what_cannot_be_read_is_named_and_the_rest_still_counts(monkeypatch, tmp_path, vault):
    (vault / "Noo" / "Todo.md").unlink()
    (vault / "Noo" / "Archive.md").write_bytes(b"- [x] \xff  [id:: b-1]\n")
    found = read()
    assert found.problems == [
        "ids_unreadable: Noo/Todo: FileNotFoundError",
        "ids_unreadable: Noo/Archive: UnicodeDecodeError",
    ]
    assert found.taken == {"b-3"}
    broken = BOTH.replace("Noo/Archive.md", "../x.md") + "[board.third]\ntodo = 1\n"
    write_vault(monkeypatch, tmp_path, broken)
    first, second = read().problems
    assert "bad_note_name" in first and "board.third needs exactly the keys" in second
    write_vault(monkeypatch, tmp_path, f'{BOTH}tag = "#other"\n')
    (problem,) = read().problems
    assert problem.startswith("ids_unreadable: ") and "board.other.tag: '#other'" in problem
