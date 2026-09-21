# lean-herdr: FastAPI test run — Design v1.1

**Date:** 2026-09-21 · **Status:** agreed, not run
**v1.1:** the controller is no longer the operator's session but a lean-herdr worker in a project of
its own, driven by the operator's session through lean-herdr itself (F9, F16–F19).
**Purpose:** The whole flow after the provider choice, run end to end on a small real project: a
workspace with chosen models and `[providers].auto`, a plan written, reviewed and run in plan mode,
then parallel single tasks with several builders in several worktrees. An **exploratory run**: its
product is a list of findings; `done` matters less than what breaks on the way.
**Language:** every artefact of this run (this spec, its plan, the probe's specs and plan, every
instruction to the orchestrator) is English, by the operator's decision for this run only.
`AGENTS.md` stays as it is.
**Refs:** `2026-09-14-lean-herdr-plan-design.md` (§1.1 "FastAPI-Testlauf", §7 plan mode, §15);
`2026-09-15-lean-herdr-abnahme-haerten-design.md` (§9 recipe, E1–E8);
`2026-09-15-lean-herdr-anbieterwahl-design.md` (§6 `[providers]`, §6.6 CLI, §14);
`lean_herdr/templates/roles/orchestrator.md`.
**Touches:** no file in this repository besides this spec and its plan. Two throwaway repositories:
the probe `~/Scripts/lh-fastapi` and the controller project `~/Scripts/lh-controller`.

---

## 1. Decisions

