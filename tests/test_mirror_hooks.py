"""Every write into the log reaches the notes, and no note holds up an order."""

import json

import pytest

from lean_herdr.mirror import mirror as module
from lean_herdr.mirror.notes import texts
from lean_herdr.orders.ordercmd import OrderRequest, answer_order, create_order, mirrored
from lean_herdr.orders.report import main as report_main
from lean_herdr.workers.dispatch import AGENT_ENV
from lean_herdr.workers.dispatch import main as dispatch_main
from tests.doubles import which_stub, write_vault

ME = "builder-plan-x"
NAMES = texts()["names"]


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", which_stub(False))
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


@pytest.fixture
def notes(tmp_path, monkeypatch, root):
    """The project's folder in a vault this machine names."""
    vault = write_vault(monkeypatch, tmp_path, "").parents[2]
    return vault / NAMES["folder"] / root.name


@pytest.fixture
def notices(monkeypatch):
    """Every notice, instead of the real obs-herdr."""
    calls = []
    monkeypatch.setattr(module, "_notice", lambda state, task_id, runner: calls.append(state))
    return calls


def test_a_vault_that_cannot_be_written_is_a_warning(root, notes, notices):
    """A file where the folder belongs: `chmod` would not stop a test that runs as root."""
    notes.parent.parent.mkdir(parents=True)
    notes.parent.write_text("", encoding="utf-8")
    created = create_order(OrderRequest(to_agent=ME, message="build it"), root=root)
    answer = mirrored(created, root=root)
    assert answer["ok"] is True and answer["task_id"] == created["task_id"]
    assert answer["warnings"] and all(w.startswith("note_failed") for w in answer["warnings"])


def test_a_crash_of_the_mirror_is_a_warning(monkeypatch, root):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(module, "after_write", boom)
    answer = mirrored({"ok": True, "task_id": "o-1"}, root=root)
    assert answer == {"ok": True, "task_id": "o-1", "warnings": ["mirror_failed: boom"]}


def test_a_refused_write_reaches_no_note(root, notes):
    refused = answer_order("o-9", "yes", root=root)
    assert mirrored(refused, root=root) == refused
    assert not notes.exists()


def test_the_four_writers_all_reach_the_notes(monkeypatch, capsys, root, notes, notices):
    monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda: root)
    monkeypatch.setattr("lean_herdr.orders.report.canonical_root", lambda: root)
    monkeypatch.setattr("lean_herdr.orders.report.worktree_stamp", dict)
    monkeypatch.setenv(AGENT_ENV, ME)

    def said(main, *argv):
        assert main(list(argv)) == 0
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is True and "warnings" not in answer, answer
        return answer["task_id"]

    task = said(dispatch_main, "order", "--to", ME, "--message", "build it")
    note = notes / NAMES["solo"] / f"{task}.md"
    states = []
    for main, argv in (
        (None, ()),
        (report_main, ("ask", "--task", task, "--message", "which?")),
        (dispatch_main, ("answer", "--task-id", task, "--message", "this")),
        (dispatch_main, ("cancel", "--task-id", task, "--message", "stop")),
    ):
        if main is not None:
            said(main, *argv)
        lines = note.read_text(encoding="utf-8").splitlines()
        states.append(next(line for line in lines if line.startswith("state: ")))
    assert states == [
        'state: "created"',
        'state: "input-required"',
        'state: "working"',
        'state: "canceled"',
    ]
