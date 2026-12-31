"""Roles from the vault: precedence, and every way the two files can be wrong."""

import os
from pathlib import Path

import pytest

import lean_herdr
from lean_herdr.settings import (
    SETTINGS_PATH,
    SettingsError,
    machine_settings_path,
    project_settings,
    settings_for,
    vault_conflicts,
)
from tests.doubles import write_vault

REPO = """\
[default]
profile = "power"

[roles.builder]
kind = "opencode"
model = "haiku"
ready_timeout_s = 9.0
"""


def repo_with(tmp_path: Path, text: str = REPO) -> Path:
    root = tmp_path / "repo"
    path = root / SETTINGS_PATH
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    return root


def machine_file(monkeypatch, tmp_path: Path, text: str) -> Path:
    path = tmp_path / "machine.toml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: path)
    return path


def test_the_machine_file_lives_in_the_config_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert machine_settings_path() == tmp_path / "lean-herdr" / "config.toml"
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert machine_settings_path() == tmp_path / ".config" / "lean-herdr" / "config.toml"


def test_without_a_vault_only_the_repository_counts(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    assert settings_for("builder", project_settings(root)).model == "haiku"
    machine_file(monkeypatch, tmp_path, "")
    assert settings_for("builder", project_settings(root)).model == "haiku"
    assert vault_conflicts(root) == []


def test_the_vault_wins_key_by_key(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
    builder = settings_for("builder", project_settings(root))
    assert builder.model == "sonnet", "the vault beats the repository"
    assert builder.kind == "opencode", "a key the vault leaves out comes from the repository"
    assert builder.ready_timeout_s == 9.0
    assert builder.profile == "power"


def test_the_vault_decides_the_tool_profile_of_a_role(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    write_vault(monkeypatch, tmp_path, '[roles.builder]\nprofile = "minimal"\n')
    data = project_settings(root)
    assert settings_for("builder", data).profile == "minimal"
    assert settings_for("reviewer", data).profile == "power", "the repository's [default]"


def test_a_role_only_the_vault_names_is_there(monkeypatch, tmp_path):
    root = repo_with(tmp_path, "")
    write_vault(monkeypatch, tmp_path, '[roles.orchestrator]\nkind = "claude"\nmodel = "opus"\n')
    orchestrator = settings_for("orchestrator", project_settings(root))
    assert (orchestrator.kind, orchestrator.model) == ("claude", "opus")
    assert orchestrator.profile == "minimal", "the built-in default still counts"


def test_a_named_vault_without_its_file_is_an_error_with_the_path(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    target = write_vault(monkeypatch, tmp_path, None)
    with pytest.raises(SettingsError) as caught:
        project_settings(root)
    assert str(target) in str(caught.value)


def test_a_wrong_vault_file_names_its_path_and_the_key(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    cases = (
        ("[roles.builder\n", "malformed"),
        ('[routing]\nimplement = "builder"\n', "routing"),
        ("[roles.builder]\nready_timeout_s = 5\n", "ready_timeout_s"),
        ("[roles.builder]\nmodel = 5\n", "builder.model"),
        ('[roles.builder]\nkind = "gemini"\n', "kind='gemini'"),
        ('[roles]\nbuilder = "sonnet"\n', "roles.builder"),
        ("roles = 1\n", "roles"),
        ('[roles."Bad Name"]\nmodel = "opus"\n', "Bad Name"),
    )
    for text, named in cases:
        target = write_vault(monkeypatch, tmp_path, text)
        with pytest.raises(SettingsError) as caught:
            project_settings(root)
        assert str(target) in str(caught.value), text
        assert named in str(caught.value), text


def test_a_wrong_machine_file_names_its_path(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    cases = (
        ("vault = \n", "malformed"),
        ('vault = "relative/path"\n', "relative/path"),
        ("vault = 5\n", "vault=5"),
        ('volt = "/x"\n', "volt"),
    )
    for text, named in cases:
        path = machine_file(monkeypatch, tmp_path, text)
        with pytest.raises(SettingsError) as caught:
            project_settings(root)
        assert str(path) in str(caught.value), text
        assert named in str(caught.value), text


def test_a_broken_roles_table_of_the_repository_is_still_named(monkeypatch, tmp_path):
    root = repo_with(tmp_path, "roles = 1\n")
    write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
    with pytest.raises(SettingsError, match="roles is not a table"):
        settings_for("builder", project_settings(root))


def test_a_key_in_both_files_is_one_line_each(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    write_vault(
        monkeypatch,
        tmp_path,
        '[roles.builder]\nkind = "claude"\nmodel = "sonnet"\nshares_reviewed_model = true\n'
        '[roles.reviewer]\nmodel = "opus"\n',
    )
    assert vault_conflicts(root) == [
        f"[roles.builder].{key} stands in the vault and in {SETTINGS_PATH} -- "
        "the vault wins; remove it from the repository's file"
        for key in ("kind", "model")
    ]


def assert_refused(root: Path, path: Path) -> None:
    for read in (project_settings, vault_conflicts):
        with pytest.raises(SettingsError) as caught:
            read(root)
        assert str(path) in str(caught.value), read.__name__


def test_a_machine_file_that_is_a_directory_is_an_error(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    path = tmp_path / "machine.toml"
    path.mkdir()
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: path)
    assert_refused(root, path)


def test_a_machine_file_that_is_a_dangling_symlink_is_an_error(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    path = tmp_path / "machine.toml"
    path.symlink_to(tmp_path / "gone.toml")
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: path)
    assert_refused(root, path)


@pytest.mark.skipif(os.geteuid() == 0, reason="root searches any directory")
def test_a_machine_file_that_cannot_be_looked_up_is_an_error(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    locked = tmp_path / "locked"
    locked.mkdir()
    path = locked / "config.toml"
    path.write_text("", encoding="utf-8")
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: path)
    locked.chmod(0)
    try:
        assert_refused(root, path)
    finally:
        locked.chmod(0o700)


def test_a_symlinked_machine_file_works(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
    link = tmp_path / "link.toml"
    link.symlink_to(tmp_path / "machine" / "config.toml")
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: link)
    assert settings_for("builder", project_settings(root)).model == "sonnet"


def test_a_vault_file_that_is_a_directory_is_an_error(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    target = write_vault(monkeypatch, tmp_path, None)
    target.mkdir()
    assert_refused(root, target)


def test_a_vault_file_that_is_not_utf8_is_an_error(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    target = write_vault(monkeypatch, tmp_path, None)
    target.write_bytes(b"\xff\xfe")
    assert_refused(root, target)


def test_a_machine_file_that_is_not_utf8_is_an_error(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    path = machine_file(monkeypatch, tmp_path, "")
    path.write_bytes(b"\xff\xfe")
    assert_refused(root, path)


def test_the_vault_beats_the_repository_default(monkeypatch, tmp_path):
    root = repo_with(tmp_path, '[default]\nmodel = "haiku"\n')
    write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
    data = project_settings(root)
    assert settings_for("builder", data).model == "sonnet"
    assert settings_for("reviewer", data).model == "haiku"


def test_shares_reviewed_model_comes_from_the_vault(monkeypatch, tmp_path):
    root = repo_with(tmp_path)
    write_vault(monkeypatch, tmp_path, "[roles.reviewer]\nshares_reviewed_model = true\n")
    assert settings_for("reviewer", project_settings(root)).shares_reviewed_model is True


def test_every_reader_of_a_role_goes_through_project_settings():
    """The others read `[llm]`, `[models]`, `[providers]` and `[scan]` alone, and no role."""
    package = Path(lean_herdr.__file__).parent
    direct = {
        path.relative_to(package).as_posix()
        for path in package.rglob("*.py")
        if "read_settings(" in path.read_text(encoding="utf-8")
    }
    assert direct == {
        "settings.py",
        "llm/llm.py",
        "llm/catalog.py",
        "providers/hooks.py",
        "safety/scan.py",
    }
