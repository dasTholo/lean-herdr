"""The target of a run: from the cards' branch tags into the log, and from there everywhere."""

import json

import pytest

from lean_herdr.board.config import board_paths
from lean_herdr.board.overview import all_views, view_of
from lean_herdr.board.runs import read_runs
from lean_herdr.board.todo import Todo
from lean_herdr.orders.ordercmd import OrderRequest, create_order
from lean_herdr.orders.orderlog import append, read_events, state_dir
from lean_herdr.orders.orders import fold
from lean_herdr.orders.report import order_text
from lean_herdr.plan.adopt import adopt
from lean_herdr.plan.landcfg import LandSettings, land_settings
from lean_herdr.plan.plan import PlanError
from lean_herdr.plan.plancmd import compose_brief, next_result, prereview_input
from lean_herdr.plan.target import for_worktree, of_checkout, of_run, plan_orders, resolve
from lean_herdr.settings import SettingsError, project_settings, settings_for
from tests.doubles import Completed, write_vault
from tests.gitrepo import SPEC, GitRepo
from tests.test_plancmd import PLAN_FILE

VAULT = """\
[land.repo]
work = "dev"

[board.repo]
todo = "Todo.md"
archive = "Archive.md"
solo = "Solo.md"
"""


class World:
    """`repo` with `main` and `dev`; the spec and the plan branch come from `dev`, as here."""

    def __init__(self, tmp_path, monkeypatch):
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
        self.vault = write_vault(monkeypatch, tmp_path, VAULT).parents[2]
        (self.vault / "Archive.md").write_text("", encoding="utf-8")
        self.cards()
        self.repo = GitRepo(tmp_path / "repo", tasks="[b-1, b-2]")
        self.root = self.repo.root
        self.repo.git("branch", "dev")
        self.log = state_dir(self.root)

    def cards(self, one="", two=""):
        text = f"# Shop\n- [ ] One {one}  [id:: b-1]\n- [ ] Two {two}  [id:: b-2]\n"
        (self.vault / "Todo.md").write_text(text, encoding="utf-8")

    def order(self, step="plan", spec=SPEC, **more):
        plan = more.pop("plan", "shop")
        request = OrderRequest(to_agent="w", message="x", plan=plan, step=step, spec=spec, **more)
        return create_order(request, root=self.root)

    def runs(self):
        return read_runs(all_views(orders_dir=self.log), {}, root=self.root, runner=self.repo)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _name: None)
    return World(tmp_path, monkeypatch)


# -- the settings


def test_without_a_table_both_branches_are_main(monkeypatch, tmp_path):
    assert land_settings("repo") == LandSettings("main", "main")
    write_vault(monkeypatch, tmp_path, "[land.other]\nwork = 'dev'\n")
    assert land_settings("repo") == LandSettings("main", "main")
    assert land_settings("other") == LandSettings("dev", "main")


@pytest.mark.parametrize(
    "text",
    ["land = 1", "land.repo = 1", "land.repo.wrok = 'x'", "land.repo.work = 1",
     "land.repo.main = ''", "land.repo.work = '-x'", "land.repo.work = 'a b'"],
)  # fmt: skip
def test_a_wrong_table_is_named_with_its_file(monkeypatch, tmp_path, text):
    path = write_vault(monkeypatch, tmp_path, text + "\n")
    with pytest.raises(SettingsError) as caught:
        land_settings("repo")
    assert str(path) in str(caught.value)


def test_the_table_in_the_repository_is_an_error(tmp_path):
    path = tmp_path / ".lean-ctx" / "lean-herdr" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_text("[land.repo]\nwork = 'x'\n")
    with pytest.raises(SettingsError, match="vault"):
        settings_for("builder", project_settings(tmp_path))


@pytest.mark.parametrize("tag", ["branch", "#", "#7", "#a b", "#a/", "#lh", "#lh/x", 5])
def test_a_wrong_branch_tag_is_named(monkeypatch, tmp_path, tag):
    write_vault(monkeypatch, tmp_path, f"{VAULT}branch_tag = {json.dumps(tag)}\n")
    with pytest.raises(SettingsError, match="branch_tag"):
        board_paths("repo")


