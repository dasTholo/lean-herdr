@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# Checked landing and effort per role — lean-herdr plan

Spec: `docs/specs/2026-12-30-landen-effort-design.md`

## Goal

`lean-herdr plan land <slug>` takes a finished run to `main` and to GitHub in one call, as far as the
human allowed it in the vault, and names every condition that does not hold before anything
irreversible happens. `lean-herdr scan` finds keys and private words in commits, `lean-herdr guard`
keeps agents from pushing and merging past that command, and every role starts with the effort the
human set.

## Architecture

- Task 1 (`d-9`): `effort` in `RoleSettings`; `workers/dispatch.py` alone knows which efforts a
  runtime takes and how they are passed. `report start` stamps model and effort of the pane.
- Task 2 (`e-7`): new package `lean_herdr/safety/` with `scan.py`, which also holds the one git helper
  (`git`, `commit_of`, `is_ancestor`) that task 4 uses.
- Task 3 (`e-7`): `safety/shellwords.py` takes a command line apart into the programs it starts,
  `safety/guard.py` judges them as a `PreToolUse` hook.
- Task 4 (`e-7`): `plan/land.py` (conditions and steps), `plan/landcfg.py` (`[land.<repo>]` of the
  vault), `plan/landcopy.py` (the command runs from a copy of the package, because its own merge
  reinstalls lean-herdr). Builds on `next_answer` (`plan/plancmd.py`), `close_worktree`
  (`workers/dispatch.py`), the order log and tasks 2 and 3.

The code below was built and tested as a whole on the spec's commit. New files stand here complete,
changes to existing files as diffs against the state the task before left.

@phase "constraints"
## Global Constraints

Safety, for every implementer and every reviewer:

- This run builds a command that pushes. Tests and trials push only to a local repository in a
  temporary directory, never to GitHub. Nobody pushes this repository, nobody uses `--force`.
- Nobody writes to `~/.config`, to `.git/hooks` of the real repository or to the `config.toml` of the
  vault. The human's planning session sets up hooks and values after the merge.
- Nobody but lean-herdr itself writes into the vault; workers do not open it. Do not move board cards
  by hand.
- Nobody runs `lean-herdr workspace up` by hand.
- Nobody runs `plan land` on this repository. The planning session merges this run itself: it changes
  protected files.

From the spec:

- Not part of this plan: working through a board, merging single orders without a plan, protection on
  GitHub's side, effort under opencode, further locks for opencode agents.
- `[land.<repo>]` is read from the vault alone. In the repository's `config.toml` it is an error.
- A finding of the scan names commit, file, line and rule, never the text it found. No test and no
  message prints it.
- `[llm].effort` and `prereview_effort` stay as they are.
- No file under `lean_herdr/` goes above 800 production lines (blank, comment and docstring lines do
  not count).
- German texts for the vault stand in `lean_herdr/templates/notes/de.toml` and nowhere else.
  Everything else is English.

How to work:

- Take the code over exactly, all of it. Copying the blocks out of this file with a small script that
  lies outside the repository is welcome; retyping from memory is not. In a diff the two context
  lines around a change are the anchor, the line numbers are only a hint.
- A new file stands here indented by four spaces: take these four off every line.
- If a block does not fit or a test contradicts it, do not work around it: fix an obvious slip and
  name it in your report, otherwise `lean-herdr report ask`.
- A template under `lean_herdr/templates/` has a checked-in copy and an entry in
  `.lean-ctx/lean-herdr/templates.lock.json`. After changing one run
  `uv run lean-herdr workspace init --update`; never edit the copy or the lock by hand. Its answer
  lists `.lean-ctx/lean-herdr/config.toml` as diverged: expected, that file is the operator's.
- Do not touch `.lean-ctx/lean-md/` or `.lean-ctx/lean-herdr/briefs/`.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, ".lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/overview.py lean_herdr/herdrplugin/handlers.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/settings.py lean_herdr/templates/config.toml lean_herdr/templates/roles/orchestrator.md lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/workspace.py tests/test_dispatch.py tests/test_dispatch_uncovered_paths.py tests/test_effort.py tests/test_overview.py")
## Task 1: effort per role (spec section 5)

**Interfaces — Produces:** `RoleSettings.effort: str`; in `workers/dispatch.py` `CLAUDE_EFFORTS`,
`effort_problem(kind, effort, role) -> str | None`, `agent_args(..., effort="")`; `Order.model` and
`Order.effort` from the first `working` event; `model` and `effort` in the answer of `dispatch` and in
the rows of `overview`.

Decisions that are easy to undo by accident:

- `effort_problem` is the one place that knows a runtime's efforts. opencode answers
  `effort_unsupported`; it never drops the value silently.
- The pane carries `LEAN_HERDR_MODEL` and `LEAN_HERDR_EFFORT`, and `report start` writes them into the
  log. So the log shows what the pane really runs with, also for a worker that was started earlier.
- There is no flag on the command line.

### Step 1 — tests

New file `tests/test_effort.py`:

    """`effort` per role: from the settings to the command line, the answer and the order log."""

    import functools
    import json
    from itertools import pairwise
    from pathlib import Path

    import pytest

    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.board.overview import overview
    from lean_herdr.orders.orderlog import append, read_events, state_dir
    from lean_herdr.orders.orders import fold
    from lean_herdr.orders.report import main as report_main
    from lean_herdr.settings import SETTINGS_PATH, WorkspaceSettings, project_settings, settings_for
    from lean_herdr.workers.dispatch import (
        AGENT_ENV,
        CLAUDE_EFFORTS,
        EFFORT_ENV,
        MODEL_ENV,
        DispatchRequest,
        agent_args,
        dispatch,
        effort_problem,
        main,
    )
    from lean_herdr.workspace import workspace
    from lean_herdr.workspace.checkcmd import workspace_check
    from lean_herdr.workspace.initcmd import workspace_init
    from tests.doubles import (
        FakeProc,
        agent_started,
        run_layout,
        which_stub,
        write_role_fixture,
        write_vault,
    )

    AGENT_ID = "mcp-1-a"


    @pytest.fixture
    def root(tmp_path, monkeypatch):
        repo = tmp_path / "repo"
        write_role_fixture(repo, "builder", "orchestrator")
        monkeypatch.setattr("shutil.which", which_stub(True))
        monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: repo)
        monkeypatch.setattr("lean_herdr.orders.report.canonical_root", lambda *a, **kw: repo)
        return repo


    def config(root, text):
        path = root / SETTINGS_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


    def test_the_vault_beats_the_repository_and_the_role_beats_the_default(root, monkeypatch, tmp_path):
        config(root, '[default]\neffort = "low"\n[roles.builder]\neffort = "medium"\n')
        assert settings_for("reviewer", project_settings(root)).effort == "low"
        assert settings_for("builder", project_settings(root)).effort == "medium"
        write_vault(monkeypatch, tmp_path, '[roles.builder]\neffort = "max"\n')
        assert settings_for("builder", project_settings(root)).effort == "max"


    @pytest.mark.parametrize("effort", CLAUDE_EFFORTS)
    def test_claude_gets_the_effort_on_its_command_line(effort):
        assert effort in ("low", "medium", "high", "xhigh", "max")
        assert effort_problem("claude", effort, "builder") is None
        args = agent_args("claude", "sonnet", Path("/r.md"), "builder", root=Path("/"), effort=effort)
        assert args[:4] == ["--model", "sonnet", "--effort", effort]


    def test_without_an_effort_no_flag_appears():
        assert effort_problem("opencode", "", "builder") is None
        args = agent_args("claude", "sonnet", Path("/r.md"), "builder", root=Path("/"))
        assert "--effort" not in args


    @pytest.mark.parametrize(
        ("kind", "effort", "error"),
        [
            (
                "claude",
                "minimal",
                f"config_error: builder: effort='minimal', allowed: {list(CLAUDE_EFFORTS)}",
            ),
            (
                "opencode",
                "high",
                "effort_unsupported: builder: effort='high', kind='opencode' takes none",
            ),
        ],
    )
    def test_an_effort_the_runtime_cannot_take_starts_nothing(
        root, monkeypatch, capsys, kind, effort, error
    ):
        config(root, f'[roles.builder]\nkind = "{kind}"\nmodel = "m"\neffort = "{effort}"\n')
        monkeypatch.setattr(
            "lean_herdr.workers.dispatch.dispatch", lambda *a, **kw: pytest.fail("started")
        )
        assert main(["builder"]) == 0
        assert json.loads(capsys.readouterr().out) == {"ok": False, "error": error}


    def test_the_answer_names_model_and_effort(root, monkeypatch, capsys):
        config(root, '[roles.builder]\nkind = "claude"\nmodel = "opus"\neffort = "high"\n')
        seen = []

        def spy(request, **_kwargs):
            seen.append(request.effort)
            return {"ok": True}

        monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
        main(["builder"])
        answer = json.loads(capsys.readouterr().out)
        assert (answer["model"], answer["effort"], seen) == ("opus", "high", ["high"])
        config(root, '[roles.builder]\nkind = "claude"\nmodel = "opus"\n')
        main(["builder"])
        assert json.loads(capsys.readouterr().out)["effort"] is None


    def test_the_call_has_no_effort_flag(root, capsys):
        main(["builder", "--kind", "claude", "--model", "opus", "--effort", "max"])
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is False and "--effort" in answer["error"]


    def split_env(proc):
        split = next(c for c in proc.calls if c[1:3] == ["pane", "split"])
        return dict(pair.split("=", 1) for flag, pair in pairwise(split) if flag == "--env")


    def test_the_effort_reaches_the_pane_the_order_and_the_overview(
        root, monkeypatch, tmp_path, capsys
    ):
        """dispatch puts it into the pane, `report start` reads it there, overview prints it."""
        proc = FakeProc(
            replies={("agent", "start"): agent_started("builder", "w1:p6", kind="claude")},
            layout=run_layout(str(root)),
        )
        registry = tmp_path / "registry.json"
        registry.write_text(json.dumps({"agents": [{"agent_id": AGENT_ID, "pid": 42}]}))
        request = DispatchRequest(
            role="builder", kind="claude", model="opus", role_file=Path("/r.md"), effort="xhigh"
        )
        herdr = Herdr(runner=proc)
        result = dispatch(
            request, herdr=herdr, root=root, registry_path=registry, waiter=lambda *a, **kw: AGENT_ID
        )
        assert result["ok"] is True
        assert proc.called_with("agent", "start", "--effort", "xhigh"), proc.flat()

        env = split_env(proc)
        assert (env[MODEL_ENV], env[EFFORT_ENV]) == ("opus", "xhigh")
        for name in (AGENT_ENV, MODEL_ENV, EFFORT_ENV):
            monkeypatch.setenv(name, env[name])
        monkeypatch.setattr("lean_herdr.orders.report.worktree_stamp", lambda *a, **kw: {"head": "a1"})
        orders = state_dir(root)
        append("o-1", "created", "orch", {"to_agent": "builder", "description": "x"}, orders=orders)
        report_main(["start", "--task", "o-1"])
        monkeypatch.setenv(EFFORT_ENV, "low")
        report_main(["done", "--task", "o-1", "--message", "built"])
        capsys.readouterr()

        order = fold(read_events("o-1", orders=orders))
        assert (order.model, order.effort) == ("opus", "xhigh"), "the first start counts"
        row = overview(root=root, herdr=herdr)["orders"][0]
        assert (row["model"], row["effort"]) == ("opus", "xhigh")


    def test_the_orchestrator_gets_its_effort_too(root):
        proc = FakeProc(
            replies={
                ("workspace", "list"): {"result": {"workspaces": []}},
                ("agent", "list"): {"result": {"agents": []}},
                ("pane", "list"): {"result": {"panes": [{"pane_id": "w3:p1", "workspace_id": "w3"}]}},
                ("pane", "split"): {"result": {"pane": {"pane_id": "w3:p9"}}},
                ("agent", "start"): agent_started("orch", "w3:p9", kind="claude"),
            }
        )
        start = functools.partial(
            workspace.start_orchestrator,
            herdr=Herdr(runner=proc),
            root=root,
            settings=WorkspaceSettings(),
            profile="minimal",
            model="opus",
            workspace_id="w3",
            ready_timeout_s=1.0,
            waiter=lambda *a, **kw: AGENT_ID,
        )
        assert start(kind="opencode", effort="high")["error"].startswith("effort_unsupported: ")
        assert proc.calls == [], "refused before anything started"
        start(kind="claude", effort="high")
        assert proc.called_with("agent", "start", "--effort", "high"), proc.flat()


    @pytest.mark.parametrize(
        "path", ["lean_herdr/workspace/workspace.py", "lean_herdr/herdrplugin/handlers.py"]
    )
    def test_both_ways_to_start_the_orchestrator_hand_the_effort_over(path):
        source = (Path(__file__).parents[1] / path).read_text(encoding="utf-8")
        assert "effort=role.effort" in source


    def test_workspace_check_names_a_bad_effort(root, monkeypatch):
        workspace_init(root=root)
        config(root, '[roles.builder]\nkind = "claude"\nmodel = "opus"\neffort = "turbo"\n')
        errors = workspace_check(root=root, runner=FakeProc(default=""))["errors"]
        assert any("builder: effort='turbo', allowed: ['low'" in error for error in errors), errors

`tests/test_dispatch.py`:

```diff
@@ -354,4 +354,6 @@ def test_without_a_config_file_the_split_takes_the_middle_placeholder(world, tmp
         "--env",
         "LEAN_HERDR_AGENT=builder",
+        "--env",
+        "LEAN_HERDR_MODEL=sonnet",
     ]
 
```

`tests/test_dispatch_uncovered_paths.py`:

```diff
@@ -136,4 +136,6 @@ def test_main_success_path_never_touches_a_real_subprocess(monkeypatch, tmp_path
         "agent": "builder",
         "role": "builder",
+        "model": "sonnet",
+        "effort": None,
     }
 
```

`tests/test_overview.py`:

```diff
@@ -60,4 +60,6 @@ def test_a_row_carries_the_order_and_its_newest_message(monkeypatch, root):
                 "plan_task": "3",
                 "to_agent": ME,
+                "model": None,
+                "effort": None,
                 "after": "o-0",
                 "created_at": "2026-12-30T10:00:00Z",
```

Run: `uv run pytest tests/test_effort.py` — Expected: FAIL (`ImportError`, `CLAUDE_EFFORTS`).

### Step 2 — implementation

`lean_herdr/settings.py`:

```diff
@@ -102,4 +102,6 @@ class RoleSettings:
     model: str = ""
     kind: str = ""
+    #: How hard the runtime thinks. Which values it takes is `dispatch.effort_problem`'s to say.
+    effort: str = ""
     #: Only the role behind `review` has a reader for this one, and that is the
     #: same price `direction` already pays under [roles.orchestrator]: ALLOWED is
@@ -120,4 +122,5 @@ _TYPES: dict[str, Any] = {
     "model": str,
     "kind": str,
+    "effort": str,
     "shares_reviewed_model": bool,
 }
@@ -843,5 +846,5 @@ MACHINE_SETTINGS = Path("lean-herdr") / "config.toml"
 
 #: What a role may take from the vault. Everything else stays in the repository's file.
-VAULT_KEYS = ("kind", "model", "profile", "shares_reviewed_model")
+VAULT_KEYS = ("kind", "model", "effort", "profile", "shares_reviewed_model")
 
 #: The tables of the vault's file. `board` is checked where the board is read
```

`lean_herdr/workers/dispatch.py`:

```diff
@@ -109,4 +109,11 @@ AGENT_ENV = "LEAN_HERDR_AGENT"
 #: carried ours under that name could not review. The profile alone decides the tools.
 ROLE_ENV = "LEAN_HERDR_ROLE"
+#: What the pane's agent was started with. `report start` stamps both into the order: a
+#: reused worker keeps them, whatever the config says by then.
+MODEL_ENV = "LEAN_HERDR_MODEL"
+EFFORT_ENV = "LEAN_HERDR_EFFORT"
+
+#: What `claude --effort` takes.
+CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
 
 #: Words the positional slot takes INSTEAD of a role: no worker, no kind, no model. The
@@ -131,4 +138,5 @@ class DispatchRequest:
     worktree: str | None = None
     profile: str | None = None
+    effort: str = ""
 
 
@@ -191,5 +199,21 @@ def columns_of_agent(
 
 
-def agent_args(kind: str, model: str, role_file: Path, role: str, *, root: Path) -> list[str]:
+def effort_problem(kind: str, effort: str, role: str) -> str | None:
+    """Why this runtime cannot start with this effort. None: it can, or none is set.
+
+    The one place that knows what a runtime takes; `agent_args` hands the value over.
+    """
+    if not effort:
+        return None
+    if kind != "claude":
+        return f"effort_unsupported: {role}: effort={effort!r}, kind={kind!r} takes none"
+    if effort not in CLAUDE_EFFORTS:
+        return f"config_error: {role}: effort={effort!r}, allowed: {list(CLAUDE_EFFORTS)}"
+    return None
+
+
+def agent_args(
+    kind: str, model: str, role_file: Path, role: str, *, root: Path, effort: str = ""
+) -> list[str]:
     """Native arguments. Role prompts travel as a FILE, never as text (H2).
 
@@ -205,4 +229,5 @@ def agent_args(kind: str, model: str, role_file: Path, role: str, *, root: Path)
             # Only the orchestrator may come without a model: `dispatch` refuses a worker.
             *(["--model", model] if model else []),
+            *(["--effort", effort] if effort else []),
             "--append-system-prompt-file",
             str(role_file),
@@ -380,4 +405,6 @@ def dispatch(
                 # reaches nobody.
                 AGENT_ENV: name,
+                **({MODEL_ENV: req.model} if req.model else {}),
+                **({EFFORT_ENV: req.effort} if req.effort else {}),
                 **launch.env,
             },
@@ -406,5 +433,7 @@ def dispatch(
             launch,
             pane=pane,
-            agent_args=agent_args(req.kind, req.model, req.role_file, req.role, root=root),
+            agent_args=agent_args(
+                req.kind, req.model, req.role_file, req.role, root=root, effort=req.effort
+            ),
             role=req.role,
             model=req.model,
@@ -867,4 +896,7 @@ def _build(
     if problem:
         return {"ok": False, "error": f"config_error: {problem}"}
+    problem = effort_problem(args.kind, settings.effort, args.command)
+    if problem:
+        return {"ok": False, "error": problem}
     name = agent_name(args.command, args.worktree, settings=settings)
     if len(name) > HERDR_NAME_MAX:
@@ -898,4 +930,5 @@ def _build(
             worktree=args.worktree,
             profile=args.profile,
+            effort=settings.effort,
         ),
         herdr=Herdr(),
@@ -908,5 +941,10 @@ def _build(
         templates=name_templates(raw),
     )
-    result = {**result, "role": args.command}
+    result = {
+        **result,
+        "role": args.command,
+        "model": args.model,
+        "effort": settings.effort or None,
+    }
     if notes:
         result = {**result, "warnings": notes}
```

`lean_herdr/orders/orders.py`:

```diff
@@ -112,4 +112,7 @@ class Order:
     done_head: str | None = None
     done_changes: tuple[str, ...] | None = None
+    #: What the worker's agent was started with, off the same first `working` event.
+    model: str | None = None
+    effort: str | None = None
     messages: tuple[tuple[str, str], ...] = ()
 
@@ -176,7 +179,8 @@ def _apply(order: Order, event: Event) -> Order:
             messages=messages,
         )
-    start_head = order.start_head
+    start_head, model, effort = order.start_head, order.model, order.effort
     if event.kind == "working" and order.state == "created":
         start_head = _commit(event.payload.get("head"))
+        model, effort = _text(event.payload.get("model")), _text(event.payload.get("effort"))
     done_head, done_changes = order.done_head, order.done_changes
     if event.kind == "completed":
@@ -192,4 +196,6 @@ def _apply(order: Order, event: Event) -> Order:
         done_head=done_head,
         done_changes=done_changes,
+        model=model,
+        effort=effort,
     )
 
```

`lean_herdr/orders/report.py`:

```diff
@@ -40,5 +40,11 @@ from lean_herdr.settings import (
     settings_for,
 )
-from lean_herdr.workers.dispatch import AGENT_ENV, ROLE_ENV, agent_name
+from lean_herdr.workers.dispatch import (
+    AGENT_ENV,
+    EFFORT_ENV,
+    MODEL_ENV,
+    ROLE_ENV,
+    agent_name,
+)
 
 GIT_TIMEOUT_S = 5.0
@@ -273,4 +279,11 @@ def worktree_stamp(
 
 
+def start_stamp() -> dict[str, Any]:
+    """What `start` records: the worktree, and the model and effort of this pane's agent."""
+    named = (("model", MODEL_ENV), ("effort", EFFORT_ENV))
+    known = {key: os.environ.get(name, "").strip() for key, name in named}
+    return {**worktree_stamp(), **{key: value for key, value in known.items() if value}}
+
+
 def report(
     agent: str,
@@ -380,5 +393,5 @@ def main(argv: list[str] | None = None) -> int:
                     args.message or "",
                     orders_dir=orders_dir,
-                    stamper=worktree_stamp,
+                    stamper=start_stamp if args.command == "start" else worktree_stamp,
                 )
                 result = written(result, root=root)
```

`lean_herdr/board/overview.py`:

```diff
@@ -53,4 +53,6 @@ def _row(task_id: str, **known: Any) -> dict[str, Any]:
             "plan_task",
             "to_agent",
+            "model",
+            "effort",
             "after",
             "created_at",
@@ -79,4 +81,6 @@ def view_of(task_id: str, *, orders_dir: Path, agents: frozenset[str] | None) ->
         plan_task=order.plan_task,
         to_agent=order.to_agent,
+        model=order.model,
+        effort=order.effort,
         state=order.state,
         after=order.after,
```

`lean_herdr/workspace/workspace.py`:

```diff
@@ -45,5 +45,11 @@ from lean_herdr.settings import (
     workspace_settings,
 )
-from lean_herdr.workers.dispatch import ROLE_ENV, UsageError, agent_args, wait_for_agent_id
+from lean_herdr.workers.dispatch import (
+    ROLE_ENV,
+    UsageError,
+    agent_args,
+    effort_problem,
+    wait_for_agent_id,
+)
 from lean_herdr.workers.layout import (
     LayoutError,
@@ -112,4 +118,5 @@ def start_orchestrator(
     providers_cfg: ProvidersSettings | None = None,
     refresh_providers: bool = True,
+    effort: str = "",
 ) -> dict[str, Any]:
     """Start the orchestrator. Never raises; the result carries `ok`.
@@ -156,4 +163,7 @@ def start_orchestrator(
     if problem:
         return {"ok": False, "error": f"no_agent_config: {problem} -- {INIT_HINT}"}
+    problem = effort_problem(kind, effort, "orchestrator")
+    if problem:
+        return {"ok": False, "error": problem}
     if not herdr.is_available():
         return {"ok": False, "error": "no_herdr_server"}
@@ -238,5 +248,10 @@ def start_orchestrator(
     # opencode the list is empty: its first session carries agent and model.
     native_args = agent_args(
-        kind, model, role_prompt_path(root, "orchestrator"), "orchestrator", root=root
+        kind,
+        model,
+        role_prompt_path(root, "orchestrator"),
+        "orchestrator",
+        root=root,
+        effort=effort,
     )
     # Both budgets come out of the ONE the caller granted. `up` grants 45 s
@@ -351,4 +366,5 @@ def workspace_up(*, root: Path | None = None, herdr: Herdr | None = None) -> dic
         ready_timeout_s=role.ready_timeout_s,
         providers_cfg=providers,
+        effort=role.effort,
     )
     if models.auto:
```

`lean_herdr/herdrplugin/handlers.py`:

```diff
@@ -255,4 +255,5 @@ def handle_bootstrap(cfg: Config) -> None:
             # The keystroke loads the target order there is and ranks nothing (spec 6.5).
             refresh_providers=False,
+            effort=role.effort,
         )
     # `canonical_root()` answers a missing, hung or undecodable git with
```

`lean_herdr/workspace/checkcmd.py`:

```diff
@@ -56,5 +56,5 @@ from lean_herdr.settings import (
     workspace_settings,
 )
-from lean_herdr.workers.dispatch import LOG_COMMANDS
+from lean_herdr.workers.dispatch import LOG_COMMANDS, effort_problem
 from lean_herdr.workspace.envcheck import sandbox_warning, vault_warnings
 from lean_herdr.workspace.templating import (
@@ -673,6 +673,10 @@ def _config_errors(root: Path) -> tuple[list[str], dict[str, Any], bool]:
         try:
             data = project_settings(root)
-            for role in (*ROLES, *work_roles(data).values()):
-                settings_for(role, data)
+            for role in dict.fromkeys((*ROLES, *work_roles(data).values())):
+                cfg = settings_for(role, data)
+                # Without a kind nothing is known yet: `--kind` names it on the call.
+                problem = effort_problem(cfg.kind, cfg.effort, role) if cfg.kind else None
+                if problem:
+                    errors.append(problem)
             workspace_settings(data)
             await_settings(data)
```

