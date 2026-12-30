"""The mirror from the log to the vault, and that it never holds up an order."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.mirror import mirror as module
from lean_herdr.mirror.mirror import after_write, sync
from lean_herdr.mirror.notes import texts
from lean_herdr.orders.orderlog import append, read_events, state_dir
from tests.doubles import FakeProc, which_stub, write_vault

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


def order(root, task="o-1", *, plan="x", **payload):
    body = {"to_agent": ME, "description": "build it", "plan": plan, **payload}
    append(task, "created", "orch", body, orders=state_dir(root))


def names_in(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_without_a_vault_there_is_no_mirror(root):
    order(root)
    assert after_write("o-1", root=root) == []
    assert sync(root=root) is None


def test_a_write_brings_the_order_and_its_run_up_to_date(root, notes, notices):
    order(root, "o-1")
    order(root, "o-2", plan="other")
    assert after_write("o-1", root=root) == []
    assert names_in(notes) == [f"x/{NAMES['run'].format(run='x')}.md", "x/o-1.md"]
    append("o-1", "completed", ME, {"message": "shipped"}, orders=state_dir(root))
    assert after_write("o-1", root=root) == []
    assert "shipped" in (notes / "x" / "o-1.md").read_text(encoding="utf-8")
    assert f"x/{NAMES['done'].format(run='x')}.md" in names_in(notes)


def test_an_order_without_a_plan_has_a_folder_of_its_own(root, notes, notices):
    order(root, plan=None)
    assert after_write("o-1", root=root) == []
    assert (notes / NAMES["solo"] / "o-1.md").is_file()


def test_sync_writes_every_run_and_the_board_once(monkeypatch, root, notes):
    monkeypatch.setattr("shutil.which", which_stub(True))
    herdr = Herdr(runner=FakeProc(replies={("agent", "list"): {"result": {"agents": []}}}))
    order(root, "o-1")
    order(root, "o-2", plan="other")
    answer = sync(root=root, herdr=herdr)
    assert answer == {"ok": True, "repo": "repo", "written": 4, "warnings": []}
    assert 'status: "interrupted"' in (notes / "x" / "o-1.md").read_text(encoding="utf-8")
    assert read_events("o-1", orders=state_dir(root))[-1].kind == "created", "display only"
    base = notes.parent / NAMES["base"]
    assert "type: herdr-agent-board" in base.read_text(encoding="utf-8")
    base.write_text("mine", encoding="utf-8")
    again = sync(root=root, herdr=herdr)
    assert again is not None and again["written"] == 0
    assert base.read_text(encoding="utf-8") == "mine"


def test_sync_names_a_damaged_order_and_writes_the_others(root, notes):
    order(root, "o-1")
    order(root, "o-2")
    (path,) = (state_dir(root) / "o-1" / "events").glob("*.json")
    path.write_bytes(b"{}")
    answer = sync(root=root)
    assert answer is not None and answer["ok"] is True
    assert len(answer["warnings"]) == 1 and "order_damaged: chain_broken" in answer["warnings"][0]
    assert (notes / "x" / "o-2.md").is_file() and not (notes / "x" / "o-1.md").exists()


def test_an_order_whose_name_leads_out_gets_no_note(root, notes):
    order(root, "o-1", plan="../../../escape")
    answer = sync(root=root)
    assert answer is not None and "bad_note_name" in answer["warnings"][0]
    assert not notes.exists()


def test_a_note_without_markers_is_a_warning(root, notes, notices):
    order(root)
    (notes / "x").mkdir(parents=True)
    (notes / "x" / "o-1.md").write_text("mine\n", encoding="utf-8")
    (warning,) = after_write("o-1", root=root)
    assert warning.startswith("no_markers: o-1.md")
    assert (notes / "x" / "o-1.md").read_text(encoding="utf-8").endswith("---\nmine\n")


def test_concurrent_writes_end_on_the_newest_state(root, notes, notices):
    tasks = [f"o-{number}" for number in range(8)]
    for task in tasks:
        order(root, task)

    def finish(task):
        append(task, "completed", ME, {"message": "done"}, orders=state_dir(root))
        return after_write(task, root=root)

    with ThreadPoolExecutor(len(tasks)) as pool:
        assert list(pool.map(finish, tasks)) == [[]] * len(tasks)
    text = (notes / "x" / f"{NAMES['run'].format(run='x')}.md").read_text(encoding="utf-8")
    assert "completed: 8" in text


def test_a_notice_only_for_a_new_question_and_a_failure(root, notes):
    """A progress note behind the question leaves it open and must not ring again."""
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv[:3], kwargs["timeout"]))
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    order(root)
    told = []
    for kind in ("working", "input-required", "note", "answered", "failed"):
        append("o-1", kind, ME, {"message": kind}, orders=state_dir(root))
        assert after_write("o-1", root=root, runner=runner) == []
        told.append(len(calls))
    assert told == [0, 1, 1, 1, 2]
    assert calls[0] == (["obs-herdr", "workspace", "notice"], 2.0)


def test_a_board_that_cannot_be_created_costs_no_note(tmp_path, root, notes):
    order(root)
    notes.parent.mkdir(parents=True)
    (notes.parent / NAMES["base"]).symlink_to(tmp_path / "elsewhere.base")
    answer = sync(root=root)
    assert answer is not None and answer["ok"] is True
    (warning,) = answer["warnings"]
    assert warning.startswith("board_failed: outside_mirror")
    assert (notes / "x" / "o-1.md").is_file()


def test_main_takes_sync_alone_and_names_a_missing_vault(monkeypatch, capsys, root):
    monkeypatch.setattr(module, "canonical_root", lambda: root)
    for argv, error in ((["sync"], "no_vault: "), ([], "usage_error: "), (["x"], "usage_error: ")):
        assert module.main(argv) == 0
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is False and answer["error"].startswith(error)