def test_a_cards_branch_tags(monkeypatch, tmp_path):
    todo = Todo(
        "- [ ] a #branch/feat/x  [id:: a-1]\n"
        "- [ ] b `#branch/no` x#branch/no #branches/no  [id:: a-2] #branch/y\n"
        "- [ ] c #branch/p #branch/q  [id:: a-3]\n"
    )
    assert todo.branch_tags("#branch") == {"a-1": ("feat/x",), "a-2": ("y",), "a-3": ("p", "q")}
    assert Todo("- [ ] a #Branch/Feat/X  [id:: a-1]\n").branch_tags("#branch") == {
        "a-1": ("Feat/X",)
    }, "git tells Feat/X from feat/x"
    write_vault(monkeypatch, tmp_path, f'{VAULT}branch_tag = "#into"\n')
    paths = board_paths("repo")
    assert paths is not None and paths.branch_tag == "#into"


# -- resolving


def test_without_a_tag_the_target_is_the_work_branch(world):
    assert resolve(world.root, SPEC, runner=world.repo) == "dev"


def test_the_tag_of_the_cards_names_the_target(world):
    world.repo.git("branch", "feat/big")
    world.cards("#branch/feat/big", "#branch/feat/big")
    assert resolve(world.root, SPEC, runner=world.repo) == "feat/big"


@pytest.mark.parametrize("cards", [("#branch/a #branch/b", ""), ("#branch/a", "")])
def test_two_targets_in_one_run_are_a_conflict(world, cards):
    world.repo.git("branch", "a")
    world.repo.git("branch", "b")
    world.cards(*cards)
    with pytest.raises(PlanError, match="branch_conflict"):
        resolve(world.root, SPEC, runner=world.repo)
    answer = world.order()
    assert answer["ok"] is False and answer["error"].startswith("branch_conflict: ")
    assert plan_orders("shop", orders_dir=world.log) == []


def test_a_target_that_does_not_exist_is_refused_and_not_created(world):
    world.cards("#branch/gone", "#branch/gone")
    assert world.order()["error"].startswith("no_target_branch: ")
    assert world.repo.git("branch", "--list", "gone") == ""


def test_a_git_that_fails_names_no_target(world):
    """Read as a missing spec, the run would go to the work branch whatever its cards say."""

    def runner(cmd, **kwargs):
        if cmd[1] == "show":
            return Completed(returncode=128, stderr="fatal: bad object")
        return world.repo(cmd, **kwargs)

    with pytest.raises(PlanError, match=r"^git_failed: .*: fatal: bad object$"):
        resolve(world.root, SPEC, runner=runner)


def test_a_spec_that_stands_on_the_feature_branch_alone_is_found(world):
    world.repo.git("switch", "-q", "-c", "feat/big")
    world.repo.write("docs/specs/big.md", "---\ntasks: [b-1]\n---\n")
    world.repo.commit()
    world.repo.git("switch", "-q", "main")
    world.cards("#branch/feat/big")
    assert resolve(world.root, "docs/specs/big.md", runner=world.repo) == "feat/big"


def test_a_spec_no_branch_carries_starts_no_run(world):
    """Its cards name the target, so without it nobody knows where the run goes."""
    world.repo.git("branch", "feat/big")
    world.cards("#branch/feat/big")
    for start in (resolve, lambda root, spec, **kw: for_worktree(root, "plan/shop", spec, **kw)):
        with pytest.raises(PlanError) as caught:
            start(world.root, "docs/specs/none.md", runner=world.repo)
        assert str(caught.value) == "no_spec: no docs/specs/none.md on dev or feat/big"
    answer = world.order(spec="docs/specs/none.md")
    assert answer["ok"] is False and answer["error"].startswith("no_spec: ")
    assert plan_orders("shop", orders_dir=world.log) == []


def test_a_todo_that_cannot_be_read_stops_the_run_and_quotes_nothing(world):
    (world.vault / "Todo.md").write_bytes(b"\xff secret")
    assert world.order()["error"] == "todo_unreadable: UnicodeDecodeError"


# -- the log


def test_the_first_order_records_the_target_and_a_later_tag_moves_nothing(world):
    assert world.order()["target"] == "dev"
    world.repo.git("branch", "other")
    world.cards("#branch/other", "#branch/other")
    assert world.order("plan-review", spec=None)["target"] == "dev"
    assert [o.target for o in plan_orders("shop", orders_dir=world.log)] == ["dev", "dev"]
    runs = world.runs()
    assert runs.recorded == {"shop": "dev"} and runs.by_task["b-1"].into == "dev"