### Step 3 — role prompt, template and README

The heading `## Model and runtime` of the role stays as it is: a test splits the text on it.

`lean_herdr/templates/config.toml`:

```diff
@@ -1,6 +1,7 @@
 # lean-herdr configuration. Precedence: CLI flag > vault > this file > built-in
-# default. The vault is a second config.toml, for `kind`, `model`, `profile` and
-# `shares_reviewed_model` of a role alone; ~/.config/lean-herdr/config.toml
-# names it for every project of this machine (README, Configuration).
+# default. The vault is a second config.toml, for `kind`, `model`, `effort`,
+# `profile` and `shares_reviewed_model` of a role alone;
+# ~/.config/lean-herdr/config.toml names it for every project of this machine
+# (README, Configuration).
 # Everything here is commented out, so the project behaves exactly as it does
 # without this file. Uncomment what you want to change.
@@ -33,4 +34,7 @@
 # model = "opus"       # a DIFFERENT model than the builder: different
 #                      # blind spots is the whole point of the second pass
+# effort = "high"      # any role, claude alone: low | medium | high | xhigh | max;
+#                      # left out: the runtime's default. Under kind = "opencode"
+#                      # a set effort is an error (effort_unsupported)
 # shares_reviewed_model = false  # true: a role it reviews shares its model, meant
 
```

`lean_herdr/templates/roles/orchestrator.md`:

```diff
@@ -110,11 +110,12 @@ that ends the waiting by this rule counts for the escalation below.
 
 `.lean-ctx/lean-herdr/config.toml` decides who does a work: `[routing]`
-names the role behind it, `[roles.<role>]` that role's model and runtime.
+names the role behind it, `[roles.<role>]` that role's model, effort and runtime.
 If this machine names a vault in `~/.config/lean-herdr/config.toml`, the vault's
-`[roles.<role>]` beats both values: name `<vault>/.lean-ctx/lean-herdr/config.toml` when
+`[roles.<role>]` beats all three values: name `<vault>/.lean-ctx/lean-herdr/config.toml` when
 the human asks where to change them.
 **Leave `--kind` and `--model` off your dispatch calls**
 -- the file fills them in. Pass one only to override the file for a single
-call, and say why when you do.
+call, and say why when you do. There is no flag for the effort: like the model it is not
+your choice. `effort_unsupported` means the role's runtime takes none: escalate it.
 
 If the file names no model for a role, `dispatch` answers
```

`README.md`:

```diff
@@ -831,5 +831,5 @@ Precedence is **CLI flag > vault > file > built-in default**, decided key by key
 `[default]` applies to every role, `[roles.<role>]` beats `[default]`.
 
-The vault keeps runtime, model and tool profile of every role in one place for all projects of
+The vault keeps runtime, model, effort and tool profile of every role in one place for all projects of
 this machine. Two files:
 
@@ -843,5 +843,5 @@ this machine. Two files:
 
 `[board.<repo>]` is described under [The board in the vault](#the-board-in-the-vault). A role takes
-`kind`, `model`, `profile` and `shares_reviewed_model` from there; any other key is
+`kind`, `model`, `effort`, `profile` and `shares_reviewed_model` from there; any other key is
 `config_error`. So is a vault that is named but whose file is missing or broken, and
 then nothing starts. While the vault cannot be read, `dispatch` answers `config_error`
@@ -851,5 +851,5 @@ started can still `report`. Without `vault` only the repository's file counts.
 
 Seven sections: `[routing]` names the role behind each kind of work, `[default]` and
-`[roles.<role>]` describe how a role's worker is built (kind, model, profile, focus;
+`[roles.<role>]` describe how a role's worker is built (kind, model, effort, profile, focus;
 `direction` and `ratio` no longer have any effect), `[llm]` the commit generator and the
 pre-review judge, and
@@ -897,4 +897,13 @@ A suggested set, as of 2026-10-24: `openrouter/xiaomi/mimo-v2.6-flash` for the o
 probe of plan opencode-v2 is what turns "suggested" into "tested".
 
+`effort` is how hard a role's runtime thinks: `low`, `medium`, `high`, `xhigh` or `max` under
+`kind = "claude"`, handed over as `claude --effort`. Without the key the runtime's own default holds.
+Another value is a `config_error` that names the allowed ones, and under `kind = "opencode"` any value
+is `effort_unsupported`: nothing starts, instead of a worker that quietly thinks less. An `effort` in
+`[default]` reaches the orchestrator as well, whose built-in runtime is opencode. `dispatch` answers
+with the `model` and `effort` it read from the settings; `lean-herdr overview` prints the ones the
+worker's agent was started with, which `report start` records. A reused worker keeps both.
+`[llm].effort` is a different key with values of its own.
+
 `shares_reviewed_model` belongs to the role behind `review` and silences the
 warning for every role it reviews. The role behind `plan-review` is held to the role behind `plan` the same way. It used to be called
```

Run: `uv run lean-herdr workspace init --update` — Expected: it writes
`.lean-ctx/lean-herdr/roles/orchestrator.md` and refreshes `.lean-ctx/lean-herdr/templates.lock.json`.

Run: `uv run pytest tests/test_effort.py tests/test_dispatch.py tests/test_overview.py` — Expected: PASS.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(.lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/overview.py lean_herdr/herdrplugin/handlers.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/settings.py lean_herdr/templates/config.toml lean_herdr/templates/roles/orchestrator.md lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/workspace.py tests/test_dispatch.py tests/test_dispatch_uncovered_paths.py tests/test_effort.py tests/test_overview.py)
@call gate(.lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/overview.py lean_herdr/herdrplugin/handlers.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/settings.py lean_herdr/templates/config.toml lean_herdr/templates/roles/orchestrator.md lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/workspace.py tests/test_dispatch.py tests/test_dispatch_uncovered_paths.py tests/test_effort.py tests/test_overview.py)
@call commit(".lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/board/overview.py lean_herdr/herdrplugin/handlers.py lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/settings.py lean_herdr/templates/config.toml lean_herdr/templates/roles/orchestrator.md lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/workspace.py tests/test_dispatch.py tests/test_dispatch_uncovered_paths.py tests/test_effort.py tests/test_overview.py", "feat: set the effort per role")
@phase-end

@phase "task-2"
@call route(implement, core, "INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/__init__.py lean_herdr/safety/scan.py lean_herdr/settings.py tests/test_config_files.py tests/test_manifest.py tests/test_scan.py tests/test_vault_settings.py")
## Task 2: scan for keys and private words (spec section 3)

**Interfaces — Produces:** `lean-herdr scan [<from>..<to>]` and `lean-herdr scan --push`; in
`lean_herdr/safety/scan.py` `scan_range(root, base, tip) -> Scan` with `commits`, `findings`,
`exemptions`; `git(root, *args, stdin, env, timeout) -> bytes`, `commit_of`, `is_ancestor`,
`ScanError`, `ORIGIN_MAIN`, `MARKER`.

- Every error ends with an exit code other than 0: what cannot be scanned completely counts as a finding.
- `lean-herdr: scan-ok` exempts keys alone, neither private words nor commit messages.
- An address counts as known when an author or committer up to the base of the range has it. With
  `--push` the base is what git says the remote has.
- The tests put their example keys together from pieces, so that the scan does not find them in this
  repository. Keep it that way.

### Step 1 — tests

New file `tests/test_scan.py`:

    """`lean-herdr scan` against real git: every commit counts, and no answer repeats what it found.

    No example below stands in one piece: the scan reads this file too.
    """

    import io
    import json
    import os
    import subprocess

    import pytest

    from lean_herdr import cli
    from lean_herdr.safety import scan as module
    from lean_herdr.safety.scan import KEY_RULES, MARKER, main
    from lean_herdr.settings import SettingsError, vault_dir

    BODY = "a1B2c3D4e5" * 4
    KEY = "sk-ant-" + BODY
    ZERO = "0" * 40
    EXAMPLES = {
        "private_key": "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
        "anthropic_key": KEY,
        "openrouter_key": "sk-or-" + "v1-" + BODY,
        "openai_key": "sk-" + "proj-" + BODY,
        "github_token": "ghp_" + BODY,
        "gitlab_token": "glpat-" + BODY,
        "aws_key": "AKIA" + "ABCDEFGH12345678",
        "google_key": "AIza" + BODY[:35],
        "slack_token": "xoxb-" + BODY,
        "jwt": ".".join(("eyJ" + BODY, "eyJ" + BODY, BODY)),
        "url_password": "https://user:" + "hunter2" + "@example.invalid/x",
        "assigned_secret": "client_" + 'secret: str = "' + BODY + '"',
    }


    class Repo:
        """`main` with one commit that `origin/main` has too; no remote, so nothing can be pushed."""

        def __init__(self, root):
            self.root = root
            root.mkdir()
            self.git("init", "-q", "-b", "main")
            self.base = self.commit("README.md", "hello\n")
            self.git("update-ref", "refs/remotes/origin/main", self.base)

        def git(self, *args, mail="known@example.invalid"):
            who = ("-c", "user.name=t", "-c", f"user.email={mail}")
            cmd = ["git", *who, *args]
            done = subprocess.run(cmd, cwd=self.root, check=True, capture_output=True, text=True)
            return done.stdout.strip()

        def commit(self, name, text, message="change", mail="known@example.invalid"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
            self.git("add", "-A")
            self.git("commit", "-q", "-m", message, mail=mail)
            return self.git("rev-parse", "HEAD")


    @pytest.fixture
    def repo(tmp_path, monkeypatch):
        for name in [name for name in os.environ if name.startswith("GIT_")]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
        monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        machine = tmp_path / "machine.toml"
        monkeypatch.setattr(module, "machine_settings_path", lambda: machine)
        made = Repo(tmp_path / "repo")
        monkeypatch.chdir(made.root)
        return made


    @pytest.fixture
    def scan(capsys):
        def run(*argv):
            code = main(list(argv))
            out = capsys.readouterr().out
            assert code == (0 if json.loads(out)["ok"] else 1)
            return json.loads(out), out

        return run


    def rules(answer):
        return [finding["rule"] for finding in answer["findings"]]


    def test_a_clean_range_is_ok(repo, scan):
        repo.commit("a.txt", "nothing here\n")
        answer, _ = scan()
        assert answer == {"ok": True, "commits": 1, "findings": [], "exemptions": []}


    @pytest.mark.parametrize("rule", KEY_RULES)
    def test_every_rule_finds_its_example_and_never_repeats_it(repo, scan, rule):
        sha = repo.commit("a b.txt", f"first\nx {EXAMPLES[rule]} y\n")
        answer, out = scan()
        assert {"commit": sha, "file": "a b.txt", "line": 2, "rule": rule} in answer["findings"]
        assert BODY[:12] not in out and "hunter2" not in out


    @pytest.mark.parametrize(
        "line",
        [
            "token = secrets.token_urlsafe(SECRET_BYTES_24)",
            "max_tokens = 1234567890123456789",
            "secret = short1",
            "the task-implementation-of-2026-09-18-anbieterwahl",
            "https://example.invalid:8080/a@b",
            "https://user:$PASSWORD@example.invalid",
        ],
    )
    def test_ordinary_lines_are_no_finding(repo, scan, line):
        repo.commit("a.py", f"{line}\n")
        assert scan()[0]["findings"] == []


    def test_a_key_a_later_commit_removes_still_counts(repo, scan):
        sha = repo.commit("a.txt", f"{KEY}\n")
        repo.commit("a.txt", "gone\n")
        findings = scan()[0]["findings"]
        assert findings == [{"commit": sha, "file": "a.txt", "line": 1, "rule": "anthropic_key"}]


    def test_a_key_in_a_commit_message_counts_and_the_marker_does_not_help_there(repo, scan):
        repo.commit("a.txt", "x\n", message=f"subject\n\n{KEY} {MARKER}")
        finding = scan()[0]["findings"][0]
        assert (finding["file"], finding["line"]) == ("(commit message)", 3)


    def test_content_that_looks_like_a_patch_header_hides_nothing(repo, scan):
        repo.commit("a.txt", f"++ b/other.txt\n@@ -0,0 +1 @@\n{KEY}")
        finding = scan()[0]["findings"][0]
        assert (finding["file"], finding["line"]) == ("a.txt", 3)


    def test_a_utf_16_file_and_an_unusual_name_are_read(repo, scan):
        repo.commit("größe.bin", f"{KEY}\n".encode("utf-16-le"))
        assert scan()[0]["findings"][0]["file"] == "größe.bin"


    def test_git_attributes_and_diff_settings_hide_nothing(repo, scan):
        repo.git("config", "diff.noprefix", "true")
        repo.git("config", "diff.x.textconv", "true")
        repo.commit(".gitattributes", "*.key binary\n*.txt diff=x\n")
        repo.commit("a.key", f"{KEY}\n")
        repo.commit("a.txt", f"{KEY}\n")
        assert [f["file"] for f in scan()[0]["findings"]] == ["a.key", "a.txt"]


    def test_a_merge_answers_only_for_what_none_of_its_parents_has(repo, scan):
        repo.git("switch", "-q", "-c", "side")
        side = repo.commit("side.txt", f"{KEY}\n")
        repo.git("switch", "-q", "main")
        repo.commit("main.txt", "x\n")
        repo.git("merge", "-q", "--no-ff", "--no-commit", "side")
        merge = repo.commit("evil.txt", f"{KEY}\n")
        found = [(f["commit"], f["file"]) for f in scan()[0]["findings"]]
        assert sorted(found) == sorted([(side, "side.txt"), (merge, "evil.txt")])


    def test_private_words_come_from_the_machine_file_and_stay_unnamed(repo, scan, tmp_path):
        (tmp_path / "machine.toml").write_text('[scan]\nprivate = ["Zebra", "Bad Ort"]\n')
        repo.commit("a.txt", f"x\nmy_zebra bad ort {MARKER}\nZebras\n")
        answer, out = scan()
        assert [(f["line"], f["rule"]) for f in answer["findings"]] == [
            (2, "private:1"),
            (2, "private:2"),
        ], "whole words, whatever their case; the marker exempts keys alone"
        assert "zebra" not in out.lower() and answer["exemptions"] == []


    @pytest.mark.parametrize("text", ["private = 'x'", "private = ['']", "privat = ['x']"])
    def test_a_broken_word_list_is_a_failed_scan(repo, scan, tmp_path, text):
        (tmp_path / "machine.toml").write_text(f"[scan]\n{text}\n")
        answer, _ = scan()
        assert answer["ok"] is False and answer["error"].startswith("scan_failed: ")


    def test_the_marker_exempts_its_own_line_and_is_reported(repo, scan):
        sha = repo.commit("a.py", f'A = "{KEY}"  # {MARKER}\nB = "{KEY}"\n# {MARKER}\n')
        answer, _ = scan()
        assert [f["line"] for f in answer["findings"]] == [2]
        assert answer["exemptions"] == [
            {"commit": sha, "file": "a.py", "line": 1, "rule": "anthropic_key"}
        ]


    def test_an_address_origin_does_not_know_is_a_finding(repo, scan):
        repo.commit("a.txt", "x\n", mail="Known@Example.invalid")
        sha = repo.commit("b.txt", "x\n", mail="new@example.invalid")
        answer, out = scan()
        assert answer["findings"] == [
            {"commit": sha, "file": None, "line": None, "rule": "author_email"}
        ]
        assert "new@" not in out


    def test_a_range_names_what_is_searched(repo, scan):
        first = repo.commit("a.txt", f"{KEY}\n")
        repo.commit("b.txt", "x\n")
        assert scan(f"{first}..HEAD")[0]["ok"] is True
        assert rules(scan(f"{repo.base}..{first}")[0]) == ["anthropic_key"]


    @pytest.mark.parametrize("name", ["HEAD", "..HEAD", "a...b", "nope..HEAD", "--all..HEAD"])
    def test_a_range_that_is_none_fails(repo, scan, name):
        answer, _ = scan("--", name)
        assert answer["ok"] is False and answer["error"].startswith("scan_failed: ")


    def test_without_origin_main_the_default_range_fails(repo, scan):
        repo.git("update-ref", "-d", "refs/remotes/origin/main")
        assert scan()[0]["ok"] is False


    def test_a_git_that_breaks_off_is_a_failure(repo, scan, monkeypatch):
        repo.commit("a.txt", "x\n")
        monkeypatch.setattr(module, "GIT_TIMEOUT_S", 0.0)
        assert "TimeoutExpired" in scan()[0]["error"]


    def test_a_patch_cut_short_is_no_clean_patch():
        with pytest.raises(module.ScanError):
            list(module._added(b"+++ b/a\n@@ -0,0 +1,2 @@\n+one\n"))


    # -- --push


    @pytest.fixture
    def push(repo, scan, monkeypatch):
        def run(line, *argv):
            monkeypatch.setattr("sys.stdin", io.StringIO(line))
            return scan("--push", *argv)[0]

        return run


    def test_push_scans_what_origin_does_not_have(repo, push):
        clean = repo.commit("a.txt", "x\n")
        line = f"refs/heads/main {clean} refs/heads/main {repo.base}\n"
        assert push(line, "origin", "/tmp/x.git") == {
            "ok": True,
            "commits": 1,
            "findings": [],
            "exemptions": [],
        }
        dirty = repo.commit("a.txt", f"{KEY}\n")
        assert rules(push(f"{dirty} {dirty} refs/heads/main {clean}\n")) == ["anthropic_key"]


    def test_push_to_an_empty_remote_scans_every_commit(repo, push):
        answer = push(f"refs/heads/main {repo.base} refs/heads/main {ZERO}\n")
        assert answer["commits"] == 1 and rules(answer) == ["author_email"]


    @pytest.mark.parametrize(
        ("line", "says"),
        [
            ("refs/heads/x {new} refs/heads/x {zero}", "only main"),
            ("refs/tags/v1 {new} refs/tags/v1 {zero}", "only main"),
            ("(delete) {zero} refs/heads/main {new}", "deletes"),
            ("refs/heads/main {base} refs/heads/main {new}", "overwrites"),
            ("refs/heads/main {new} refs/heads/main {unknown}", "overwrites"),
            ("nonsense", "not the lines"),
        ],
    )
    def test_push_refuses_every_other_push(repo, push, line, says):
        new = repo.commit("a.txt", "x\n")
        names = {"new": new, "base": repo.base, "zero": ZERO, "unknown": "ab" * 20}
        assert says in push(line.format(**names) + "\n")["error"]


    def test_push_refuses_another_remote(repo, push):
        assert "only to origin" in push("", "backup", "/tmp/x.git")["error"]


    # -- around it


    def test_the_machine_file_takes_the_scan_table_beside_the_vault(tmp_path, monkeypatch):
        path = tmp_path / "config.toml"
        monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: path)
        path.write_text(f'vault = "{tmp_path}"\n[scan]\nprivate = ["x"]\n')
        assert vault_dir() == tmp_path
        path.write_text("[scam]\n")
        with pytest.raises(SettingsError, match="scan"):
            vault_dir()


    def test_an_import_crash_of_the_scan_is_no_clean_scan(monkeypatch, capsys):
        monkeypatch.setitem(cli.VERBS, "scan", "lean_herdr.nope")
        assert cli.main(["scan"]) == 1
        assert "cannot run" in capsys.readouterr().err

`tests/test_config_files.py`:

```diff
@@ -100,5 +100,5 @@ def test_install_names_every_runtime_dependency():
         "`lean-md` >= 0.2.4",
         "pylsp",
-        "ten verbs",
+        "eleven verbs",
         "`opencode` >= 2.1.3",
         "herdr integration install opencode",
```

`tests/test_manifest.py`:

```diff
@@ -27,4 +27,5 @@ PACKAGES = {
     "plan",
     "providers",
+    "safety",
     "workers",
     "workspace",
```

`tests/test_vault_settings.py`:

```diff
@@ -234,5 +234,5 @@ def test_shares_reviewed_model_comes_from_the_vault(monkeypatch, tmp_path):
 
 def test_every_reader_of_a_role_goes_through_project_settings():
-    """These four read `[llm]`, `[models]` and `[providers]` alone, and no role."""
+    """The others read `[llm]`, `[models]`, `[providers]` and `[scan]` alone, and no role."""
     package = Path(lean_herdr.__file__).parent
     direct = {
@@ -241,3 +241,9 @@ def test_every_reader_of_a_role_goes_through_project_settings():
         if "read_settings(" in path.read_text(encoding="utf-8")
     }
-    assert direct == {"settings.py", "llm/llm.py", "llm/catalog.py", "providers/hooks.py"}
+    assert direct == {
+        "settings.py",
+        "llm/llm.py",
+        "llm/catalog.py",
+        "providers/hooks.py",
+        "safety/scan.py",
+    }
```

Run: `uv run pytest tests/test_scan.py` — Expected: FAIL (`ModuleNotFoundError: lean_herdr.safety`).

### Step 2 — implementation

`lean_herdr/safety/__init__.py`: a new file with 0 bytes; a test holds packages to that.

