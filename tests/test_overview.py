"""`lean-herdr overview`: one row per order, a damaged one beside the others, nothing written."""

import json

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.board import overview as module
from lean_herdr.board.overview import overview
from lean_herdr.orders.orderlog import OrderLogError, append, state_dir
from tests.doubles import FakeProc, which_stub

ORCH = "orch"
ME = "builder-plan-x"


def herdr_listing(monkeypatch, *names):
    """A herdr that lists these agents; without a name at all it lists none."""
    monkeypatch.setattr("shutil.which", which_stub(True))
    reply = {"result": {"agents": [{"name": name} for name in names]}}
    return Herdr(runner=FakeProc(replies={("agent", "list"): reply}))


def silent_herdr(monkeypatch):
    monkeypatch.setattr("shutil.which", which_stub(False))
    return Herdr()


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


def created(root, task, *, to_agent=ME, at="2026-12-30T10:00:00Z", **payload):
    payload = {"to_agent": to_agent, "description": "build it", **payload}
    append(task, "created", ORCH, payload, orders=state_dir(root), at=at)


def test_a_row_carries_the_order_and_its_newest_message(monkeypatch, root):
    created(root, "o-1", plan="x", step="implement", plan_task="3", after="o-0")
    append(
        "o-1",
        "note",
        ME,
        {"message": "tests written"},
        orders=state_dir(root),
        at="2026-12-30T10:05:00Z",
    )
    assert overview(root=root, herdr=herdr_listing(monkeypatch, ME)) == {
        "ok": True,
        "repo": "repo",
        "orders": [
            {
                "task_id": "o-1",
                "run": "x",
                "step": "implement",
                "plan_task": "3",
                "target": None,
                "to_agent": ME,
                "model": None,
                "effort": None,
                "after": "o-0",
                "created_at": "2026-12-30T10:00:00Z",
                "updated_at": "2026-12-30T10:05:00Z",
                "last_message": "tests written",
                "verdict": None,
                "agent_alive": True,
                "state": "created",
            }
        ],
    }


def test_the_verdict_is_the_one_of_the_wait_mode(monkeypatch, root):
    """Only a completed order has one, and only on the first line of its message."""
    for task, kind, message in (
        ("o-1", "completed", "VERDIKT: reject\nno test"),
        ("o-2", "completed", "done\nVERDIKT: result"),
        ("o-3", "failed", "VERDIKT: result"),
    ):
        created(root, task)
        append(task, kind, ME, {"message": message}, orders=state_dir(root))
    rows = overview(root=root, herdr=herdr_listing(monkeypatch))["orders"]
    assert {row["task_id"]: row["verdict"] for row in rows} == {
        "o-1": "reject",
        "o-2": None,
        "o-3": None,
    }


def test_a_missing_agent_differs_from_a_silent_herdr(monkeypatch, root):
    created(root, "o-1")
    assert (
        overview(root=root, herdr=herdr_listing(monkeypatch))["orders"][0]["agent_alive"] is False
    )
    assert overview(root=root, herdr=silent_herdr(monkeypatch))["orders"][0]["agent_alive"] is None


def test_the_agents_are_listed_after_the_log_was_read(monkeypatch, root):
    """A worker that starts in between has its order in the log and must count as alive."""
    created(root, "o-1")
    steps = []
    read, listed = module.view_of, module.live_agents
    monkeypatch.setattr(module, "view_of", lambda *a, **k: (steps.append("log"), read(*a, **k))[1])
    monkeypatch.setattr(module, "live_agents", lambda h: (steps.append("agents"), listed(h))[1])
    overview(root=root, herdr=silent_herdr(monkeypatch))
    assert steps == ["log", "agents"]


def test_a_damaged_order_hides_no_other(monkeypatch, root):
    created(root, "o-1")
    created(root, "o-2")
    (path,) = (state_dir(root) / "o-1" / "events").glob("*.json")
    path.write_bytes(path.read_bytes() + b" ")
    good, bad = overview(root=root, herdr=silent_herdr(monkeypatch))["orders"]
    assert (good["task_id"], good["state"]) == ("o-2", "created")
    assert bad["task_id"] == "o-1" and bad["error"].startswith("chain_broken")
    assert "state" not in bad


def test_it_writes_nothing(monkeypatch, tmp_path, root):
    answer = overview(root=root, herdr=silent_herdr(monkeypatch))
    assert answer == {"ok": True, "repo": "repo", "orders": []}
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("content", [None, "", "\n"])
def test_a_missing_or_empty_marker_stays_as_it_is(monkeypatch, root, content):
    created(root, "o-1")
    home = state_dir(root).parent
    marker = home / "root"
    marker.unlink()
    if content is not None:
        marker.write_text(content, encoding="utf-8")
    listed = sorted(home.rglob("*"))
    rows = overview(root=root, herdr=silent_herdr(monkeypatch))["orders"]
    assert [row["task_id"] for row in rows] == ["o-1"]
    assert sorted(home.rglob("*")) == listed
    assert content is None or marker.read_text(encoding="utf-8") == content


def test_a_marker_of_another_repository_is_still_a_mismatch(monkeypatch, root):
    (state_dir(root).parent / "root").write_text("/elsewhere/repo\n", encoding="utf-8")
    with pytest.raises(OrderLogError, match="^state_root_mismatch"):
        overview(root=root, herdr=silent_herdr(monkeypatch))


@pytest.fixture
def cli(monkeypatch, capsys, root):
    monkeypatch.setattr("shutil.which", which_stub(False))
    monkeypatch.setattr(module, "canonical_root", lambda: root)

    def run(*argv):
        assert module.main(list(argv)) == 0
        return json.loads(capsys.readouterr().out)

    return run


def test_main_prints_one_line_and_refuses_what_it_does_not_know(cli):
    assert cli() == {"ok": True, "repo": "repo", "orders": []}
    for argv in (["--all"], ["--run"], ["--run", "x", "--task", "o-1"]):
        assert cli(*argv)["error"].startswith("usage_error: ")


def test_run_and_task_show_only_that(cli, root):
    created(root, "o-1", plan="x", step="plan")
    created(root, "o-2", plan="y", step="plan")
    created(root, "o-3", plan="x", step="implement")
    created(root, "o-4")
    for argv, found in (
        ([], ["o-4", "o-3", "o-2", "o-1"]),
        (["--run", "x"], ["o-3", "o-1"]),
        (["--task", "o-4"], ["o-4"]),
    ):
        answer = cli(*argv)
        assert answer["ok"] is True and "damaged" not in answer
        assert [row["task_id"] for row in answer["orders"]] == found


def test_a_run_or_a_task_nobody_knows_is_an_error_that_names_it(cli, root):
    created(root, "o-1", plan="x", step="plan")
    assert cli("--run", "z") == {"ok": False, "repo": "repo", "error": "run_not_found: z"}
    assert cli("--task", "o-9") == {"ok": False, "repo": "repo", "error": "task_not_found: o-9"}


def test_a_damaged_order_is_named_beside_the_run_it_may_belong_to(cli, root):
    created(root, "o-1", plan="x", step="plan")
    created(root, "o-2", plan="x", step="plan")
    (path,) = (state_dir(root) / "o-1" / "events").glob("*.json")
    path.write_bytes(path.read_bytes() + b" ")
    answer = cli("--run", "x")
    assert [row["task_id"] for row in answer["orders"]] == ["o-2"] and answer["damaged"] == ["o-1"]
    assert cli("--task", "o-1")["orders"][0]["error"].startswith("chain_broken")
