"""`pylsp`: the entry point lean-ctx starts as its Python language server, handed to `ty server`."""

import sys

import pytest

from lean_herdr.adapters import pylsp


@pytest.fixture
def scripts(monkeypatch, tmp_path):
    """The install's scripts directory is `tmp_path`; `os.execv` records instead of replacing us."""
    calls = []
    monkeypatch.setattr(
        pylsp.sysconfig, "get_path", lambda name: str(tmp_path) if name == "scripts" else None
    )
    monkeypatch.setattr(pylsp.os, "execv", lambda path, argv: calls.append((path, argv)))
    monkeypatch.setattr(sys, "argv", ["pylsp", "--stdio"])
    return tmp_path, calls


def test_pylsp_becomes_the_ty_of_its_own_install(scripts):
    root, calls = scripts
    ty = root / "ty"
    ty.write_text("", encoding="utf-8")
    pylsp.main()
    assert calls == [(ty, [str(ty), "server", "--stdio"])]


def test_without_ty_pylsp_exits_127_and_names_it(scripts, capsys):
    root, calls = scripts
    with pytest.raises(SystemExit) as stop:
        pylsp.main()
    assert stop.value.code == 127
    assert capsys.readouterr().err == (
        f"pylsp: {root / 'ty'} is missing -- reinstall lean-herdr, see INSTALL.md\n"
    )
    assert calls == []