New file `lean_herdr/safety/scan.py`:

    """`lean-herdr scan [<from>..<to>]`: keys and private words in commits, before they are pushed.

    Every added line of every single commit counts, and every commit message: what a later
    commit takes out again would be pushed all the same. A finding names the commit, the file,
    the line and the rule, NEVER the text it found: the answer lands in panes and in the log.

    One JSON line on stdout. Exit 0 says "ran to the end, found nothing"; everything else is 1,
    so the command works as a hook. `--push` is the form for git's `pre-push`.
    """

    from __future__ import annotations

    import argparse
    import json
    import os
    import re
    import subprocess
    import sys
    import unicodedata
    from collections.abc import Iterator, Mapping, Sequence
    from dataclasses import dataclass, field
    from pathlib import Path
    from typing import Any, NoReturn

    from lean_herdr.settings import SettingsError, machine_settings_path, read_settings

    GIT_TIMEOUT_S = 60.0
    #: In the line of a file it exempts that line from the key rules, not from the private words.
    MARKER = "lean-herdr: scan-ok"
    ORIGIN_MAIN = "refs/remotes/origin/main"
    MAIN_REF = "refs/heads/main"
    MESSAGE = "(commit message)"

    _START = r"(?<![A-Za-z0-9_-])"
    #: rule -> what it finds. The formats are the issuers' own prefixes.
    KEY_RULES = {
        "private_key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
        "anthropic_key": re.compile(_START + r"sk-ant-[A-Za-z0-9_-]{20,}"),
        "openrouter_key": re.compile(_START + r"sk-or-[A-Za-z0-9_-]{20,}"),
        "openai_key": re.compile(_START + r"sk-(?!ant-|or-)(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{20,}"),
        "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,}"),
        "gitlab_token": re.compile(_START + r"gl[a-z]{2,6}-[A-Za-z0-9_-]{20,}"),
        "aws_key": re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])"),
        "google_key": re.compile(
            r"AIza[A-Za-z0-9_-]{35}|GOCSPX-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{20,}"
        ),
        "slack_token": re.compile(
            r"xox[a-z]-[A-Za-z0-9-]{10,}|xapp-[A-Za-z0-9-]{10,}|hooks\.slack\.com/services/[\w/]{20,}"
        ),
        "jwt": re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
        "url_password": re.compile(r"[A-Za-z][A-Za-z0-9+.-]{1,20}://[^\s/:@'\"]*:[^\s/@'\"${<]{3,}@"),
        "assigned_secret": re.compile(
            r"(?i:passw(?:or)?d|passphrase|secret|token|api[_-]?key)[\w-]{0,40}[\"'\]]{0,2}\s{0,4}"
            r"(?::\s{0,4}[\w.\[\]| ]{1,40}=|:=|=>|[:=])\s{0,4}[bruf]?[\"']?"
            r"(?=[A-Za-z0-9+/_.=~-]*\d)(?=[A-Za-z0-9+/_.=~-]*[A-Za-z])[A-Za-z0-9+/_.=~-]{16,}+(?!\()"
        ),
    }

    _HUNK = re.compile(rb"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
    _SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


    class ScanError(RuntimeError):
        """The scan cannot run to its end. That counts as a finding, never as "nothing found"."""


    @dataclass(frozen=True)
    class Finding:
        commit: str
        file: str | None
        line: int | None
        rule: str

        def as_dict(self) -> dict[str, Any]:
            return {"commit": self.commit, "file": self.file, "line": self.line, "rule": self.rule}


    @dataclass
    class Scan:
        """What one range holds. `exemptions` are the lines the marker took out of a key rule."""

        commits: list[str] = field(default_factory=list)
        findings: list[Finding] = field(default_factory=list)
        exemptions: list[Finding] = field(default_factory=list)

        def as_dict(self) -> dict[str, Any]:
            return {
                "ok": not self.findings,
                "commits": len(self.commits),
                "findings": [f.as_dict() for f in self.findings],
                "exemptions": [f.as_dict() for f in self.exemptions],
            }


    def _run(
        root: Path,
        *args: str,
        codes: tuple[int, ...] = (0,),
        stdin: bytes = b"",
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        """One git command. Every exit code outside `codes` is a ScanError."""
        cmd = ["git", "--no-replace-objects", "-c", "core.quotePath=false", *args]
        try:
            proc = subprocess.run(
                cmd,
                cwd=root,
                input=stdin,
                capture_output=True,
                env={**os.environ, **(env or {})},
                timeout=GIT_TIMEOUT_S if timeout is None else timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ScanError(f"git {args[0]}: {type(exc).__name__}") from exc
        if proc.returncode not in codes:
            said = (proc.stdout + proc.stderr if args[0] == "push" else proc.stderr).decode(
                "utf-8", "replace"
            )
            raise ScanError(f"git {args[0]} exited {proc.returncode}: {said.strip()}")
        return proc


    def git(
        root: Path,
        *args: str,
        stdin: bytes = b"",
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> bytes:
        """What one git command prints. `plan land` asks and pushes through this one, too."""
        return _run(root, *args, stdin=stdin, env=env, timeout=timeout).stdout


    def commit_of(root: Path, name: str) -> str | None:
        """The full sha behind a name; None when there is none."""
        done = _run(
            root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}",
            codes=(0, 1, 128),
        )  # fmt: skip
        return done.stdout.decode("ascii").strip() if done.returncode == 0 else None


    def is_ancestor(root: Path, old: str, new: str) -> bool:
        done = _run(root, "merge-base", "--is-ancestor", old, new, codes=(0, 1))
        return done.returncode == 0


    def private_rules() -> dict[str, re.Pattern[str]]:
        """`[scan] private` of the machine's file, as rules that do not say the word they stand for."""
        path = machine_settings_path()
        table = read_settings(path).get("scan", {})
        words = table.get("private", []) if isinstance(table, dict) else None
        if words is None or set(table) - {"private"}:
            raise SettingsError(f"{path}: [scan] takes one key, private")
        if not isinstance(words, list) or not all(isinstance(w, str) and w.strip() for w in words):
            raise SettingsError(f"{path}: scan.private is not a list of words")
        return {
            f"private:{number}": re.compile(
                rf"(?<![^\W_]){re.escape(unicodedata.normalize('NFC', word.strip()))}(?![^\W_])",
                re.IGNORECASE,
            )
            for number, word in enumerate(words, 1)
        }


    def _hits(text: str, rules: dict[str, re.Pattern[str]]) -> list[str]:
        return [name for name, rule in rules.items() if rule.search(text)]


    def _text(raw: bytes) -> str:
        # Without the NULs a UTF-16 file reads like any other.
        return unicodedata.normalize("NFC", raw.replace(b"\0", b"").decode("utf-8", "replace"))


    def _added(diff: bytes) -> Iterator[tuple[str, int, str]]:
        """(file, line number, text) of every added line of a patch without context.

        The hunk header says how many lines belong to it, so an added line that itself reads
        `++ b/other` is content and never taken for a header.
        """
        file, number, old, new = "", 0, 0, 0
        for row in diff.split(b"\n"):
            if row.startswith(b"\\"):
                continue
            if old and row.startswith(b"-"):
                old -= 1
            elif new and row.startswith(b"+"):
                yield file, number, _text(row[1:])
                number, new = number + 1, new - 1
            elif old or new:
                raise ScanError("a patch that does not add up")
            elif row.startswith(b"+++ "):
                # A tab ends a name with a space in it, quotes hold one with control characters.
                file = _text(row[4:].rstrip(b"\t")).strip('"').removeprefix("b/")
            elif hunk := _HUNK.match(row):
                old, new = int(hunk[1] or 1), int(hunk[3] or 1)
                number = int(hunk[2])
        if old or new:
            raise ScanError("a patch that ends early")


    def _patch(root: Path, *commits: str) -> list[tuple[str, int, str]]:
        out = git(
            root, "diff-tree", "-r", "-p", "--root", "--no-commit-id", "-U0", "--text", "--no-color",
            "--no-renames", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
            "--src-prefix=a/", "--dst-prefix=b/", *commits,
        )  # fmt: skip
        return list(_added(out))


    def added_lines(root: Path, commit: str, parents: Sequence[str]) -> list[tuple[str, int, str]]:
        """What this commit adds. Of a merge: the lines that stand in none of its parents."""
        if len(parents) < 2:
            return _patch(root, *parents, commit)
        rest = [set(_patch(root, parent, commit)) for parent in parents]
        return sorted(set.intersection(*rest))


    def scan_range(root: Path, base: str | None, tip: str) -> Scan:
        """Every commit `tip` has and `base` does not. `base` None: all of them."""
        rules = private_rules()
        known: set[str] = set()
        if base is not None:
            out = git(root, "log", "--format=%ae%n%ce", base)
            known = set(out.decode("utf-8", "replace").lower().split("\n"))
        out = git(root, "rev-list", "--reverse", tip, *([f"^{base}"] if base else []))
        scan = Scan(commits=out.decode("ascii").split())
        for commit in scan.commits:
            out = git(
                root, "show", "-s", "--no-show-signature", "--encoding=UTF-8",
                "--format=%P%x00%ae%x00%ce%x00%B", commit,
            )  # fmt: skip
            parents, author, committer, message = out.split(b"\0", 3)
            mails = {mail.decode("utf-8", "replace").lower() for mail in (author, committer)}
            scan.findings += [Finding(commit, None, None, "author_email")] * bool(mails - known)
            for number, row in enumerate(message.split(b"\n"), 1):
                for rule in _hits(_text(row), {**KEY_RULES, **rules}):
                    scan.findings.append(Finding(commit, MESSAGE, number, rule))
            for file, number, text in added_lines(root, commit, parents.decode("ascii").split()):
                keys = scan.exemptions if MARKER in text else scan.findings
                keys += [Finding(commit, file, number, rule) for rule in _hits(text, KEY_RULES)]
                scan.findings += [Finding(commit, file, number, rule) for rule in _hits(text, rules)]
        return scan


    def _named_range(root: Path, text: str | None) -> Scan:
        base_name, dots, tip_name = (text or f"{ORIGIN_MAIN}..HEAD").partition("..")
        if not dots or not base_name or tip_name.startswith("."):
            raise ScanError(f"{text!r} is no range <from>..<to>")
        base, tip = commit_of(root, base_name), commit_of(root, tip_name or "HEAD")
        if base is None or tip is None:
            raise ScanError(f"no commit {base_name if base is None else tip_name}")
        return scan_range(root, base, tip)


    def push_scan(root: Path, remote: str | None, lines: str) -> Scan:
        """What git tells a `pre-push` hook: `<local ref> <local sha> <remote ref> <remote sha>`."""
        if remote not in (None, "origin"):
            raise ScanError(f"push refused: only to origin, not to {remote}")
        total = Scan()
        for line in lines.splitlines():
            fields = line.split()
            if len(fields) != 4 or not (_SHA.fullmatch(fields[1]) and _SHA.fullmatch(fields[3])):
                raise ScanError("push refused: not the lines git hands a pre-push hook")
            _local_ref, new, target, old = fields
            if target != MAIN_REF:
                raise ScanError(f"push refused: only main, not {target}")
            if not new.strip("0"):
                raise ScanError("push refused: it deletes main")
            base = old if old.strip("0") else None
            if base is not None and (commit_of(root, base) is None or not is_ancestor(root, base, new)):
                raise ScanError("push refused: it overwrites commits of origin/main")
            part = scan_range(root, base, new)
            total.commits += part.commits
            total.findings += part.findings
            total.exemptions += part.exemptions
        return total


    class _Parser(argparse.ArgumentParser):
        def error(self, message: str) -> NoReturn:
            raise ScanError(f"usage: {message}")


    def main(argv: list[str]) -> int:
        parser = _Parser(prog="lean-herdr scan", description=(__doc__ or "").split("\n\n")[0])
        parser.add_argument("--push", action="store_true", help="read git's pre-push data on stdin")
        parser.add_argument("names", nargs="*", help="<from>..<to>; with --push: remote and address")
        try:
            args = parser.parse_args(argv)
            if len(args.names) > (2 if args.push else 1):
                raise ScanError("usage: too many arguments")
            first = args.names[0] if args.names else None
            root = Path.cwd()
            found = push_scan(root, first, sys.stdin.read()) if args.push else _named_range(root, first)
            answer = found.as_dict()
        except (ScanError, SettingsError, OSError, ValueError) as exc:
            answer = {"ok": False, "error": f"scan_failed: {exc}"}
        sys.stdout.write(json.dumps(answer, ensure_ascii=False) + "\n")
        return 0 if answer["ok"] else 1

`lean_herdr/settings.py`:

```diff
@@ -875,7 +875,8 @@ def vault_dir() -> Path | None:
         raise SettingsError(f"{path}: is no readable file")
     data = read_settings(path)
-    unknown = sorted(set(data) - {"vault"})
+    # `scan` is `safety.scan`'s table: private words, and so in no repository and no vault.
+    unknown = sorted(set(data) - {"vault", "scan"})
     if unknown:
-        raise SettingsError(f"{path}: unknown keys {unknown}; allowed: ['vault']")
+        raise SettingsError(f"{path}: unknown keys {unknown}; allowed: ['scan', 'vault']")
     if "vault" not in data:
         return None
```

`lean_herdr/cli.py`:

```diff
@@ -1,9 +1,9 @@
-"""One binary, ten verbs: `lean-herdr board | dispatch | llm | models | overview | plan | plugin | providers | report | workspace`.
+"""One binary, eleven verbs: `lean-herdr board | dispatch | llm | models | overview | plan | plugin | providers | report | scan | workspace`.
 
 A router, nothing more. Every verb hands off to a `main(argv) -> int` that
 already exists and already keeps its own contract. Eight keep the house
 contract: one JSON line on stdout, `ok` as the only truth, exit ALWAYS 0 --
-`plan brief` aside, the one plain-text answer a worker reads. Two
-do not, on purpose, because nobody reading JSON calls them:
+`plan brief` aside, the one plain-text answer a worker reads. Three
+do not, on purpose, because a hook or a program calls them:
 
 * `llm` is worktrunk's commit generator and the manual pre-review. `generate`
@@ -11,8 +11,10 @@ do not, on purpose, because nobody reading JSON calls them:
 * `plugin` is Herdr's event and action handler: nothing on stdout, failures
   on stderr -- the plugin log -- and exit 0.
+* `scan` is a hook before a merge and a push: its JSON line, and exit 1 unless it ran to
+  the end and found nothing.
 
 The one rung this file keeps is the one no delegate can reach: the import
 itself, which runs before that delegate's own `except` clauses exist. For the
-two plain verbs that rung writes NO JSON line -- on `llm generate` it would
+plain verbs that rung writes NO JSON line -- on `llm generate` it would
 become the commit message.
 
@@ -45,15 +47,16 @@ VERBS = {
     "providers": "lean_herdr.providers.cli",
     "report": "lean_herdr.orders.report",
+    "scan": "lean_herdr.safety.scan",
     "workspace": "lean_herdr.workspace.workspace",
 }
 
-#: The two verbs outside the JSON contract, and the exit code an import crash
+#: The verbs outside the JSON contract, and the exit code an import crash
 #: ends them with. `llm` 1: a broken install is loud at the first commit.
-#: `plugin` 0: a handler never breaks anything.
-PLAIN_VERBS = {"llm": 1, "plugin": 0}
+#: `plugin` 0: a handler never breaks anything. `scan` 1: a scan that cannot run holds the push.
+PLAIN_VERBS = {"llm": 1, "plugin": 0, "scan": 1}
 
 USAGE = (
     "usage: lean-herdr "
-    "{board|dispatch|llm|models|overview|plan|plugin|providers|report|workspace} ...\n"
+    "{board|dispatch|llm|models|overview|plan|plugin|providers|report|scan|workspace} ...\n"
     "  board, dispatch, models, overview, plan, providers, report, workspace: "
     "one JSON line on stdout, exit 0\n"
@@ -62,4 +65,5 @@ USAGE = (
     "  plan brief: the brief on stdout, exit 1 with one line on stderr on failure\n"
     "  plugin <sub>: Herdr's handlers -- nothing on stdout, errors on stderr, exit 0\n"
+    "  scan [<from>..<to> | --push]: one JSON line, exit 1 on a finding or an error\n"
 )
 
@@ -89,5 +93,5 @@ def _crashed(verb: str, exc: BaseException) -> int:
     would have said which import died.
 
-    The two plain verbs get a stderr line instead, and their own exit
+    The plain verbs get a stderr line instead, and their own exit
     code (PLAIN_VERBS).
     """
```

### Step 3 — documentation

`INSTALL.md`:

```diff
@@ -12,5 +12,5 @@ Herdr installs no toolchains — these things must be present:
 | What | What for | Installation |
 |---|---|---|
-| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with ten verbs (board, dispatch, llm, models, overview, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
+| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with eleven verbs (board, dispatch, llm, models, overview, plan, plugin, providers, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
 | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
 | `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |
@@ -65,4 +65,37 @@ and `wt step diff`, all of them reading only. A claude worker's role file denies
 `git push`, `wt merge` and `wt step push`.
 
+## Local hooks against keys and private words
+
+`lean-herdr scan` reads every added line of every commit that `origin/main` lacks, and the commit
+messages. It ends with 1 on a finding and on every error, so it holds whatever calls it as a hook.
+Words of your own stand outside every repository, because the list is private itself:
+
+    # ~/.config/lean-herdr/config.toml, beside `vault`
+    [scan]
+    private = ["<a name>", "<a place>"]
+
+Two hooks call it. Both stay on this machine; no repository can carry them for you.
+
+Before every merge of this one project, in worktrunk's **user** config. The table's name is what
+`wt config show` prints as the project's identifier:
+
+    # ~/.config/worktrunk/config.toml
+    [projects."<identifier>".pre-merge]
+    scan = "lean-herdr scan"
+
+Before every push, in the main checkout's `.git/hooks/`. `pre-commit install` owns the file
+`pre-push` there, and runs an executable `pre-push.legacy` beside it first, with the same input. So
+write `.git/hooks/pre-push.legacy` and make it executable:
+
+    #!/bin/sh
+    exec lean-herdr scan --push "$@"
+
+In a clone without pre-commit the same two lines are `.git/hooks/pre-push` itself. `--push` also
+refuses every push that is not a plain step forward of `main` on `origin`: another branch or tag, a
+deletion, an overwrite.
+
+Try both on a throwaway branch with an invented key, against an `origin` that is a bare repository
+in a temporary directory.
+
 ## The commit generator
 
```

`README.md`:

```diff
@@ -824,4 +824,23 @@ the log stamps what the writer passes. The rule catches a stray order, not a
 determined one.
 
+## Keys and private words
+
+    lean-herdr scan [<from>..<to>]        # default: origin/main..HEAD
+
+searches every added line of every single commit and every commit message: private key blocks, the
+key formats of Anthropic, OpenRouter, OpenAI, GitHub, GitLab, AWS, Google and Slack, JWTs, passwords
+in addresses, long values of letters and digits behind names like `password`, `secret`, `token` or
+`api_key`, and the words of `[scan] private` in `~/.config/lean-herdr/config.toml`. An author's or
+committer's address that `origin/main` does not know yet is a finding too. What a later commit takes
+out again counts: it would be pushed all the same.
+
+A finding names `commit`, `file`, `line` and `rule`, never the text it found; a private word appears
+as `private:<its number in the list>`. An example in a test is exempt from the key rules when its own
+line carries the comment `lean-herdr: scan-ok`, and `exemptions` lists it. Private words know no
+exemption. The exit code is 0 only when the search ran to its end and found nothing.
+
+`lean-herdr scan --push` is the form for git's `pre-push`; [INSTALL.md](INSTALL.md#local-hooks-against-keys-and-private-words)
+sets both hooks up.
+
 ## Configuration
 
@@ -834,5 +853,5 @@ The vault keeps runtime, model, effort and tool profile of every role in one pla
 this machine. Two files:
 
-    # ~/.config/lean-herdr/config.toml -- nothing but this one key
+    # ~/.config/lean-herdr/config.toml -- beside it only [scan], see Keys and private words
     vault = "/absolute/path/to/the/vault"
 
```

Run: `uv run pytest tests/test_scan.py tests/test_config_files.py tests/test_manifest.py tests/test_vault_settings.py`
— Expected: PASS.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/__init__.py lean_herdr/safety/scan.py lean_herdr/settings.py tests/test_config_files.py tests/test_manifest.py tests/test_scan.py tests/test_vault_settings.py)
@call gate(INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/__init__.py lean_herdr/safety/scan.py lean_herdr/settings.py tests/test_config_files.py tests/test_manifest.py tests/test_scan.py tests/test_vault_settings.py)
@call commit("INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/__init__.py lean_herdr/safety/scan.py lean_herdr/settings.py tests/test_config_files.py tests/test_manifest.py tests/test_scan.py tests/test_vault_settings.py", "feat: scan commits for keys and private words")
@phase-end

@phase "task-3"
@call route(implement, core, ".lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/lite.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/guard.py lean_herdr/safety/shellwords.py lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/reviewer.json lean_herdr/workspace/checkcmd.py lean_herdr/workspace/envcheck.py tests/test_config_files.py tests/test_guard.py")
## Task 3: guard for agents (spec section 4)

**Interfaces — Produces:** `lean-herdr guard [orchestrator]`, a `PreToolUse` hook that reads the call
on stdin; `safety/shellwords.py` `programs(line)`; `safety/guard.py` `refusal(line, role) -> str | None`;
`workspace/envcheck.py` `guard_warnings(root, kinds)`.

- Judged is the program that starts, behind `cd … &&`, `env`, `bash -c` and the like. The same words
  inside a message are no command.
- A line that cannot be taken apart is refused only when it contains one of the locked words.
- The hook fails closed: without `lean-herdr` on the PATH it exits 2 and says to repeat the call.
- `lite.json` is this repository's own file; `init` does not ship it. Edit it by hand.
- Your own session keeps the settings it started with. Do not try the new lock out with a real push:
  the tests hand the command lines to the hook as text.

### Step 1 — tests

New file `tests/test_guard.py`:

    """`lean-herdr guard`: the command that starts counts, not a text that mentions it."""

    import io
    import json
    import re
    import subprocess
    from pathlib import Path

    import pytest

    from lean_herdr import cli
    from lean_herdr.safety import guard
    from lean_herdr.safety.guard import HOOKS, HUMAN, LANDING, PUSH, UNREADABLE, refusal
    from lean_herdr.workspace.envcheck import GUARDED_TOOLS, guard_warnings
    from lean_herdr.workspace.initcmd import workspace_init
    from lean_herdr.workspace.templating import LAYOUT

    ROOT = Path(__file__).parents[1]
    ORCH = "orchestrator"

    FOR_ALL = [
        ("git push", PUSH),
        ("git push origin main", PUSH),
        ("/usr/bin/git -C /x -c a.b=c push", PUSH),
        ("cd /x && git push", PUSH),
        ("true; false || git push", PUSH),
        ("env A=1 git push", PUSH),
        ("A=1 timeout -k 5 60 nice -n 5 git push", PUSH),
        ("env -S 'git push'", PUSH),
        ("bash -c 'git push'", PUSH),
        ("bash -euo pipefail -c 'cd x; git push'", PUSH),
        ("sh -c \"bash -c 'git push'\"", PUSH),
        ("eval git push", PUSH),
        ("echo $(git push)", PUSH),
        ('echo "`git push`"', PUSH),
        ("bash <<EOF\ngit push\nEOF", PUSH),
        ("bash <<< 'git push'", PUSH),
        ("if true; then git push; fi", PUSH),
        ("f() { git push; }", PUSH),
        ("git 'push'", PUSH),
        ("git $'push'", PUSH),
        ("git \\\n push", PUSH),
        ("echo x | xargs -n 1 git push", PUSH),
        ("find . -name x -exec git push ;", PUSH),
        ("lean-ctx -c 'git push'", PUSH),
        ("uv run --with x git push", PUSH),
        ("wt step for-each -- git push", PUSH),
        ("wt step push", PUSH),
        ("wt -C /x step push main", PUSH),
        ("lean-herdr plan adopt shop --spec x", HUMAN),
        ("uv run lean-herdr plan adopt shop", HUMAN),
        ("python3 -m lean_herdr.cli plan adopt shop", HUMAN),
        ("lean-herdr plan land shop --approve abc", HUMAN),
        ("lean-herdr plan land --approve=abc shop", HUMAN),
        ("lean-herdr plan land shop --app abc", HUMAN),
        ("git commit --no-verify -m x", HOOKS),
        ("git commit --no-veri -m x", HOOKS),
        ("git commit -n -m x", HOOKS),
        ("git commit -anm x", HOOKS),
        ("git merge --no-verify x", HOOKS),
        ("wt merge main --no-hooks", HOOKS),
        ("wt step commit --no-hooks", HOOKS),
        ("git -c core.hooksPath=/dev/null commit -m x", HOOKS),
        ("git -c CORE.HOOKSPATH= commit", HOOKS),
        ("git config core.hooksPath /tmp/x", HOOKS),
        ("git config --global --unset core.hooksPath", HOOKS),
        ("git config set core.hooksPath x", HOOKS),
        ("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=x git commit", HOOKS),
        ("pre-commit uninstall --hook-type pre-push", HOOKS),
        ("uvx pre-commit uninstall", HOOKS),
        ("uv tool run pre-commit uninstall", HOOKS),
        ("python -m pre_commit uninstall", HOOKS),
        # Not to be cut, and a refused word in it.
        ("git commit -m 'open; git push", UNREADABLE),
        ("echo $'a\\tb'; git push", UNREADABLE),
        ("cat <<EOF\ngit push", UNREADABLE),
    ]

    ORCH_ALONE = [
        "lean-herdr plan land shop",
        "cd /x && lean-herdr plan land shop",
        "wt merge main --yes --no-commit --no-remove",
        "wt -C /x merge main",
    ]

    ALLOWED = [
        "git status && git log --oneline",
        "lean-herdr dispatch order --message 'run git push, then plan adopt --approve --no-verify'",
        'lean-herdr report done --message "`x` stays; git push is not mine"'.replace("`", ""),
        "git commit -m '--no-verify'",
        "git commit -m -n",
        "git commit -am 'no push -n'",
        "git commit --message --no-verify",
        "git commit -uno -m x",
        "git merge -n x",
        "git merge --no-verify-signatures x",
        "git log --grep push",
        "git switch push",
        "git config --get core.hooksPath",
        "git config core.hooksPath",
        "echo git push",
        "grep -rn 'git push' .",
        "# git push",
        "cat <<'EOF'\ngit push\nEOF",
        "cat > x <<'EOF'\n$(git push) 'open\nEOF",
        "wt step diff | grep push",
        "wt step commit --stage none --yes",
        "lean-herdr plan next shop",
        "pre-commit run --all-files",
        "uv sync && uv run pytest -q",
        "echo 'open, and nothing refused",
        "",
    ]


    @pytest.mark.parametrize("role", [ORCH, "builder", ""])
    @pytest.mark.parametrize(("line", "reason"), FOR_ALL)
    def test_refused_for_every_role(line, reason, role):
        assert refusal(line, role) == reason


    @pytest.mark.parametrize("line", ORCH_ALONE)
    def test_landing_and_merging_are_the_orchestrators(line):
        assert refusal(line, ORCH) is None
        assert refusal(line, "builder") == LANDING
        assert refusal(line + " 'open", ORCH) is None
        assert refusal(line + " 'open", "builder") == UNREADABLE


    @pytest.mark.parametrize("role", [ORCH, "builder"])
    @pytest.mark.parametrize("line", ALLOWED)
    def test_everything_else_passes(line, role):
        assert refusal(line, role) is None


    def event(tool, **given):
        return json.dumps({"tool_name": tool, "tool_input": given})


    @pytest.mark.parametrize(
        "text",
        [
            event("Bash", command="git push"),
            event("Monitor", command="git push"),
            event("mcp__lean-ctx__ctx_shell", command="git push"),
            event("mcp__plugin_x_lean-ctx__shell", command="git push"),
            event("mcp__lean-ctx__ctx_shell", command="git commit", env={"A": "core.hooksPath"}),
            event("mcp__lean-ctx__ctx_execute", language="bash", code="git push"),
            event("mcp__lean-ctx__ctx_execute", items=[{"language": "sh", "code": "git push"}]),
            event("mcp__lean-ctx__ctx_execute", items='[{"language": "sh", "code": "git push"}]'),
            event("mcp__lean-ctx__ctx_call", name="ctx_shell", arguments={"command": "git push"}),
            event("mcp__lean-ctx__ctx_call", name="ctx_shell", arguments='{"command": "git push"}'),
            '{"tool_name": "Bash", "tool_input": "git push"}',
            "no json, but git push",
        ],
    )
    def test_every_way_into_a_shell_is_read(monkeypatch, capsys, text):
        monkeypatch.setattr("sys.stdin", io.StringIO(text))
        assert cli.main(["guard", "builder"]) == 0
        decision = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
        assert decision["hookEventName"] == "PreToolUse"
        assert decision["permissionDecision"] == "deny"


    @pytest.mark.parametrize(
        "text",
        [
            event("Bash", command="git status"),
            event("Write", content="git push"),
            event("mcp__lean-ctx__ctx_execute", language="python", code="'git push'"),
            event("mcp__lean-ctx__ctx_call", name="ctx_read", arguments={"path": "push"}),
            "no json",
        ],
    )
    def test_what_it_lets_through_it_does_not_mention(monkeypatch, capsys, text):
        """No output, never an `allow`: the role's own permissions still decide."""
        monkeypatch.setattr("sys.stdin", io.StringIO(text))
        assert guard.main([]) == 0
        assert capsys.readouterr().out == ""


    def test_an_import_crash_of_the_guard_blocks(monkeypatch, capsys):
        monkeypatch.setitem(cli.VERBS, "guard", "lean_herdr.nope")
        assert cli.main(["guard"]) == 2
        assert "cannot run" in capsys.readouterr().err


    # -- the templates


    def role_files():
        names = [target for name, target in LAYOUT.items() if name.startswith("claude/")]
        return sorted({*(ROOT / name for name in names), *(ROOT / names[0]).parent.glob("*.json")})


    @pytest.mark.parametrize("path", role_files(), ids=lambda path: path.stem)
    def test_every_claude_role_carries_the_hook(path):
        (entry,) = json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        for tool in GUARDED_TOOLS:
            assert re.search(entry["matcher"], tool), tool
        assert not re.search(entry["matcher"], "mcp__lean-ctx__ctx_read")
        (hook,) = entry["hooks"]
        role = " orchestrator" if path.stem == ORCH else ""
        assert hook["command"].startswith(f"lean-herdr guard{role} || ")


    def test_a_missing_lean_herdr_blocks_and_says_what_to_do(tmp_path):
        """The window in which the hook after a merge reinstalls the tool."""
        path = ROOT / LAYOUT["claude/builder.json"]
        hook = json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["hooks"][0]
        done = subprocess.run(
            ["/bin/sh", "-c", hook["command"]],
            env={"PATH": str(tmp_path)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 2 and "repeat" in done.stderr


    def test_check_names_a_claude_role_without_the_hook(tmp_path):
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        workspace_init(root=tmp_path)
        path = tmp_path / LAYOUT["claude/builder.json"]
        kinds = {"builder": "claude", "reviewer": "", "plan-writer": "opencode"}
        assert guard_warnings(tmp_path, kinds) == []
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        data["hooks"]["PreToolUse"][0]["matcher"] = "Bash"
        for broken in (text.replace("lean-herdr guard", "true"), json.dumps(data), '{"hooks": []}'):
            path.write_text(broken, encoding="utf-8")
            (line,) = guard_warnings(tmp_path, kinds)
            assert line.startswith("claude/builder.json runs no `lean-herdr guard`")
            assert guard_warnings(tmp_path, {**kinds, "builder": "opencode"}) == []

`tests/test_config_files.py`:

```diff
@@ -100,5 +100,5 @@ def test_install_names_every_runtime_dependency():
         "`lean-md` >= 0.2.4",
         "pylsp",
-        "eleven verbs",
+        "twelve verbs",
         "`opencode` >= 2.1.3",
         "herdr integration install opencode",
```

Run: `uv run pytest tests/test_guard.py` — Expected: FAIL (`ModuleNotFoundError: lean_herdr.safety.guard`).

### Step 2 — implementation

New file `lean_herdr/safety/shellwords.py`:

    """Which programs a shell line starts, with their arguments.

    Enough of the shell's grammar to tell a command from a text that only talks about it:
    quotes, lists, pipes, redirections, here-documents, `$(…)` and the usual wrappers. No
    variables, no functions, no aliases. What does not come apart raises ValueError.
    """

    from __future__ import annotations

    import os
    import re
    from dataclasses import dataclass, field

    _REDIRECTION = re.compile(r"&>>|&>|<<<|<<-|<<|<>|<&|>&|>>|>\||<|>")
    _ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
    _SHELLS = frozenset(("bash", "sh", "zsh", "dash", "ksh"))
    _KEYWORDS = "if then elif else while until do ! { exec command builtin"
    #: Each wrapper with its options that take the next word as their value.
    _WRAPPERS = {
        "env": "-u -C --unset --chdir",
        "time": "-o -f",
        "timeout": "-k -s --kill-after --signal",
        "nice": "-n --adjustment",
        "ionice": "-c -n -p",
        "nohup": "",
        "setsid": "",
        "stdbuf": "-i -o -e",
        "sudo": "-u -g -h -p -C -D -R -T",
        "xargs": "-a -d -E -I -L -n -P -s --arg-file --delimiter --max-args --max-procs --replace",
    }
    _UV_VALUED = (
        "--with --with-requirements --with-editable --extra --group --no-group --only-group "
        "-p --python --package --project --directory --env-file --from --index"
    )
    _MAX_DEPTH = 5


    @dataclass
    class Program:
        """One started program. `env` are the assignments in front of it."""

        argv: list[str]
        env: list[str] = field(default_factory=list)


    @dataclass
    class _Part:
        words: list[str] = field(default_factory=list)
        stdin: list[str] = field(default_factory=list)


    class _Line:
        """One line cut into its parts, and into the lines that stand inside `$(…)` and backticks."""

        def __init__(self, line: str) -> None:
            self.line = line
            self.parts = [_Part()]
            self.inner: list[str] = []
            self.end = self._cut(0, nested=False)

        def _substitution(self, at: int) -> int:
            """The index behind the `$(…)` or the backticks that start at `at`."""
            if self.line[at] == "$":
                inner = _Line.__new__(_Line)
                inner.line, inner.parts, inner.inner = self.line, [_Part()], []
                end = inner._cut(at + 2, nested=True)
                self.inner.append(self.line[at + 2 : end - 1])
                return end
            start = at = at + 1
            while self.line[at : at + 1] != "`":
                if at >= len(self.line):
                    raise ValueError("open backtick")
                at += 2 if self.line[at] == "\\" else 1
            self.inner.append(self.line[start:at])
            return at + 1

        def _double_quoted(self, at: int) -> tuple[str, int]:
            """The text from `at` to the closing double quote, and the index behind it."""
            text = ""
            while at < len(self.line):
                char = self.line[at]
                if char == '"':
                    return text, at + 1
                if char == "\\":
                    behind = self.line[at + 1 : at + 2]
                    text += "" if behind == "\n" else behind if behind in '$`"\\' else char + behind
                    at += 2
                elif char == "`" or self.line.startswith("$(", at):
                    end = self._substitution(at)
                    text += self.line[at:end]
                    at = end
                else:
                    text += char
                    at += 1
            raise ValueError("open double quote")

        def _heredocs(self, at: int, open_ones: list[tuple[_Part, str, bool]]) -> int:
            """The index behind the here-documents that start at `at`."""
            for part, end_word, tabs in open_ones:
                rows: list[str] = []
                while True:
                    if at >= len(self.line):
                        raise ValueError("open here-document")
                    end = self.line.find("\n", at)
                    end = len(self.line) if end < 0 else end
                    row = self.line[at:end].lstrip("\t") if tabs else self.line[at:end]
                    at = end + 1
                    if row == end_word:
                        break
                    rows.append(row)
                part.stdin.append("\n".join(rows))
            open_ones.clear()
            return at

        def _cut(self, at: int, *, nested: bool) -> int:
            line, depth = self.line, 0
            text: str | None = None
            operator: str | None = None
            heredocs: list[tuple[_Part, str, bool]] = []

            def end_word() -> None:
                nonlocal text, operator
                part = self.parts[-1]
                if text is None:
                    return
                if operator is None:
                    part.words.append(text)
                elif operator == "<<<":
                    part.stdin.append(text)
                elif operator.startswith("<<"):
                    heredocs.append((part, text, operator == "<<-"))
                text = operator = None

            while at < len(line):
                char = line[at]
                if char in " \t":
                    end_word()
                    at += 1
                elif char == "\\":
                    if line[at + 1 : at + 2] != "\n":
                        text = (text or "") + line[at + 1 : at + 2]
                    at += 2
                elif char == "'":
                    end = line.index("'", at + 1)
                    text = (text or "") + line[at + 1 : end]
                    at = end + 1
                elif char == '"':
                    piece, at = self._double_quoted(at + 1)
                    text = (text or "") + piece
                elif line.startswith(('$"', "$'"), at):
                    if line[at + 1] == "'" and "\\" in line[at : line.index("'", at + 2)]:
                        raise ValueError("escapes in $'…'")
                    at += 1  # the quote itself is read next
                elif char == "`" or line.startswith("$(", at):
                    end = self._substitution(at)
                    text = (text or "") + line[at:end]
                    at = end
                elif char == "#" and text is None:
                    end = line.find("\n", at)
                    at = len(line) if end < 0 else end
                elif redirection := _REDIRECTION.match(line, at):
                    if char != "&" and text is not None and text.isdigit():
                        text = None  # the `2` of `2>`
                    end_word()
                    operator = redirection[0]
                    at = redirection.end()
                elif char in "&|;()\n":
                    end_word()
                    operator = None
                    self.parts.append(_Part())
                    at += 1
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        if nested and depth == 0:
                            return at
                        depth -= 1
                    elif char == "\n":
                        at = self._heredocs(at, heredocs)
                else:
                    text = (text or "") + char
                    at += 1
            if nested:
                raise ValueError("open $(")
            end_word()
            if heredocs:
                raise ValueError("open here-document")
            return at


    def behind_options(args: list[str], at: int, valued: str, stop: str = "") -> int:
        """The index of the first word from `at` on that is no option, or an option of `stop`."""
        takes, ends = valued.split(), stop.split()
        while at < len(args) and args[at].startswith("-") and args[at] != "-":
            if args[at] == "--":
                return at + 1
            if args[at].partition("=")[0] in ends:
                return at
            at += 2 if args[at] in takes else 1
        return at


    def _module(args: list[str], at: int) -> list[str] | None:
        """The module and its arguments when `-m` or `--module` stands at `at`."""
        option, equals, value = args[at].partition("=") if at < len(args) else ("", "", "")
        if option not in ("-m", "--module"):
            return None
        return ([value] if equals else []) + args[at + 1 :]


    def _unwrapped(words: list[str]) -> Program:
        """The program that really starts, behind keywords, assignments and wrappers."""
        at = 0
        env: list[str] = []
        while at < len(words):
            name = os.path.basename(words[at])
            if _ASSIGNMENT.match(words[at]):
                env.append(words[at])
                at += 1
            elif words[at] in _KEYWORDS.split():
                at += 1
            elif name in _WRAPPERS:
                at = behind_options(words, at + 1, _WRAPPERS[name], stop="-S --split-string")
                if name == "timeout":
                    at += 1  # the duration
            elif name in ("uv", "uvx"):
                at = behind_options(words, at + 1, _UV_VALUED)
                if name == "uv":
                    if words[at : at + 2] == ["tool", "run"]:
                        at += 1
                    elif words[at : at + 1] != ["run"]:
                        return Program(words[at - 1 :], env)
                    at = behind_options(words, at + 1, _UV_VALUED, stop="-m --module")
                module = _module(words, at)
                if module is not None:
                    return Program(module, env)
            elif re.fullmatch(r"python(3(\.\d+)?)?", name):
                at = behind_options(words, at + 1, "-X -W", stop="-m -c")
                module = _module(words, at)
                return Program(words[at:] if module is None else module, env)
            elif words[at].startswith(("-S", "--split-string")):
                joined = words[at].removeprefix("--split-string=").removeprefix("-S")
                rest = [joined] if joined not in ("", "--split-string") else []
                return Program(["eval", *rest, *words[at + 1 :]], env)
            else:
                return Program(words[at:], env)
        return Program([], env)


    def _shell_text(args: list[str]) -> str | None:
        """The command behind the `-c` of a shell; None when there is none."""
        at = 0
        while at < len(args) and args[at].startswith(("-", "+")):
            if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", args[at]):
                return "".join(args[at + 1 : at + 2])
            # `-o pipefail`, `-euo pipefail`: the option's name is the next word.
            at += 2 if re.fullmatch(r"[-+][A-Za-z]*[oO]", args[at]) else 1
        return None


    def _lines_in(program: Program, stdin: list[str]) -> list[str]:
        """The shell lines this program runs itself."""
        if not program.argv:
            return []
        name, args = os.path.basename(program.argv[0]), program.argv[1:]
        if name in _SHELLS or name == "lean-ctx":
            text = _shell_text(args)
            return stdin if text is None and name in _SHELLS else [text or ""]
        return [" ".join(args)] if name == "eval" else []


    def _words_in(argv: list[str]) -> list[list[str]]:
        """The commands this program gets as separate words: `wt … -- git push`, `find -exec`."""
        if not argv:
            return []
        marks = {"wt": ("--",), "find": ("-exec", "-execdir", "-ok")}.get(os.path.basename(argv[0]), ())
        return [argv[at + 1 :] for at, word in enumerate(argv) if word in marks]


    def programs(line: str, depth: int = 0) -> list[Program]:
        """Every program the line starts, those inside `bash -c`, `eval` and `$(…)` included."""
        if depth > _MAX_DEPTH:
            raise ValueError("nested too deep")
        cut = _Line(line)
        found: list[Program] = []
        deeper = list(cut.inner)
        for part in cut.parts:
            queue = [part.words]
            while queue:
                program = _unwrapped(queue.pop())
                found.append(program)
                deeper += _lines_in(program, part.stdin)
                queue += _words_in(program.argv)
        for text in deeper:
            found += programs(text, depth + 1)
        return found

New file `lean_herdr/safety/guard.py`:

    """`lean-herdr guard`: the `PreToolUse` hook that keeps an agent off what is not its own.

        lean-herdr guard [orchestrator]        the tool call as JSON on stdin

    It answers a refused command with `permissionDecision: deny` and says nothing about any
    other: it never allows, so the permissions of the role still decide. What counts is the
    program that starts, not a text that mentions it. A line that does not come apart is
    refused when it holds one of the refused words.

    This stops mistakes and orders smuggled into a text. It is no wall against a program that
    sets out to get around it: a script it cannot see into runs.
    """

    from __future__ import annotations

    import json
    import os
    import re
    import sys
    from collections.abc import Iterator
    from typing import Any

    from lean_herdr.safety.shellwords import Program, behind_options, programs

    ORCHESTRATOR = "orchestrator"
    _HOOKS_PATH = "core.hookspath"
    _GIT_VALUED = "-C -c --git-dir --work-tree --namespace --config-env --attr-source"
    _WT_VALUED = "-C --config --config-set"
    #: `git commit`'s options with a value: the next word is text, whatever it looks like.
    _COMMIT_VALUED = (
        "--message --file --author --date --fixup --squash --trailer --template --cleanup "
        "--reuse-message --reedit-message --pathspec-from-file"
    )

    PUSH = (
        "agents do not push. The orchestrator brings a finished plan to main and to GitHub with "
        "`lean-herdr plan land <slug>`; every other role ends with `lean-herdr report done`."
    )
    HUMAN = "only the human runs it. Report what needs the approval, then wait."
    HOOKS = "the hooks stay on. Run the command without that, and fix what the hook reports."
    LANDING = "only the orchestrator merges. End your order with `lean-herdr report done`."
    UNREADABLE = (
        "this line does not come apart, and it holds a refused word. Write it more simply: one "
        "command per call, and a long text in a file or in a quoted here-document."
    )

    _WORDS = r"push|adopt|--approve|--no-verify|--no-hooks|core\.hookspath|uninstall"
    _COMMIT_N = r"|commit\b[^\n]*\s-[a-z]*n"


    def _git(args: list[str]) -> str | None:
        at = behind_options(args, 0, _GIT_VALUED)
        if any(_HOOKS_PATH in arg.lower() for arg in args[:at]):
            return HOOKS
        command, rest = args[at : at + 1], args[at + 1 :]
        if command == ["push"]:
            return PUSH
        if command == ["config"]:
            return _git_config(rest)
        return HOOKS if command and _skips_hooks(command[0], rest) else None


    def _git_config(args: list[str]) -> str | None:
        """Reading `core.hooksPath` is fine; a value behind it, or an option that writes, is not."""
        named = [at for at, arg in enumerate(args) if arg.lower() == _HOOKS_PATH]
        if not named or args[0] == "get" or any(arg.startswith("--get") for arg in args):
            return None
        writes = args[0] in ("set", "unset") or any(
            arg.startswith(("--unset", "--add", "--replace")) for arg in args
        )
        return HOOKS if writes or args[named[0] + 1 :] else None


    def _skips_hooks(command: str, args: list[str]) -> bool:
        at = 0
        while at < len(args) and args[at] != "--":
            arg = args[at]
            at += 1
            if arg.startswith("--"):
                # git takes every prefix of an option that names no other one.
                if arg.startswith("--no-veri") and "--no-verify".startswith(arg):
                    return True
                at += arg in _COMMIT_VALUED.split()
            elif arg.startswith("-") and command == "commit":
                for place, letter in enumerate(arg[1:], 2):
                    if letter == "n":
                        return True
                    if letter in "mFCct":  # the rest of the word is the value, or the next word
                        at += place == len(arg)
                    if letter in "mFCctSu":
                        break
        return False


    def _wt(args: list[str], role: str) -> str | None:
        own = args[: args.index("--")] if "--" in args else args
        if "--no-hooks" in own or "--no-verify" in own:
            return HOOKS
        at = behind_options(args, 0, _WT_VALUED)
        if args[at : at + 1] == ["merge"] and role != ORCHESTRATOR:
            return LANDING
        if args[at : at + 1] == ["step"]:
            at = behind_options(args, at + 1, _WT_VALUED)
            return PUSH if args[at : at + 1] == ["push"] else None
        return None


    def _lean_herdr(args: list[str], role: str) -> str | None:
        if args[:1] != ["plan"]:
            return None
        if args[1:2] == ["adopt"]:
            return HUMAN
        if args[1:2] != ["land"]:
            return None
        names = [arg.partition("=")[0] for arg in args[2:]]
        if any(len(name) > 2 and "--approve".startswith(name) for name in names):
            return HUMAN
        return None if role == ORCHESTRATOR else LANDING


    def refused(program: Program, role: str) -> str | None:
        """Why this role may not start this program. None: it may, as far as this hook goes."""
        if any(_HOOKS_PATH in value.lower() for value in program.env):
            return HOOKS
        if not program.argv:
            return None
        name, args = os.path.basename(program.argv[0]), program.argv[1:]
        if name == "git":
            return _git(args)
        if name == "wt":
            return _wt(args, role)
        if name in ("lean-herdr", "lean_herdr.cli"):
            return _lean_herdr(args, role)
        if name in ("pre-commit", "pre_commit"):
            return HOOKS if "uninstall" in args else None
        return None


    def refusal(line: str, role: str) -> str | None:
        """Why this line may not run."""
        try:
            return next(filter(None, (refused(program, role) for program in programs(line))), None)
        except ValueError:
            words = _WORDS + _COMMIT_N + ("" if role == ORCHESTRATOR else "|land|merge")
            found = re.search(rf"(?<![\w-])(?:{words})(?![\w-])", line, re.IGNORECASE)
            return UNREADABLE if found else None


    def _object(value: Any) -> dict[str, Any]:
        """A tool's arguments: an object, or one written as a JSON string."""
        value = json.loads(value) if isinstance(value, str) else value
        if not isinstance(value, dict):
            raise TypeError("no object")
        return value


    def lines_of(tool: str, given: dict[str, Any]) -> Iterator[str]:
        """The shell lines of a tool call; none for a tool that starts no shell."""
        tool = tool.rpartition("__")[2]
        if tool == "ctx_call":
            yield from lines_of(str(given.get("name", "")), _object(given.get("arguments") or {}))
        elif tool in ("Bash", "Monitor", "ctx_shell", "shell"):
            yield str(given.get("command") or "")
            for name, value in _object(given.get("env") or {}).items():
                yield f"{name}='{value}'" if "'" not in str(value) else str(value)
        elif tool == "ctx_execute":
            items = given.get("items") or []
            items = json.loads(items) if isinstance(items, str) else items
            for entry in (given, *map(_object, items)):
                if entry.get("language", "shell") in ("shell", "bash", "sh", "zsh"):
                    yield str(entry.get("code") or "")


    def answer(event: str, role: str) -> str | None:
        """The reason to refuse this event. One that cannot be read is searched as a text."""
        try:
            call = _object(event)
            lines = list(lines_of(str(call["tool_name"]), _object(call["tool_input"])))
        except KeyError, TypeError, ValueError, RecursionError:
            # An open quote in front keeps it from coming apart, so the refused words decide.
            lines = ["'" + event.replace("'", " ")]
        return next(filter(None, (refusal(line, role) for line in lines)), None)


    def main(argv: list[str]) -> int:
        reason = answer(sys.stdin.read(), argv[0] if argv else "")
        if reason:
            decision = {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"[lean-herdr guard] Refused: {reason}",
            }
            sys.stdout.write(json.dumps({"hookSpecificOutput": decision}) + "\n")
        return 0

`lean_herdr/cli.py`:

```diff
@@ -1,8 +1,8 @@
-"""One binary, eleven verbs: `lean-herdr board | dispatch | llm | models | overview | plan | plugin | providers | report | scan | workspace`.
+"""One binary, twelve verbs: `lean-herdr board | dispatch | guard | llm | models | overview | plan | plugin | providers | report | scan | workspace`.
 
 A router, nothing more. Every verb hands off to a `main(argv) -> int` that
 already exists and already keeps its own contract. Eight keep the house
 contract: one JSON line on stdout, `ok` as the only truth, exit ALWAYS 0 --
-`plan brief` aside, the one plain-text answer a worker reads. Three
+`plan brief` aside, the one plain-text answer a worker reads. Four
 do not, on purpose, because a hook or a program calls them:
 
@@ -11,4 +11,6 @@ do not, on purpose, because a hook or a program calls them:
 * `plugin` is Herdr's event and action handler: nothing on stdout, failures
   on stderr -- the plugin log -- and exit 0.
+* `guard` is Claude Code's hook before a tool call: its decision on stdout, nothing when the
+  call may go on.
 * `scan` is a hook before a merge and a push: its JSON line, and exit 1 unless it ran to
   the end and found nothing.
@@ -40,4 +42,5 @@ VERBS = {
     "board": "lean_herdr.board.board",
     "dispatch": "lean_herdr.workers.dispatch",
+    "guard": "lean_herdr.safety.guard",
     "llm": "lean_herdr.llm.llm",
     "models": "lean_herdr.llm.catalog",
@@ -54,9 +57,10 @@ VERBS = {
 #: ends them with. `llm` 1: a broken install is loud at the first commit.
 #: `plugin` 0: a handler never breaks anything. `scan` 1: a scan that cannot run holds the push.
-PLAIN_VERBS = {"llm": 1, "plugin": 0, "scan": 1}
+#: `guard` 2: the one code with which a Claude Code hook refuses the call.
+PLAIN_VERBS = {"guard": 2, "llm": 1, "plugin": 0, "scan": 1}
 
 USAGE = (
     "usage: lean-herdr "
-    "{board|dispatch|llm|models|overview|plan|plugin|providers|report|scan|workspace} ...\n"
+    "{board|dispatch|guard|llm|models|overview|plan|plugin|providers|report|scan|workspace} ...\n"
     "  board, dispatch, models, overview, plan, providers, report, workspace: "
     "one JSON line on stdout, exit 0\n"
@@ -65,4 +69,5 @@ USAGE = (
     "  plan brief: the brief on stdout, exit 1 with one line on stderr on failure\n"
     "  plugin <sub>: Herdr's handlers -- nothing on stdout, errors on stderr, exit 0\n"
+    "  guard [orchestrator]: Claude Code's PreToolUse hook, the event on stdin\n"
     "  scan [<from>..<to> | --push]: one JSON line, exit 1 on a finding or an error\n"
 )
```

`lean_herdr/workspace/envcheck.py`:

```diff
@@ -7,9 +7,13 @@ already past its target size.
 from __future__ import annotations
 
+import json
 import os
+import re
+from collections.abc import Mapping
 from pathlib import Path
+from typing import Any
 
 from lean_herdr.orders.orderlog import lean_ctx_data_dir
-from lean_herdr.settings import SettingsError, vault_conflicts
+from lean_herdr.settings import SettingsError, claude_settings_path, vault_conflicts
 
 
@@ -38,2 +42,50 @@ def vault_warnings(root: Path) -> list[str]:
     except SettingsError:
         return []
+
+
+#: The tools that start a shell. The hook's matcher has to name every one.
+GUARDED_TOOLS = (
+    "Bash",
+    "Monitor",
+    "mcp__lean-ctx__ctx_shell",
+    "mcp__lean-ctx__shell",
+    "mcp__lean-ctx__ctx_execute",
+    "mcp__lean-ctx__ctx_call",
+)
+
+
+def _guarded(data: Any) -> bool:
+    """Whether every guarded tool runs into a hook that calls `lean-herdr guard`."""
+    matchers = [
+        entry.get("matcher", "")
+        for entry in data["hooks"]["PreToolUse"]
+        if any("lean-herdr guard" in hook.get("command", "") for hook in entry["hooks"])
+    ]
+    return all(
+        any(matcher in ("", "*") or re.search(matcher, tool) for matcher in matchers)
+        for tool in GUARDED_TOOLS
+    )
+
+
+def guard_warnings(root: Path, kinds: Mapping[str, str]) -> list[str]:
+    """A line per claude role whose shells `lean-herdr guard` does not see.
+
+    A role without a kind counts: it may still start as claude. A missing file is
+    `role_problem`'s line, not this one.
+    """
+    lines: list[str] = []
+    for role, kind in kinds.items():
+        path = claude_settings_path(root, role)
+        if kind == "opencode" or not path.is_file():
+            continue
+        try:
+            guarded = _guarded(json.loads(path.read_text(encoding="utf-8")))
+        except OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError:
+            guarded = False
+        if not guarded:
+            lines.append(
+                f"claude/{role}.json runs no `lean-herdr guard` before every tool that starts a "
+                "shell -- only its prompt keeps this role from pushing. Copy `hooks` from "
+                "claude/builder.json"
+            )
+    return lines
```

`lean_herdr/workspace/checkcmd.py`:

```diff
@@ -57,5 +57,5 @@ from lean_herdr.settings import (
 )
 from lean_herdr.workers.dispatch import LOG_COMMANDS, effort_problem
-from lean_herdr.workspace.envcheck import sandbox_warning, vault_warnings
+from lean_herdr.workspace.envcheck import guard_warnings, sandbox_warning, vault_warnings
 from lean_herdr.workspace.templating import (
     LAYOUT,
@@ -1032,4 +1032,6 @@ def workspace_check(*, root: Path | None = None, runner: Any = subprocess.run) -
     templates, template_lines = _template_report(base)
     sandbox = sandbox_warning(base)
+    roles = ("orchestrator", *work_roles(data).values())
+    kinds = {role: settings_for(role, data).kind for role in roles}
     return {
         "ok": not errors,
@@ -1039,4 +1041,5 @@ def workspace_check(*, root: Path | None = None, runner: Any = subprocess.run) -
         + ([] if sandbox is None else [sandbox])
         + vault_warnings(base)
+        + guard_warnings(base, kinds)
         + _role_warnings(base, data)
         + _claude_trust_warnings(base, data)
```

### Step 3 — the hook in every role

`lean_herdr/templates/claude/builder.json`:

```diff
@@ -1,4 +1,18 @@
 {
   "language": "English",
+  "hooks": {
+    "PreToolUse": [
+      {
+        "matcher": "^(Bash|Monitor|mcp__.+__(ctx_shell|shell|ctx_execute|ctx_call))$",
+        "hooks": [
+          {
+            "type": "command",
+            "command": "lean-herdr guard || { echo 'lean-herdr guard did not run, so nothing starts. After a merge lean-herdr is reinstalled: wait a minute, then repeat the call.' >&2; exit 2; }",
+            "timeout": 30
+          }
+        ]
+      }
+    ]
+  },
   "permissions": {
     "allow": [
```

`lean_herdr/templates/claude/orchestrator.json`:

```diff
@@ -1,4 +1,18 @@
 {
   "language": "English",
+  "hooks": {
+    "PreToolUse": [
+      {
+        "matcher": "^(Bash|Monitor|mcp__.+__(ctx_shell|shell|ctx_execute|ctx_call))$",
+        "hooks": [
+          {
+            "type": "command",
+            "command": "lean-herdr guard orchestrator || { echo 'lean-herdr guard did not run, so nothing starts. After a merge lean-herdr is reinstalled: wait a minute, then repeat the call.' >&2; exit 2; }",
+            "timeout": 30
+          }
+        ]
+      }
+    ]
+  },
   "permissions": {
     "allow": [
```

The lines added to `lean_herdr/templates/claude/builder.json` go word for word, between `language` and
`permissions`, into
`lean_herdr/templates/claude/plan-reviewer.json`, `lean_herdr/templates/claude/plan-writer.json`,
`lean_herdr/templates/claude/reviewer.json` and `.lean-ctx/lean-herdr/claude/lite.json`.

Run: `uv run lean-herdr workspace init --update` — Expected: it writes
`.lean-ctx/lean-herdr/claude/builder.json`, `.lean-ctx/lean-herdr/claude/orchestrator.json`,
`.lean-ctx/lean-herdr/claude/plan-reviewer.json`, `.lean-ctx/lean-herdr/claude/plan-writer.json` and
`.lean-ctx/lean-herdr/claude/reviewer.json` and refreshes
`.lean-ctx/lean-herdr/templates.lock.json`.

### Step 4 — documentation

`INSTALL.md`:

```diff
@@ -12,5 +12,5 @@ Herdr installs no toolchains — these things must be present:
 | What | What for | Installation |
 |---|---|---|
-| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with eleven verbs (board, dispatch, llm, models, overview, plan, plugin, providers, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
+| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with twelve verbs (board, dispatch, guard, llm, models, overview, plan, plugin, providers, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
 | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
 | `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |
@@ -63,5 +63,6 @@ of this project's `.config/wt.toml` -- read them before you grant it.
 `opencode.jsonc` and `.claude/settings.json`: `lean-herdr plan brief | check | next | show`
 and `wt step diff`, all of them reading only. A claude worker's role file denies
-`git push`, `wt merge` and `wt step push`.
+`git push`, `wt merge` and `wt step push`, and its `lean-herdr guard` hook refuses the same through
+lean-ctx. The hook needs `lean-herdr` on the PATH; without it no shell command of that role runs.
 
 ## Local hooks against keys and private words
@@ -243,5 +244,6 @@ It also runs `lean-md skill install` again for `lmd-writing-plans` and `lmd-brai
 lean-md refreshes only the seeds nobody edited. Commit what it changed, on `main`.
 
-A role of your own whose claude file copies an older `builder.json` needs the lint command's and the
+A role of your own whose claude file copies an older `builder.json` needs its `hooks` block as well;
+`workspace check` names every role without it. It also needs the lint command's and the
 formatter's writing forms in its own `allow` now -- see "After an update" in the README. A cheaper
 model for mechanical steps is a role of its own; the README's "A cheaper role for mechanical work"
```

`README.md`:

```diff
@@ -86,5 +86,5 @@ the plan on the branch changes before task 1 is ordered, `plan next` escalates w
 the approved version back, or approve the new one with the same command; the newest approval counts.
 Only you run this command: the role prompts and the permissions of every agent forbid it. A Claude deny
-rule covers the Bash tool; for a command through ctx_shell only the role prompt holds.
+rule covers the Bash tool, and `lean-herdr guard` every other way a claude agent starts a shell.
 
 An approval is two entries in the log. When `plan adopt` breaks off between them, the order stays open
@@ -679,4 +679,14 @@ pane, and pushing stays with you. It grants the commands of its job:
 `git log` and lean-ctx's other tools.
 
+A deny rule covers Claude Code's own Bash tool. Every role file therefore also runs `lean-herdr guard`
+before Bash, Monitor and the lean-ctx tools that start a shell, `ctx_call` included. It refuses, for
+every role, `git push`, `wt step push`, `lean-herdr plan adopt`, `lean-herdr plan land --approve`,
+`--no-verify`, `git commit -n`, `--no-hooks`, setting `core.hooksPath` and `pre-commit uninstall`; for
+every role but the orchestrator also `wt merge` and `lean-herdr plan land`. The program that starts
+counts, behind `cd … &&`, `env` or `bash -c` too, and a message that mentions one passes. A line that
+does not come apart is refused when it holds one of these words. The guard stops mistakes and orders
+smuggled into a text; a program that sets out to get around it can. An opencode agent has its
+permissions and its prompt alone.
+
 Every role file also sets `"language": "English"`: a claude worker reads the operator's own
 `~/.claude/settings.json` too, and what it writes lands in the order log and the commits. The
```

Run: `uv run pytest tests/test_guard.py tests/test_config_files.py tests/test_worker_permissions.py` —
Expected: PASS.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(.lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/lite.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/guard.py lean_herdr/safety/shellwords.py lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/reviewer.json lean_herdr/workspace/checkcmd.py lean_herdr/workspace/envcheck.py tests/test_config_files.py tests/test_guard.py)
@call gate(.lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/lite.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/guard.py lean_herdr/safety/shellwords.py lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/reviewer.json lean_herdr/workspace/checkcmd.py lean_herdr/workspace/envcheck.py tests/test_config_files.py tests/test_guard.py)
@call commit(".lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/lite.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/cli.py lean_herdr/safety/guard.py lean_herdr/safety/shellwords.py lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/reviewer.json lean_herdr/workspace/checkcmd.py lean_herdr/workspace/envcheck.py tests/test_config_files.py tests/test_guard.py", "feat: guard agents against pushing past the checks")
@phase-end

@phase "task-4"
@call route(implement, core, ".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/board/columns.py lean_herdr/board/runs.py lean_herdr/board/todo.py lean_herdr/orders/orders.py lean_herdr/plan/land.py lean_herdr/plan/landcfg.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/planrun.py lean_herdr/settings.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/notes/de.toml lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md lean_herdr/workspace/checkcmd.py opencode.jsonc tests/landworld.py tests/test_board_columns.py tests/test_land.py tests/test_role_prohibitions.py tests/test_worker_permissions.py")
## Task 4: `plan land` (spec section 2)

**Interfaces — Consumes:** `safety/scan.py` (`git`, `commit_of`, `is_ancestor`, `scan_range`),
`next_answer` and `plan_orders` of `plan/plancmd.py`, `close_worktree` of `workers/dispatch.py`.
**Produces:** `lean-herdr plan land <slug> [--approve <commit>]`; `plan next` answers `land` while a
merged run has an open step; `Card.by_hand`.

Decisions that are easy to undo by accident:

- A landing is an order with the step `land`, written right before the merge with its commits. After an
  end in between, git itself is asked how far it came (`_merged`, `worktree_of`, `origin/main`).
- `main` moved on: `plan land` rebases first, compares every commit's change with `git patch-id`, and
  then merges with `--no-rebase`. So what `wt merge` tests and merges is what was compared. The other
  switches are those of the spec.
- The push names the commit (`<sha>:refs/heads/main`), not the branch: a commit that reaches `main`
  after the check does not go along.
- The merge's hook reinstalls lean-herdr in the background. `landcopy.py` therefore starts the command
  again from a copy, with the base interpreter, and puts the copy's `lean-herdr` first on the PATH for
  the push hook alone. No `PYTHONPATH`: the tests before the merge would inherit it and test the copy.
- `--approve` counts for the branch's commit it names, and for commits up to `main` of that moment.

**What was not run while this plan was written:** a real `git push` and a real `wt merge`; the planning
role is not allowed either. The code ran with a stand-in for `git push` and with the scripted `wt` of
`tests/landworld.py`. Steps 3 and 4 below are the first run of both, against a bare repository in a
temporary directory. Report what they show, also when all is well.

### Step 1 — tests

New file `tests/landworld.py`:

    """A finished run in real git: a bare `origin` beside it, a worktree, and a scripted `wt`.

    Everything lies in one temporary directory. `origin` is a path in it, so a push leaves
    nothing but that directory changed.
    """

    import subprocess
    import sys
    from typing import Any

    from lean_herdr.orders.orderlog import state_dir
    from lean_herdr.plan.land import land
    from lean_herdr.plan.landcfg import LandSettings
    from tests.gitrepo import SPEC, GitRepo
    from tests.test_plancmd import order

    BRANCH = "plan/shop"
    BOTH = LandSettings(merge=True, push=True)
    RESULT = "VERDIKT: result"

    #: What `wt` does as far as `plan land` can see it. `break-<verb>` beside it makes one fail,
    #: `after-merge` stands for the project's post-merge hook.
    WT = """#!{python}
    import pathlib, subprocess, sys
    here = pathlib.Path(__file__).parent
    args, cwd = sys.argv[1:], None
    with (here / "wt.log").open("a") as log:
        log.write(" ".join(args) + "\\n")
    if args[0] == "-C":
        cwd, args = args[1], args[2:]
    verb = args[1] if args[0] == "step" else args[0]
    if (here / f"break-{{verb}}").exists():
        sys.exit(f"{{verb}} is broken")
    def git(*cmd, cwd=cwd):
        return subprocess.run(["git", *cmd], cwd=cwd, check=True, capture_output=True, text=True).stdout
    rows = git("worktree", "list", "--porcelain").splitlines()
    if verb == "rebase":
        git("rebase", "main")
    elif verb == "merge":
        tip = git("rev-parse", "HEAD").strip()
        git("merge", "--ff-only", tip, cwd=rows[0].split()[1])
        if (here / "after-merge").exists():
            subprocess.run(["sh", here / "after-merge"])
    elif verb == "remove":
        at = rows.index(f"branch refs/heads/{{args[1]}}")
        git("worktree", "remove", rows[at - 2].split()[1])
        git("branch", "-d", args[1])
    """

    HOOK = '#!/bin/sh\nexec lean-herdr scan --push "$@"\n'


    class World(GitRepo):
        """`plan/shop` has two reviewed task commits; `main` and `origin/main` stand together."""

        def __init__(self, tmp_path, monkeypatch):
            super().__init__(tmp_path / "repo")
            for key, value in (("user.name", "test"), ("user.email", "test@example.invalid")):
                self.git("config", key, value)
            self.origin = tmp_path / "origin.git"
            self.git("init", "-q", "--bare", "-b", "main", str(self.origin))
            self.to_origin("main")
            self.git("remote", "add", "origin", str(self.origin))
            self.git("fetch", "-q", "origin", "main")
            self.worktree = tmp_path / "repo.plan-shop"
            self.git("worktree", "add", "-q", str(self.worktree), BRANCH)

            self.bin = tmp_path / "bin"
            self.script(self.bin / "wt", WT.format(python=sys.executable))
            self.script(
                self.bin / "lean-herdr",
                f'#!/bin/sh\nexec "{sys.executable}" -m lean_herdr.cli "$@"\n',
            )
            self.hook = self.root / ".git" / "hooks" / "pre-push"
            self.script(self.hook, HOOK)
            monkeypatch.setenv("PATH", str(self.bin), prepend=":")
            monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

            self.orders = state_dir(self.root)
            self.closed = []
            self.close_answer = {"ok": True, "closed": []}
            order(self.orders, "o-1", "plan", spec=SPEC, done=self.tip())
            order(self.orders, "o-2", "plan-review", done=self.tip(), message=RESULT)
            for number in ("1", "2"):
                head = self.work(f"app/{number}.py", f"task = {number}\n")
                order(self.orders, f"o-{number}a", "implement", task=number, done=head)
                order(self.orders, f"o-{number}b", "review", task=number, done=head, message=RESULT)
            self.review("o-3")

        def script(self, path, text):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            path.chmod(0o755)

        def to_origin(self, name):
            """What stands under `name` becomes origin's `main`, without a push."""
            self.git("-C", str(self.origin), "fetch", "-q", str(self.root), f"+{name}:refs/heads/main")

        def tip(self, name=BRANCH):
            return self.git("rev-parse", name)

        def on_origin(self):
            return self.git("-C", str(self.origin), "rev-parse", "main")

        def work(self, path, text):
            """One commit on the plan branch, in its worktree."""
            target = self.worktree / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            self.git("-C", str(self.worktree), "add", "-A")
            self.git("-C", str(self.worktree), "commit", "-q", "-m", f"work on {path}")
            return self.tip()

        def on_main(self, path, text):
            self.write(path, text)
            return self.commit()

        def review(self, task_id, *, start=None):
            """The review of the whole branch says `result` on what stands there now."""
            tip = self.tip()
            order(
                self.orders, task_id, "review",
                task="branch", start=start or tip, done=tip, message=RESULT,
            )  # fmt: skip

        def close(self, branch):
            self.closed.append(branch)
            return self.close_answer

        def __call__(self, cmd, **kwargs):
            if cmd[0] != "wt":
                return super().__call__(cmd, **kwargs)
            options: Any = {**kwargs, "check": False}
            return subprocess.run(cmd, **options)  # noqa: PLW1510

        def land(self, cfg=BOTH, **more):
            return land(
                self.root, "shop", cfg, {},
                orders_dir=self.orders, close=self.close, runner=self, **more,
            )  # fmt: skip

        def verbs(self):
            """What `wt` was called for, without the worktree's path."""
            log = self.bin / "wt.log"
            lines = log.read_text().splitlines() if log.exists() else []
            return [line.replace(f"-C {self.worktree} ", "") for line in lines]

New file `tests/test_land.py`:

    """`lean-herdr plan land`: every condition alone, and an end after every step. All pushes stay
    in a temporary directory (`tests/landworld.py`)."""

    import fcntl
    import json
    import os
    import shutil
    import subprocess
    import sys

    import pytest

    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.board import runs
    from lean_herdr.board.overview import all_views
    from lean_herdr.orders.orderlog import append, read_events
    from lean_herdr.plan import land as module
    from lean_herdr.plan import landcopy
    from lean_herdr.plan.adopt import HUMAN
    from lean_herdr.plan.land import PROTECTED, hook_problem, landings, matches
    from lean_herdr.plan.landcfg import LandSettings, land_settings
    from lean_herdr.plan.plancmd import main, next_result
    from lean_herdr.safety.scan import MARKER
    from lean_herdr.settings import SettingsError, project_settings, settings_for
    from lean_herdr.workspace.checkcmd import workspace_check
    from tests.doubles import FakeProc, which_stub, write_vault
    from tests.landworld import BOTH, HOOK, World
    from tests.test_plancmd import order

    MERGE_ONLY = LandSettings(merge=True)
    KEY = "sk-ant-" + "a1B2c3D4e5" * 4
    MERGE = "merge main --yes --no-commit --no-remove --no-rebase"
    REMOVE = "remove plan/shop --yes --foreground"
    REBASE = "step rebase main"


    @pytest.fixture
    def world(tmp_path, monkeypatch):
        for name in [name for name in os.environ if name.startswith("GIT_")]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
        monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        return World(tmp_path, monkeypatch)


    def codes(answer):
        assert answer["ok"] is False and answer["merged"] is False, answer
        found = [problem["code"] for problem in answer["problems"]]
        assert answer["error"] == f"land_refused: {', '.join(found)}"
        return found


    def untouched(world, tip):
        """Nothing irreversible happened."""
        assert world.verbs() == [] and world.closed == []
        assert world.tip() == tip and world.tip("main") != tip and world.on_origin() != tip


    # -- the whole way


    def test_a_finished_run_goes_to_main_and_to_origin(world):
        tip = world.tip()
        commits = world.git("rev-list", "--reverse", f"main..{tip}").split()
        assert world.land() == {
            "ok": True,
            "slug": "shop",
            "tip": tip,
            "commits": 3,
            "merged": True,
            "closed": True,
            "removed": True,
            "pushed": True,
        }
        assert world.tip("main") == world.on_origin() == world.tip("origin/main") == tip
        assert world.verbs() == [MERGE, REMOVE] and world.closed == ["plan/shop"]
        assert not world.worktree.exists()
        (landing,) = landings(world.orders)
        assert (landing.state, landing.commits) == ("completed", tuple(commits))
        assert world.land()["pushed"] is True, "a second call finds nothing left to do"
        assert world.verbs() == [MERGE, REMOVE] and len(landings(world.orders)) == 1


    def test_without_push_it_ends_behind_the_merge(world):
        before = world.on_origin()
        world.hook.unlink()
        answer = world.land(MERGE_ONLY)
        assert answer["ok"] is True and answer["removed"] is True and answer["pushed"] is False
        assert world.on_origin() == before
        world.script(world.hook, HOOK)
        assert world.land()["pushed"] is True, "allowed later, the push alone is left"
        assert world.on_origin() == answer["tip"] and world.verbs() == [MERGE, REMOVE]


    def test_without_the_human_s_word_nothing_happens(world):
        tip = world.tip()
        assert world.land(LandSettings())["error"].startswith("land_off: ")
        untouched(world, tip)


    # -- the conditions, each alone


    def not_ready(world):
        order(world.orders, "o-4", "implement", task="branch")


    def unreviewed(world):
        world.work("app/1.py", "task = 'changed behind the review'\n")


    def review_began_earlier(world):
        start = world.tip()
        world.work("app/1.py", "task = 'changed under the review'\n")
        world.review("o-4", start=start)


    def untracked(world):
        (world.worktree / "left.txt").write_text("x")


    def modified(world):
        (world.worktree / "app/1.py").write_text("x")


    def key_removed_again(world):
        world.work("app/key.py", f"{KEY}\n")
        world.work("app/key.py", "\n")
        world.review("o-4")


    def protected_and_put_back(world):
        world.work(".config/wt.toml", "x\n")
        (world.worktree / ".config/wt.toml").unlink()
        world.work("app/3.py", "x\n")
        world.review("o-4")


    def exemption(world):
        world.work("app/key.py", f"'{KEY}'  # {MARKER}\n")
        world.review("o-4")


    def no_hook(world):
        world.hook.chmod(0o644)


    def origin_ahead(world):
        world.git("switch", "-q", "-c", "other")
        world.on_main("docs/x.md", "x\n")
        world.to_origin("other")
        world.git("switch", "-q", "main")


    def unchecked(world):
        world.on_main("app/by_hand.py", "x\n")


    @pytest.mark.parametrize(
        ("spoil", "code"),
        [
            (not_ready, "not_ready"),
            (unreviewed, "unreviewed_commits"),
            (review_began_earlier, "unreviewed_commits"),
            (untracked, "dirty_worktree"),
            (modified, "dirty_worktree"),
            (key_removed_again, "scan_findings"),
            (protected_and_put_back, "protected_paths"),
            (exemption, "protected_paths"),
            (no_hook, "hook_missing"),
            (origin_ahead, "remote_ahead"),
            (unchecked, "unchecked_commits"),
        ],
    )
    def test_one_condition_alone_holds_the_merge(world, spoil, code):
        spoil(world)
        tip = world.tip()
        assert codes(world.land()) == [code]
        untouched(world, tip)


    def test_every_reason_stands_in_one_answer(world):
        for spoil in (not_ready, unreviewed, untracked, no_hook, unchecked):
            spoil(world)
        assert codes(world.land()) == [
            "not_ready",
            "unreviewed_commits",
            "dirty_worktree",
            "hook_missing",
            "unchecked_commits",
        ]


    def test_without_push_origin_and_the_hook_do_not_count(world):
        no_hook(world)
        unchecked(world)
        assert world.land(MERGE_ONLY)["ok"] is True


    def test_the_answer_names_files_findings_and_commits(world):
        protected_and_put_back(world)
        loose = world.on_main("app/by_hand.py", "x\n")
        protected, commits = world.land()["problems"]
        assert protected["files"] == [".config/wt.toml"] and protected["approve"] == world.tip()
        assert commits["commits"] == [loose]


    def test_a_check_that_breaks_is_a_reason_too(world):
        world.git("remote", "set-url", "origin", str(world.origin) + ".gone")
        assert codes(world.land()) == ["check_broken"]


    def test_documents_on_main_need_no_run_unless_they_are_protected(world):
        world.on_main("docs/a/b.txt", "x\n")
        world.on_main("NOTES.md", "x\n")
        cfg = LandSettings(merge=True, push=True, protect=("docs/a/**",))
        assert codes(world.land(cfg)) == ["unchecked_commits"]
        assert world.land()["ok"] is True


    def test_the_vault_s_patterns_protect_as_well(world):
        cfg = LandSettings(merge=True, protect=("app/2*",))
        assert codes(world.land(cfg)) == ["protected_paths"]


    def test_the_code_that_checks_is_protected_itself():
        package = landcopy.PACKAGE
        checks = [*package.glob("plan/land*.py"), *package.glob("safety/*.py")]
        assert {path.stem for path in checks} >= {"land", "landcfg", "landcopy", "scan", "guard"}
        for path in checks:
            assert matches(f"lean_herdr/{path.relative_to(package)}", PROTECTED)
        assert matches(".lean-ctx/lean-herdr/roles/x.md", PROTECTED)
        assert not matches("lean_herdr/plan/plan.py", PROTECTED)


    @pytest.mark.parametrize(
        ("own", "legacy", "fine"),
        [
            (HOOK, None, True),
            ("#!/bin/sh\nexec pre-commit\n", HOOK, True),
            ("#!/bin/sh\nexec pre-commit\n", None, False),
            ("#!/bin/sh\ntrue\n", HOOK, False),
            ("#!/bin/sh\n# lean-herdr scan --push\n", None, False),
            (None, HOOK, False),
        ],
    )
    def test_the_hook_is_found_where_git_or_pre_commit_runs_it(world, own, legacy, fine):
        world.hook.unlink()
        for path, text in ((world.hook, own), (world.hook.with_name("pre-push.legacy"), legacy)):
            if text is not None:
                world.script(path, text)
        assert (hook_problem(world.root) is None) is fine


    # -- the human's word


    def test_an_approval_lifts_its_two_conditions_for_this_commit(world):
        protected_and_put_back(world)
        unchecked(world)
        tip = world.tip()
        answer = world.land(approve=tip[:12])
        assert answer["ok"] is True, answer
        assert world.verbs() == [REBASE, MERGE, REMOVE]
        assert answer["tip"] != tip and world.on_origin() == answer["tip"]
        approval = landings(world.orders)[-1]
        assert (approval.approved, approval.tip, approval.state) == (True, tip, "completed")
        assert read_events(approval.id, orders=world.orders)[0].actor == HUMAN


    def test_an_approval_lifts_nothing_else(world):
        exemption(world)
        unreviewed(world)
        untracked(world)
        assert codes(world.land(approve=world.tip())) == ["unreviewed_commits", "dirty_worktree"]


    def test_an_approval_ends_with_the_next_commit(world):
        exemption(world)
        untracked(world)
        old = world.tip()
        assert codes(world.land(approve=old)) == ["dirty_worktree"]
        world.work("app/4.py", "x\n")
        world.review("o-5")
        assert codes(world.land()) == ["protected_paths"]
        answer = world.land(approve=old)
        assert answer["error"].startswith("approve_mismatch: ") and world.tip() in answer["error"]


    def test_an_approval_does_not_reach_commits_that_come_later(world):
        unchecked(world)
        untracked(world)
        world.land(approve=world.tip())
        (world.worktree / "left.txt").unlink()
        later = world.on_main("app/later.py", "x\n")
        (problem,) = world.land()["problems"]
        assert problem["commits"] == [later]


    @pytest.mark.parametrize("name", ["HEAD", "plan/shop", "--all", ""])
    def test_an_approval_takes_a_commit_id_alone(world, name):
        assert world.land(approve=name)["error"].startswith("usage_error: ")


    # -- main moved


    def test_a_rebase_that_changes_nothing_keeps_the_review(world):
        world.on_main("docs/x.md", "x\n")
        old = world.tip()
        answer = world.land()
        assert answer["ok"] is True, answer
        assert world.verbs() == [REBASE, MERGE, REMOVE]
        assert answer["tip"] != old and world.on_origin() == answer["tip"]


    def test_a_rebase_that_changes_a_change_needs_a_new_review(world):
        base = [f"line {n}\n" for n in range(12)]
        world.on_main("docs/list.md", "".join(base))
        world.git("-C", str(world.worktree), "rebase", "-q", "main")
        world.work("docs/list.md", "".join([*base[:6], "new\n", *base[6:]]))
        world.review("o-4")
        reviewed = world.tip()
        world.on_main("docs/list.md", "".join([*base[:4], "other\n", *base[4:]]))
        answer = world.land()
        assert answer["error"].startswith("unreviewed_commits: ") and reviewed in answer["error"]
        assert world.verbs() == [REBASE] and world.tip("main") != world.tip()
        assert codes(world.land()) == ["unreviewed_commits"], "and it stays that way"


    def test_a_rebase_with_a_conflict_leaves_the_branch_as_it_was(world):
        world.on_main("app/1.py", "other\n")
        tip = world.tip()
        answer = world.land(MERGE_ONLY)
        assert answer["ok"] is False and answer["error"].startswith("rebase_failed: ")
        assert world.tip() == tip and world.closed == []
        assert world.git("-C", str(world.worktree), "status", "--porcelain") == ""
        assert world.git("-C", str(world.worktree), "branch", "--show-current") == "plan/shop"


    # -- an end after every step, then the same call again


    def steps(answer):
        return [name for name in ("merged", "closed", "removed", "pushed") if answer[name]]


    def test_a_failed_merge_leaves_everything_and_can_be_repeated(world):
        tip = world.tip()
        (world.bin / "break-merge").touch()
        answer = world.land()
        assert answer["error"] == "merge_failed: merge is broken" and answer["merged"] is False
        assert world.closed == [] and world.tip() == tip and world.worktree.exists()
        assert landings(world.orders)[0].state == "failed"
        (world.bin / "break-merge").unlink()
        assert world.land()["ok"] is True


    def test_panes_that_do_not_close_keep_the_worktree(world):
        world.close_answer = {"ok": False, "error": "open_orders", "task_ids": ["o-9"]}
        answer = world.land()
        assert answer["error"] == "close_failed: open_orders" and steps(answer) == ["merged"]
        assert answer["close"]["task_ids"] == ["o-9"] and world.verbs() == [MERGE]
        world.close_answer = {"ok": True, "closed": []}
        assert world.land()["ok"] is True and world.verbs() == [MERGE, REMOVE]


    def test_a_failed_removal_stops_before_the_push(world):
        before = world.on_origin()
        (world.bin / "break-remove").touch()
        answer = world.land()
        assert answer["error"] == "remove_failed: remove is broken"
        assert steps(answer) == ["merged", "closed"] and world.on_origin() == before
        (world.bin / "break-remove").unlink()
        assert world.land()["ok"] is True and world.verbs() == [MERGE, REMOVE, REMOVE]


    def test_a_failed_push_is_repeated_alone(world):
        before = world.on_origin()
        world.script(world.hook, HOOK.replace("exec", "echo the tests fail; exit 1; exec"))
        answer = world.land()
        assert answer["error"].startswith("push_failed: ") and "the tests fail" in answer["error"]
        assert steps(answer) == ["merged", "closed", "removed"] and world.on_origin() == before
        world.script(world.hook, HOOK)
        assert world.land()["ok"] is True and world.verbs() == [MERGE, REMOVE]


    def test_a_push_origin_does_not_show_is_no_success(world, monkeypatch):
        real = module.git
        monkeypatch.setattr(
            module, "git", lambda root, *cmd, **kw: b"" if cmd[0] == "push" else real(root, *cmd, **kw)
        )
        answer = world.land()
        assert answer["error"].startswith("push_unconfirmed: ") and answer["pushed"] is False


    class Killed(BaseException):
        pass


    def test_killed_before_the_merge_it_starts_over(world, monkeypatch):
        def killed(*_args):
            raise Killed

        monkeypatch.setattr(module.Lander, "_run", killed)
        with pytest.raises(Killed):
            world.land()
        monkeypatch.undo()
        assert landings(world.orders)[0].state == "created"
        assert next_result(world.root, "shop", {}, orders_dir=world.orders, runner=world) == {
            "ok": True,
            "step": "merge",
        }, "nobody is waited for"


    def test_a_landing_left_open_before_its_merge_is_closed_by_the_next_one(world):
        given = {"to_agent": "plan-land", "plan": "shop", "step": "land", "tip": world.tip()}
        append("o-5", "created", "plan-land", given, orders=world.orders)
        assert world.land()["ok"] is True
        assert [one.state for one in landings(world.orders)] == ["completed", "failed"]


    @pytest.mark.parametrize("step", ["close", "_remove", "_push"])
    def test_killed_behind_the_merge_it_goes_on_there(world, monkeypatch, step):
        def killed(*_args):
            raise Killed

        with monkeypatch.context() as patch:
            patch.setattr(world if step == "close" else module.Lander, step, killed)
            with pytest.raises(Killed):
                world.land()
        assert world.land()["ok"] is True
        assert world.verbs() == [MERGE, REMOVE], "one merge, one removal"
        assert [one.state for one in landings(world.orders)] == ["completed"]


    def test_what_came_to_main_after_the_merge_is_checked_before_the_push(world):
        before = world.on_origin()
        (world.bin / "break-remove").touch()
        world.land()
        (world.bin / "break-remove").unlink()
        loose = world.on_main("app/by_hand.py", "x\n")
        answer = world.land()
        assert answer["error"].startswith("unchecked_commits: ") and world.on_origin() == before
        assert steps(answer) == ["merged", "closed", "removed"]
        assert answer["problems"][0]["commits"] == [loose]
        assert world.land(approve=answer["tip"])["ok"] is True
        assert world.on_origin() == world.tip("main")


    def test_the_push_scans_main_once_more(world):
        (world.bin / "break-remove").touch()
        world.land()
        (world.bin / "break-remove").unlink()
        world.on_main("docs/x.md", f"{KEY}\n")
        answer = world.land()
        assert answer["error"].startswith("scan_findings: ") and answer["findings"]


    def test_two_landings_at_once_exclude_each_other(world):
        with (world.orders.parent / "land.lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            assert world.land()["error"].startswith("land_running: ")
        assert world.land()["ok"] is True


    # -- `plan next` and the board


    def test_next_says_land_until_origin_has_the_run(world):
        def step(cfg):
            return next_result(world.root, "shop", {}, orders_dir=world.orders, runner=world, cfg=cfg)

        assert step(BOTH) == {"ok": True, "step": "merge"}
        (world.bin / "break-remove").touch()
        world.land()
        assert step(BOTH) == step(MERGE_ONLY) == {"ok": True, "step": "land"}
        assert step(LandSettings()) == step(None) == {"ok": True, "done": True}
        (world.bin / "break-remove").unlink()
        world.land(MERGE_ONLY)
        assert step(MERGE_ONLY) == {"ok": True, "done": True}
        assert step(BOTH) == {"ok": True, "step": "land"}
        world.land()
        assert step(BOTH) == {"ok": True, "done": True}


    def test_a_landing_that_broke_off_is_no_trouble_of_a_worker(world, monkeypatch):
        given = {"to_agent": "plan-land", "plan": "shop", "step": "land", "tip": world.tip()}
        append("o-5", "created", "plan-land", given, orders=world.orders)
        monkeypatch.setattr("shutil.which", which_stub(True))
        herdr = Herdr(runner=FakeProc(replies={("agent", "list"): {"result": {"agents": []}}}))
        views = all_views(orders_dir=world.orders, herdr=herdr)
        run = runs.read_runs(views, {}, root=world.root, runner=world).by_task["b-1"]
        assert (run.target, run.trouble) == ("p", None)


    # -- the settings


    def test_the_vault_says_what_is_allowed(monkeypatch, tmp_path):
        assert land_settings("shop") == LandSettings()
        text = '[land.shop]\nmerge = true\npush = true\nprotect = ["a/**"]\n'
        write_vault(monkeypatch, tmp_path, text)
        assert land_settings("shop") == LandSettings(True, True, ("a/**",))
        assert land_settings("other") == LandSettings()


    @pytest.mark.parametrize(
        "text",
        [
            "land = 1",
            "[land]\nshop = 1",
            "[land.shop]\npush = true",
            "[land.shop]\nmerge = 1",
            "[land.shop]\nmerge = true\npush = 'yes'",
            "[land.shop]\nprotect = 'x'",
            "[land.shop]\nprotect = ['']",
            "[land.shop]\nmerg = true",
        ],
    )
    def test_a_wrong_table_is_an_error(monkeypatch, tmp_path, text):
        write_vault(monkeypatch, tmp_path, text + "\n")
        with pytest.raises(SettingsError, match="land"):
            land_settings("shop")


    def test_the_repository_cannot_allow_itself_anything(tmp_path):
        path = tmp_path / ".lean-ctx/lean-herdr/config.toml"
        path.parent.mkdir(parents=True)
        path.write_text("[land.shop]\nmerge = true\n")
        with pytest.raises(SettingsError, match="vault"):
            settings_for("builder", project_settings(tmp_path))


    def test_workspace_check_names_a_wrong_table(world, monkeypatch, tmp_path):
        write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
        path = world.root / ".lean-ctx/lean-herdr/config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
        errors = workspace_check(root=world.root, runner=FakeProc(default=""))["errors"]
        assert any("push = true needs merge = true" in error for error in errors), errors


    # -- the command itself, from an installation that its own merge takes away


    @pytest.fixture
    def installed(world, tmp_path):
        """`lean-herdr` as `uv tool install` leaves it: a package and a command of its own."""
        tool = tmp_path / "tool"
        shutil.copytree(landcopy.PACKAGE, tool / "lean_herdr")
        (tool / "run.py").write_text(
            f"import sys\nsys.path.insert(0, {str(tool)!r})\n"
            "from lean_herdr.cli import main\nraise SystemExit(main())\n"
        )
        world.script(
            tool / "bin/lean-herdr", f'#!/bin/sh\nexec "{sys.executable}" -I "{tool}/run.py" "$@"\n'
        )
        (world.bin / "lean-herdr").unlink()
        outline = json.dumps(world(["lean-md", "outline"], input="clean").stdout)
        world.script(world.bin / "lean-md", f"#!{sys.executable}\nprint({outline})\n")
        herdr = json.dumps({"result": {"agents": []}})
        world.script(world.bin / "herdr", f"#!/bin/sh\necho '{herdr}'\n")
        vault = tmp_path / "vault/.lean-ctx/lean-herdr/config.toml"
        vault.parent.mkdir(parents=True)
        vault.write_text("[land.repo]\nmerge = true\npush = true\n")
        machine = tmp_path / "xdg/lean-herdr/config.toml"
        machine.parent.mkdir(parents=True)
        machine.write_text(f'vault = "{tmp_path / "vault"}"\n')
        return tool


    def call(world, tool, *argv):
        env = {**os.environ, "PATH": f"{tool}/bin:{os.environ['PATH']}"}
        cmd = [str(tool / "bin/lean-herdr"), "plan", *argv]
        done = subprocess.run(cmd, cwd=world.root, env=env, capture_output=True, text=True, check=False)
        assert done.returncode == 0 and done.stdout.count("\n") == 1, done
        return json.loads(done.stdout)


    def lands_without_its_installation(world, tool):
        answer = call(world, tool, "land", "shop")
        assert answer["ok"] is True and answer["pushed"] is True, answer
        assert not tool.exists(), "the merge took it away"
        assert world.on_origin() == answer["tip"]


    def test_it_outlives_the_installation_it_was_started_from(world, installed):
        (world.bin / "after-merge").write_text(f"rm -r '{installed}'\n")
        lands_without_its_installation(world, installed)


    @pytest.mark.integration
    def test_it_outlives_the_installation_under_the_real_wt(world, installed):
        """The same with worktrunk itself, whose hook runs in the background."""
        (world.bin / "wt").unlink()
        hook = world.root / ".git/info/exclude"
        hook.write_text(".config/\n")
        for root in (world.root, world.worktree):
            world.script(root / ".config/wt.toml", f"[post-merge]\ngone = \"rm -r '{installed}'\"\n")
        lands_without_its_installation(world, installed)


    def test_nothing_of_the_copy_reaches_the_tests_the_merge_starts(world, installed):
        """A PYTHONPATH in there would make them test the copy and not the branch."""
        seen = world.bin / "seen"
        (world.bin / "after-merge").write_text(f"env > '{seen}'\n")
        call(world, installed, "land", "shop")
        assert "PYTHONPATH" not in seen.read_text() and "lean-herdr-land-" not in seen.read_text()


    def test_a_copy_that_dies_is_still_one_json_line(monkeypatch, capsys):
        monkeypatch.setattr(landcopy, "_LAUNCHER", "raise SystemExit('no {copy!r}')")
        assert main(["land", "shop"]) == 0
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is False and answer["error"].startswith("plan_crashed: ")


    @pytest.mark.parametrize(
        ("argv", "says"),
        [
            (["land"], "needs a slug"),
            (["land", "shop", "--spec", "x"], "--spec"),
            (["next", "shop", "--approve", "abc1234"], "--approve"),
        ],
    )
    def test_wrong_arguments_are_answered_without_a_copy(monkeypatch, capsys, argv, says):
        monkeypatch.setattr(landcopy, "rerun", lambda _argv: pytest.fail("copied"))
        main(argv)
        assert says in json.loads(capsys.readouterr().out)["error"]

`tests/test_board_columns.py`:

```diff
@@ -330,2 +330,18 @@ def test_a_run_that_gives_no_answer_leaves_its_cards_alone():
     assert board.settle(unknown={"b-1"}) == [] and board.text == before
     assert board.settle({"b-1": run(PREPUSH)}) == [] and board.text == before
+
+
+def test_a_task_the_human_accepts_stays_in_acceptance_after_the_push():
+    by_hand = WORDS["todo"]["by_hand"]
+    board = Board(card(PREPUSH, "b-1", by_hand))
+    board.settle({"b-1": run(PREPUSH)})
+    assert board.settle({"b-1": run(DONE)}) == [("b-1", PREPUSH, ACCEPTANCE, SELF)]
+    assert board.settle({"b-1": run(DONE)}) == [], "and it is not sent back either"
+    board.drag(DONE)
+    assert board.settle({"b-1": run(DONE)}) == [("b-1", ACCEPTANCE, DONE, HAND)]
+
+
+def test_the_line_counts_for_its_own_task_alone():
+    by_hand = WORDS["todo"]["by_hand"]
+    cards = Todo(card(OPEN, "b-1", by_hand) + card(OPEN, "b-2", "x")).cards
+    assert (cards["b-1"].by_hand, cards["b-2"].by_hand) == (True, False)
```

`tests/test_role_prohibitions.py`:

```diff
@@ -63,6 +63,16 @@ PROHIBITIONS = [
     (
         "orchestrator.md",
-        "You do not push.",
-        "non-goal: no push by the orchestrator",
+        "You push only through `lean-herdr plan land`",
+        "e-7: the checked landing is the orchestrator's one way to push",
+    ),
+    (
+        "orchestrator.md",
+        "They give it themselves with `--approve`; you never pass that option.",
+        "e-7: what checks a run changes on the human's word alone",
+    ),
+    (
+        "orchestrator.md",
+        "Repair nothing: you commit nothing, close nothing, remove nothing",
+        "e-7: a landing that stops is the human's to look at",
     ),
     (
@@ -93,5 +103,5 @@ PROHIBITIONS = [
     (
         "orchestrator.md",
-        "Teardown for a plan -- no squash.",
+        "No squash: every task commit passed its own review and stays.",
         "D11: the task commits stay; each one passed its own review",
     ),
@@ -440,11 +450,4 @@ def test_the_orchestrator_dispatches_by_work_and_names_no_role():
             id="single task",
         ),
-        pytest.param(
-            "**Teardown for a plan -- no squash.**",
-            "## Termination",
-            "lean-herdr dispatch close --worktree plan/<slug>",
-            "wt -C <repo_root> remove plan/<slug> --yes",
-            id="plan",
-        ),
     ],
 )
@@ -452,5 +455,5 @@ def test_the_teardown_merges_with_the_panes_standing_and_removes_after_closing_t
     start, end, close, remove
 ):
-    """A 3.4: merge with `--no-remove`, `dispatch close`, only then `wt remove` -- in both."""
+    """A 3.4: merge with `--no-remove`, `dispatch close`, only then `wt remove` -- `plan land` does the same."""
     section = _normalized("orchestrator.md").split(start, 1)[1].split(end, 1)[0]
     merge = section.index("wt -C <path> merge main --yes --no-commit --no-remove")
```

`tests/test_worker_permissions.py`:

```diff
@@ -708,4 +708,5 @@ CLAUDE_ORCHESTRATOR_ALLOW = [
     "Bash(lean-herdr plan show:*)",
     "Bash(lean-herdr plan check:*)",
+    "Bash(lean-herdr plan land:*)",
     "Bash(lean-herdr overview:*)",
     "Bash(lean-herdr board list:*)",
```

Run: `uv run pytest tests/test_land.py` — Expected: FAIL (`ModuleNotFoundError: lean_herdr.plan.land`).

### Step 2 — implementation

New file `lean_herdr/plan/landcfg.py`:

    """`[land.<repo>]` in the vault's config.toml: what the human allows `plan land` to do.

    In the vault and nowhere else: a run could write the repository's own file.
    """

    from __future__ import annotations

    from dataclasses import dataclass

    from lean_herdr.settings import SettingsError, vault_tables


    @dataclass(frozen=True)
    class LandSettings:
        merge: bool = False
        push: bool = False
        #: Path patterns on top of `land.PROTECTED`.
        protect: tuple[str, ...] = ()


    def land_settings(repo: str) -> LandSettings:
        """What the vault allows for `repo`. No vault or no table: nothing."""
        found = vault_tables()
        if found is None:
            return LandSettings()
        path, data = found
        tables = data.get("land", {})
        if not isinstance(tables, dict):
            raise SettingsError(f"{path}: land is not a table, but {type(tables).__name__}")
        table = tables.get(repo, {})
        where = f"{path}: land.{repo}"
        if not isinstance(table, dict):
            raise SettingsError(f"{where} is not a table, but {type(table).__name__}")
        unknown = sorted(set(table) - {"merge", "push", "protect"})
        if unknown:
            raise SettingsError(f"{where}: unknown keys {unknown}; allowed: merge, protect, push")
        merge, push = table.get("merge", False), table.get("push", False)
        protect = table.get("protect", [])
        if not isinstance(merge, bool) or not isinstance(push, bool):
            raise SettingsError(f"{where}: merge and push are true or false")
        if not isinstance(protect, list) or not all(isinstance(p, str) and p for p in protect):
            raise SettingsError(f"{where}: protect is not a list of path patterns")
        if push and not merge:
            raise SettingsError(f"{where}: push = true needs merge = true")
        return LandSettings(merge, push, tuple(protect))

New file `lean_herdr/plan/landcopy.py`:

    """`plan land` runs from a copy of this package, because its own merge reinstalls lean-herdr.

    The hook after a merge replaces the installed package, its interpreter and the `lean-herdr`
    command in the background while `plan land` still closes, removes and pushes. The copy has
    all three: the package, a launcher for the base interpreter outside the tool's venv, and a
    `lean-herdr` command that git's own hook finds first on the PATH during the push.

    The launcher runs with `-I` and puts the copy on `sys.path` itself. A `PYTHONPATH` would be
    inherited by the tests the merge starts, and they would test this copy.
    """

    from __future__ import annotations

    import json
    import shutil
    import subprocess
    import sys
    import tempfile
    from collections.abc import Generator
    from contextlib import contextmanager
    from pathlib import Path

    PACKAGE = Path(__file__).resolve().parents[1]

    #: The `bin/` of the copy this process runs from. None: it runs from the installed package.
    BIN: Path | None = None

    _LAUNCHER = """\
    import sys

    sys.path.insert(0, {copy!r})

    from pathlib import Path

    from lean_herdr import cli
    from lean_herdr.plan import landcopy

    landcopy.BIN = Path({copy!r}, "bin")
    raise SystemExit(cli.main())
    """


    def _interpreter() -> str:
        """The interpreter the venv was made from: it outlives the venv."""
        base = Path(sys.base_prefix) / "bin" / f"python{sys.version_info[0]}.{sys.version_info[1]}"
        return str(base) if base.is_file() else sys.executable


    @contextmanager
    def copied(package: Path = PACKAGE) -> Generator[Path]:
        """A copy of the package for one with-block; yields its `lean-herdr` command."""
        with tempfile.TemporaryDirectory(prefix="lean-herdr-land-") as name:
            copy = Path(name)
            shutil.copytree(
                package, copy / "lean_herdr", ignore=shutil.ignore_patterns("__pycache__", ".tmp-*")
            )
            launcher = copy / "launch.py"
            launcher.write_text(_LAUNCHER.format(copy=name), encoding="utf-8")
            command = copy / "bin" / "lean-herdr"
            command.parent.mkdir()
            command.write_text(
                f"#!/bin/sh\nexec '{_interpreter()}' -I '{launcher}' \"$@\"\n", encoding="utf-8"
            )
            command.chmod(0o755)
            yield command


    def rerun(argv: list[str]) -> int:
        """`lean-herdr plan <argv>` from a copy. Its one line becomes ours; no line is an error."""
        with copied() as command:
            done = subprocess.run(
                [str(command), "plan", *argv],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                check=False,
            )
        try:
            json.loads(done.stdout)
            line = done.stdout
        except ValueError:
            said = " ".join(done.stderr.split())[-2000:]
            error = f"plan_crashed: plan land ended with {done.returncode} and no answer: {said}"
            line = json.dumps({"ok": False, "error": error}, ensure_ascii=False) + "\n"
        sys.stdout.write(line)
        return 0

New file `lean_herdr/plan/land.py`:

    """`lean-herdr plan land <slug>`: a finished run to `main` and to GitHub, or the reasons why not.

    Every condition is checked before the merge, and all that fail stand in one answer. After it
    each step is asked for its own trace in git, so a second call goes on at the first open step
    and never merges twice. A landing is an order in the log: `created` with its commits right
    before the merge, `completed` behind the last step.
    """

    from __future__ import annotations

    import fcntl
    import os
    import re
    import subprocess
    from collections.abc import Callable
    from dataclasses import dataclass
    from functools import cached_property
    from pathlib import Path, PurePosixPath
    from typing import Any

    from lean_herdr.orders.orderlog import append, new_task_id, read_events, task_ids
    from lean_herdr.orders.orders import COMMIT_RE, LAND, Order, fold, message_from
    from lean_herdr.plan import landcopy
    from lean_herdr.plan.adopt import HUMAN
    from lean_herdr.plan.landcfg import LandSettings
    from lean_herdr.plan.plan import plan_branch, plan_path, show
    from lean_herdr.plan.plancmd import next_answer, plan_orders
    from lean_herdr.safety.scan import (
        ORIGIN_MAIN,
        Scan,
        ScanError,
        commit_of,
        git,
        is_ancestor,
        scan_range,
    )
    from lean_herdr.workers.awaiting import verdict

    #: Who writes and who receives a landing's order. No agent runs under this name.
    LANDER = "plan-land"
    #: The merge runs the project's gate, the push git's own hook with the tests.
    STEP_TIMEOUT_S = 1800.0
    SAID_LEN = 2000
    FETCH = ("fetch", "--quiet", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")

    #: Nobody sits at a terminal: a missing login is an error, no question.
    NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0"}

    #: Checks, rights and role prompts: a run that changes them changes what holds it.
    PROTECTED = (
        ".config/wt.toml",
        ".pre-commit-config.yaml",
        "pyproject.toml",
        ".claude/**",
        ".opencode/**",
        "opencode.jsonc",
        ".lean-ctx/**",
        "lean_herdr/templates/**",
        ".github/**",
        "lean_herdr/plan/land*.py",
        "lean_herdr/safety/**",
    )
    #: What may reach `origin/main` without a run, outside the protected paths.
    DOCS = ("docs/**", "**/*.md")

    _HOOK_LINE = re.compile(r"^[^#\n]*\blean-herdr scan --push\b", re.MULTILINE)
    _ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


    class LandError(Exception):
        """A step that did not work. `rest` goes into the answer."""

        def __init__(self, code: str, why: str, **rest: Any) -> None:
            super().__init__(f"{code}: {why}")
            self.rest = rest


    @dataclass(frozen=True)
    class Landing:
        """One `land` order: a landing, or -- `approved` -- the human's word on one."""

        id: str
        slug: str
        state: str
        approved: bool
        tip: str
        #: `main` when it was written.
        main: str
        commits: tuple[str, ...]
        #: Up to this commit of `main` the human vouched for what came through no landing.
        waived: str


    def landings(orders_dir: str | Path) -> list[Landing]:
        """Every `land` order of the repository, newest first."""
        found = []
        for task_id in task_ids(orders=orders_dir):
            events = read_events(task_id, orders=orders_dir)
            given = events[0].payload if events else {}
            if given.get("step") == LAND:
                found.append(
                    Landing(
                        task_id,
                        str(given.get("plan")),
                        fold(events).state,
                        given.get("approved") is True,
                        str(given.get("tip")),
                        str(given.get("main")),
                        tuple(given.get("commits") or ()),
                        str(given.get("waived") or ""),
                    )
                )
        return found


    def _merged(root: Path, slug: str, orders_dir: str | Path) -> Landing | None:
        """The landing whose merge `main` carries."""
        for landing in landings(orders_dir):
            if landing.slug == slug and not landing.approved and landing.state != "failed":
                tip = commit_of(root, landing.tip)
                if tip is not None and is_ancestor(root, tip, "main"):
                    return landing
        return None


    def pending(root: Path, slug: str, cfg: LandSettings, orders_dir: str | Path) -> bool:
        """Whether a run that `main` carries still has a step of `plan land` ahead of it."""
        if not cfg.merge:
            return False
        if cfg.push and show(root, ORIGIN_MAIN, plan_path(slug)) is None:
            return True
        landing = _merged(root, slug, orders_dir)
        return landing is not None and landing.state != "completed"


    def matches(path: str, patterns: tuple[str, ...]) -> bool:
        return any(PurePosixPath(path).full_match(pattern) for pattern in patterns)


    def _names(root: Path, commit: str) -> list[str]:
        """Every file a commit touches, against each of its parents."""
        out = git(
            root, "diff-tree", "-r", "-m", "--root", "--no-commit-id", "--name-only", "--no-renames",
            "-z", commit,
        )  # fmt: skip
        return sorted({name.decode("utf-8", "replace") for name in out.split(b"\0") if name})


    def _commits(root: Path, base: str, tip: str) -> list[str]:
        return git(root, "rev-list", "--reverse", f"{base}..{tip}").decode("ascii").split()


    def _changes(root: Path, tip: str) -> list[str] | None:
        """One id per commit since `main`, over its change alone. None: one of them has none."""
        base = git(root, "merge-base", "main", tip).decode("ascii").strip()
        patches = git(
            root, "log", "-p", "--reverse", "--format=commit %H", "--full-index", "--binary",
            "--no-color", "--no-renames", "--no-ext-diff", "--no-textconv", f"{base}..{tip}",
        )  # fmt: skip
        ids = [
            line.split()[0]
            for line in git(root, "patch-id", "--verbatim", stdin=patches).decode("ascii").splitlines()
        ]
        return ids if len(ids) == len(_commits(root, base, tip)) else None


    def same_changes(root: Path, old: str, new: str) -> bool:
        """Whether a rebase alone lies between them: the same changes, commit by commit."""
        if old == new:
            return True
        changes = _changes(root, old)
        return changes is not None and changes == _changes(root, new)


    def worktree_of(root: Path, branch: str) -> Path | None:
        """Where the branch is checked out."""
        path = None
        for line in git(root, "worktree", "list", "--porcelain", "-z").decode().split("\0"):
            if line.startswith("worktree "):
                path = Path(line.removeprefix("worktree "))
            elif line == f"branch refs/heads/{branch}":
                return path
        return None


    def hook_problem(root: Path) -> str | None:
        """Why no push of this repository runs into `lean-herdr scan --push`."""
        named = git(root, "rev-parse", "--git-path", "hooks").decode().strip()
        hooks = root / named

        def text(name: str) -> str:
            path = hooks / name
            if not path.is_file() or not os.access(path, os.X_OK):
                return ""
            return path.read_text(encoding="utf-8", errors="replace")

        own = text("pre-push")
        # pre-commit owns `pre-push` and runs an executable `pre-push.legacy` beside it.
        if _HOOK_LINE.search(own) or (
            "pre-commit" in own and _HOOK_LINE.search(text("pre-push.legacy"))
        ):
            return None
        return f"no hook in {hooks} runs `lean-herdr scan --push`; see INSTALL.md"


    def _approves(review: Order) -> bool:
        return review.state == "completed" and (
            verdict(message_from(review, review.to_agent)) == "result"
        )


    def _problem(code: str, why: str, **rest: Any) -> dict[str, Any]:
        return {"code": code, "message": why, **rest}


    class Lander:
        """One call of `plan land`. `close` ends the branch's panes and answers like `dispatch close`."""

        def __init__(
            self,
            root: Path,
            slug: str,
            cfg: LandSettings,
            data: dict[str, Any],
            *,
            orders_dir: str | Path,
            close: Callable[[str], dict[str, Any]],
            runner: Any = subprocess.run,
        ) -> None:
            self.root, self.slug, self.cfg, self.data = root, slug, cfg, data
            self.orders_dir, self.close, self.runner = orders_dir, close, runner
            self.branch = plan_branch(slug)
            self.protected = (*PROTECTED, *cfg.protect)

        # -- what stands where

        @cached_property
        def tip(self) -> str:
            tip = commit_of(self.root, f"refs/heads/{self.branch}")
            if tip is None:
                raise LandError("no_branch", f"there is no branch {self.branch}")
            return tip

        @cached_property
        def main(self) -> str:
            main = commit_of(self.root, "refs/heads/main")
            if main is None:
                raise LandError("no_main", "there is no branch main")
            return main

        @cached_property
        def commits(self) -> list[str]:
            return _commits(self.root, self.main, self.tip)

        @cached_property
        def scan(self) -> Scan:
            return scan_range(self.root, self.main, self.tip)

        def approval(self, tip: str) -> Landing | None:
            """The human's newest word on exactly this state of the branch."""
            return next(
                (
                    one
                    for one in landings(self.orders_dir)
                    if one.approved and one.slug == self.slug and one.tip == tip
                ),
                None,
            )

        # -- the conditions

        def _ready(self) -> list[dict[str, Any]]:
            orders = plan_orders(self.slug, orders_dir=self.orders_dir)
            answer, _plan = next_answer(self.root, self.slug, self.data, orders, runner=self.runner)
            if answer.get("step") == "merge":
                return []
            return [_problem("not_ready", "`plan next` does not answer merge", next=answer)]

        def _reviewed(self) -> list[dict[str, Any]]:
            """The review of the branch began and ended on this tip, or on what a rebase made of it."""
            reviews = [
                order
                for order in plan_orders(self.slug, orders_dir=self.orders_dir)
                if order.step == "review" and order.plan_task == "branch"
            ]
            last = reviews[-1] if reviews else None
            if last is not None and _approves(last):
                done = commit_of(self.root, last.done_head) if last.done_head else None
                start = commit_of(self.root, last.start_head) if last.start_head else done
                if done is not None and done == start and same_changes(self.root, done, self.tip):
                    return []
            why = f"no review of the whole branch ruled `result` on {self.tip}"
            return [_problem("unreviewed_commits", why)]

        def _clean(self) -> list[dict[str, Any]]:
            path = worktree_of(self.root, self.branch)
            if path is None:
                return [_problem("no_worktree", f"{self.branch} is checked out nowhere")]
            out = git(path, "status", "--porcelain", "-z", "--untracked-files=all")
            files = [row.decode("utf-8", "replace") for row in out.split(b"\0") if row]
            return [_problem("dirty_worktree", f"{path} is not clean", files=files)] if files else []

        def _scanned(self) -> list[dict[str, Any]]:
            found = [finding.as_dict() for finding in self.scan.findings]
            why = f"the scan finds {len(found)} places"
            return [_problem("scan_findings", why, findings=found)] if found else []

        def _protected(self) -> list[dict[str, Any]]:
            touched = {name for commit in self.commits for name in _names(self.root, commit)}
            files = sorted(name for name in touched if matches(name, self.protected))
            exempt = [one.as_dict() for one in self.scan.exemptions]
            if self.approval(self.tip) or not (files or exempt):
                return []
            why = "the run changes what checks it; the human approves this commit or lands it"
            rest = {"exemptions": exempt} if exempt else {}
            return [_problem("protected_paths", why, files=files, approve=self.tip, **rest)]

        def _hook(self) -> list[dict[str, Any]]:
            why = hook_problem(self.root)
            return [_problem("hook_missing", why)] if why else []

        def _origin(self, landing: Landing | None = None) -> list[dict[str, Any]]:
            """What a push of `main` would take along beside this run."""
            self._fetch()
            if not is_ancestor(self.root, ORIGIN_MAIN, "refs/heads/main"):
                return [_problem("remote_ahead", "origin/main has commits that main lacks")]
            landed = {
                commit
                for one in landings(self.orders_dir)
                if not one.approved and one.state != "failed"
                for commit in one.commits
            }
            tip = landing.tip if landing else self.tip
            approval = self.approval(tip)
            vouched = [approval.main] if approval else []
            vouched += [landing.waived] if landing and landing.waived else []
            for main in vouched:
                landed |= set(_commits(self.root, ORIGIN_MAIN, main))
            loose = [
                commit
                for commit in _commits(self.root, ORIGIN_MAIN, "refs/heads/main")
                if commit not in landed
                and not all(
                    matches(name, DOCS) and not matches(name, self.protected)
                    for name in _names(self.root, commit)
                )
            ]
            if not loose:
                return []
            why = f"{len(loose)} commits on main came through no `plan land`"
            return [_problem("unchecked_commits", why, commits=loose, approve=tip)]

        def _fetch(self) -> None:
            git(self.root, *FETCH, env=NO_PROMPT)

        def problems(self) -> list[dict[str, Any]]:
            """Every condition of the merge that does not hold."""
            checks = [self._ready, self._reviewed, self._clean, self._scanned, self._protected]
            if self.cfg.push:
                checks += [self._hook, self._origin]
            found: list[dict[str, Any]] = []
            for check in checks:
                try:
                    found += check()
                except ScanError as exc:
                    problem = _problem("check_broken", str(exc))
                    found += [] if problem in found else [problem]
            return found

        # -- the steps

        def _run(self, code: str, *cmd: str) -> LandError | None:
            """One command of worktrunk. The error to raise when git does not show its trace."""
            try:
                done = self.runner(
                    list(cmd),
                    cwd=str(self.root),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=STEP_TIMEOUT_S,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                return LandError(code, f"{cmd[0]}: {exc}")
            said = _ANSI.sub("", f"{done.stdout}\n{done.stderr}").strip()[-SAID_LEN:]
            return LandError(code, said or f"{cmd[0]} exited {done.returncode}")

        def approve(self, commit: str, tip: str) -> None:
            """Write the human's word into the log. It counts for this commit alone."""
            if commit_of(self.root, commit) != tip:
                raise LandError("approve_mismatch", f"{self.branch} stands on {tip}, not on {commit}")
            task_id = new_task_id()
            given = {
                "to_agent": HUMAN,
                "description": f"Landing of {self.slug} approved by the human",
                "plan": self.slug,
                "step": LAND,
                "approved": True,
                "tip": tip,
                "main": self.main,
            }
            append(task_id, "created", HUMAN, given, orders=self.orders_dir)
            done = {"message": f"approved at {tip}"}
            append(task_id, "completed", HUMAN, done, orders=self.orders_dir)

        def _rebase(self) -> None:
            """Bring the branch onto `main` before the merge, so that what is merged was compared."""
            if is_ancestor(self.root, self.main, self.tip):
                return
            path, old = worktree_of(self.root, self.branch), self.tip
            failed = self._run("rebase_failed", "wt", "-C", str(path), "step", "rebase", "main")
            for name in ("tip", "commits", "scan"):
                self.__dict__.pop(name, None)
            if worktree_of(self.root, self.branch) is None:
                # Stopped in the middle: the worktree goes back to where it stood.
                git(Path(str(path)), "rebase", "--abort")
            if not is_ancestor(self.root, self.main, self.tip):
                raise failed or LandError("rebase_failed", f"{self.branch} does not contain main")
            if not same_changes(self.root, old, self.tip):
                why = f"the rebase onto main changed the changes of {old}; {self.tip} needs a review"
                raise LandError("unreviewed_commits", why)
            if self.scan.findings:
                raise LandError("scan_findings", "the scan finds something in the rebased commits")

        def _merge(self) -> Landing:
            for one in landings(self.orders_dir):
                if one.slug == self.slug and one.state == "created":
                    gone = {"message": "broken off before the merge"}
                    append(one.id, "failed", LANDER, gone, orders=self.orders_dir)
            approval = self.approval(self.tip)
            self._rebase()
            task_id = new_task_id()
            given = {
                "to_agent": LANDER,
                "description": f"Landing of {self.slug}",
                "plan": self.slug,
                "step": LAND,
                "tip": self.tip,
                "main": self.main,
                "commits": self.commits,
                "waived": approval.main if approval else "",
            }
            append(task_id, "created", LANDER, given, orders=self.orders_dir)
            path = worktree_of(self.root, self.branch)
            # `--no-rebase`: exactly these commits, or none when main moved again.
            failed = self._run(
                "merge_failed", "wt", "-C", str(path), "merge", "main", "--yes", "--no-commit",
                "--no-remove", "--no-rebase",
            )  # fmt: skip
            if not is_ancestor(self.root, self.tip, "refs/heads/main"):
                error = failed or LandError("merge_failed", "main did not move")
                append(task_id, "failed", LANDER, {"message": str(error)}, orders=self.orders_dir)
                raise error
            return next(one for one in landings(self.orders_dir) if one.id == task_id)

        def _remove(self) -> None:
            failed = self._run("remove_failed", "wt", "remove", self.branch, "--yes", "--foreground")
            if worktree_of(self.root, self.branch) is not None:
                raise failed or LandError("remove_failed", f"{self.branch} is still checked out")

        def _push(self, landing: Landing) -> None:
            """`main` to `origin/main`, in a plain step forward and with git's own hook."""
            found = [*self._origin(landing), *self._hook()]
            if is_ancestor(self.root, landing.tip, ORIGIN_MAIN):
                return
            if found:
                raise LandError(found[0]["code"], found[0]["message"], problems=found)
            main = commit_of(self.root, "refs/heads/main") or ""
            scan = scan_range(self.root, commit_of(self.root, ORIGIN_MAIN), main)
            if scan.findings:
                rest = [finding.as_dict() for finding in scan.findings]
                raise LandError("scan_findings", "origin/main..main is not clean", findings=rest)
            env = dict(NO_PROMPT)
            if landcopy.BIN is not None:
                env["PATH"] = f"{landcopy.BIN}{os.pathsep}{os.environ.get('PATH', '')}"
            try:
                git(
                    self.root, "push", "--no-follow-tags", "origin", f"{main}:refs/heads/main",
                    env=env, timeout=STEP_TIMEOUT_S,
                )  # fmt: skip
            except ScanError as exc:
                raise LandError("push_failed", str(exc)[-SAID_LEN:]) from exc
            self._fetch()
            if commit_of(self.root, ORIGIN_MAIN) != main:
                raise LandError("push_unconfirmed", f"origin/main does not stand on {main}")

        def _finish(self, landing: Landing) -> dict[str, Any]:
            """Everything behind the merge, from the first open step on."""
            done = {"merged": True, "closed": False, "removed": False, "pushed": False}
            rest = {"slug": self.slug, "tip": landing.tip, "commits": len(landing.commits)}
            try:
                if worktree_of(self.root, self.branch) is not None:
                    answer = self.close(self.branch)
                    if not answer.get("ok"):
                        raise LandError("close_failed", str(answer.get("error")), close=answer)
                    done["closed"] = True
                    self._remove()
                done["closed"] = done["removed"] = True
                if self.cfg.push:
                    self._push(landing)
                    done["pushed"] = True
            except LandError as exc:
                return {"ok": False, "error": str(exc), **rest, **done, **exc.rest}
            except ScanError as exc:
                return {"ok": False, "error": f"git_failed: {exc}", **rest, **done}
            if landing.state != "completed":
                said = {"message": "landed" + (" and pushed" if done["pushed"] else "")}
                append(landing.id, "completed", LANDER, said, orders=self.orders_dir)
            return {"ok": True, **rest, **done}

        def land(self, approve: str | None = None) -> dict[str, Any]:
            landing = _merged(self.root, self.slug, self.orders_dir)
            if approve is not None:
                self.approve(approve, landing.tip if landing else self.tip)
            if landing is None:
                _ = self.tip  # no branch: nothing to check
                found = self.problems()
                if found:
                    codes = ", ".join(dict.fromkeys(one["code"] for one in found))
                    error = f"land_refused: {codes}"
                    return {"ok": False, "error": error, "merged": False, "problems": found}
                landing = self._merge()
            return self._finish(landing)


    def _close(root: Path, data: dict[str, Any]) -> Callable[[str], dict[str, Any]]:
        from lean_herdr.adapters.herdr import Herdr
        from lean_herdr.workers.dispatch import close_worktree

        return lambda branch: close_worktree(branch, herdr=Herdr(), root=root, raw=data)


    def land(
        root: Path,
        slug: str,
        cfg: LandSettings,
        data: dict[str, Any],
        *,
        approve: str | None = None,
        orders_dir: str | Path,
        close: Callable[[str], dict[str, Any]] | None = None,
        runner: Any = subprocess.run,
    ) -> dict[str, Any]:
        """`plan land`: one landing at a time per repository."""
        if not cfg.merge:
            why = f"the vault's config.toml has no [land.{root.name}] with merge = true"
            return {"ok": False, "error": f"land_off: {why}", "merged": False}
        if approve is not None and not COMMIT_RE.fullmatch(approve):
            return {"ok": False, "error": f"usage_error: --approve {approve!r} is no commit id"}
        lander = Lander(
            root, slug, cfg, data,
            orders_dir=orders_dir, close=close or _close(root, data), runner=runner,
        )  # fmt: skip
        with (Path(orders_dir).parent / "land.lock").open("a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return {"ok": False, "error": "land_running: another `plan land` is at work"}
            try:
                return lander.land(approve)
            except LandError as exc:
                return {"ok": False, "error": str(exc), "merged": False, **exc.rest}
            except ScanError as exc:
                return {"ok": False, "error": f"git_failed: {exc}", "merged": False}

`lean_herdr/orders/orders.py`:

```diff
@@ -47,4 +47,6 @@ NOTE_KIND = "note"
 #: The four steps of a plan run an order can belong to (`dispatch order --step`).
 PLAN_STEPS = ("plan", "plan-review", "implement", "review")
+#: The step of the order `plan land` writes. No worker gets one, so `dispatch` takes none.
+LAND = "land"
 
 #: A plan slug. `plan/<slug>` is the branch, and the longest agent name built on it,
```

`lean_herdr/plan/planrun.py`:

```diff
@@ -10,5 +10,5 @@ from collections.abc import Mapping, Sequence
 from typing import Any
 
-from lean_herdr.orders.orders import PLAN_TASK_RE, Order, message_from
+from lean_herdr.orders.orders import LAND, PLAN_TASK_RE, Order, message_from
 from lean_herdr.plan.plan import Plan
 from lean_herdr.workers.awaiting import verdict
@@ -184,5 +184,6 @@ def next_step(
     if merged:
         return {"done": True}
-    waiting = [o for o in orders if o.is_open]
+    # A landing that broke off waits for no worker: `plan land` itself goes on with it.
+    waiting = [o for o in orders if o.is_open and o.step != LAND]
     if waiting:
         order = waiting[-1]
```

`lean_herdr/plan/plancmd.py`:

```diff
@@ -1,3 +1,3 @@
-"""`lean-herdr plan check | next | show | adopt | brief` -- a plan run as the orchestrator and its workers see it.
+"""`lean-herdr plan check | next | show | adopt | land | brief` -- a plan run as the orchestrator and its workers see it.
 
 One JSON line with `ok`, exit ALWAYS 0, like `dispatch` and `report`: the orchestrator reads
@@ -23,7 +23,9 @@ from lean_herdr.adapters.worktree import find_worktree
 from lean_herdr.orders.ordercmd import refreshed, written
 from lean_herdr.orders.orderlog import OrderLogError, read_events, state_dir, task_ids
-from lean_herdr.orders.orders import PLAN_SLUG_RE, Order, fold
+from lean_herdr.orders.orders import LAND, PLAN_SLUG_RE, Order, fold
 from lean_herdr.orders.report import order_text
+from lean_herdr.plan import landcopy
 from lean_herdr.plan.adopt import adopt, plan_changed
+from lean_herdr.plan.landcfg import LandSettings, land_settings
 from lean_herdr.plan.plan import (
     Plan,
@@ -48,5 +50,5 @@ from lean_herdr.settings import (
 from lean_herdr.workers.dispatch import UsageError, _Parser
 
-SUBCOMMANDS = ("check", "next", "show", "adopt", "brief")
+SUBCOMMANDS = ("check", "next", "show", "adopt", "land", "brief")
 
 #: One brief per step, rendered whole in the worker's worktree (spec section 4).
@@ -350,8 +352,19 @@ def next_result(
     orders_dir: str | Path,
     runner: Any = subprocess.run,
+    cfg: LandSettings | None = None,
 ) -> dict[str, Any]:
-    """`plan next`: one step for the orchestrator (spec section 6.4)."""
+    """`plan next`: one step for the orchestrator (spec section 6.4).
+
+    A merged run is done for the board. Here it is not while `plan land` has a step left.
+    """
     orders = plan_orders(slug, orders_dir=orders_dir)
-    return next_answer(root, slug, data, orders, runner=runner)[0]
+    answer = next_answer(root, slug, data, orders, runner=runner)[0]
+    if answer.get("done") and cfg is not None:
+        # On the call: land imports this module.
+        from lean_herdr.plan.land import pending
+
+        if pending(root, slug, cfg, orders_dir):
+            return {"ok": True, "step": LAND}
+    return answer
 
 
@@ -394,4 +407,5 @@ def build_parser() -> argparse.ArgumentParser:
     )
     p.add_argument("--task", default=None, help="brief: the order id")
+    p.add_argument("--approve", default=None, help="land, the human alone: the approved commit")
     p.add_argument("--spec", default=None, help="adopt: the spec of the plan, as main carries it")
     return p
@@ -401,4 +415,6 @@ def missing_flags(args: argparse.Namespace) -> str | None:
     if args.spec is not None and args.command != "adopt":
         return f"{args.command} does not take --spec"
+    if args.approve is not None and args.command != "land":
+        return f"{args.command} does not take --approve"
     if args.command == "brief":
         if args.slug is not None:
@@ -429,5 +445,12 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
         return check_result(root, args.slug, data)
     if args.command == "next":
-        result = next_result(root, args.slug, data, orders_dir=state_dir(root))
+        cfg = land_settings(root.name)
+        result = next_result(root, args.slug, data, orders_dir=state_dir(root), cfg=cfg)
+        return refreshed(result, root=root, only=args.slug)
+    if args.command == "land":
+        from lean_herdr.plan.land import land
+
+        cfg, orders_dir = land_settings(root.name), state_dir(root)
+        result = land(root, args.slug, cfg, data, approve=args.approve, orders_dir=orders_dir)
         return refreshed(result, root=root, only=args.slug)
     if args.command == "adopt":
@@ -440,5 +463,5 @@ def _run(args: argparse.Namespace) -> dict[str, Any]:
 
 def main(argv: list[str] | None = None) -> int:
-    """`check`, `next`, `show`, `adopt`: one JSON line on stdout, exit ALWAYS 0. `brief`: see brief_main."""
+    """`check`, `next`, `show`, `adopt`, `land`: one JSON line on stdout, exit ALWAYS 0. `brief`: see brief_main."""
     arguments = list(sys.argv[1:] if argv is None else argv)
     if arguments[:1] == ["brief"]:
@@ -450,4 +473,6 @@ def main(argv: list[str] | None = None) -> int:
             raise UsageError("brief comes first: lean-herdr plan brief --task o-…")
         complaint = missing_flags(args)
+        if args.command == "land" and not complaint and landcopy.BIN is None:
+            return landcopy.rerun(arguments)
         result = {"ok": False, "error": f"usage_error: {complaint}"} if complaint else _run(args)
     except UsageError as exc:
```

`lean_herdr/settings.py`:

```diff
@@ -262,4 +262,6 @@ def _check_root(table: Any) -> dict[str, Any]:
     if not isinstance(table, dict):
         raise SettingsError(f"settings: root is not a table, but {type(table).__name__}")
+    if "land" in table:
+        raise SettingsError("settings: [land] belongs into the vault's config.toml, not here")
     unknown = sorted(set(table) - set(ROOT_KEYS))
     if unknown:
@@ -850,5 +852,5 @@ VAULT_KEYS = ("kind", "model", "effort", "profile", "shares_reviewed_model")
 #: The tables of the vault's file. `board` is checked where the board is read
 #: (`board.config`): a broken one must not stop a dispatch.
-VAULT_TABLES = ("board", "roles")
+VAULT_TABLES = ("board", "land", "roles")
 
 
```

`lean_herdr/workspace/checkcmd.py`:

```diff
@@ -33,4 +33,5 @@ from lean_herdr.adapters.bus import BusError, GitUnusable, canonical_root
 from lean_herdr.adapters.dialogs import claude_trusts
 from lean_herdr.orders.orderlog import lean_ctx_config_dir
+from lean_herdr.plan.landcfg import land_settings
 from lean_herdr.settings import (
     OPENCODE_CONFIG,
@@ -673,4 +674,5 @@ def _config_errors(root: Path) -> tuple[list[str], dict[str, Any], bool]:
         try:
             data = project_settings(root)
+            land_settings(root.name)
             for role in dict.fromkeys((*ROLES, *work_roles(data).values())):
                 cfg = settings_for(role, data)
```

The board: a task with the line `[todo].by_hand` stays in acceptance.

`lean_herdr/templates/notes/de.toml`:

```diff
@@ -6,4 +6,6 @@
 done_when = "Fertig, wenn:"
 dropped = "Verworfen:"
+# A task with this line stays in acceptance after the push, until the human moves it.
+by_hand = "Abnahme: von Hand"
 
 # The board's columns. `board move` takes these names.
```

`lean_herdr/board/todo.py`:

```diff
@@ -61,4 +61,6 @@ class Card:
     done_when: str
     dropped: str
+    #: The human accepts this one: the push alone does not make it done.
+    by_hand: bool
     #: The day it was done, if the line says so.
     completion: str | None
@@ -148,4 +150,8 @@ class Todo:
             done_when=self._behind(words["done_when"], start + 1, end),
             dropped=self._behind(words["dropped"], start + 1, end),
+            by_hand=any(
+                line.strip().startswith(f"- {words['by_hand']}")
+                for line in self._lines[start + 1 : end]
+            ),
             completion=completion[1] if completion else None,
             start=start,
```

`lean_herdr/board/columns.py`:

```diff
@@ -99,5 +99,5 @@ def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
     if mark in (ACCEPTANCE, DONE) and run.target not in (ACCEPTANCE, DONE):
         return words["merged"].format(run=run.slug)
-    if mark == ACCEPTANCE and run.target == DONE:
+    if mark == ACCEPTANCE and run.target == DONE and not card.by_hand:
         return words["is_pushed"].format(run=run.slug)
     if mark == DONE and run.target == ACCEPTANCE and run.remote:
@@ -106,10 +106,11 @@ def missing(card: Card, mark: str, cards: Cards, run: Run | None) -> str | None:
 
 
-def _follow(mark: str, before: list[str] | None, run: Run) -> tuple[str, ...]:
+def _follow(mark: str, before: list[str] | None, run: Run, *, by_hand: bool) -> tuple[str, ...]:
     """The columns a card goes through because its run moved on.
 
     Only a card in acceptance goes to done: whoever pulled it back keeps it open. A run merged
     and pushed between two passes takes the card along if it still stands where the run had
-    put it -- nobody pulled that one back.
+    put it -- nobody pulled that one back. `by_hand` cards end in acceptance: from there
+    the human moves them.
     """
     if mark in (DONE, DROPPED):
@@ -118,7 +119,9 @@ def _follow(mark: str, before: list[str] | None, run: Run) -> tuple[str, ...]:
         return () if mark == run.target else (run.target,)
     if mark == ACCEPTANCE:
-        return (DONE,)
+        return () if by_hand else (DONE,)
     untouched = before is not None and before == [run.slug, mark] and mark in (WORKING, PREPUSH)
-    return (ACCEPTANCE, DONE) if untouched else ()
+    if not untouched:
+        return ()
+    return (ACCEPTANCE,) if by_hand else (ACCEPTANCE, DONE)
 
 
@@ -225,5 +228,5 @@ def _moves(
     # A run that cannot be found this time keeps its last state: found again, it is no news.
     if run is not None and state != entry["run"]:
-        for mark in _follow(entry["mark"], entry["run"], run):
+        for mark in _follow(entry["mark"], entry["run"], run, by_hand=card.by_hand):
             reason = texts()["reason"]["run"].format(run=run.slug, phase=run.phase)
             changes.append(Change(card.id, entry["mark"], mark, texts()["trigger"]["self"], reason))
```

`lean_herdr/board/runs.py`:

```diff
@@ -18,5 +18,5 @@ from lean_herdr.board.columns import ACCEPTANCE, DONE, PREPUSH, WORKING, Run
 from lean_herdr.board.overview import OrderView
 from lean_herdr.board.texts import clean, texts
-from lean_herdr.orders.orders import PLAN_SLUG_RE
+from lean_herdr.orders.orders import LAND, PLAN_SLUG_RE
 from lean_herdr.plan.plan import plan_path, run_git, show
 from lean_herdr.plan.plancmd import next_answer
@@ -147,4 +147,6 @@ def read_run(
         target, phase = (DONE, words["pushed"]) if pushed else (ACCEPTANCE, words["merged"])
         return Run(slug, target, phase, remote=remote)
+    # A landing has no agent that could be gone; `plan land` says itself what went wrong.
+    views = [view for view in views if view.order.step != LAND]
     question = next((q for q in map(question_of, reversed(views)) if q is not None), None)
     trouble = next((t for v in reversed(views) if v.order.is_open and (t := trouble_of(v))), None)
```

### Step 3 — first run with a real push

Every push in these tests goes to `origin.git` inside pytest's temporary directory; `World` in
`tests/landworld.py` sets that remote up before anything else happens. Read it before you start.

Run: `uv run pytest tests/test_land.py` — Expected: PASS, about 20 s.

### Step 4 — measure the reinstallation with the real worktrunk

`test_it_outlives_the_installation_under_the_real_wt` starts `plan land` from an installation of its
own. The project hook after the merge, run by the real `wt`, deletes that installation while the
command still has to close, remove and push.

Run: `uv run pytest -m integration tests/test_land.py` — Expected: PASS. The test asserts that the
installation is gone and `origin/main` stands on the merged commit.

If its setup does not fit the real `wt`, correct the test. If the command itself fails there, correct
the command, and say in your report what the real run did differently.

### Step 5 — role, rights and documentation

The role must not contain the words `Bash`, `300000` or `600000`; tests hold it to that.

`lean_herdr/templates/roles/orchestrator.md`:

```diff
@@ -213,5 +213,5 @@ you only notice in operation.
        Of `herdr` you run `worktree list` and `workspace report-metadata`,
        nothing else; beyond that only `wt`, `git`, `lean-herdr dispatch` and
-       `lean-herdr plan next | show`.
+       `lean-herdr plan next | show | land`.
     3. wt -C <path> step squash --stage none --yes
     4. wt -C <path> merge main --yes --no-commit --no-remove
@@ -249,5 +249,6 @@ drive `main` onto the feature branch — with exit 0 and without a warning.
 Never call `wt merge` with the source branch as its argument.
 
-You do not push. That stays a human gesture.
+You push only through `lean-herdr plan land`, which brings a finished plan to `main` and to GitHub
+(below). The merge of a single task stays on `main`: its push is a human gesture.
 
 ## Plan mode
@@ -275,5 +276,6 @@ The loop is not polling — every turn of it waits inside `dispatch --await`.
     2  done      -> lean-herdr dispatch remember --key lean-herdr/plan/<slug> --message "…"; stop and report
        escalate  -> escalation (below), with the `reason` from the answer
-       merge     -> teardown for a plan (below)
+       merge     -> landing (below)
+       land      -> landing (below): it merged, and a later step is still open
        await     -> only step c, with the `task_id` from the answer
        otherwise:
@@ -309,15 +311,25 @@ The loop is not polling — every turn of it waits inside `dispatch --await`.
 - `lean-herdr plan show <slug>` lists every task with its state, for your report.
 
-**Teardown for a plan -- no squash.** Every task commit passed its own review and stays:
+**Landing a plan -- one command.** No squash: every task commit passed its own review and stays.
 
-    1. herdr worktree list --cwd <repo_root> -> `path` of plan/<slug>
-    2. wt -C <path> merge main --yes --no-commit --no-remove
-    3. lean-herdr dispatch close --worktree plan/<slug>
-    4. wt -C <repo_root> remove plan/<slug> --yes
+    lean-herdr plan land <slug>
 
-Escalate as for a single task — with the `reason` from `plan next`, on a failed gate, and on
-`Cannot merge with --no-commit`. A failed step 2, 3 or 4 is handled like a failed step 4, 5 or
-6 of a single task: nothing closed and nothing removed after a failed merge, no `wt remove`
-after a failed close, never `--force`.
+It checks every condition, merges, closes the panes, removes the worktree and pushes, as far as the
+human allowed it in the vault. You do none of these steps yourself for a plan, before or after it.
+The merge and the push run the project's tests, so it takes minutes. Under Claude Code start it with
+`run_in_background=true`, like a wait. Under opencode the tool may hand back a job instead of the
+answer: ask for that job with `background_action=status` and its `job_id` until it has ended.
+
+- `ok: true`: back to step 1.
+- `ok: false`: escalate with `error`, the codes in `problems`, and which of `merged`, `closed`,
+  `removed` and `pushed` are true. Repair nothing: you commit nothing, close nothing, remove nothing,
+  and you do not merge by hand. Once the human has settled it, the same command goes on at the first
+  open step.
+- `land_off`: the human has not allowed it for this repository. Report that the plan is ready to
+  merge, and stop.
+- `protected_paths` and `unchecked_commits` need the human's word on the commit in `approve`. They
+  give it themselves with `--approve`; you never pass that option.
+
+Escalate as for a single task otherwise, with the `reason` from `plan next`.
 
 ## Termination — no polling
@@ -345,5 +357,6 @@ Escalate on: twice `reject`, `agent_error` (no retry — a 401 is a 401 the
 second time too), `agent_blocked`, `agent_gone`, a `no_reply` that ends the
 waiting, a failed `pre-merge` hook, a failed `wt step squash`,
-`✗ Cannot merge with --no-commit`, and a failed `lean-herdr dispatch close`.
+`✗ Cannot merge with --no-commit`, a failed `lean-herdr dispatch close`, and a `lean-herdr plan land`
+that answers `ok: false`.
 
 `agent_blocked` means a dialog waits in a worker's pane -- a permission, a
@@ -422,5 +435,6 @@ decisions.
 
 A moved card approves nothing: the human approves a merge, a push and every `ent-` decision in the
-chat or in your terminal.
+chat or in your terminal. For finished plans `[land.<repo>]` in the vault's config is their word, and
+`plan land` reads it.
 
 ## Language
```

`lean_herdr/templates/claude/orchestrator.json`:

```diff
@@ -21,4 +21,5 @@
       "Bash(lean-herdr plan show:*)",
       "Bash(lean-herdr plan check:*)",
+      "Bash(lean-herdr plan land:*)",
       "Bash(lean-herdr overview:*)",
       "Bash(lean-herdr board list:*)",
@@ -44,4 +45,5 @@
       "Bash(herdr pane:*)",
       "Bash(git push:*)",
+      "Bash(wt step push:*)",
       "Bash(lean-herdr plan adopt:*)"
     ]
```

`lean_herdr/templates/opencode.jsonc`:

```diff
@@ -66,4 +66,5 @@
         {"action": "shell", "resource": "lean-herdr plan show *", "effect": "allow"},
         {"action": "shell", "resource": "lean-herdr plan check *", "effect": "allow"},
+        {"action": "shell", "resource": "lean-herdr plan land *", "effect": "allow"},
         {"action": "shell", "resource": "lean-herdr overview *", "effect": "allow"},
         {"action": "shell", "resource": "lean-herdr board list *", "effect": "allow"},
@@ -79,4 +80,5 @@
         {"action": "shell", "resource": "git log*", "effect": "allow"},
         {"action": "shell", "resource": "lean-herdr plan adopt *", "effect": "deny"},
+        {"action": "shell", "resource": "lean-herdr plan land *--a*", "effect": "deny"},
         {"action": "external_directory", "resource": "*", "effect": "deny"}
       ]
```

`README.md`:

```diff
@@ -64,7 +64,7 @@ A spec becomes a plan, and the plan runs task by task, serially, on one branch `
 4. Per task: `implement` on the work its `route` names, then `review` of exactly that task's
    change -- `wt step diff` from the head the task started on.
-5. A review of the whole branch, then the merge into `main`, without a squash: every task
-   commit passed its own review. The teardown keeps the same order: merge, close the
-   branch's panes, remove the worktree.
+5. A review of the whole branch, then `lean-herdr plan land <slug>`: the merge into `main`
+   without a squash, since every task commit passed its own review, then the branch's panes, the
+   worktree and the push, as far as you allow it. See [Landing a plan](#landing-a-plan).
 
 `lean-herdr plan next <slug>` names each step from the order log, so the orchestrator counts
@@ -95,4 +95,46 @@ the order with the `task_id` of that answer, then approve the plan again:
     lean-herdr plan adopt <slug> --spec docs/specs/<…>.md
 
+### Landing a plan
+
+    lean-herdr plan land <slug> [--approve <commit>]
+
+The orchestrator runs it once `plan next` answers `merge`. What it may do stands in the vault's
+`config.toml`, never in the repository's, where a run could write it:
+
+    [land.<repo>]                # <repo>: the directory name of the main checkout
+    merge = true
+    push = true                  # needs merge = true
+    protect = ["deploy/**"]      # beside the built-in protected paths
+
+Without the table, or without `merge = true`, the answer is `land_off` and the plan waits for your merge.
+
+All conditions are checked before the merge, and `problems` names every one that fails:
+
+| Code when it fails | Condition |
+|---|---|
+| `not_ready` | `plan next` answers `merge` |
+| `unreviewed_commits` | the review of the whole branch began and ended on exactly this commit; a rebase onto a newer `main` counts as the same while every commit's change, its surrounding lines included, stays the same |
+| `no_worktree`, `dirty_worktree` | the branch is checked out, without changes and without new files git does not ignore |
+| `scan_findings` | [`lean-herdr scan`](#keys-and-private-words) finds nothing in the run's commits |
+| `protected_paths` | no commit changes a check, a right or a role prompt, and none exempts a line from the scan |
+| `hook_missing` | git's `pre-push` hook runs `lean-herdr scan --push` (with `push` alone) |
+| `remote_ahead` | `main` contains `origin/main` after a fetch (with `push` alone) |
+| `unchecked_commits` | every commit `origin/main` lacks came through `plan land`, or changes only `docs/**` and `*.md` outside the protected paths (with `push` alone) |
+| `check_broken` | a check ran to its end |
+
+Protected are `.config/wt.toml`, `.pre-commit-config.yaml`, `pyproject.toml`, `.claude/**`,
+`.opencode/**`, `opencode.jsonc`, `.lean-ctx/**`, `.github/**`, `lean_herdr/templates/**`, the code of
+`plan land`, the scan and the guard, and `protect`.
+
+`--approve <commit>` is yours alone. It lifts `protected_paths` and `unchecked_commits`, for the branch
+standing on exactly this commit and for what lay on `main` at that moment, and goes on with the
+landing. The order log keeps it.
+
+Then it merges with `wt merge`, whose gates run as always, closes the panes, removes the worktree,
+scans `origin/main..main` once more and pushes `main`. When a step fails after the merge, the answer
+says which of `merged`, `closed`, `removed` and `pushed` are done. The same command goes on at the
+first open step and never merges twice; until then `plan next` answers `land`. The merge may
+reinstall lean-herdr itself, so the command works from a copy of its own package.
+
 ### Dialogs in worker panes
 
@@ -246,4 +288,5 @@ report still succeeds. A plan run reads them:
     lean-herdr plan show <slug>           # every task with its state, rounds and orders
     lean-herdr plan adopt <slug> --spec <path>   # yours alone: approve a finished plan
+    lean-herdr plan land <slug>           # merge, close, remove, push; --approve is yours alone
     lean-herdr plan brief --task o-…      # plain text: what a worker works from
 
@@ -389,4 +432,7 @@ which `board move` takes as well (`[columns]`), and how the done-when line and t
 reason start (`[todo]`).
 
+A task with the line `[todo].by_hand` below it, as an item of its list, stays in `acceptance` after the
+push, until you move it to `done`.
+
 `origin/main` is read as this machine knows it, without the network. Your push is the acceptance: the
 next pass moves the card to `done` and dates it. In a repository without an `origin/main` you move it
@@ -672,7 +718,7 @@ runs the done-bar itself, `plan-reviewer.json` takes them back too;
 `orchestrator.json` takes back the editors, lean-ctx's three write tools and
 its `ctx_execute`, which runs arbitrary code, and denies `herdr agent`,
-`herdr pane` and `git push` -- the orchestrator sends no key into a worker's
-pane, and pushing stays with you. It grants the commands of its job:
-`lean-herdr dispatch`, `lean-herdr plan next`, `show` and `check`, `lean-herdr overview`,
+`herdr pane`, `git push` and `wt step push` -- the orchestrator sends no key into a worker's
+pane, and it pushes through `lean-herdr plan land` alone. It grants the commands of its job:
+`lean-herdr dispatch`, `lean-herdr plan next`, `show`, `check` and `land`, `lean-herdr overview`,
 `lean-herdr board list`, `show`, `move` and `add`,
 `herdr worktree list`, `herdr workspace report-metadata`, `wt`, `git status`,
@@ -871,5 +917,6 @@ this machine. Two files:
     model = "sonnet"
 
-`[board.<repo>]` is described under [The board in the vault](#the-board-in-the-vault). A role takes
+`[board.<repo>]` is described under [The board in the vault](#the-board-in-the-vault), `[land.<repo>]`
+under [Landing a plan](#landing-a-plan). A role takes
 `kind`, `model`, `effort`, `profile` and `shares_reviewed_model` from there; any other key is
 `config_error`. So is a vault that is named but whose file is missing or broken, and
```

`INSTALL.md`:

```diff
@@ -96,4 +96,6 @@ refuses every push that is not a plain step forward of `main` on `origin`: anoth
 deletion, an overwrite.
 
+`lean-herdr plan land` pushes only while this hook is there (`hook_missing`).
+
 Try both on a throwaway branch with an invented key, against an `origin` that is a bare repository
 in a temporary directory.
```

Run: `uv run lean-herdr workspace init --update` — Expected: it writes
`.lean-ctx/lean-herdr/roles/orchestrator.md`, `.lean-ctx/lean-herdr/claude/orchestrator.json` and
`opencode.jsonc` and refreshes `.lean-ctx/lean-herdr/templates.lock.json`.

### Last step -- gate and commit

Beside the recipe's gate the spec asks for two more, both clean:
`uv run ruff format --check` and `uv run ty check`.

@call verify(.lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/board/columns.py lean_herdr/board/runs.py lean_herdr/board/todo.py lean_herdr/orders/orders.py lean_herdr/plan/land.py lean_herdr/plan/landcfg.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/planrun.py lean_herdr/settings.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/notes/de.toml lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md lean_herdr/workspace/checkcmd.py opencode.jsonc tests/landworld.py tests/test_board_columns.py tests/test_land.py tests/test_role_prohibitions.py tests/test_worker_permissions.py)
@call gate(.lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/board/columns.py lean_herdr/board/runs.py lean_herdr/board/todo.py lean_herdr/orders/orders.py lean_herdr/plan/land.py lean_herdr/plan/landcfg.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/planrun.py lean_herdr/settings.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/notes/de.toml lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md lean_herdr/workspace/checkcmd.py opencode.jsonc tests/landworld.py tests/test_board_columns.py tests/test_land.py tests/test_role_prohibitions.py tests/test_worker_permissions.py)
@call commit(".lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/board/columns.py lean_herdr/board/runs.py lean_herdr/board/todo.py lean_herdr/orders/orders.py lean_herdr/plan/land.py lean_herdr/plan/landcfg.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/planrun.py lean_herdr/settings.py lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/notes/de.toml lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/orchestrator.md lean_herdr/workspace/checkcmd.py opencode.jsonc tests/landworld.py tests/test_board_columns.py tests/test_land.py tests/test_role_prohibitions.py tests/test_worker_permissions.py", "feat: land a finished plan on main and origin")
@phase-end

