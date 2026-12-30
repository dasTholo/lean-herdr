"""Where the mirror may write, and what it does when somebody else writes too."""

import pytest

from lean_herdr.mirror import vaultfs
from lean_herdr.mirror.vaultfs import VaultError, create_once, inside, mirror_lock, write_note


@pytest.fixture
def vault(tmp_path):
    path = tmp_path / "vault"
    path.mkdir()
    return path


def test_a_note_lies_below_the_folder(vault):
    assert inside(vault, "A/B", ("repo", "x", "n.md")) == vault / "A" / "B" / "repo" / "x" / "n.md"


@pytest.mark.parametrize("name", ["..", ".", "", "a/b", "../x", ".hidden", "a]]b", "a|b", "a\n"])
def test_a_name_that_leads_out_is_refused(vault, name):
    with pytest.raises(VaultError, match="bad_note_name"):
        inside(vault, "A", ("repo", name, "n.md"))


@pytest.mark.parametrize("link", ["A", "A/repo", "A/repo/x"])
def test_a_symlinked_folder_is_refused_before_anything_is_created(tmp_path, vault, link):
    outside = tmp_path / "outside"
    outside.mkdir()
    (vault / link).parent.mkdir(parents=True, exist_ok=True)
    (vault / link).symlink_to(outside, target_is_directory=True)
    with pytest.raises(VaultError, match="outside_mirror"):
        inside(vault, "A", ("repo", "x", "n.md"))
    assert list(outside.iterdir()) == []


def test_a_symlinked_note_is_refused(tmp_path, vault):
    (vault / "A" / "repo").mkdir(parents=True)
    (vault / "A" / "repo" / "n.md").symlink_to(tmp_path / "elsewhere.md")
    with pytest.raises(VaultError, match="outside_mirror"):
        inside(vault, "A", ("repo", "n.md"))


def test_the_vault_itself_may_be_a_symlink(tmp_path, vault):
    link = tmp_path / "link"
    link.symlink_to(vault, target_is_directory=True)
    assert inside(link, "A", ("n.md",)) == vault / "A" / "n.md"


def test_a_missing_vault_is_not_created(tmp_path):
    with pytest.raises(VaultError, match="vault_missing"):
        inside(tmp_path / "gone", "A", ("n.md",))
    assert not (tmp_path / "gone").exists()


def test_a_note_is_written_once_and_leaves_no_temp_file(vault):
    path = vault / "A" / "n.md"
    assert write_note(path, lambda old: "text\r\n") is True
    assert write_note(path, lambda old: old or "") is False, "nothing new, nothing written"
    assert path.read_bytes() == b"text\r\n", "no newline is translated"
    assert [p.name for p in path.parent.iterdir()] == ["n.md"]


def test_a_note_that_changes_meanwhile_is_built_again(vault):
    path = vault / "n.md"
    path.write_text("one", encoding="utf-8")
    seen = []

    def build(old):
        seen.append(old)
        if len(seen) == 1:
            path.write_text("typed", encoding="utf-8")
        return f"{old}+ours"

    assert write_note(path, build) is True
    assert seen == ["one", "typed"]
    assert path.read_text(encoding="utf-8") == "typed+ours"


def test_a_note_that_keeps_changing_is_left_alone(vault):
    path = vault / "n.md"
    path.write_text("0", encoding="utf-8")

    def build(old):
        path.write_text(f"{old}.", encoding="utf-8")
        return "ours"

    with pytest.raises(VaultError, match="note_busy"):
        write_note(path, build)
    assert path.read_text(encoding="utf-8") == "0.."
    assert [p.name for p in vault.iterdir()] == ["n.md"]


def test_the_board_is_created_once(vault):
    path = vault / "A" / "b.base"
    assert create_once(path, "first") is True
    assert create_once(path, "second") is False
    assert path.read_text(encoding="utf-8") == "first"


def test_the_lock_is_given_up_on(tmp_path, monkeypatch):
    monkeypatch.setattr(vaultfs, "LOCK_TIMEOUT_S", 0.0)
    with (
        mirror_lock(tmp_path),
        pytest.raises(VaultError, match="mirror_busy"),
        mirror_lock(tmp_path),
    ):
        pass
    with mirror_lock(tmp_path):
        pass
