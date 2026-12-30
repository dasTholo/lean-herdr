"""The warnings of `workspace check` about where lean-herdr runs and what it reads."""

from pathlib import Path

from lean_herdr.workspace.checkcmd import workspace_check
from lean_herdr.workspace.envcheck import sandbox_warning
from tests.doubles import which_stub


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
