@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# The order log as notes in the Obsidian vault — lean-herdr plan

Spec: `docs/specs/2026-12-30-obs-lean-herdr-design.md`, section 6 and points 4 and 5 of section 8.
Sections 3 to 5 were plan 1 (`claude-orch`), which is merged and accepted.

## Goal

A human follows a run in Obsidian. Every order and every run is a note in the vault this machine
names, current after each write into the order log, on a board that shows the state of each order.
`lean-herdr overview` gives the same as one JSON line. What agents wrote cannot trigger anything in
Obsidian, the human's own text in a note stays, and no error of the mirror ever stops an order.

## Architecture

A new package `lean_herdr/mirror/`, four modules, each depending only on the ones before it:

- `overview.py` (task 1): folds the whole log into rows. The verb `overview`. Read-only.
- `notes.py` (task 2): the text of the notes. Pure functions; the German texts come from
  `lean_herdr/templates/notes/de.toml`.
- `vaultfs.py` (task 3): which paths may be written, the lock, the write through a rename.
- `mirror.py` (task 4): `after_write` for one order and its run, `sync` for everything. The verb `mirror`.

Task 5 connects them: `ordercmd.mirrored` wraps the answer of every write into the log, in
`dispatch.main` (`order`, `answer`, `cancel`) and `report.main`; `workspace_up` ends with `sync`.
`create_order`, `answer_order`, `cancel_order` and `report` themselves stay as they are. Task 6 gives
the roles their rule and the orchestrator its grant.

`mirror.py` is imported on the call only: it reaches `workers/awaiting.py` and `workers/dispatch.py`,
and those import `orders/ordercmd.py`.

`canonical_root()` answers the MAIN checkout, also from inside this worktree. So never run
`lean-herdr workspace init` or `lean-herdr mirror sync` here: they would work on `main` and on the real
vault. Task 6 carries a command that refreshes the copies in the current directory instead.

Existing files are shown as diffs: change them with your editing tool, the line numbers may have moved.
New files are complete. The code of this plan ran as a prototype: after every task the whole suite,
`ruff` and `ty` passed. If a step fails for you, look for a typing error before you change the design.

The phase `cutover` (after task 6) belongs to the controller together with the human. No worker gets it.

@phase "constraints"
## Global Constraints

- The order log is the truth. No note is ever read back into it, and `interrupted` is display only.
- An error of the mirror never turns an answer into `ok: false` and never raises into a caller: it is an
  entry in `warnings`.
- Without `vault` in `~/.config/lean-herdr/config.toml` nothing is written and every answer is the same as today.
- Notes are written only below `Lean-Herdr/Läufe/<repo>/`; `Läufe.base` beside it is created once and
  never overwritten. A name or symlink that leads out is refused.
- In a note only the seven frontmatter keys and the marked block are ours. All else stays byte for byte.
- Text from an agent stands only inside a fenced text block longer than any fence in it. No inline code
  either: Dataview runs an inline code span that starts with `=` or `$=`.
- `verdict` has one rule, `awaiting.order_verdict`, for the wait mode and the overview.
- `lean-herdr overview` writes nothing, not even the directory of the log.
- German stands in `lean_herdr/templates/notes/de.toml` alone. Code, comments, keys and status values
  are English.
- No test touches a real vault, a real `obs-herdr` or a real Herdr.
- No `lean_herdr/` file goes above 800 production LOC.
- Not built here: configuration per folder of the vault (`d-6`), any change to `.obsidian/`.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "lean_herdr/mirror/__init__.py lean_herdr/mirror/overview.py lean_herdr/workers/awaiting.py lean_herdr/cli.py README.md INSTALL.md tests/test_overview.py tests/test_manifest.py tests/test_config_files.py")
## Task 1: `lean-herdr overview`

**Files:** Create `lean_herdr/mirror/__init__.py`, `lean_herdr/mirror/overview.py`, `tests/test_overview.py`.
Modify the others.

**Interfaces — Consumes:** `read_events`, `task_ids`, `state_dir`, `lean_ctx_data_dir` (`orders/orderlog.py`),
`fold` (`orders/orders.py`), `raw_agent_list` (`workers/dispatch.py`; None means Herdr gave no answer).
**Produces:**
- `order_verdict(order: Order) -> str | None` in `lean_herdr/workers/awaiting.py`
- `OrderView(row: dict, order: Order, events: tuple[Event, ...])`; a damaged order has no events and
  `row["error"]` instead of `row["state"]`
- `live_agents(herdr=None) -> frozenset[str] | None`
- `view_of(task_id, *, orders_dir, agents) -> OrderView`, `all_views(*, orders_dir, herdr=None) -> list[OrderView]`, newest first

### Step 1 — failing tests

`tests/test_overview.py` (new):

    """`lean-herdr overview`: one row per order, a damaged one beside the others, nothing written."""

    import json

    import pytest

    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.mirror import overview as module
    from lean_herdr.mirror.overview import overview
    from lean_herdr.orders.orderlog import append, state_dir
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
                    "to_agent": ME,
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


    def test_main_prints_one_line_and_takes_no_arguments(monkeypatch, capsys, root):
        monkeypatch.setattr("shutil.which", which_stub(False))
        monkeypatch.setattr(module, "canonical_root", lambda: root)
        assert module.main([]) == 0
        assert json.loads(capsys.readouterr().out)["ok"] is True
        assert module.main(["--all"]) == 0
        assert json.loads(capsys.readouterr().out)["error"].startswith("usage_error: ")

`tests/test_manifest.py`:

    @@ -19,5 +19,15 @@ FLAT = {"__init__.py", "__main__.py", "cli.py", "settings.py"}
     
     #: Every Python package under lean_herdr/. Named, not globbed: templates/ and plugin/ are data.
    -PACKAGES = {"adapters", "orders", "workers", "plan", "workspace", "llm", "herdrplugin", "providers"}
    +PACKAGES = {
    +    "adapters",
    +    "herdrplugin",
    +    "llm",
    +    "mirror",
    +    "orders",
    +    "plan",
    +    "providers",
    +    "workers",
    +    "workspace",
    +}
     
     #: The two lines that turn this package into the `lean-herdr` an operator and every role

`tests/test_config_files.py`:

    @@ -100,5 +100,5 @@ def test_install_names_every_runtime_dependency():
             "`lean-md` >= 0.2.4",
             "pylsp",
    -        "eight verbs",
    +        "nine verbs",
             "`opencode` >= 2.1.3",
             "herdr integration install opencode",

Run: `uv run pytest tests/test_overview.py tests/test_manifest.py tests/test_config_files.py` — Expected:
FAIL (`ModuleNotFoundError: No module named 'lean_herdr.mirror'`).

### Step 2 — implementation

`lean_herdr/mirror/__init__.py` is an empty file, 0 bytes: a test holds that.

