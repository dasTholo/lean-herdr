"""The warnings of `workspace check` about where lean-herdr runs and what it reads."""

from pathlib import Path

from lean_herdr.settings import SETTINGS_PATH
from lean_herdr.workspace.checkcmd import workspace_check
from lean_herdr.workspace.envcheck import llm_warnings, sandbox_warning
from tests.doubles import which_stub, write_vault


def test_a_native_environment_earns_no_line(tmp_path):
    assert sandbox_warning(tmp_path) is None


def test_a_flatpak_is_named_with_the_order_log(monkeypatch, tmp_path):
    data = tmp_path / "data"
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(data))
    monkeypatch.setenv("FLATPAK_ID", "md.obsidian.Obsidian")
    root = tmp_path / "repo"
    line = sandbox_warning(root)
    assert line is not None
    assert "FLATPAK_ID=md.obsidian.Obsidian" in line
    assert str(data / "lean-herdr" / "repo" / "orders") in line
    assert not data.exists(), "a check writes nothing"


def test_a_data_directory_of_a_flatpak_is_named_without_the_variable(monkeypatch, tmp_path):
    data = tmp_path / ".var" / "app" / "md.obsidian.Obsidian" / "data" / "lean-ctx"
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(data))
    line = sandbox_warning(tmp_path / "repo")
    assert line is not None and str(data) in line


def test_check_reports_the_split_environment(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", which_stub(False))
    monkeypatch.setenv("FLATPAK_ID", "md.obsidian.Obsidian")
    warnings = workspace_check(root=tmp_path)["warnings"]
    assert sandbox_warning(tmp_path) in warnings, warnings


def test_a_missing_claude_is_named_while_it_writes_the_commit_messages(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", which_stub(False))
    (line,) = llm_warnings({})
    assert "[llm].provider is 'claude'" in line and "not on PATH" in line
    assert line in workspace_check(root=tmp_path)["warnings"]
    assert llm_warnings({"llm": {"provider": "openrouter"}}) == []
    monkeypatch.setattr("shutil.which", which_stub(True))
    assert llm_warnings({}) == []


def test_check_names_a_key_both_files_set(monkeypatch, tmp_path):
    root = tmp_path / "repo"
    (root / SETTINGS_PATH).parent.mkdir(parents=True)
    (root / SETTINGS_PATH).write_text('[roles.builder]\nmodel = "haiku"\n', encoding="utf-8")
    write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
    monkeypatch.setattr("shutil.which", which_stub(False))
    warnings = workspace_check(root=root)["warnings"]
    assert any(w.startswith("[roles.builder].model stands in the vault") for w in warnings)


def test_check_reports_a_broken_vault_as_an_error(monkeypatch, tmp_path):
    root = tmp_path / "repo"
    (root / SETTINGS_PATH).parent.mkdir(parents=True)
    (root / SETTINGS_PATH).write_text("", encoding="utf-8")
    target = write_vault(monkeypatch, tmp_path, "[routing]\n")
    monkeypatch.setattr("shutil.which", which_stub(False))
    errors = workspace_check(root=root)["errors"]
    assert any(e.startswith("config_error: ") and str(target) in e for e in errors), errors