def test_an_order_canceled_before_its_start_names_no_target(world):
    """The spec was wrong, say. The run starts anew with the next order, wherever that goes."""
    first = world.order()
    assert first["target"] == "dev"
    append(first["task_id"], "canceled", "orch", {"message": "no"}, orders=world.log)
    world.repo.git("branch", "feat/big")
    world.cards("#branch/feat/big", "#branch/feat/big")
    with pytest.raises(PlanError, match="--spec"):
        for_worktree(world.root, "plan/shop", None, runner=world.repo)
    started = for_worktree(world.root, "plan/shop", SPEC, runner=world.repo)
    assert started == ("feat/big", "feat/big")
    assert world.order()["target"] == "feat/big"
    answer = next_result(world.root, "shop", {}, orders_dir=world.log, runner=world.repo)
    assert answer["target"] == "feat/big"
    assert world.runs().recorded == {"shop": "feat/big"}


def test_the_board_reports_a_tag_that_changed(world):
    from lean_herdr.board.board import all_warnings, look

    world.order()
    world.repo.git("branch", "other")
    world.cards("#branch/other", "#branch/other")
    paths = board_paths("repo")
    assert paths is not None
    state = look(paths, all_views(orders_dir=world.log), root=world.root, runner=world.repo)
    state.todo = Todo(paths.todo.read_text(encoding="utf-8"))
    said = "target_changed: shop stays on dev, its cards name other"
    assert said in all_warnings(state, None) and said in all_warnings(state, "shop")
    assert said not in all_warnings(state, "x")


def test_a_single_order_goes_to_the_work_branch(world):
    answer = world.order(None, spec=None, plan=None)
    assert answer["target"] == "dev"
    row = view_of(answer["task_id"], orders_dir=world.log, agents=None).row
    assert row["target"] == "dev"


def old_order(world, state="created"):
    """An order from before the target was recorded."""
    given = {"to_agent": "w", "description": "x", "plan": "shop", "step": "plan", "spec": SPEC}
    append("o-1", "created", "orch", given, orders=world.log)


@pytest.mark.parametrize("branch", ["dev", "main"])
def test_an_older_run_is_done_once_work_or_main_carries_it(world, branch):
    old_order(world)
    assert world.order("plan-review", spec=None)["target"] is None, "it stays an older run"
    assert "done" not in next_result(
        world.root, "shop", {}, orders_dir=world.log, runner=world.repo
    )
    world.repo.git("branch", "-f", "elsewhere", "plan/shop")
    world.repo.git("switch", "-q", branch)
    world.repo.git("merge", "-q", "--ff-only", "plan/shop")
    answer = next_result(world.root, "shop", {}, orders_dir=world.log, runner=world.repo)
    assert answer == {"ok": True, "target": "dev", "done": True}


def test_a_run_is_done_in_its_target_alone_and_its_card_waits_for_main_on_origin(world):
    world.order()
    world.repo.git("branch", "-f", "main-too", "plan/shop")
    world.repo.git("update-ref", "refs/remotes/origin/main", "main")
    world.repo.git("merge", "-q", "--ff-only", "plan/shop")  # into main, not into dev
    answer = next_result(world.root, "shop", {}, orders_dir=world.log, runner=world.repo)
    assert "done" not in answer and answer["target"] == "dev"
    world.repo.git("branch", "-f", "dev", "plan/shop")
    answer = next_result(world.root, "shop", {}, orders_dir=world.log, runner=world.repo)
    assert answer["done"] is True
    assert world.runs().by_task["b-1"].target == "a"
    world.repo.git("update-ref", "refs/remotes/origin/main", "plan/shop")
    assert world.runs().by_task["b-1"].target == "x"


def test_adopt_records_the_target_and_looks_there_for_the_plan(world):
    answer = adopt(world.root, "shop", SPEC, {}, [], orders_dir=world.log, runner=world.repo)
    assert answer["ok"] is True and answer["target"] == "dev"
    orders = plan_orders("shop", orders_dir=world.log)
    assert of_run(orders, LandSettings("x", "main")).branch == "dev"
    world.repo.git("branch", "-f", "dev", "plan/shop")
    answer = adopt(world.root, "shop", SPEC, {}, orders, orders_dir=world.log, runner=world.repo)
    assert answer["error"].startswith("plan_merged: dev ")


# -- the worker


def test_a_runs_branch_starts_from_its_target_and_a_single_one_as_ever(world):
    assert for_worktree(world.root, "plan/shop", SPEC, runner=world.repo) == ("dev", "dev")
    with pytest.raises(PlanError, match="--spec"):
        for_worktree(world.root, "plan/shop", None, runner=world.repo)
    world.order()
    assert for_worktree(world.root, "plan/shop", None, runner=world.repo) == ("dev", "dev")
    assert for_worktree(world.root, "feat/x", None) == ("dev", "@")
    assert for_worktree(world.root, None, None) == ("dev", "@")