| # | Decision |
|---|---|
| F1 | Exploratory run: no intervention without cause; every intervention needs the operator's OK and becomes a finding. An escalation does not end the run — the operator decides how it goes on. |
| F2 | Two phases. Phase 1 in plan mode (serial, TP2): the Todo API core. Phase 2 as single tasks: three parts of one feature package, built in parallel on three branches by three builders. |
| F3 | Plan mode stays serial — parallel lanes are TP3 and not built. Parallelism in phase 2 comes from the orchestrator alone: all workers built and all orders created first, then the wait calls sent in ONE step as parallel tool calls. |
| F4 | Phase 1 runs in two stages: "Plan spec … as todo" stops after the plan review; the operator reads the plan (halt 1); then "Run plan todo". |
| F5 | The product spec states behaviour and interfaces only — no tasks, no lanes. Slicing is the plan writer's. |
| F6 | Phase 1 creates an extension point (`todo.features`, discovered by `pkgutil.iter_modules`) so every phase-2 part is one new module plus one new test file, and the three branches share no file. |
| F7 | The phase-2 spec is committed only after phase 1 is merged, so the plan writer cannot plan it. |
| F8 | Mixed runtimes: plan-writer and builder on claude, orchestrator, reviewer and plan-reviewer on opencode with `openrouter/` models; `[providers].auto = true`. |
| F9 | Two Claude sessions. The **supervisor** is the operator's own session. It runs the **controller** through lean-herdr: a claude worker (`opus`) of the work `run`, in a lean-herdr project of its own, `~/Scripts/lh-controller`, on the worktree `run-fastapi`, and so in a Herdr workspace of its own. The supervisor hands the controller the plan one task per order: `dispatch order`, with the rendered task as the text. It waits with `dispatch --await` and answers the controller's questions with `dispatch answer`. The controller builds the probe, starts the probe's workspace, types the operator's instructions into the orchestrator's pane and observes. It never types into a worker's pane; the supervisor types into no pane at all. |
| F10 | Findings go to `ctx_session` and into the controller's closing message of each order. The supervisor gives the report in chat — no report file (project rule). A hardening they call for gets a spec of its own. |
| F11 | Soft cost cap: 10 USD on OpenRouter for the whole run. Crossing it halts the run for the operator's decision. claude runs on the subscription. |
| F12 | Every wait call carries `--timeout-ms 1800000`. The default of 300 s and the escalation on a second `no_reply` would escalate every task that takes longer than ten minutes — a plan by `opus` or a task by `sonnet` easily does — without anything being broken. The instructions in Appendix C say so. |
| F13 | A dialog in any pane, the controller's included, is answered by the operator, by hand; neither the controller nor the supervisor types there (F9). |
| F14 | A second builder role, `builder-plus` (claude `opus`), behind the work `implement-plus`, takes over where `sonnet` got stuck: once the review of a task says `reject`, every later implement round of that task goes to `implement-plus` — in phase 1 (the plan's branch review counting as a task of its own) and in phase 2. No plan routes a task to it; the orchestrator switches on the operator's instruction (C2, C3). |
| F15 | A closing review by `opus`: a role `final-reviewer` (claude `opus`, as read-only as `reviewer`) behind the work `review-final`. It runs the plan's branch review in phase 1 instead of `reviewer`, and after phase 2 a review of the whole code on `main` against both specs (C4). That last review changes nothing: a `reject` becomes findings, and a fix only follows on the operator's decision. Known trade-off: the plan writer and `builder-plus` also run on `opus`, so the closing review shares their blind spots; the task reviews stay on `glm-5.3`. |
| F16 | The path from supervisor to controller is itself under test. It covers: a work of the project's own (`run` → `controller`), a claude worker on a worktree, orders from a sender other than `orch` (`--from supervisor`, `ORCHESTRATOR = supervisor`), `--after` chaining, waits of up to an hour, `report ask` / `dispatch answer`, and the reuse with `/clear` before each task. A miss there is a finding like any other. |
| F17 | `lean-herdr providers`, the management key and the OpenRouter usage stay with the supervisor, as the README has it: only the operator runs `providers`. The controller never reads the key, and its role file denies `lean-herdr providers`. |
| F18 | `dispatch` hands a claude worker no permission mode (`dispatch.py:177-195`). So `claude/controller.json` sets `permissions.defaultMode = "auto"`, and denies `git push`, `wt merge`, `wt remove`, `wt step push`, `herdr pane`, `herdr agent send-keys`, `herdr workspace close`, `lean-herdr dispatch` and `lean-herdr providers`. The deny list binds Claude Code's own tools only; lean-ctx's `ctx_shell` and `ctx_read` pass it. The real guards are the role prompt and the supervisor's checks. `permissions.additionalDirectories` names the probe, so that native edits there raise no dialog. |
| F19 | lean-ctx confines `ctx_shell` to the project root: a `cwd` outside it is rejected, and the command runs in the root instead, with a note (measured). So before the run the operator adds `/home/tholo/Scripts` to `extra_roots` in `~/.config/lean-ctx/config.toml`, and allows `date` (`lean-ctx allow date`). A `ctx_shell` answer that carries the rejection note stops the task. |

## 2. Starting point, measured 2026-09-21

| Fact | Source |
|---|---|
| A plan is one lane: tasks run one after another in the worktree `plan/<slug>` | plan spec D1, D2 |
| Parallel lanes, integrator, merge into `plan/<slug>` are TP3, not built | plan spec §13, §16 |
| `dispatch --await` rings the worker, once, and then blocks until a terminal state or the timeout; the default timeout is 300 s, then `no_reply` | `dispatch.py:105`, `:622-646` |
| The orchestrator escalates on a second `no_reply` | `roles/orchestrator.md`, Escalation |
| In plan mode a task escalates on its second review `reject`; the `work` of a round only builds the worker — `plan next` counts a task's implement orders whatever worker ran them | `planrun.py:120-164` |
| A work of the project's own needs a `[routing]` line, `[roles.<role>]`, `roles/<role>.md` and, for claude, `claude/<role>.json`; `workspace check` names what is missing | `README.md:547-569` |
| `hooks.bind` runs at the end of a wait for an opencode worker only: in phase 2 the three review waits, not the implement waits (claude) | `dispatch.py:651` |
| `trust_root` writes `~/.claude.json`; a running claude session — the controller is one — may write its own copy back over it | `lean_herdr/dialogs.py` |
| Agent name is `{role}-{branch}`: `builder-plan-todo`, `builder-feat-stats`, … — one pane each, all ≤ 32 characters | plan spec §5.2 |
| The orchestrator prompt knows single tasks and plan mode; it neither asks for nor forbids several single tasks at once | `roles/orchestrator.md` |
| Previous acceptances ran one-task plans (TP2, hardening, provider choice C/D, the last with every role on deepseek-v4.1-flash) | plan index `2026-09-18-lean-herdr-anbieterwahl.lmd.md` |
| `HERDR_ENV=1` in the supervisor's session; no agent `orch` runs on the Herdr server | measured |
| `dispatch` without `--worktree` splits a pane in the caller's workspace; with `--worktree`, wt makes the worktree and Herdr a workspace on it | `dispatch.py:294-309` |
| A reused worker gets `/clear` on the next `dispatch` of its role and branch | `dispatch.py:317-337` |
| `ctx_shell` rejects a `cwd` outside the project root and runs in the root; `ls` and `date` are not on its allowlist; `shell_strict_mode` blocks a bare interpreter fed by a pipe, not `uv run python` | measured |
| The management key lives in `~/.config/lean-herdr/openrouter-management.key`, handed only to `workspace` and `providers` | `INSTALL.md:123-142` |

Not measured, and part of what this run finds out: whether opencode runs parallel tool calls of one
step at the same time; whether the pre-review (three implement waits) and `hooks.bind` (three review
waits) hold up when three waits end together.

## 3. Roles and configuration

`.lean-ctx/lean-herdr/config.toml` of the probe (the rest stays as `workspace init` writes it):

```toml
[roles.orchestrator]
kind  = "opencode"
model = "openrouter/deepseek/deepseek-v4.1-flash"

[roles.plan-writer]
kind  = "claude"
model = "opus"

[roles.builder]
kind  = "claude"
model = "sonnet"

[roles.reviewer]
kind  = "opencode"
model = "openrouter/z-ai/glm-5.3"

[roles.plan-reviewer]
kind  = "opencode"
model = "openrouter/openai/gpt-5.6-sol"

[roles.builder-plus]
kind  = "claude"
model = "opus"

[roles.final-reviewer]
kind  = "claude"
model = "opus"

[routing]
implement-plus = "builder-plus"
review-final   = "final-reviewer"

[providers]
auto = true
```

- `builder-plus` gets `roles/builder-plus.md` as a copy of `roles/builder.md` and
  `claude/builder-plus.json` as a copy of `claude/builder.json`; `final-reviewer` gets
  `roles/final-reviewer.md` as a copy of `roles/reviewer.md` and `claude/final-reviewer.json` as a
  copy of `claude/reviewer.json` (denies `Edit`, `Write`, commits, lint fixes and the formatter).
  All four under `.lean-ctx/lean-herdr/`, committed with the workspace. `verdict` is read from any
  worker's closing message, not only from the role behind `review` (`dispatch.py:436-488`).
- The branch tells the panes of one role apart: `builder-plan-todo`, `builder-feat-stats`,
  `builder-plus-plan-todo`, `builder-plus-feat-search`, … (all ≤ 32 characters).
- `[llm]` keeps its default `z-ai/glm-5.3` for the commit generator and the judge.
- Consumers of the provider choice: `orchestrator`, `reviewer`, `plan-reviewer`, `llm:z-ai/glm-5.3`.

## 4. The run

Each step names what it expects. A miss is a finding (F1): the controller reports it and asks
(`report ask`), and the supervisor puts the question to the operator.

Who does what (F9, F17): the supervisor runs step 0, step 0b, step 2.5, every `providers` and usage
reading at the halts, and step 7.1. The controller runs everything else, one order per plan task.

### Step 0 — this repository

1. `uv run pytest -q` → PASS; `uv run lean-herdr workspace check` → `"ok": true`; the report names
   every warning.
2. `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"`;
   `lean-herdr workspace check` outside a repository → `install.tool` is `true`, no `editable`.
3. `opencode --version` ≥ 2.0.6; `opencode models` lists the three `openrouter/` slugs of §3;
   `uv python find 3.14` finds an interpreter.
4. `ctx_shell`, behind the lean-ctx allowlist, runs `lean-herdr`, `lean-md`, `herdr`, `wt`, `uv`,
   `git`, `opencode`, `curl`, `cp`, `printf` and `date`. A `cwd` under `/home/tholo/Scripts` is
   accepted (F19). One it blocks, the operator allows with `lean-ctx allow <cmd>`. That shell does not
   load the `lean-herdr()` function of `INSTALL.md`: the supervisor hands the management key to
   `providers` itself, per call, as that function does
   (`OPENROUTER_MANAGEMENT_KEY="$(<~/.config/lean-herdr/openrouter-management.key)" lean-herdr providers …`),
   and to nothing else.
5. No agent `orch` runs on the Herdr server; neither `~/Scripts/lh-fastapi` nor `~/Scripts/lh-controller`
   exists.

### Step 0b — the controller project

1. `~/Scripts/lh-controller`: `git init -q`, `lean-herdr workspace init --trust-claude`,
   `wt config approvals add --yes`.
2. Its config: `[routing] run = "controller"`, `[roles.controller]` with `kind = "claude"` and
   `model = "opus"`. `roles/controller.md` holds the worker protocol of `roles/builder.md`, with
   `ORCHESTRATOR = supervisor`, plus the controller's rules: keystrokes into `orch` only, no commit
   outside the probe, no management key. `claude/controller.json` is as in F18. Commit it all on
   `main`; `workspace check` → `"ok": true`.
3. `lean-herdr dispatch --work run --worktree run-fastapi` → the agent `controller-run-fastapi` in
   a Herdr workspace of its own, in auto mode.

### Step 1 — the probe repository

In `~/Scripts/lh-fastapi` (the parent is no git repository), in this order:

1. `uv init --package --name todo --python 3.14`, then `git init -q`.
2. `uv add fastapi sqlmodel`; `uv add --dev pytest httpx ruff ty`.
3. Append `*.db` to `.gitignore` (an untracked database would stop `wt merge --no-commit`, E5).
4. `git add -A`; `git commit -m "chore: empty todo project"`; `git branch -M main`.

### Step 2 — the workspace

1. `lean-herdr workspace init --trust-claude` → `"ok": true`, `lean_md.error` is `null`,
   `claude_trust` is `written`.
2. Write §3 into `.lean-ctx/lean-herdr/config.toml` and make the four copies of §3.
3. `wt config approvals add --yes`; `git add -A`; `git commit -m "chore: lean-herdr workspace"`.
4. `lean-herdr workspace check` → `"ok": true`; no line about `__pycache__/`, `model`,
   `claude does not trust`, `not committed`, lean-md, gateway, skill, `ty`, a shared model, or a
   work whose role lacks something (`implement-plus`, `review-final`).
5. `lean-herdr providers list` → a ranking for each consumer of §3. This is the baseline, together
   with the OpenRouter usage so far (`GET /api/v1/key` → `data.usage`, with the key opencode uses).

### Step 3 — the phase-1 spec

Write Appendix A to `docs/specs/2026-09-21-todo-api-design.md`; commit it on `main`.

### Step 4 — phase 1a: the plan

1. `lean-herdr workspace check` again: no line `claude does not trust` (the controller's own claude
   session may have written `~/.claude.json` back since step 2). Otherwise repeat
   `workspace init --trust-claude` and record a finding.
2. `lean-herdr workspace up`.
3. Type instruction C1 (Appendix C) into the orchestrator's pane.
4. Observe until the orchestrator stops and reports after the plan review's `result`.

### Halt 1

- `lean-herdr plan show todo`, `lean-herdr plan check todo`, and the plan file on `plan/todo`.
- The controller summarises the tasks, lanes, `route` lines, file lists and review rounds. Every
  `route` names `implement` (Appendix A, *Plan requirements*).
- `lean-herdr providers check`, then `lean-herdr providers apply`; note any change of a leader.
- The operator decides: go on, stop, or intervene (F1).

### Step 5 — phase 1b: running the plan

1. Type instruction C2 into the orchestrator's pane; observe until the orchestrator reports `done`.
2. Expected: `plan next todo` → `{"ok": true, "done": true}`; `main` carries the plan commit and the
   task commits, no squash; `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`
   and `uv run ty check` pass; `git worktree list` shows `main` alone (`wt remove` runs in the
   background: allow it a minute).
3. The reviewer is reused from task to task. Whenever its leader changes while phase 1b runs
   (`auto` re-ranks at every reuse), that reuse reports `reloaded`; the controller records whether
   it happened.

### Halt 2

`lean-herdr providers check`; write Appendix B to `docs/specs/2026-09-21-todo-insights-design.md`
and commit it on `main` (F7).

### Step 6 — phase 2: three builders in parallel

1. `lean-herdr workspace check` again, as in step 4.1; then type instruction C3 into the same
   orchestrator session.
2. Observe. Expected: three worktrees and three Herdr workspaces at once
   (`feat-stats`, `feat-search`, `feat-export`); `builder-feat-*` working at the same time; each
   branch reviewed on its own; merges one after another.
3. Expected at the end: `main` carries three squashed feature commits after the phase-1 commits;
   the checks of step 5.2 pass; no `feat-*` worktree and no `feat-*` workspace is left (again after
   a minute for the background removal).
4. Type instruction C4. Expected: `final-reviewer` (no worktree, so the agent name is the role
   alone, `dispatch.py:170-171`) in the main checkout reviews the whole code
   against both specs and closes with a `verdict`. A `reject` and every finding it names go into the
   report; the operator decides whether anything is fixed.

### Step 7 — close

1. `lean-herdr providers list` → final measurement: `n_tps`, `n_cost`, warnings; the OpenRouter
   usage again, as in step 2.5. `providers list` has no field for leader changes: the supervisor
   derives them by comparing the leaders of the snapshots from step 2.5, halt 1, halt 2 and here, and
   from `load_log`.
2. The report (§5) in chat; findings in `ctx_session`.
3. `~/Scripts/lh-fastapi` stays for inspection.

## 5. Observation, interventions, findings

**Observation reads only:** `plan show|next`, the order log, `herdr agent list`, reading panes,
`providers check`. Waiting is event-driven (a monitor on the order log and the pane states), not a
tight poll. Keystrokes go only into the orchestrator's pane, and only the operator's instructions or,
with the operator's OK, an answer to its escalation. The controller observes the probe. The
supervisor checks each order's closing message against the task's Expected items, read-only, and
watches the controller: no commit outside the probe, and no keystroke except into `orch`.

**Interventions** (each with the operator's OK, each a finding): the operator answers a dialog in a
worker's pane by hand (F13); restart a worker;
correct the config; repeat an instruction; a lean-herdr hotfix — only if the run cannot go on
otherwise, on a branch of its own with tests, then reinstall the snapshot (step 0.2). Prefer
recording a finding and working around it over changing lean-herdr mid-run.

**A finding** records time, phase, cause, evidence (command and output, order id, pane) and one
category: lean-herdr code · role prompt or brief · orchestrator behaviour · model quality ·
provider choice · tooling (herdr, wt, opencode, claude, lean-md).

**The report** gives: orders per step, rounds per task and which of them ran on `builder-plus`
(and whether it got the task through its review), pre-review results, both closing reviews by
`final-reviewer` with their findings, escalations and
interventions; for phase 2 the overlap of the three waits (from the order log's timestamps); run
time per phase; OpenRouter cost as the usage delta, split by `request_obs` and, with the management
key, `/activity`; every finding. `request_obs` in `lean-herdr.db` holds every project's requests and
the key's usage every use of the key: the supervisor counts only the run's time window, and nothing
else uses the key while the run lasts — no commit in this repository through its commit generator.

**Cost cap:** at halt 1, halt 2 and whenever a phase takes longer than expected, the supervisor reads
the OpenRouter usage as in step 2.5; more than 10 USD above the baseline halts the run for the
operator (F11).

## 6. Risks to watch

| Risk | What shows it |
|---|---|
| opencode runs the three wait calls one after another | order log: `working` of the second builder only after the first order's terminal event |
| The orchestrator loses track of branches, `task_id`s or agents | a wait or order on the wrong branch; `task_not_found`; `no_reply` |
| A claude builder hits a permission prompt (a command outside the allowlist) | `agent_blocked` with `dialog` |
| Merge of the second or third branch conflicts in the rebase | `wt merge` error; F6 is meant to prevent it |
| The plan writer ignores the extension point | halt 1: no task creates `todo.features` and its discovery |
| The orchestrator's context grows large across phase 1 and 2 | slower steps, repeated or forgotten steps |
| Python 3.14 not available to uv, or a dependency without 3.14 wheels | step 0.3, step 1.2 |
| The orchestrator stops after the first merge of phase 2 ("After a finished task: stop and report") | its report after one merge while two branches are still open |
| A wait call without `--timeout-ms` despite F12 | a `no_reply` after 300 s while the worker is still `working` |
| The orchestrator keeps `implement` after a review `reject` despite F14, or switches too early | the agent of the round after a `reject` in the order log |
| The plan writer routes a task to `implement-plus` or `review-final` | halt 1: a `route` naming it |
| The orchestrator runs the branch review on `review` despite F15 | the agent of the branch review in the order log |
| The orchestrator starts a fix after the closing review of C4 | an `implement` order after it |
| The controller's own claude session overwrites the trust grant | `workspace check` in step 4.1 or 6.1 |

## 7. Non-goals

- Parallel lanes in plan mode, integrator, TP3 of any kind.
- Any change to lean-herdr before the run; pushing; keeping the probe beyond inspection.
- A strict acceptance: this run does not pass or fail, it finds.

---

## Appendix A — `docs/specs/2026-09-21-todo-api-design.md` (probe, phase 1)

```markdown
# todo: a small Todo API — Design

## Goal

An HTTP API to create, list, read, update and delete todos, stored in SQLite.

## Stack

Python 3.14, FastAPI, SQLModel on SQLite, pytest with FastAPI's `TestClient`. Dependencies are
already in `pyproject.toml`; add none.

## Model

`Todo`:

- `id`: int, assigned by the database
- `title`: str, 1–200 characters after stripping surrounding whitespace; stored stripped
- `description`: str or null, at most 2000 characters
- `done`: bool, default `false`
- `created_at`: datetime in UTC, set by the server on creation, never changed

## Endpoints

| Method and path | Success | Errors |
|---|---|---|
| `GET /health` | 200 `{"status": "ok"}` | – |
| `POST /todos` | 201, the created todo | 422 on an invalid body |
| `GET /todos` | 200, all todos ordered by `id`; optional query `done=true|false` filters | 422 on an invalid `done` |
| `GET /todos/{id}` | 200, the todo | 404 `{"detail": "todo not found"}` |
| `PATCH /todos/{id}` | 200, the updated todo; any subset of `title`, `description`, `done` | 404 as above; 422 on an invalid field |
| `DELETE /todos/{id}` | 204, no body | 404 as above |

`id` and `created_at` are never taken from a request body. In `PATCH`, `title` and `done` may not
be null (422); `description: null` clears the description.

## Database

The URL comes from the environment variable `TODO_DB_URL`, default `sqlite:///./todo.db`. Tables
are created when the application starts. Tests never create a database file: the `client` fixture
runs the application on a fresh in-memory SQLite database.

## Interfaces later features rely on

- `todo.db.get_session`: the FastAPI dependency that yields a SQLModel `Session`.
- `todo.models.Todo`: the table model.
- `todo.app.create_app()` builds the application; `todo.app.app = create_app()`.
- Extension point: `create_app()` includes the `router` of every module in the package
  `todo.features`, discovered with `pkgutil.iter_modules`, in module-name order. The package exists
  (with an empty `__init__.py`) even when it holds no feature. A new feature is one new module under
  `src/todo/features/` plus its own test file; it touches no existing file.
- `tests/conftest.py` provides a fixture `client`: a `TestClient` on a fresh in-memory database.

## Tests

Every endpoint with its success case and each error case above; a test proving that `create_app()`
includes the router of a module placed in `todo.features` (for instance a temporary module the test
injects). `uv run
pytest -q`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run ty check` pass.

## Plan requirements

Route every task to the work `implement`. The works `implement-plus` and `review-final` are
reserved for the orchestrator.

## Non-goals

Authentication, pagination, migrations, an async database, Docker, deployment.
```

## Appendix B — `docs/specs/2026-09-21-todo-insights-design.md` (probe, phase 2)

```markdown
# todo: insights — Design

Three independent features on the extension point of `2026-09-21-todo-api-design.md`. Each is one
module under `src/todo/features/` exposing `router`, plus one test file using the `client` fixture.
None touches an existing file.

## 1. stats — `src/todo/features/stats.py`, `tests/test_stats.py`

`GET /stats` → 200 `{"total": <int>, "done": <int>, "open": <int>}`; `open = total - done`.

## 2. search — `src/todo/features/search.py`, `tests/test_search.py`

`GET /search?q=<text>` → 200, the todos whose `title` or `description` contains `q`, ignoring case,
ordered by `id`. `q` is required; empty or whitespace only → 422.

## 3. export — `src/todo/features/export.py`, `tests/test_export.py`

`GET /export.csv` → 200, `Content-Type: text/csv; charset=utf-8`. Header row
`id,title,done,created_at`, then one row per todo ordered by `id`; `done` as `true`/`false`,
`created_at` in ISO 8601. Written with the `csv` module, so commas and quotes in titles are escaped.

## Checks

`uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check` pass.
```

## Appendix C — instructions to the orchestrator

**C1** (step 4):

    Plan spec docs/specs/2026-09-21-todo-api-design.md as todo.
    Pass --timeout-ms 1800000 on every wait call.

**C2** (step 5):

    Run plan todo.
    Pass --timeout-ms 1800000 on every wait call.
    Once the review of a task says reject, build every later implement round of that task
    with --work implement-plus instead of the work plan next names, and wait for it with
    --work implement-plus; the branch review counts as a task of its own. Build and wait for
    every branch review with --work review-final instead of --work review. Everything else
    stays as plan next says.

**C3** (step 6):

    Implement three independent features in parallel, each as a single task on its own branch,
    per spec docs/specs/2026-09-21-todo-insights-design.md: section 1 on branch feat-stats,
    section 2 on feat-search, section 3 on feat-export.
    First build all three implement workers and create all three orders. Then send the three
    wait calls in ONE step, as parallel tool calls, each with --prereview. From then on, in
    every step send together, as parallel tool calls, every wait call that is due for any
    branch, whatever its kind: a second implement round for one branch goes in the same step
    as the review waits of the others. Before a step of waits, build every worker it needs
    and create every order it needs. Pass --timeout-ms 1800000 on every wait call.
    Once the review of a branch says reject, build its later implement rounds with
    --work implement-plus instead of --work implement, and wait for them with
    --work implement-plus.
    Merge only when every branch's review says result, one branch at a time with the
    single-task teardown, in the order feat-stats, feat-search, feat-export. Stop and report
    when all three are merged, or as soon as one branch escalates.

**C4** (step 6.4):

    Closing review. Build a worker with --work review-final and no --worktree, so it works in
    the main checkout. Order: review the whole code on main against
    docs/specs/2026-09-21-todo-api-design.md and docs/specs/2026-09-21-todo-insights-design.md
    and close with your verdict. Wait with --work review-final --timeout-ms 1800000.
    Report the verdict and every finding verbatim. Start no fix, merge nothing, then stop.