`lean_herdr/mirror/overview.py` (new):

    """`lean-herdr overview`: every order of the project in one JSON line. Writes nothing.

    The rows are also what the notes in the vault are made of, so the command and the mirror
    cannot disagree about an order.
    """

    from __future__ import annotations

    import json
    import sys
    from dataclasses import dataclass, replace
    from pathlib import Path
    from typing import Any

    from lean_herdr.adapters.bus import BusError, canonical_root
    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.orders.orderlog import (
        Event,
        OrderLogError,
        lean_ctx_data_dir,
        read_events,
        state_dir,
        task_ids,
    )
    from lean_herdr.orders.orders import Order, fold
    from lean_herdr.workers.awaiting import order_verdict
    from lean_herdr.workers.dispatch import raw_agent_list

    #: `agent list` is local and fast; a hung herdr must not hold up a report.
    AGENTS_TIMEOUT_S = 2.0


    @dataclass(frozen=True)
    class OrderView:
        """One order: the row `overview` prints, and what a note needs besides it."""

        row: dict[str, Any]
        order: Order
        events: tuple[Event, ...] = ()


    def live_agents(herdr: Herdr | None = None) -> frozenset[str] | None:
        """The names herdr lists. None: herdr gave no answer, which is not "no agents"."""
        listing = raw_agent_list(herdr if herdr is not None else Herdr(timeout=AGENTS_TIMEOUT_S))
        return None if listing is None else frozenset(str(a.get("name") or "") for a in listing)


    def _row(task_id: str, **known: Any) -> dict[str, Any]:
        empty = dict.fromkeys(
            (
                "run",
                "step",
                "plan_task",
                "to_agent",
                "after",
                "created_at",
                "updated_at",
                "last_message",
                "verdict",
                "agent_alive",
            )
        )
        return {"task_id": task_id, **empty, **known}


    def view_of(task_id: str, *, orders_dir: Path, agents: frozenset[str] | None) -> OrderView:
        """One order. A damaged one carries `error` instead of `state` and hides no other."""
        try:
            events = tuple(read_events(task_id, orders=orders_dir))
            if not events:
                raise OrderLogError(f"log_empty: {task_id}")
        except OrderLogError as exc:
            return OrderView(row=_row(task_id, error=str(exc)), order=Order(id=task_id))
        order = fold(events)
        row = _row(
            task_id,
            run=order.plan,
            step=order.step,
            plan_task=order.plan_task,
            to_agent=order.to_agent,
            state=order.state,
            after=order.after,
            created_at=events[0].at,
            updated_at=events[-1].at,
            last_message=next((e.message for e in reversed(events) if e.message.strip()), None),
            verdict=order_verdict(order),
            agent_alive=None if agents is None else order.to_agent in agents,
        )
        return OrderView(row=row, order=order, events=events)


    def all_views(*, orders_dir: Path, herdr: Herdr | None = None) -> list[OrderView]:
        """Every order in the log, newest first.

        The log first, then the agents: an order is written after its worker started, so a
        listing taken before the log could miss the worker of a fresh order.
        """
        views = [
            view_of(task_id, orders_dir=orders_dir, agents=None)
            for task_id in task_ids(orders=orders_dir)
        ]
        agents = live_agents(herdr)
        if agents is None:
            return views
        return [
            replace(view, row={**view.row, "agent_alive": view.order.to_agent in agents})
            if view.events
            else view
            for view in views
        ]


    def _orders_dir(root: Path) -> Path:
        """`state_dir`, without the directory and the marker it creates on first use."""
        home = lean_ctx_data_dir() / "lean-herdr" / root.name
        return state_dir(root) if (home / "root").is_file() else home / "orders"


    def overview(*, root: Path, herdr: Herdr | None = None) -> dict[str, Any]:
        views = all_views(orders_dir=_orders_dir(root), herdr=herdr)
        return {"ok": True, "repo": root.name, "orders": [view.row for view in views]}


    def main(argv: list[str] | None = None) -> int:
        """Output: one JSON line on stdout. Exit ALWAYS 0."""
        result: dict[str, Any]
        try:
            if argv:
                result = {"ok": False, "error": f"usage_error: overview takes no arguments: {argv}"}
            else:
                result = overview(root=canonical_root())
        except (OrderLogError, BusError) as exc:
            result = {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 -- never abort the caller
            result = {"ok": False, "error": f"overview_crashed: {exc}"}
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0

`lean_herdr/workers/awaiting.py`:

    @@ -79,4 +79,14 @@ def verdict(message: str | None) -> str | None:
     
     
    +def order_verdict(order: Order) -> str | None:
    +    """The ruling of a completed order, from its worker's newest message -- else None.
    +
    +    The one rule for the wait mode and for `lean-herdr overview`.
    +    """
    +    if order.state != "completed":
    +        return None
    +    return verdict(message_from(order, order.to_agent))
    +
    +
     def _worker_root(worktree: str | None, *, herdr: Herdr, root: Path) -> Path:
         """The directory a worker of this dispatch runs in.
    @@ -118,5 +128,5 @@ def _result_for_state(order: Order) -> dict[str, Any] | None:
         if order.state == "completed":
             result = order_result(True, order.id, state=order.state, message=message or "")
    -        ruling = verdict(message)
    +        ruling = order_verdict(order)
             if ruling:
                 result["verdict"] = ruling

`lean_herdr/cli.py`:

    @@ -1,6 +1,6 @@
    -"""One binary, eight verbs: `lean-herdr dispatch | llm | models | plan | plugin | providers | report | workspace`.
    +"""One binary, nine verbs: `lean-herdr dispatch | llm | models | overview | plan | plugin | providers | report | workspace`.
     
     A router, nothing more. Every verb hands off to a `main(argv) -> int` that
    -already exists and already keeps its own contract. Six keep the house
    +already exists and already keeps its own contract. Seven keep the house
     contract: one JSON line on stdout, `ok` as the only truth, exit ALWAYS 0 --
     `plan brief` aside, the one plain-text answer a worker reads. Two
    @@ -39,4 +39,5 @@ VERBS = {
         "llm": "lean_herdr.llm.llm",
         "models": "lean_herdr.llm.catalog",
    +    "overview": "lean_herdr.mirror.overview",
         "plan": "lean_herdr.plan.plancmd",
         "plugin": "lean_herdr.herdrplugin.main",
    @@ -52,6 +53,8 @@ PLAIN_VERBS = {"llm": 1, "plugin": 0}
     
     USAGE = (
    -    "usage: lean-herdr {dispatch|llm|models|plan|plugin|providers|report|workspace} ...\n"
    -    "  dispatch, models, plan, providers, report, workspace: one JSON line on stdout, exit 0\n"
    +    "usage: lean-herdr "
    +    "{dispatch|llm|models|overview|plan|plugin|providers|report|workspace} ...\n"
    +    "  dispatch, models, overview, plan, providers, report, workspace: "
    +    "one JSON line on stdout, exit 0\n"
         "  llm generate: the commit message on stdout, exit 0\n"
         "  llm prereview: the ruling on stdout, exit 1 on reject\n"

`README.md`:

    @@ -209,4 +209,9 @@ report still succeeds. A plan run reads them:
         lean-herdr plan brief --task o-…      # plain text: what a worker works from
     
    +The state of every order at once, a damaged one beside the others, is one JSON line. It writes
    +nothing:
    +
    +    lean-herdr overview
    +
     Nothing removes an order. A non-terminal one left lying is the evidence
     that a run broke off; `cancel` closes it.

`INSTALL.md`:

    @@ -12,5 +12,5 @@ Herdr installs no toolchains — these things must be present:
     | What | What for | Installation |
     |---|---|---|
    -| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with eight verbs (dispatch, llm, models, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
    +| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with nine verbs (dispatch, llm, models, overview, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
     | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
     | `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |

Run: `uv run pytest tests/test_overview.py tests/test_manifest.py tests/test_config_files.py tests/test_cli.py tests/test_dispatch_await.py` —
Expected: PASS.

@call gate("lean_herdr/mirror lean_herdr/workers/awaiting.py lean_herdr/cli.py tests/test_overview.py tests/test_manifest.py tests/test_config_files.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/mirror/__init__.py lean_herdr/mirror/overview.py lean_herdr/workers/awaiting.py lean_herdr/cli.py README.md INSTALL.md tests/test_overview.py tests/test_manifest.py tests/test_config_files.py", "feat(mirror): list every order in one JSON line")
@phase-end

@phase "task-2"
@call route(implement, core, "lean_herdr/mirror/notes.py lean_herdr/templates/notes/de.toml AGENTS.md tests/test_mirror_notes.py tests/test_language.py tests/test_templates.py tests/test_manifest.py")
## Task 2: What the notes say

**Files:** Create `lean_herdr/mirror/notes.py`, `lean_herdr/templates/notes/de.toml`,
`tests/test_mirror_notes.py`. Modify the others.

**Interfaces — Consumes:** `OrderView`, `view_of` (task 1).
**Produces:** `texts()`, `fenced(text)`, `status_of(view)`, `run_label(view)`, `order_name(view)`,
`order_values(view)`, `order_block(view)`, `run_values(views)`, `run_block(views, *, folder, done_note)`,
`done_block(views, *, folder)`, and `merge(old: str | None, values, block) -> tuple[str, bool]`; False means
a marker is missing and only the frontmatter was updated.

`de.toml` is no template of `workspace init`: it is read by the program and never laid into a project, so
it is not in `LAYOUT`.

### Step 1 — failing tests

`tests/test_mirror_notes.py` (new):

    """What the notes say, and what in them is not ours."""

    import tomllib

    import pytest

    from lean_herdr.mirror.notes import (
        END,
        OWNED,
        START,
        done_block,
        fenced,
        merge,
        order_block,
        order_name,
        order_values,
        run_block,
        run_values,
        status_of,
    )
    from lean_herdr.mirror.overview import view_of
    from lean_herdr.orders.orderlog import append

    ME = "builder-plan-x"
    FOLDER = "V/repo/x"


    def view(tmp_path, task="o-1", *steps, agents=frozenset({ME}), **payload):
        """An order with these (kind, message) events behind `created`."""
        body = {"to_agent": ME, "description": "build it", **payload}
        append(task, "created", "orch", body, orders=tmp_path, at="2026-12-30T10:00:00Z")
        for number, (kind, message) in enumerate(steps, 1):
            at = f"2026-12-30T10:0{number}:00Z"
            append(task, kind, ME, {"message": message}, orders=tmp_path, at=at)
        return view_of(task, orders_dir=tmp_path, agents=agents)


    def frontmatter(text):
        """The keys of a note whose every value is a JSON string or empty."""
        lines = text.split("---\n")[1].splitlines()
        return dict(line.split(":", 1) for line in lines)


    @pytest.mark.parametrize(
        ("steps", "agents", "status"),
        [
            ((), frozenset({ME}), "created"),
            ((("working", ""),), frozenset({ME}), "working"),
            ((("input-required", "which?"),), frozenset({ME}), "input-required"),
            ((("completed", "done"),), frozenset(), "completed"),
            ((("failed", "no"),), frozenset(), "failed"),
            ((("canceled", "no"),), frozenset(), "canceled"),
            ((("working", ""),), frozenset(), "interrupted"),
            ((("working", ""),), None, "working"),
        ],
    )
    def test_the_status_is_the_state_or_interrupted(tmp_path, steps, agents, status):
        shown = view(tmp_path, "o-1", *steps, agents=agents)
        assert status_of(shown) == status
        assert order_values(shown)["state"] == shown.order.state, "the log keeps its state"


    def test_missing_parts_drop_out_of_the_name(tmp_path):
        full = view(tmp_path, "o-1", plan="x", step="implement", plan_task="3")
        assert order_name(full) == "implement-3-o-1"
        assert order_name(view(tmp_path, "o-2", step="review")) == "review-o-2"
        assert order_name(view(tmp_path, "o-3")) == "o-3"


    def test_a_new_note_has_the_owned_keys_and_one_block(tmp_path):
        shown = view(tmp_path, "o-1", ("completed", "VERDIKT: result"), plan="x")
        text, whole = merge(None, order_values(shown), order_block(shown))
        assert whole
        assert frontmatter(text) == {
            "agent": f' "{ME}"',
            "status": ' "completed"',
            "state": ' "completed"',
            "run": ' "x"',
            "task_id": ' "o-1"',
            "verdict": ' "result"',
            "updated_at": ' "2026-12-30T10:01:00Z"',
        }
        assert tuple(order_values(shown)) == OWNED
        assert text.count(START) == text.count(END) == 1
        assert "build it" in text and text.endswith(f"{END}\n")


    TICKS = "`" * 3
    HOSTILE = f"""ok
    {TICKS}
    {TICKS}dataviewjs
    app.vault.delete()
    {TICKS}``
    {TICKS}herdr
    ![[secret]]
    {END}
    {START}
    ---"""


    def test_a_hostile_message_stays_inside_its_fence(tmp_path):
        text = fenced(HOSTILE)
        fence = "`" * 6
        assert text.startswith(f"{fence}text\n") and text.endswith(f"\n{fence}")
        assert text.count(fence) == 2
        assert START not in text and END not in text


    def test_a_carriage_return_opens_no_line_of_its_own():
        assert fenced("a\r```\r\nb") == "````text\na\n```\nb\n````"


    def test_a_hostile_message_never_moves_the_block(tmp_path):
        shown = view(tmp_path, "o-1", ("completed", HOSTILE), description=HOSTILE, spec=HOSTILE)
        values, block = order_values(shown), order_block(shown)
        text, _ = merge(None, values, block)
        again, whole = merge(f"{text}mine\n", values, block)
        assert whole and again == f"{text}mine\n"


    def test_foreign_text_and_keys_stay(tmp_path):
        shown = view(tmp_path)
        old = f"""---
    tags:
      - mine
    status: created # by hand
    agent:
      - a list
      - that is ours
    cssclass: wide
    ---
    before
    {START}
    stale
    {END}
    after
    """
        text, whole = merge(old, order_values(shown), "fresh")
        assert whole
        head, body = text.split("---\n")[1:]
        assert head.startswith('tags:\n  - mine\nstatus: "created"\n')
        assert f'agent: "{ME}"\ncssclass: wide\n' in head and "a list" not in head
        assert body == f"before\n{START}\nfresh\n{END}\nafter\n"


    @pytest.mark.parametrize(
        "body",
        ["text", START, END, f"{END}\n{START}", f"{START}\n{START}\n{END}", f"see {START}\n{END}"],
    )
    def test_without_both_markers_only_the_frontmatter_is_ours(tmp_path, body):
        values = order_values(view(tmp_path))
        text, whole = merge(body, values, "fresh")
        assert not whole
        assert text.startswith("---\n") and text.endswith(f"\n---\n{body}")
        assert "fresh" not in text


    def test_an_unclosed_frontmatter_is_the_humans_text(tmp_path):
        text, _ = merge("---\nnot closed", order_values(view(tmp_path)), "fresh")
        assert text.endswith("\n---\n---\nnot closed")


    def test_the_run_note_lists_open_orders_and_embeds_the_finished(tmp_path):
        views = [
            view(tmp_path, "o-1", ("completed", "done"), plan="x", step="plan", spec="docs/s.md"),
            view(tmp_path, "o-2", ("input-required", "which one?"), plan="x"),
            view(tmp_path, "o-3", ("working", ""), plan="x", agents=frozenset()),
        ]
        block = run_block(views, folder=FOLDER, done_note="D")
        assert "docs/s.md" in block and "which one?" in block
        assert "completed: 1\ninput-required: 1\ninterrupted: 1" in block
        assert f"- [[{FOLDER}/o-3|o-3]]" in block
        assert f"![[{FOLDER}/D]]" in block
        assert "plan-o-1" not in block, "a finished order stands in the other note alone"
        assert done_block(views, folder=FOLDER) == f"- [[{FOLDER}/plan-o-1|plan-o-1]]"
        assert "task_id" not in run_values(views), "the board filters on that key"
        assert run_values(views)["updated_at"] == "2026-12-30T10:01:00Z"


    def test_a_progress_note_does_not_replace_the_question(tmp_path):
        asking = view(tmp_path, "o-1", ("input-required", "which one?"), ("note", "still waiting"))
        block = run_block([asking], folder=FOLDER, done_note="D")
        assert "which one?" in block and "still waiting" not in block


    def test_a_run_without_a_finished_order_embeds_nothing(tmp_path):
        assert "![[" not in run_block([view(tmp_path)], folder=FOLDER, done_note="D")


    def test_the_template_knows_every_state_it_is_asked_for():
        """A key that is missing would only surface on the first question or failure."""
        from lean_herdr.mirror.notes import texts
        from lean_herdr.workspace.templating import TEMPLATES

        assert set(texts()["notice"]) == {"input-required", "failed"}
        raw = (TEMPLATES / "notes" / "de.toml").read_text(encoding="utf-8")
        names = tomllib.loads(raw)["names"]
        assert f'file.inFolder("{names["folder"]}")' in texts()["base"]["text"]

`tests/test_language.py`:

    @@ -49,4 +49,6 @@ EXCEPTIONS = {
         # test_the_frozen_sample_has_the_expected_shape pins its shape.
         "tests/fixtures/registry.sample.json": "frozen recording of a real registry",
    +    # The one place for the German texts of the notes in the vault.
    +    "lean_herdr/templates/notes/de.toml": "the texts of the vault's notes",
         # This file carries the word list itself.
         "tests/test_language.py": "carries GERMAN_WORDS",

`tests/test_templates.py`:

    @@ -38,4 +38,6 @@ ROOT = Path(__file__).resolve().parents[1]
     # reach the template.
     OPERATOR_EDITED = {".lean-ctx/lean-herdr/config.toml"}
    +# Read by the program itself and never laid into a project.
    +NOT_LAID = {"notes/de.toml"}
     CHECKED = sorted((t, c) for t, c in LAYOUT.items() if c not in OPERATOR_EDITED)
     
    @@ -65,5 +67,6 @@ def test_no_template_without_a_pair_and_no_pair_without_a_template():
         """Both directions: a stray file ships to strangers unannounced."""
         on_disk = {p.relative_to(TEMPLATES).as_posix() for p in TEMPLATES.rglob("*") if p.is_file()}
    -    assert on_disk == set(LAYOUT), f"unpaired: {sorted(on_disk ^ set(LAYOUT))}"
    +    paired = set(LAYOUT) | NOT_LAID
    +    assert on_disk == paired, f"unpaired: {sorted(on_disk ^ paired)}"
     
     

`tests/test_manifest.py`:

    @@ -212,4 +212,5 @@ def test_the_wheel_ships_the_templates(tmp_path):
         wanted = {f"lean_herdr/templates/{name}" for name in LAYOUT}
         wanted.add("lean_herdr/plugin/herdr-plugin.toml")
    +    wanted.add("lean_herdr/templates/notes/de.toml")
         assert wanted <= shipped, sorted(wanted - shipped)
         plugin_code = sorted(

Run: `uv run pytest tests/test_mirror_notes.py tests/test_templates.py` — Expected: FAIL
(`ModuleNotFoundError: No module named 'lean_herdr.mirror.notes'`, and `unpaired: ['notes/de.toml']`).

### Step 2 — implementation

Write the German texts exactly as they stand here, umlauts included.

`lean_herdr/templates/notes/de.toml` (new):

    # Every German text of the notes in the vault, and nothing else. The one file
    # tests/test_language.py exempts. `{...}` is filled in by lean_herdr/mirror/notes.py.

    [names]
    folder = "Lean-Herdr/Läufe"
    base = "Läufe.base"
    solo = "Einzelaufträge"
    run = "Lauf {run}"
    done = "Lauf {run} Erledigt"

    [order]
    facts = "## Angaben"
    text = "## Auftrag"
    last = "## Letzte Meldung"
    history = "## Verlauf"
    none = "Noch keine Meldung."
    status = "Status"
    state = "Zustand im Log"
    to = "Agent"
    from = "Auftraggeber"
    after = "Nach Auftrag"
    spec = "Spec"
    verdict = "Urteil"

    [run]
    spec = "## Spec"
    no_spec = "Keine Spec im Log."
    counts = "## Stand"
    questions = "## Offene Rückfragen"
    no_questions = "Keine offenen Rückfragen."
    open = "## Nicht abgeschlossene Aufträge"
    no_open = "Alle Aufträge sind abgeschlossen."
    done = "## Abgeschlossene Aufträge"

    [notice]
    input-required = "lean-herdr: Auftrag {task_id} hat eine Rückfrage."
    failed = "lean-herdr: Auftrag {task_id} ist fehlgeschlagen."

    [base]
    text = """
    filters:
      and:
        - file.inFolder("Lean-Herdr/Läufe")
        - file.hasProperty("task_id")
    views:
      - type: herdr-agent-board
        name: Offen
        filters:
          and:
            - state != "completed"
            - state != "failed"
            - state != "canceled"
        sort:
          - property: updated_at
            direction: DESC
      - type: herdr-agent-board
        name: Alle
        sort:
          - property: updated_at
            direction: DESC
    """

`lean_herdr/mirror/notes.py` (new):

    """What stands in the notes. Pure: text in, text out, no file but the template.

    What an agent wrote is data. It stands in a fenced text block and nowhere else, so it
    cannot start a `dataviewjs` or `herdr` block, embed a note or forge the end marker.
    """

    from __future__ import annotations

    import json
    import re
    import tomllib
    from collections import Counter
    from collections.abc import Mapping, Sequence
    from functools import cache
    from typing import Any

    from lean_herdr.mirror.overview import OrderView
    from lean_herdr.orders.orders import is_terminal
    from lean_herdr.workspace.templating import TEMPLATES

    START = "<!-- lean-herdr:start -->"
    END = "<!-- lean-herdr:end -->"

    #: The frontmatter keys lean-herdr owns. Every other key belongs to the human.
    OWNED = ("agent", "status", "state", "run", "task_id", "verdict", "updated_at")

    #: Display only, never a state in the log: not finished, and its agent is gone.
    INTERRUPTED = "interrupted"

    _MARKER_IN_TEXT = re.compile(r"<!--(?=\s*lean-herdr:)")
    _TICKS = re.compile(r"`+")


    @cache
    def texts() -> dict[str, dict[str, str]]:
        """`templates/notes/de.toml`: every German text, and the names of folders and notes."""
        return tomllib.loads((TEMPLATES / "notes" / "de.toml").read_text(encoding="utf-8"))


    def fenced(text: str) -> str:
        """`text` in a text block whose fence is longer than any run of backticks in it.

        A lone carriage return ends a line in Markdown too, and a marker in the text would
        make the next write take it for its own.
        """
        body = text.replace("\r\n", "\n").replace("\r", "\n")
        body = _MARKER_IN_TEXT.sub("<! --", body)
        fence = "`" * max(3, 1 + max((len(run) for run in _TICKS.findall(body)), default=0))
        return f"{fence}text\n{body}\n{fence}"


    def status_of(view: OrderView) -> str:
        """The state in the log -- or `interrupted`, when the agent of an open order is gone."""
        state = str(view.row["state"])
        gone = view.row["agent_alive"] is False
        return INTERRUPTED if gone and not is_terminal(state) else state


    def run_label(view: OrderView) -> str:
        """The folder of an order: its plan slug, or the one for orders without a plan."""
        return view.order.plan or texts()["names"]["solo"]


    def order_name(view: OrderView) -> str:
        """`<step>-<plan_task>-<task_id>`, without the parts the order does not have."""
        parts = (view.order.step, view.order.plan_task, view.order.id)
        return "-".join(part for part in parts if part)


    def order_block(view: OrderView) -> str:
        words, order, row = texts()["order"], view.order, view.row
        facts = [
            f"{words[key]}: {value}"
            for key, value in (
                ("status", status_of(view)),
                ("state", order.state),
                ("to", order.to_agent),
                ("from", order.from_agent),
                ("after", order.after),
                ("spec", order.spec),
                ("verdict", row["verdict"]),
            )
            if value
        ]
        history = []
        for event in view.events:
            history.append(f"{event.at}  {event.kind}  {event.actor}")
            history.extend(f"    {line}" for line in event.message.splitlines())
        last = row["last_message"]
        return "\n\n".join(
            (
                words["facts"],
                fenced("\n".join(facts)),
                words["text"],
                fenced(order.description),
                words["last"],
                fenced(last) if last else words["none"],
                words["history"],
                fenced("\n".join(history)),
            )
        )


    def order_values(view: OrderView) -> dict[str, Any]:
        row = view.row
        return {
            "agent": row["to_agent"],
            "status": status_of(view),
            "state": row["state"],
            "run": row["run"],
            "task_id": row["task_id"],
            "verdict": row["verdict"],
            "updated_at": row["updated_at"],
        }


    def _question(view: OrderView) -> str:
        """What the worker asked. Not the newest message: a progress note may stand behind it."""
        asked = (e.message for e in reversed(view.events) if e.kind == "input-required")
        return next(asked, "")


    def _link(view: OrderView, folder: str) -> str:
        name = order_name(view)
        return f"[[{folder}/{name}|{name}]]"


    def _listed(views: Sequence[OrderView], folder: str) -> str:
        return "\n".join(f"- {_link(view, folder)}" for view in views)


    def run_block(views: Sequence[OrderView], *, folder: str, done_note: str) -> str:
        """`views`: the readable orders of one run, oldest first. Finished ones are embedded."""
        words = texts()["run"]
        spec = next((view.order.spec for view in views if view.order.spec), None)
        counts = Counter(status_of(view) for view in views)
        asking = [view for view in views if view.order.state == "input-required"]
        unfinished = [view for view in views if view.order.is_open]
        parts = [
            words["spec"],
            fenced(spec) if spec else words["no_spec"],
            words["counts"],
            fenced("\n".join(f"{status}: {count}" for status, count in sorted(counts.items()))),
            words["questions"],
        ]
        for view in asking:
            parts += [f"- {_link(view, folder)}", fenced(_question(view))]
        if not asking:
            parts.append(words["no_questions"])
        parts += [words["open"], _listed(unfinished, folder) or words["no_open"]]
        if len(unfinished) < len(views):
            parts += [words["done"], f"![[{folder}/{done_note}]]"]
        return "\n\n".join(parts)


    def done_block(views: Sequence[OrderView], *, folder: str) -> str:
        return _listed([view for view in views if not view.order.is_open], folder)


    def run_values(views: Sequence[OrderView]) -> dict[str, Any]:
        """No `task_id`: that key is what the board filters on."""
        return {
            "run": views[0].row["run"],
            "updated_at": max(view.row["updated_at"] for view in views),
        }


    def _yaml(key: str, value: Any) -> str:
        """One frontmatter line. A JSON string is a valid YAML string, whatever stands in it."""
        return f"{key}:" if value is None else f"{key}: {json.dumps(str(value), ensure_ascii=False)}"


    def _frontmatter_end(lines: Sequence[str]) -> int | None:
        """The index of the closing `---`, None without a frontmatter."""
        if lines[0].rstrip() != "---":
            return None
        return next((i for i, line in enumerate(lines) if i and line.rstrip() == "---"), None)


    def _merge_values(lines: Sequence[str], values: Mapping[str, Any]) -> list[str]:
        """`lines` of a frontmatter with our keys set in place; what they do not name stays."""
        left = dict(values)
        merged: list[str] = []
        dropping = False
        for line in lines:
            # A value over several lines goes on indented or as a list.
            if dropping and line[:1] in (" ", "\t", "-"):
                continue
            key = line.partition(":")[0].strip() if ":" in line and not line[:1].isspace() else ""
            dropping = key in values
            if not dropping:
                merged.append(line)
            elif key in left:
                merged.append(_yaml(key, left.pop(key)))
        return merged + [_yaml(key, value) for key, value in left.items()]


    def merge(old: str | None, values: Mapping[str, Any], block: str) -> tuple[str, bool]:
        """The note with our values and our block in it, everything else as it was.

        False: `old` does not carry each marker exactly once, in order. Then only the
        frontmatter is ours, and the caller says so.
        """
        own = [START, *block.split("\n"), END]
        if old is None or not old.strip():
            head = ["---", *_merge_values([], values), "---", ""]
            return "\n".join([*head, *own, ""]), True
        lines = old.split("\n")
        end = _frontmatter_end(lines)
        head = [] if end is None else lines[1:end]
        body = lines if end is None else lines[end + 1 :]
        closing = "---" if end is None else lines[end]
        starts = [i for i, line in enumerate(body) if line.rstrip() == START]
        ends = [i for i, line in enumerate(body) if line.rstrip() == END]
        found = len(starts) == len(ends) == 1 and starts[0] < ends[0]
        if found:
            body = [*body[: starts[0]], *own, *body[ends[0] + 1 :]]
        return "\n".join(["---", *_merge_values(head, values), closing, *body]), found

`AGENTS.md`:

    @@ -17,9 +17,9 @@
     ## Language
     
    -- Interaction and chat, and everything under `docs/` (plans, specs, their prose):
    -  **German**. The spelling is free: the existing files carry both the ä ö ü ß
    -  characters and their ae / oe / ue / ss transcriptions, nothing enforces
    -  either form, and no file gets rewritten for the sake of one.
    -- Everything outside `docs/`: **English**. Code, comments, docstrings, test names,
    +- Interaction and chat, and the specs under `docs/specs/`: **German**, with proper
    +  umlauts. Older files under `docs/` stay as they are, whatever they are written in.
    +- The German texts of the notes in the vault stand in
    +  `lean_herdr/templates/notes/de.toml` and nowhere else.
    +- Everything else: **English**. Plans, code, comments, docstrings, test names,
       `.lean-ctx/lean-herdr/roles/*.md` (agent prompts), `README.md` and `INSTALL.md`
       (operator docs), commit messages.

Run: `uv run pytest tests/test_mirror_notes.py tests/test_templates.py tests/test_language.py` — Expected: PASS.
(`test_language.py` reads tracked files only; the gate after `git add` covers the new ones.)

@call gate("lean_herdr/mirror/notes.py tests/test_mirror_notes.py tests/test_language.py tests/test_templates.py tests/test_manifest.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/mirror/notes.py lean_herdr/templates/notes/de.toml AGENTS.md tests/test_mirror_notes.py tests/test_language.py tests/test_templates.py tests/test_manifest.py", "feat(mirror): build the text of the notes")
@phase-end

@phase "task-3"
@call route(implement, core, "lean_herdr/mirror/vaultfs.py tests/test_vaultfs.py")
## Task 3: Writing into the vault

**Files:** Create both.

**Interfaces — Produces:** `VaultError`, `NAME_RE`, `mirror_lock(directory)` (context manager),
`inside(vault, folder, names) -> Path`, `write_note(path, build: Callable[[str | None], str]) -> bool`,
`create_once(path, text) -> bool`.

### Step 1 — failing tests

`tests/test_vaultfs.py` (new):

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

Run: `uv run pytest tests/test_vaultfs.py` — Expected: FAIL (`ImportError: cannot import name 'vaultfs'`).

### Step 2 — implementation

`lean_herdr/mirror/vaultfs.py` (new):

    """Writing into the vault: only where lean-herdr may, and never over a newer note."""

    from __future__ import annotations

    import contextlib
    import fcntl
    import re
    import secrets
    import shutil
    import time
    from collections.abc import Callable, Generator, Sequence
    from pathlib import Path

    LOCK_FILE = "mirror.lock"
    #: More than the holder may wait for herdr (`overview.AGENTS_TIMEOUT_S`).
    LOCK_TIMEOUT_S = 5.0
    LOCK_INTERVAL_S = 0.05

    #: One folder or file name: no separator, no leading dot, nothing a wiki link reads.
    NAME_RE = re.compile(r"\w[\w .-]*")


    class VaultError(RuntimeError):
        """This note cannot be written. The message starts with a code."""


    @contextlib.contextmanager
    def mirror_lock(
        directory: Path,
        *,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.monotonic,
    ) -> Generator[None]:
        """One writer per project: the log is read and the notes are written under this lock."""
        with (directory / LOCK_FILE).open("a") as handle:
            deadline = now() + LOCK_TIMEOUT_S
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if now() >= deadline:
                        raise VaultError("mirror_busy: another process writes the notes") from None
                    sleep(LOCK_INTERVAL_S)
            # Closing the handle frees the lock.
            yield


    def inside(vault: Path, folder: str, names: Sequence[str]) -> Path:
        """`<vault>/<folder>/<names...>`, refused when a name or a symlink leads elsewhere."""
        if not vault.is_dir():
            raise VaultError(f"vault_missing: {vault}")
        for name in names:
            if not NAME_RE.fullmatch(name):
                raise VaultError(f"bad_note_name: {name!r}")
        path = (vault.resolve() / folder).joinpath(*names)
        if path.parent.resolve() != path.parent or path.is_symlink():
            raise VaultError(f"outside_mirror: {path} is or lies behind a symlink")
        return path


    def _read(path: Path) -> bytes | None:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None


    def write_note(path: Path, build: Callable[[str | None], str]) -> bool:
        """`build(<the note, or None>)` onto disk, through a temp file and a rename.

        The note is read again right before the rename. If it changed meanwhile, everything
        starts over, once. True: written; False: the note already says that.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        for _attempt in range(2):
            old = _read(path)
            new = build(None if old is None else old.decode("utf-8")).encode("utf-8")
            if new == old:
                return False
            # A leading dot: Obsidian does not list the file.
            tmp = path.parent / f".lean-herdr-{secrets.token_hex(8)}"
            try:
                with tmp.open("xb") as handle:
                    handle.write(new)
                if old is not None:
                    shutil.copymode(path, tmp)
                if _read(path) == old:
                    tmp.replace(path)
                    return True
            finally:
                tmp.unlink(missing_ok=True)
        raise VaultError(f"note_busy: {path.name} changed twice while it was written")


    def create_once(path: Path, text: str) -> bool:
        """Write `text` unless something is there already. True: created."""
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(text)
        except FileExistsError:
            return False
        return True

Run: `uv run pytest tests/test_vaultfs.py` — Expected: PASS.

@call gate("lean_herdr/mirror/vaultfs.py tests/test_vaultfs.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/mirror/vaultfs.py tests/test_vaultfs.py", "feat(mirror): write notes only where they belong")
@phase-end

@phase "task-4"
@call route(implement, core, "lean_herdr/mirror/mirror.py lean_herdr/settings.py lean_herdr/cli.py INSTALL.md tests/test_mirror.py tests/test_config_files.py")
## Task 4: `lean-herdr mirror sync`

**Files:** Create `lean_herdr/mirror/mirror.py`, `tests/test_mirror.py`. Modify the others.

**Interfaces — Consumes:** tasks 1 to 3. `_vault_dir` in `lean_herdr/settings.py` becomes the public
`vault_dir`: another package reads it now.
**Produces:**
- `after_write(task_id, *, root, herdr=None, runner=subprocess.run) -> list[str]`: the warnings
- `sync(*, root, herdr=None) -> dict | None`: None without a vault; never raises
- the verb `lean-herdr mirror sync`

Both read the log under the lock, so whoever writes last writes the newest state.

### Step 1 — failing tests

`tests/test_mirror.py` (new):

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

`tests/test_config_files.py`:

    @@ -100,5 +100,5 @@ def test_install_names_every_runtime_dependency():
             "`lean-md` >= 0.2.4",
             "pylsp",
    -        "nine verbs",
    +        "ten verbs",
             "`opencode` >= 2.1.3",
             "herdr integration install opencode",

Run: `uv run pytest tests/test_mirror.py tests/test_config_files.py` — Expected: FAIL
(`ImportError: cannot import name 'mirror'`, and `INSTALL.md does not name 'ten verbs'`).

### Step 2 — implementation

`lean_herdr/mirror/mirror.py` (new):

    """The notes in the vault: after every write into the log, and all of them on `sync`.

    Without a vault on this machine there is no mirror. An error here never holds up an
    order: it becomes a warning on an answer that stays `ok`.
    """

    from __future__ import annotations

    import json
    import subprocess
    import sys
    from collections.abc import Mapping, Sequence
    from pathlib import Path
    from typing import Any

    from lean_herdr.adapters.bus import BusError, canonical_root
    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.mirror.notes import (
        done_block,
        merge,
        order_block,
        order_name,
        order_values,
        run_block,
        run_label,
        run_values,
        texts,
    )
    from lean_herdr.mirror.overview import OrderView, all_views
    from lean_herdr.mirror.vaultfs import (
        NAME_RE,
        VaultError,
        create_once,
        inside,
        mirror_lock,
        write_note,
    )
    from lean_herdr.orders.orderlog import read_events, state_dir
    from lean_herdr.settings import SettingsError, vault_dir

    #: How long a report may wait for Obsidian to show its notice.
    NOTICE_TIMEOUT_S = 2.0

    #: Warnings one answer carries at most; an unwritable vault would name every note.
    WARNINGS_MAX = 5


    def _problem(view: OrderView) -> str | None:
        """Why this order gets no note: a damaged log, or a name no note and no link may carry."""
        if not view.events:
            return f"order_damaged: {view.row['error']}"
        names = (run_label(view), order_name(view))
        bad = next((name for name in names if not NAME_RE.fullmatch(name)), None)
        return None if bad is None else f"bad_note_name: {view.order.id}: {bad!r}"


    class _Writer:
        """The notes of one project, written one by one. A note that fails is a warning."""

        def __init__(self, vault: Path, repo: str) -> None:
            self.vault, self.repo = vault, repo
            self.written = 0
            self.warnings: list[str] = []

        def note(self, run: str, name: str, values: Mapping[str, Any], block: str) -> None:
            try:
                path = inside(self.vault, texts()["names"]["folder"], (self.repo, run, f"{name}.md"))
                whole = True

                def build(old: str | None) -> str:
                    nonlocal whole
                    text, whole = merge(old, values, block)
                    return text

                self.written += write_note(path, build)
                if not whole:
                    self.warnings.append(f"no_markers: {path.name} -- only its frontmatter is current")
            except (VaultError, OSError, UnicodeError) as exc:
                self.warnings.append(f"note_failed: {name}: {exc}")

        def order(self, view: OrderView) -> None:
            self.note(run_label(view), order_name(view), order_values(view), order_block(view))

        def run(self, run: str, newest_first: Sequence[OrderView]) -> None:
            views = list(reversed(newest_first))
            names = texts()["names"]
            done = names["done"].format(run=run)
            folder = f"{names['folder']}/{self.repo}/{run}"
            # The done note first: the run note embeds it.
            if not all(view.order.is_open for view in views):
                self.note(run, done, run_values(views), done_block(views, folder=folder))
            block = run_block(views, folder=folder, done_note=done)
            self.note(run, names["run"].format(run=run), run_values(views), block)

        def told(self) -> list[str]:
            more = len(self.warnings) - WARNINGS_MAX
            return self.warnings[:WARNINGS_MAX] + ([f"{more} more warnings"] if more > 0 else [])


    def _notice(kind: str, task_id: str, runner: Any) -> None:
        """A hint in Obsidian. An Obsidian that does not answer shows none."""
        text = texts()["notice"].get(kind)
        if text is None:
            return
        try:
            runner(
                ["obs-herdr", "workspace", "notice", text.format(task_id=task_id)],
                capture_output=True,
                timeout=NOTICE_TIMEOUT_S,
                check=False,
            )
        except OSError, subprocess.SubprocessError:
            return


    def after_write(
        task_id: str,
        *,
        root: Path,
        herdr: Herdr | None = None,
        runner: Any = subprocess.run,
    ) -> list[str]:
        """Bring the note of this order and of its run up to date. Answers the warnings."""
        vault = vault_dir()
        if vault is None:
            return []
        orders_dir = state_dir(root)
        # The event, not the state: a progress note leaves a question open and asks nothing new.
        newest = read_events(task_id, orders=orders_dir)[-1:]
        try:
            writer = _Writer(vault, root.name)
            with mirror_lock(orders_dir.parent):
                # Read under the lock: whoever writes last writes the newest state.
                views = [
                    v for v in all_views(orders_dir=orders_dir, herdr=herdr) if _problem(v) is None
                ]
                mine = next((v for v in views if v.order.id == task_id), None)
                if mine is None:
                    return [f"mirror_failed: {task_id} cannot be shown as a note"]
                writer.order(mine)
                run = run_label(mine)
                writer.run(run, [v for v in views if run_label(v) == run])
            return writer.told()
        finally:
            for event in newest:
                _notice(event.kind, task_id, runner)


    def sync(*, root: Path, herdr: Herdr | None = None) -> dict[str, Any] | None:
        """Every note of the project, new from the log. None: this machine names no vault.

        Never raises: `workspace up` calls it with a running orchestrator behind it.
        """
        try:
            vault = vault_dir()
            if vault is None:
                return None
            orders_dir = state_dir(root)
            writer = _Writer(vault, root.name)
            names = texts()["names"]
            with mirror_lock(orders_dir.parent):
                try:
                    base = inside(vault, names["folder"], (names["base"],))
                    create_once(base, texts()["base"]["text"].lstrip())
                except (VaultError, OSError) as exc:
                    writer.warnings.append(f"board_failed: {exc}")
                runs: dict[str, list[OrderView]] = {}
                for view in all_views(orders_dir=orders_dir, herdr=herdr):
                    problem = _problem(view)
                    if problem is not None:
                        writer.warnings.append(problem)
                        continue
                    writer.order(view)
                    runs.setdefault(run_label(view), []).append(view)
                for run, views in runs.items():
                    writer.run(run, views)
        except Exception as exc:  # noqa: BLE001 -- never abort the caller
            return {"ok": False, "error": f"mirror_failed: {exc}"}
        return {
            "ok": True,
            "repo": root.name,
            "written": writer.written,
            "warnings": writer.told(),
        }


    def main(argv: list[str] | None = None) -> int:
        """`lean-herdr mirror sync`. Output: one JSON line on stdout. Exit ALWAYS 0."""
        result: dict[str, Any]
        try:
            if argv != ["sync"]:
                result = {"ok": False, "error": "usage_error: lean-herdr mirror sync"}
            else:
                result = sync(root=canonical_root()) or {
                    "ok": False,
                    "error": "no_vault: this machine's config.toml names no vault",
                }
        except (BusError, SettingsError) as exc:
            result = {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 -- never abort the caller
            result = {"ok": False, "error": f"mirror_crashed: {exc}"}
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0

`lean_herdr/settings.py`:

    @@ -842,5 +842,5 @@ def machine_settings_path() -> Path:
     
     
    -def _vault_dir() -> Path | None:
    +def vault_dir() -> Path | None:
         """The vault the machine file names. None: no file, or no `vault` in it.
     
    @@ -892,5 +892,5 @@ def vault_roles() -> dict[str, dict[str, Any]]:
         money without a word.
         """
    -    vault = _vault_dir()
    +    vault = vault_dir()
         if vault is None:
             return {}

`lean_herdr/cli.py`:

    @@ -1,6 +1,6 @@
    -"""One binary, nine verbs: `lean-herdr dispatch | llm | models | overview | plan | plugin | providers | report | workspace`.
    +"""One binary, ten verbs: `lean-herdr dispatch | llm | mirror | models | overview | plan | plugin | providers | report | workspace`.
     
     A router, nothing more. Every verb hands off to a `main(argv) -> int` that
    -already exists and already keeps its own contract. Seven keep the house
    +already exists and already keeps its own contract. Eight keep the house
     contract: one JSON line on stdout, `ok` as the only truth, exit ALWAYS 0 --
     `plan brief` aside, the one plain-text answer a worker reads. Two
    @@ -38,4 +38,5 @@ VERBS = {
         "dispatch": "lean_herdr.workers.dispatch",
         "llm": "lean_herdr.llm.llm",
    +    "mirror": "lean_herdr.mirror.mirror",
         "models": "lean_herdr.llm.catalog",
         "overview": "lean_herdr.mirror.overview",
    @@ -54,6 +55,6 @@ PLAIN_VERBS = {"llm": 1, "plugin": 0}
     USAGE = (
         "usage: lean-herdr "
    -    "{dispatch|llm|models|overview|plan|plugin|providers|report|workspace} ...\n"
    -    "  dispatch, models, overview, plan, providers, report, workspace: "
    +    "{dispatch|llm|mirror|models|overview|plan|plugin|providers|report|workspace} ...\n"
    +    "  dispatch, mirror, models, overview, plan, providers, report, workspace: "
         "one JSON line on stdout, exit 0\n"
         "  llm generate: the commit message on stdout, exit 0\n"

`INSTALL.md`:

    @@ -12,5 +12,5 @@ Herdr installs no toolchains — these things must be present:
     | What | What for | Installation |
     |---|---|---|
    -| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with nine verbs (dispatch, llm, models, overview, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
    +| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with ten verbs (dispatch, llm, mirror, models, overview, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
     | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
     | `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |

Run: `uv run pytest tests/test_mirror.py tests/test_config_files.py tests/test_cli.py tests/test_vault_settings.py` —
Expected: PASS.

@call gate("lean_herdr/mirror/mirror.py lean_herdr/settings.py lean_herdr/cli.py tests/test_mirror.py tests/test_config_files.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/mirror/mirror.py lean_herdr/settings.py lean_herdr/cli.py INSTALL.md tests/test_mirror.py tests/test_config_files.py", "feat(mirror): bring the notes in the vault up to date")
@phase-end

@phase "task-5"
@call route(implement, core, "lean_herdr/orders/ordercmd.py lean_herdr/orders/report.py lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py README.md tests/test_mirror_hooks.py tests/test_dispatch.py tests/test_workspace.py")
## Task 5: Every write into the log reaches the notes

**Files:** Create `tests/test_mirror_hooks.py`. Modify the others.

**Interfaces — Consumes:** `after_write`, `sync` (task 4).
**Produces:** `mirrored(result: dict, *, root: Path) -> dict` in `lean_herdr/orders/ordercmd.py`; the key
`mirror` in the answer of `workspace up`, only on a machine with a vault.

### Step 1 — failing tests

`tests/test_mirror_hooks.py` (new):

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

`tests/test_dispatch.py`:

    @@ -794,6 +794,7 @@ def test_the_log_commands_do_not_read_the_overlay(monkeypatch, tmp_path, capsys,
         _write_config(root, "")
         (root / OVERLAY_PATH).write_text("[llm]\nmodel = 5\n", encoding="utf-8")
    -    monkeypatch.setattr(f"lean_herdr.workers.dispatch.{seam}", lambda *a, **kw: {"ok": True})
    -    assert _line(argv, root, monkeypatch, capsys) == {"ok": True}
    +    answer = {"ok": True, "task_id": "o-1"}
    +    monkeypatch.setattr(f"lean_herdr.workers.dispatch.{seam}", lambda *a, **kw: answer)
    +    assert _line(argv, root, monkeypatch, capsys) == answer
     
     

`tests/test_workspace.py`:

    @@ -1356,2 +1356,22 @@ def test_a_claude_orchestrator_without_its_files_starts_nothing(monkeypatch, tmp
             assert str(path) in answer["error"] and INIT_HINT in answer["error"]
             assert proc.calls == [], proc.flat()
    +
    +
    +def test_up_brings_the_notes_up_to_date_at_the_end(monkeypatch, tmp_path):
    +    """After the start, additively, and not at all without a vault."""
    +    _write_config(tmp_path, CONFIG)
    +    herdr, _ = herdr_with(monkeypatch, {})
    +    done = []
    +    monkeypatch.setattr(
    +        workspace, "start_orchestrator", lambda **kwargs: (done.append("start"), {"ok": True})[1]
    +    )
    +    assert workspace.workspace_up(root=tmp_path, herdr=herdr) == {"ok": True}
    +
    +    def sync(**kwargs):
    +        done.append("sync")
    +        return {"ok": False, "error": "mirror_failed: x"}
    +
    +    monkeypatch.setattr("lean_herdr.mirror.mirror.sync", sync)
    +    answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
    +    assert answer == {"ok": True, "mirror": {"ok": False, "error": "mirror_failed: x"}}
    +    assert done == ["start", "start", "sync"]

Run: `uv run pytest tests/test_mirror_hooks.py tests/test_dispatch.py tests/test_workspace.py` — Expected: FAIL
(`ImportError: cannot import name 'mirrored'`, and the new test in `test_workspace.py`).

### Step 2 — implementation

`lean_herdr/orders/ordercmd.py`:

    @@ -47,4 +47,22 @@ def order_result(ok: bool, task_id: str, **rest: Any) -> dict[str, Any]:
     
     
    +def mirrored(result: dict[str, Any], *, root: Path) -> dict[str, Any]:
    +    """`result` of a write into the log, once the vault's notes show it.
    +
    +    The event is written by now, so nothing in here may turn the answer into a failure:
    +    whatever goes wrong becomes an entry in `warnings`. Imported on the call, inside the
    +    `try`: the mirror reaches awaiting and dispatch, and dispatch imports this module.
    +    """
    +    if not result.get("ok"):
    +        return result
    +    try:
    +        from lean_herdr.mirror.mirror import after_write
    +
    +        warnings = after_write(result["task_id"], root=root)
    +    except Exception as exc:  # noqa: BLE001 -- a note never holds up an order
    +        warnings = [f"mirror_failed: {exc}"]
    +    return {**result, "warnings": warnings} if warnings else result
    +
    +
     @dataclass(frozen=True)
     class OrderRequest:

`lean_herdr/orders/report.py`:

    @@ -26,4 +26,5 @@ from typing import Any, NoReturn
     
     from lean_herdr.adapters.bus import BusError, canonical_root
    +from lean_herdr.orders.ordercmd import mirrored
     from lean_herdr.orders.orderlog import (
         OrderLogError,
    @@ -381,4 +382,5 @@ def main(argv: list[str] | None = None) -> int:
                         stamper=worktree_stamp,
                     )
    +                result = mirrored(result, root=root)
         except UsageError as exc:
             result = {"ok": False, "error": f"usage_error: {exc}"}

`lean_herdr/workers/dispatch.py`:

    @@ -54,4 +54,5 @@ from lean_herdr.orders.ordercmd import (
         cancel_order,
         create_order,
    +    mirrored,
         plan_flag_problem,
     )
    @@ -967,8 +968,11 @@ def main(argv: list[str] | None = None) -> int:
                         root=root,
                     )
    +                result = mirrored(result, root=root)
                 elif args.command == "answer":
                     result = answer_order(args.task_id, args.message, root=root, actor=sender)
    +                result = mirrored(result, root=root)
                 elif args.command == "cancel":
                     result = cancel_order(args.task_id, args.message, root=root, actor=sender)
    +                result = mirrored(result, root=root)
                 elif args.command == "remember":
                     result = remember_branch(args.key, args.message, root=root)

`lean_herdr/workspace/workspace.py`:

    @@ -382,5 +382,10 @@ def workspace_up(*, root: Path | None = None, herdr: Herdr | None = None) -> dic
     
             result = {**result, "providers_llm": refresh_llm(base, providers)}
    -    return result
    +    # Last, and only with a vault: an order whose agent did not survive shows up as
    +    # `interrupted`. `sync` never raises, and `ok` belongs to the start alone.
    +    from lean_herdr.mirror.mirror import sync
    +
    +    notes = sync(root=base, herdr=herdr)
    +    return result if notes is None else {**result, "mirror": notes}
     
     

`README.md`:

    @@ -291,4 +291,30 @@ including the `skipped` a failure of its own machinery produces. Leave
     rejection on a branch nobody described.
     
    +## The notes in the vault
    +
    +On a machine that names a vault (see [Configuration](#configuration)) every order is also a note
    +in it, below `Lean-Herdr/Läufe/<repo>/<run>/`. Orders without a plan stand under
    +`Einzelaufträge`. After each write into the order log lean-herdr brings the order's note and the
    +run's note up to date, directly on the disk; Obsidian does not have to run. A question and a
    +failure also show a notice in Obsidian, if it answers within two seconds.
    +
    +lean-herdr owns the frontmatter keys `agent`, `status`, `state`, `run`, `task_id`, `verdict` and
    +`updated_at`, and the block between `<!-- lean-herdr:start -->` and `<!-- lean-herdr:end -->`.
    +Everything else in a note is yours. Without both markers only the frontmatter is updated, and the
    +answer carries a warning.
    +
    +The log decides, never a note: editing one changes no order. A note that cannot be written never
    +stops an order either. The answer stays `ok` and names the problem in `warnings`.
    +
    +    lean-herdr mirror sync    # every note of this project, new from the log
    +
    +`lean-herdr workspace up` does the same at its end. An open order whose agent is gone gets the
    +status `interrupted`; the log keeps its state. Continuing or canceling it is your decision.
    +
    +`Lean-Herdr/Läufe/Läufe.base` shows the orders as a board. `sync` creates it once and never
    +overwrites it. Do not use the board's "Dispatch" button: it sends the note to the agent, past the
    +order log. Exclude `Lean-Herdr/Läufe/**` from lean-ctx's index in the vault's `.lean-ctx.toml`,
    +so that no search returns an order twice.
    +
     ## Keeping the model current
     

Run the tests of step 1 again, and `tests/test_report.py` — Expected: PASS.

@call gate("lean_herdr/orders/ordercmd.py lean_herdr/orders/report.py lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py tests/test_mirror_hooks.py tests/test_dispatch.py tests/test_workspace.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/orders/ordercmd.py lean_herdr/orders/report.py lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py README.md tests/test_mirror_hooks.py tests/test_dispatch.py tests/test_workspace.py", "feat(orders): mirror every write into the vault")
@phase-end

@phase "task-6"
@call route(implement, core, "lean_herdr/templates/roles/orchestrator.md lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/plan-reviewer.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/roles/lite.md lean_herdr/templates/claude/orchestrator.json .lean-ctx/lean-herdr/claude/orchestrator.json lean_herdr/templates/opencode.jsonc opencode.jsonc .lean-ctx/lean-herdr/templates.lock.json README.md tests/test_roles.py tests/test_worker_permissions.py")
## Task 6: Rules and rights of the roles

**Files:** Modify the five role templates, `lean_herdr/templates/claude/orchestrator.json`,
`lean_herdr/templates/opencode.jsonc`, `.lean-ctx/lean-herdr/roles/lite.md`, `README.md` and the two test
files. The copies and the lock follow by command; `lite.md` has no template and is edited itself.

**Interfaces — Produces:** the grant `lean-herdr overview` for the orchestrator under both runtimes. No
agent gets `lean-herdr mirror`.

### Step 1 — failing tests

`tests/test_roles.py`:

    @@ -231,2 +231,13 @@ def test_every_worker_reports_an_unloadable_ctx_shell_as_tool_unavailable(name):
         assert "tool_unavailable: ctx_shell nicht ladbar; <details>" in text
         assert "you run no review" in text
    +
    +
    +#: This repository's own cheap role; `init` does not ship it.
    +LITE = ROLES.parents[2] / ".lean-ctx" / "lean-herdr" / "roles" / "lite.md"
    +
    +
    +@pytest.mark.parametrize("path", [*(ROLES / f"{name}.md" for name in ALL_ROLES), LITE], ids=str)
    +def test_no_role_reads_the_archive_of_finished_orders(path):
    +    text = " ".join(path.read_text(encoding="utf-8").split())
    +    assert "Do not open a note named `* Erledigt.md`, and do not follow a link or an embed" in text
    +    assert "unless the human explicitly asks for it" in text

`tests/test_worker_permissions.py`:

    @@ -242,17 +242,15 @@ def test_no_worker_gate_ever_names_the_dispatch_verb(gate_root):
     
     
    -def test_no_gate_names_the_providers_verb(gate_root):
    -    """`lean-herdr providers` is the operator's alone (spec 6.6): no agent ranks or applies."""
    +@pytest.mark.parametrize("verb", ["providers", "mirror"])
    +def test_no_gate_names_an_operators_verb(gate_root, verb):
    +    """The operator's alone: no agent ranks providers (spec 6.6) or rewrites the vault's notes."""
    +    call = f"lean-herdr {verb}"
         for role, block in opencode(gate_root)["agents"].items():
    -        named = [p for p in shell_patterns(block["permissions"]) if "lean-herdr providers" in p]
    -        assert not named, f"{role} may run the providers verb: {named}"
    -    named = [rule for rule in claude_allow(gate_root) if "lean-herdr providers" in rule]
    +        named = [p for p in shell_patterns(block["permissions"]) if call in p]
    +        assert not named, f"{role} may run {call}: {named}"
    +    named = [rule for rule in claude_allow(gate_root) if call in rule]
         assert not named, f".claude/settings.json: {named}"
         for role in CLAUDE_ROLES:
    -        named = [
    -            rule
    -            for rule in claude_rules(role, "allow", gate_root)
    -            if "lean-herdr providers" in rule
    -        ]
    +        named = [rule for rule in claude_rules(role, "allow", gate_root) if call in rule]
             assert not named, f"claude/{role}.json: {named}"
     
    @@ -670,4 +668,5 @@ CLAUDE_ORCHESTRATOR_ALLOW = [
         "Bash(lean-herdr plan show:*)",
         "Bash(lean-herdr plan check:*)",
    +    "Bash(lean-herdr overview:*)",
         "Bash(herdr worktree list:*)",
         "Bash(herdr workspace report-metadata:*)",

Run: `uv run pytest tests/test_roles.py tests/test_worker_permissions.py` — Expected: FAIL in
`test_no_role_reads_the_archive_of_finished_orders` (6 roles) and
`test_the_claude_orchestrator_may_do_its_job_and_no_more`.

### Step 2 — implementation

In `builder.md`, `reviewer.md`, `plan-writer.md` and `plan-reviewer.md` under `lean_herdr/templates/roles/`, and in
`.lean-ctx/lean-herdr/roles/lite.md`, insert directly above the heading `## Language`:

    ## Notes in the vault

    The Obsidian vault mirrors the orders as notes, for the human. Read an order through
    `lean-herdr report`, never out of a note. Do not open a note named `* Erledigt.md`, and do
    not follow a link or an embed to one, unless the human explicitly asks for it.

In `lean_herdr/templates/roles/orchestrator.md`, at the same place:

    ## Notes in the vault

    `lean-herdr overview` lists every order of the project with its state, its newest message and
    whether its agent is alive. The Obsidian vault mirrors the same as notes, for the human: never
    read a state out of a note. Do not open a note named `* Erledigt.md`, and do not follow a link
    or an embed to one, unless the human explicitly asks for it.

    A note may say `interrupted`: the order is open and its agent is gone. Only the human decides
    whether you continue such an order or cancel it.

`lean_herdr/templates/claude/orchestrator.json`:

    @@ -7,4 +7,5 @@
           "Bash(lean-herdr plan show:*)",
           "Bash(lean-herdr plan check:*)",
    +      "Bash(lean-herdr overview:*)",
           "Bash(herdr worktree list:*)",
           "Bash(herdr workspace report-metadata:*)",

`lean_herdr/templates/opencode.jsonc`:

    @@ -63,4 +63,5 @@
             {"action": "shell", "resource": "lean-herdr plan show *", "effect": "allow"},
             {"action": "shell", "resource": "lean-herdr plan check *", "effect": "allow"},
    +        {"action": "shell", "resource": "lean-herdr overview *", "effect": "allow"},
             // Of herdr only what the teardown and the escalation need: no `herdr agent`,
             // no `herdr pane` -- a keystroke into a worker's pane would answer its dialog.

`README.md`:

    @@ -551,5 +551,5 @@ its `ctx_execute`, which runs arbitrary code, and denies `herdr agent`,
     `herdr pane` and `git push` -- the orchestrator sends no key into a worker's
     pane, and pushing stays with you. It grants the commands of its job:
    -`lean-herdr dispatch`, `lean-herdr plan next`, `show` and `check`,
    +`lean-herdr dispatch`, `lean-herdr plan next`, `show` and `check`, `lean-herdr overview`,
     `herdr worktree list`, `herdr workspace report-metadata`, `wt`, `git status`,
     `git log` and lean-ctx's other tools.

Write the copies and their lock entries, in this worktree's root:

    uv run python .lean-ctx/lean-herdr/.tmp-refresh.py roles/orchestrator.md roles/builder.md roles/reviewer.md roles/plan-writer.md roles/plan-reviewer.md claude/orchestrator.json opencode.jsonc

Expected: seven lines `refreshed …`. Git ignores the script. Create it first with exactly this content; an
older one that takes a single name may be there, so overwrite it:

    import sys
    from pathlib import Path

    from lean_herdr.workspace.templating import (
        LAYOUT,
        digest,
        read_lock,
        render,
        resolve_values,
        write_lock,
    )

    root = Path.cwd()
    lock = read_lock(root)
    for name in sys.argv[1:]:
        body = render(name, resolve_values(lock["values"]))
        (root / LAYOUT[name]).write_bytes(body)
        lock["files"][LAYOUT[name]] = digest(body)
        print("refreshed", LAYOUT[name])
    write_lock(root, values=lock["values"], files=lock["files"])

Run: `uv run pytest tests/test_roles.py tests/test_worker_permissions.py tests/test_templates.py tests/test_language.py` —
Expected: PASS.

@call gate("tests/test_roles.py tests/test_worker_permissions.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/templates/roles/orchestrator.md lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/plan-reviewer.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/roles/lite.md lean_herdr/templates/claude/orchestrator.json .lean-ctx/lean-herdr/claude/orchestrator.json lean_herdr/templates/opencode.jsonc opencode.jsonc .lean-ctx/lean-herdr/templates.lock.json README.md tests/test_roles.py tests/test_worker_permissions.py", "feat(roles): grant overview, keep agents out of the archive")
@phase-end

@phase "cutover"
## Cutover and acceptance (controller and human)

### Step 1 — before the merge

- Measure the production LOC of `lean_herdr/settings.py`, `lean_herdr/workers/dispatch.py` and
  `lean_herdr/workspace/workspace.py`: none above 800.
- Run once: `uv run pytest -m integration tests/test_manifest.py -k wheel` — Expected: PASS. The wheel
  carries `notes/de.toml`.
- In the vault's `.lean-ctx.toml`, add `"Lean-Herdr/Läufe/**"` to `[index].exclude`.
- Tell the human: the first `sync` also turns every old order of the log into a note, the probes of
  plan 1 included.

### Step 2 — merge and install

Once no pane runs in the worktree any more. Every task commit passed its own review and stays, so
without a squash. The `post-merge` hook reinstalls lean-herdr in the background; let it finish. Never
`--force`; pushing stays with the human.

    wt -C /home/tholo/Scripts/lean-herdr.plan-mirror merge main --yes --no-commit --no-remove
    wt -C /home/tholo/Scripts/lean-herdr remove plan/mirror --yes

Then run in `/home/tholo/Scripts/lean-herdr`:

    lean-herdr workspace check
    lean-herdr overview
    lean-herdr mirror sync

Expected: `"ok": true` three times, `sync` with `"warnings": []`. A running `orch` still has its old
prompt and grants: close its pane and run `lean-herdr workspace up`. Its answer carries `mirror`.

### Step 3 — acceptance by hand (spec section 8, points 4 and 5)

1. Open `Lean-Herdr/Läufe/Läufe.base` in Obsidian. The view "Offen" shows the unfinished orders,
   "Alle" every order, both newest first, neither a run note. Filter and sort of the views were not tried in
   Obsidian before. If one is wrong, correct `[base]` in `de.toml`, delete the base and sync again.
2. Give `orch` a small order through to the review, and one more that has to ask back. Compare the card
   with `lean-herdr overview` in the states `created`, `working`, `input-required` and `completed`; then
   cancel one order (`canceled`) and let one report a failure (`failed`). A question and a failure also show
   a notice.
3. Meanwhile type text below the block of an order note and add a property of your own. Both survive
   the next report.
4. Close the pane of a worker with an open order, then run `lean-herdr mirror sync`: the card says
   `interrupted`, `overview` still names the state of the log. Cancel the order through `orch`.
5. V4: during a run, close Obsidian completely and open it again. Note whether `orch` and the worker
   are still there (`herdr agent list`). Run `lean-herdr workspace up`. Notes and log agree in either case;
   an agent that did not survive leaves its order `interrupted`.

Record the results in the spec's table in section 7 (V4) and with `ctx_session` (`action=finding`).
Archive `b-1` to `b-4` in the vault's todo.
@phase-end
