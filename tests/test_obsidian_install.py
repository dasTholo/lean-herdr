"""`lean-herdr obsidian install` and the line of `workspace check` about it. Every vault is a temporary one."""

import json

import pytest

from lean_herdr import cli
from lean_herdr.workers.dispatch import AGENT_ENV, ROLE_ENV
from lean_herdr.workspace import obsidian
from lean_herdr.workspace.checkcmd import workspace_check
from tests.doubles import write_vault

SHIPPED = {name: (obsidian.SOURCE / name).read_bytes() for name in obsidian.FILES}
VERSION = json.loads(SHIPPED["manifest.json"])["version"]


@pytest.fixture(autouse=True)
def the_human(monkeypatch):
    """The suite may run in a worker's pane; the command is the human's."""
    monkeypatch.delenv(AGENT_ENV, raising=False)
    monkeypatch.delenv(ROLE_ENV, raising=False)


@pytest.fixture
def vault(monkeypatch, tmp_path):
    write_vault(monkeypatch, tmp_path, None)
    path = tmp_path / "vault"
    (path / ".obsidian").mkdir()
    (path / ".obsidian" / "community-plugins.json").write_text('["herdr-obs"]')
    return path


@pytest.fixture
def run(capsys):
    def call(*args):
        assert cli.main(["obsidian", *args]) == 0
        return json.loads(capsys.readouterr().out)

    return call


def files(vault):
    return {
        path.relative_to(vault).as_posix(): path.read_bytes()
        for path in vault.rglob("*")
        if path.is_file()
    }


def older(vault, run):
    """An earlier version, written by an earlier install."""
    run("install")
    folder = vault / obsidian.FOLDER
    old = {"main.js": b"// old\n", "manifest.json": b'{"version": "0.0.9"}\n'}
    for name, data in old.items():
        (folder / name).write_bytes(data)
    record = {name: obsidian._digest(data) for name, data in old.items()}
    (folder / obsidian.RECORD).write_text(json.dumps(record))
    return folder


def test_install_writes_the_plugin_and_says_how_to_switch_it_on(vault, run):
    before = files(vault)
    answer = run("install")
    assert answer == {
        "ok": True,
        "path": str(vault / ".obsidian/plugins/lean-herdr"),
        "version": VERSION,
        "previous": None,
        "written": ["main.js", "manifest.json", "installed.json"],
        "enable": obsidian.ENABLE,
    }
    after = files(vault)
    for name, data in SHIPPED.items():
        assert after.pop(f"{obsidian.FOLDER}/{name}") == data
    assert after.pop(f"{obsidian.FOLDER}/installed.json")
    # The list of active plugins among them: switching it on is the human's.
    assert after == before


def test_a_second_install_writes_nothing_and_an_older_version_is_replaced(vault, run):
    older(vault, run)
    answer = run("install")
    assert (answer["previous"], answer["version"]) == ("0.0.9", VERSION)
    assert answer["written"] == ["main.js", "manifest.json", "installed.json"]
    again = run("install")
    assert (again["ok"], again["previous"], again["written"]) == (True, VERSION, [])


@pytest.mark.parametrize("data", [b"// mine\n", b"\xff\xfe"])
def test_an_edited_file_stays_and_is_named_until_force(vault, run, data):
    folder = older(vault, run)
    (folder / "main.js").write_bytes(data)
    before = files(vault)
    answer = run("install")
    assert (answer["ok"], answer["edited"]) == (False, ["main.js"])
    assert answer["error"].startswith("edited: main.js in ")
    assert files(vault) == before, "no half update"
    assert run("install", "--force")["ok"] is True
    assert (folder / "main.js").read_bytes() == SHIPPED["main.js"]


@pytest.mark.parametrize("beside", [{}, SHIPPED, {"main.js": b"// old\n"}])
def test_a_record_that_is_no_text_stops_the_call_before_it_writes(vault, run, beside):
    folder = vault / obsidian.FOLDER
    folder.mkdir(parents=True)
    for name, data in {**beside, obsidian.RECORD: b"\xff\xfe"}.items():
        (folder / name).write_bytes(data)
    before = files(vault)
    answer = run("install")
    assert answer["ok"] is False
    assert answer["error"].startswith("edited: ")
    assert obsidian.RECORD in answer["edited"]
    assert files(vault) == before, "nothing half-installed"
    assert run("install", "--force")["ok"] is True
    for name, data in SHIPPED.items():
        assert (folder / name).read_bytes() == data
    assert run("install")["written"] == []


def test_a_file_nobody_knows_counts_as_edited(vault, run):
    folder = vault / obsidian.FOLDER
    folder.mkdir(parents=True)
    (folder / "main.js").write_text("// from somewhere")
    (folder / "installed.json").write_text("[")
    assert run("install")["edited"] == ["main.js"]


def test_without_a_vault_or_obsidian_nothing_is_written(vault, run, monkeypatch, tmp_path):
    (vault / ".obsidian" / "community-plugins.json").unlink()
    (vault / ".obsidian").rmdir()
    before = files(tmp_path)
    assert run("install")["error"].startswith("no_obsidian: ")
    assert files(tmp_path) == before
    machine = tmp_path / "machine" / "config.toml"
    machine.write_text(f'vault = "{tmp_path}/none"\n')
    assert run("install")["error"] == f"no_vault: {tmp_path}/none is missing"
    machine.write_text("vault = 5\n")
    assert run("install")["error"].startswith("config_error: ")
    machine.unlink()
    assert run("install")["error"] == "no_vault: the machine's config.toml names no vault"
    assert not (tmp_path / "none").exists()


def test_a_folder_behind_a_symlink_is_refused(vault, run, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (vault / ".obsidian" / "plugins").symlink_to(tmp_path / "elsewhere")
    assert run("install")["error"].startswith("outside_vault: ")
    assert not list((tmp_path / "elsewhere").iterdir())


@pytest.mark.parametrize("name", [AGENT_ENV, ROLE_ENV])
def test_an_agent_may_not_install(vault, run, monkeypatch, name):
    monkeypatch.setenv(name, "orch")
    before = files(vault)
    for args in (["install"], ["install", "--force"]):
        assert run(*args)["error"].startswith("human_only: ")
    assert files(vault) == before


def test_a_usage_error_is_an_answer(run):
    for args in ([], ["remove"], ["install", "--what"]):
        assert run(*args)["error"].startswith("usage_error: ")


@pytest.mark.parametrize(
    ("there", "named"),
    [
        (None, False),
        ('{"version": "0.0.9"}', True),
        ('{"version": "x"}', True),
        ("[", True),
        (json.dumps({"version": VERSION}), False),
        ('{"version": "999.10.0"}', False),
    ],
)
def test_check_names_an_older_plugin_in_the_vault(vault, tmp_path, there, named):
    folder = vault / obsidian.FOLDER
    if there is not None:
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(there)
    lines = workspace_check(root=tmp_path)["warnings"]
    assert any("run: lean-herdr obsidian install" in line for line in lines) is named


def test_versions_are_compared_as_numbers(vault, monkeypatch, tmp_path):
    folder = vault / obsidian.FOLDER
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text('{"version": "0.9.0"}')
    monkeypatch.setattr(obsidian, "SOURCE", tmp_path)
    (tmp_path / "manifest.json").write_text('{"version": "0.10.0"}')
    assert obsidian.plugin_warnings()