def test_a_checkout_is_measured_from_the_target_of_its_run(world, tmp_path):
    tree = tmp_path / "tree"
    world.repo.git("worktree", "add", "-q", str(tree), "plan/shop")
    assert of_checkout(tree) == "dev", "a run without an order goes to the work branch"
    world.repo.git("branch", "feat/big")
    world.cards("#branch/feat/big", "#branch/feat/big")
    world.order()
    assert of_checkout(tree) == of_checkout(tree / "docs") == "feat/big"
    assert of_checkout(world.root) == "dev", "no run, so the work branch"


def test_without_the_work_branch_nobody_named_one(world):
    world.repo.git("branch", "-D", "dev")
    assert of_checkout(world.root) is None


def test_the_order_names_branch_target_and_worktree(world, tmp_path):
    tree = tmp_path / "tree"
    world.repo.git("worktree", "add", "-q", str(tree), "plan/shop")
    task = world.order()["task_id"]
    text = order_text(
        fold(read_events(task, orders=world.log)), orders_dir=world.log, cwd=world.root
    )
    assert f"branch: plan/shop, target: dev, worktree: {tree}" in text
    assert "`wt step diff dev`" in text


def test_the_first_brief_puts_a_spec_the_branch_lacks_into_the_worktree(world, tmp_path):
    world.repo.git("switch", "-q", "dev")
    world.repo.write("docs/specs/new.md", "---\ntasks: [b-1]\n---\nnew\n")
    world.repo.commit()
    world.repo.git("switch", "-q", "main")
    tree = tmp_path / "tree"
    world.repo.git("worktree", "add", "-q", str(tree), "plan/shop")
    task = world.order(spec="docs/specs/new.md")["task_id"]
    order = fold(read_events(task, orders=world.log))

    def runner(cmd, **kwargs):
        if cmd[:2] == ["lean-md", "render"]:
            cmd = ["git", "version"]
        return world.repo(cmd, **kwargs)

    def brief():
        return compose_brief(
            order, root=world.root, cwd=tree, orders_dir=world.log, data={}, runner=runner
        )

    assert "`docs/specs/new.md` is new on this branch" in brief()
    copy = tree / "docs/specs/new.md"
    assert copy.read_text(encoding="utf-8").endswith("new\n")
    copy.write_text("changed")
    assert "is new on this branch" in brief() and copy.read_text() == "changed"
    world.repo.git("-C", str(tree), "add", "-A")
    world.repo.git("-C", str(tree), "commit", "-q", "-m", "x")
    assert "is new on this branch" not in brief()


def test_the_judge_of_a_plan_reads_the_diff_since_the_target(world):
    order = fold(read_events(world.order()["task_id"], orders=world.log))
    chosen = prereview_input(
        order, root=world.root, branch=None, worktree_list={}, runner=world.repo
    )
    assert chosen.base == "dev" and "# Shop" in chosen.order
    assert PLAN_FILE.endswith("shop.lmd.md")


def test_a_broken_table_costs_the_judge_and_not_the_finished_order(world, monkeypatch, tmp_path):
    order = fold(read_events(world.order()["task_id"], orders=world.log))
    write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
    chosen = prereview_input(
        order, root=world.root, branch=None, worktree_list={}, runner=world.repo
    )
    assert chosen.skip == "config_error"


@pytest.mark.parametrize("ref", ["refs/heads/dev", "refs/remotes/origin/dev"])
def test_a_run_is_done_once_its_target_carries_it_here_or_on_origin(tmp_path, ref):
    repo, log = GitRepo(tmp_path / "repo"), tmp_path / "orders"
    repo.git("branch", "dev")
    given = {"to_agent": "w", "plan": "shop", "step": "plan", "spec": SPEC, "target": "dev"}
    append("o-1", "created", "orch", given, orders=log)

    def answer():
        return next_result(repo.root, "shop", {}, orders_dir=log, runner=repo)

    repo.git("update-ref", "refs/remotes/origin/main", "plan/shop")
    assert "done" not in answer(), "another branch of origin is not the target"
    repo.git("update-ref", ref, "plan/shop")
    assert answer() == {"ok": True, "target": "dev", "done": True}
