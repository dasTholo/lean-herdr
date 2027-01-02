# lean-herdr

A workspace in which a cheap orchestrator agent hands out work to stronger
worker agents: orders over an event log of our own, findings over the agent
bus, timing over Herdr, isolation over Git worktrees.

Installing it, keeping it current and working on this repository:
[INSTALL.md](INSTALL.md).

## How it works

Five roles, each an agent in a Herdr pane of its own:

| Role | Runtime as set up here | Job |
|---|---|---|
| orchestrator | Claude Code, or opencode with a cheap model | takes the task from you, hands out orders, merges -- writes no code, reads no project files |
| builder | Claude Code | carries out one order in a worktree of its own |
| reviewer | opencode, another model than the builder's | rules on the builder's branch: `result` or `reject` |
| plan-writer | Claude Code, a strong model | writes one implementation plan on `plan/<slug>` from a spec |
| plan-reviewer | opencode, another model than the plan writer's | rules on the plan before any task of it runs: `result` or `reject` |

One task, start to finish:

1. `lean-herdr workspace up` starts the orchestrator in this repository's
   Herdr workspace. You give it the task in its terminal.
2. It builds a worker with `lean-herdr dispatch --work implement --worktree <branch>`:
   `[routing]` in the config names the role for that work -- the builder,
   unless you route it elsewhere. worktrunk creates the worktree, and the agent
   starts in a pane of the run's workspace with the worktree as its directory
   (see [One workspace per run](#one-workspace-per-run)).
3. It writes the order into the event log (`lean-herdr dispatch order`) and
   waits with `--await`. The wait runs inside the script, not inside the
   model, so a long run costs the orchestrator one step. The worker takes its
   order and reports back with `lean-herdr report`; a question comes back as
   `input_required` and gets a `dispatch answer`.
4. On request a small model pre-reviews the diff (`--prereview`). It can send
   the builder into a second round before any reviewer is built -- it can
   reject, never approve.
5. The reviewer runs on the same branch (`--work review`). On `result` the orchestrator
   squashes and merges into the [work branch](#the-work-branch) with `wt merge --no-remove`, whose pre-merge gate runs
   the project's test and lint commands. Only then does `lean-herdr dispatch close
   --worktree <branch>` close the branch's panes, and only after that does `wt remove`
   take the worktree -- no pane ever loses its directory, and a merge that fails leaves
   the panes standing for you to look at. The
   commit message comes from `lean-herdr llm generate`. Pushing stays with you.
6. Once the branch is done, one or two sentences about it go into lean-ctx's
   project memory (`lean-herdr dispatch remember`).

Two rejections, an agent error or a failed gate end in an escalation to you,
not in a retry. lean-ctx gives both agent runtimes the same tool discipline;
the Herdr plugin shows each pane's context and starts the orchestrator with
one keystroke. Which runtime and model each role gets is set in
`.lean-ctx/lean-herdr/config.toml` or in the vault, see [Configuration](#configuration).

### Plan mode

A spec becomes a plan, and the plan runs task by task, serially, on one branch `plan/<slug>`:

1. You tell the orchestrator: "Plan spec `docs/specs/<…>.md` as `<slug>` and run it".
2. `plan`: the plan writer writes `docs/lean-md/plans/<slug>.lmd.md` from
   `.lean-ctx/lean-md/herdr-plan-template.lmd.md` and commits it, and `lean-herdr plan check <slug>`
   holds it to the rules and renders every phase as a brief does: a line lean-md cannot evaluate is
   `render_failed`, with its phase and line. A small model pre-reviews the plan against the spec.
3. `plan-review`: the plan reviewer rules on it.
4. Per task: `implement` on the work its `route` names, then `review` of exactly that task's
   change -- `wt step diff` from the head the task started on.
5. A review of the whole branch, then `lean-herdr plan land <slug>`: the merge into the run's target
   without a squash, since every task commit passed its own review, then the branch's panes, the
   worktree and the push, as far as you allow it. See [Landing a plan](#landing-a-plan).

`lean-herdr plan next <slug>` names each step from the order log, so the orchestrator counts
nothing. Two failed checks or two rejections in a row end in an escalation. Every worker
fetches its brief with `lean-herdr plan brief --task o-…`. What the plan shows in a code block stands
in the brief character by character; the text around it may use variables and `@call`.

A plan you wrote yourself, or in a planning session of your own, needs neither step 2 nor step 3.
Commit it on `plan/<slug>`, approve it, and tell the orchestrator "Run plan `<slug>`":

    lean-herdr plan adopt <slug> --spec docs/specs/<…>.md

The approval goes into the order log as a completed plan order, and `plan next` starts at task 1. It
is refused while the branch or the plan on it is missing (`no_branch`, `no_plan`), `plan check` finds
errors (`check_failed`, with the errors), neither the run's target nor the work branch carries the spec
(`no_spec`), the slug has other orders than approvals (`orders_exist`), the target already carries the
plan (`plan_merged`), there is no single target (`branch_conflict`, `no_target_branch`) or `--spec` names
a file outside the repository (`spec_outside`).
`git_failed` says nothing about any of them: git gave no answer in time or failed itself, and the answer
ends with git's own words. `plan check` and `plan next` answer the same instead of taking such a plan for a
missing or an unchanged one. When
the plan on the branch changes before task 1 is ordered, `plan next` escalates with `plan_changed`: put
the approved version back, or approve the new one with the same command; the newest approval counts.
A plan is adopted by you or by your planning session; an agent of lean-herdr gets `human_only`, and
its role prompt and permissions forbid the command besides. A Claude deny
rule covers the Bash tool. `lean-herdr guard` refuses the same command where a claude agent starts it
through Bash, Monitor or a lean-ctx tool that starts a shell. That is not every way: indirect forms can
pass, such as a shell fed through a pipe, an alias or a command inside another tool.
[Setting up a project](#setting-up-a-project) lists what the guard refuses.

An approval is two entries in the log. When `plan adopt` breaks off between them, the order stays open
and no worker will ever end it: `plan next <slug>` keeps answering `step: await` with `of: plan`. Cancel
the order with the `task_id` of that answer, then approve the plan again:

    lean-herdr dispatch cancel --task-id o-… --message "adopt broke off"
    lean-herdr plan adopt <slug> --spec docs/specs/<…>.md

### The work branch

Without a word from you everything starts from `main` and is merged into `main`. The vault's
`config.toml` names other branches, never the repository's, where a run could write it:

    [land.<repo>]                # <repo>: the directory name of the main checkout
    work = "dev"                 # where finished work is merged to
    main = "main"                # what a release goes to

Every run has one target: the branch it starts from and is merged into. It is `work`, unless the cards
its spec names carry a tag `#branch/<name>`; the name may contain slashes. `branch_tag` in
`[board.<repo>]` replaces `#branch`. A card with two such tags, or cards of one run with different
targets, are a `branch_conflict`; a branch that does not exist is `no_target_branch`; a spec that stands
neither on `work` nor on a branch a tag names is `no_spec`. No such run
starts, and lean-herdr never creates the target. No agent pushes `main`, nor the branch `main =` names.

The run's first order records the target, and it holds to the end. An order canceled before its
start is not that first order: its target does not count, so the next order starts the run anew and may
name another target, while a `plan/<slug>` branch already built keeps its starting point. A tag
you change later moves nothing: the board warns with `target_changed`. A run from before this record
counts as merged once `work` or `main` carries its plan. The spec is read from the target, then from
`work`; when the target lacks it, the first `plan brief` puts it into the worktree and the run commits it.

Every order names the branch, the target and the worktree to its worker. `dispatch`, `plan next`,
`overview` and `board list` answer the target, too. An order without a plan has the target `work`.

### Landing a plan

    lean-herdr plan land <slug> [--approve <commit>]

The orchestrator runs it once `plan next` answers `merge`. What it may do stands in the same table:

    [land.<repo>]
    merge = true
    push = true                  # needs merge = true
    protect = ["deploy/**"]      # beside the built-in protected paths

No agent pushes `main`, even where `work` is `main`, too: with `push = true` its landing then stops before
the merge with `needs_release`, with `push = false` it merges as usual. When you allow the push only after
such a merge, the agent's next call stops before the push with the same code; run `plan land` yourself.

Without the table, or without `merge = true`, the answer is `land_off` and the plan waits for your merge.

All conditions are checked before the merge, and `problems` names every one that fails. `<target>` is
the run's:

| Code when it fails | Condition |
|---|---|
| `needs_release` | the target is not `main`, unless `work` is `main`, too, and no agent would push it |
| `not_ready` | `plan next` answers `merge` |
| `unreviewed_commits` | the review of the whole branch began and ended on exactly this commit; a rebase onto a newer target counts as the same while every commit's change, its surrounding lines included, stays the same |
| `no_worktree`, `dirty_worktree` | the branch is checked out, without changes and without new files git does not ignore |
| `scan_findings` | [`lean-herdr scan`](#keys-and-private-words) finds nothing in the run's commits |
| `protected_paths` | no commit changes a check, a right or a role prompt, and none exempts a line from the scan |
| `hook_missing` | git's `pre-push` hook runs `lean-herdr scan --push` (with `push` alone) |
| `remote_ahead` | the target contains `origin/<target>` after a fetch (with `push` alone) |
| `unchecked_commits` | every commit of the target that `origin/<target>` lacks came through `plan land`, or changes only `docs/**` and `*.md` outside the protected paths and did not reach the target while a landing was running; without an `origin/<target>` the distance to `origin/<main>` counts (with `push` alone) |
| `check_broken` | a check ran to its end |

Protected are `.config/wt.toml`, `.pre-commit-config.yaml`, `pyproject.toml`, `.claude/**`,
`.opencode/**`, `opencode.jsonc`, `.lean-ctx/**`, `.github/**`, `lean_herdr/templates/**`, the code of
`plan land` and `release`, the scan and the guard, and `protect`.

`--approve <commit>` is yours alone: an agent that passes it gets `human_only`, and nothing happens. It
lifts `protected_paths` and `unchecked_commits`, for the branch standing on exactly this commit and for
what lay on the target at that moment, and goes on with the landing. The order log keeps it.

Then it merges with `wt merge`, whose gates run as always, closes the panes, removes the worktree,
scans every commit origin lacks once more and pushes the target. Only what was checked lands: a branch
that moved since the checks stops the merge (`branch_moved`). What reaches the target while a landing
is running, one that fails included, holds every push (`unchecked_commits`), a document too, until you
approve it or origin has it. When `plan land` itself was killed before the merge or behind its push,
that lasts until its next call: nobody knows when it ended. What you commit after a landing is an
ordinary commit. A `wt merge` can outlive the `plan land` that started it: as long as it runs, every
other landing and release answers `land_running`. `merged`
stands in every answer about a run, an error included: `true` once the target has the run, `null` when
git cannot tell, or when no order names the target and the branch it is taken for lacks the run.
Only a call that breaks off before it knows the run goes without it: a slug or a flag
it does not take, no repository, an order log it cannot read. When a step fails after the merge, the
answer says which of `merged`, `closed`, `removed` and `pushed` are done. The same command goes on at
the first open step and never merges twice; until then `plan next` answers `land`. The merge may
reinstall lean-herdr itself, so the command works from a copy of its own package.

`removed` means the worktree; the answer names the branch apart, as `branch`, with `branch_removed`.
`plan land` deletes no branch itself. `wt remove` deletes one only once the repository's default branch
has its changes, so after a landing on `dev` the branch `plan/<slug>` stays until you delete it:
`git branch -d plan/<slug>` in a checkout of `dev`, which takes only a fully merged branch.

### Releasing to main

    lean-herdr release <branch> --title "…" [--approve <commit>]

With a `work` branch of its own, `main` takes finished features and urgent fixes alone, each as one
commit. `<branch>` is `work`, the branch of a feature, or `plan/<slug>` of a run whose target is `main`.
What lies on `work` is released together, so a feature of several runs gets a branch and a tag of its own.

Without `--approve` the command changes no branch. It fetches, runs the checks before a merge, and
answers with the commit, the `runs` and `cards` it contains, the commits `without_run` and every
obstacle in `problems`:

| Code | Obstacle |
|---|---|
| `behind_main` | the branch lacks commits of `main` |
| `main_differs` | `main` and `origin/main` differ |
| `nothing_new` | the branch has the content of `main` |
| `scan_findings` | the scan finds something in the new commits, the title or the author |
| `no_worktree`, `dirty_worktree` | the branch is checked out nowhere, or not clean |
| `checks_failed`, `branch_moved` | `wt hook pre-merge` fails, or the branch changed meanwhile |
| `other_target` | the run goes to another branch |
| `check_broken` | a check did not run to its end |

The branch of a run also needs what [`plan land`](#landing-a-plan) needs: `not_ready`,
`unreviewed_commits` and `protected_paths`.

`--approve <commit>` releases exactly this commit, after the same checks; it lifts `protected_paths`
alone. It is yours, for each release anew: an agent gets `human_only`, and no setting allows it for good.
`main` gets one commit with the content of the branch and the old `main` as its only parent, and only
while `main` stands where the checks saw it. Then the command pushes `main`, never with `--force`, and
merges it back into `work` and into the feature's branch. A conflict there is a `merge_back_conflict`
that names the files: that branch stays as it was, and you merge it. The same call goes on at the first
open step. A release that was killed before `main` moved is over: the next call, with `--approve` or
without, ends its order as failed and names it in `broken_off`, whatever else goes wrong in that call.

It pushes neither `work` nor the feature's branch, and it leaves the panes and the worktree of a run.
Its answer names the two commands that end them in `cleanup`.

### Dialogs in worker panes

A worker waits for nobody at the keyboard. Claude Code asks whether to trust a folder the
first time it starts in a repository, and every worktree inherits the answer given for the
repository root -- so `lean-herdr workspace init --trust-claude` gives that answer once, up
front (see [Setting up a project](#setting-up-a-project)).

Any other dialog -- a permission, a login -- is reported, never answered. At the start
`dispatch` answers `{"ok": false, "error": "agent_blocked", "pane": …, "dialog": "<screen text>"}`,
and the same when a worker it would reuse waits in a dialog, instead of sending `/clear`;
while it waits, `dispatch --await` answers `agent_blocked` in the round the dialog appears in,
instead of `no_reply` after the timeout. The orchestrator escalates it with the dialog's text
and sends no key into a worker's pane: of `herdr` an opencode orchestrator may run
`worktree list` and `workspace report-metadata`, and nothing else; a claude
orchestrator is denied `herdr agent` and `herdr pane`. Those rules cover its Bash tool;
for a command through ctx_shell only the role prompt holds.

`workspace up` does the same for the orchestrator's own pane: when a dialog waits there as it
starts, `up` answers `{"ok": false, "error": "agent_blocked", "dialog": "<screen text>", "workspace": …, "pane": …}`
instead of reading it as a hang.

### One workspace per run

Every agent of a run shares one Herdr workspace, in three columns:

    +------------+----------+------------------------+
    |            | agent    | reviewer               |
    |   orch     +----------+                        |
    |            | agent    +------------------------+
    |            |          | reviewer               |
    +------------+----------+------------------------+
        ~30 %       ~20 %            ~50 %

`lean-herdr workspace up` -- and the keystroke -- builds this skeleton before the orchestrator
starts, in a workspace with exactly one pane: `orch` left, a placeholder `lean-herdr: agents` in
the middle and `lean-herdr: reviewers` on the right. The right column takes every role behind a
work whose name has `review` as a dash-separated part (`review`, `plan-review`, `review-final`);
every other role goes in the middle. The first agent of a column takes its placeholder's place,
every further one splits the column's tallest pane in half; when the last one goes, a placeholder
holds the column open again. A worker with `--worktree` runs in this workspace with the worktree
as its directory -- `dispatch` opens no workspace per branch any more.

`dispatch` finds the run's workspace in this order: the one `orch` runs in, else the one of the
repository, else a new one with the skeleton and an empty slot `lean-herdr: orch` that a later
`workspace up` fills.

Panes closed by hand come back in three cases. When only the pane of `orch` is left in its tab,
`dispatch` opens the middle and the right column again and places the worker as usual. When one of
these two columns is gone, `dispatch` opens it again, provided that `orch` stands alone on the left
and the other column tells which one it is: by a placeholder's label, or by the names of its agents.
Running agents keep their panes; when the right column was gone, they trade places with new, empty
ones. The pane you type into keeps the focus; when it cannot be given back, `layout_note` in the
answer says so. When a step of the rebuild fails, the worker is placed all the same and the answer says
`"layout": "degraded"`. When the pane
of `orch` is gone, `workspace up` -- and the keystroke -- opens the left column again and starts
`orch` there, provided that the tab has exactly two columns, the left one is a single pane, and any
pane of the tab carries a placeholder's label or runs a named agent. The left pane keeps its label,
its content and its agent and moves to the middle.

Any other layout is not repaired: `dispatch` splits the largest pane that is not `orch`'s,
`workspace up` the first pane, and both answer `"layout": "degraded"`. So does `workspace up` when
herdr refuses to swap the two panes; `orch` then runs to the right of the other one. `direction` and
`ratio` in the config have no effect any more; `focus` still does.

Worker panes stay until the teardown and take the next order after `/clear`.
`lean-herdr dispatch close --worktree <branch>` closes the panes of that branch's agents, and an
opencode server dies with its pane; while one of them holds an open order it closes nothing and
answers `open_orders` -- `lean-herdr dispatch cancel` ends such an order; when herdr gives no
answer to `agent list` it closes nothing either and answers `no_herdr_server`. A worker whose pane
is gone -- closed by hand, crashed -- ends `dispatch --await` with `agent_gone` once it is missing
from two rounds of `herdr agent list` in a row, with `detail` when its session left an error; the
orchestrator escalates it and builds nothing anew.

### A server in each opencode pane

opencode 2's TUI (measured on opencode 2.1.3) is a client only: it takes neither `--model` nor `--agent`, and without
`--server` it attaches to one background service shared by the whole user. So every opencode
pane lean-herdr starts -- a worker through `dispatch`, the orchestrator through `workspace up`
or the keystroke -- runs a server of its own: `opencode serve --hostname 127.0.0.1 --port <n>`
as a background job of the pane's shell, with a random password per pane in
`<lean-ctx data dir>/lean-herdr/opencode/<agent>.secret` (the file 0600, the directory 0700)
and a free port per server. The password reaches the shell through one typed line,
`export OPENCODE_SERVER_PASSWORD="$(cat …)"`, never through `argv`, an environment variable of
the workspace or the scrollback.

lean-herdr then asks the server (`GET /api/info`), creates the first session over the API with
the role's agent, its `model` and the pane's directory, writes the session id to
`<agent>.session`, and only then starts the TUI on it:
`opencode --server http://127.0.0.1:<n> --session <id>`. A server that stays silent, or makes no
session, gets one more try on a new port; a second failure answers
`{"ok": false, "error": "opencode_no_server"}` or `"opencode_no_session"`. The keystroke tries
once and shows the error as a notification.

After that the worker lives on as before: `/clear` between two orders, the bell of
`dispatch --await` and the plugin's digest injection are typed into the pane. While an order
runs, `dispatch --await` reads its session id from the pane's server (`/api/session/active`)
into `<agent>.session`; after the timeout it looks for the order's error there, else in
opencode's own `opencode.db`. A worker waiting in a dialog gets none of it.

### Rights under opencode

Every opencode role in `opencode.jsonc` starts with `{"action": "*", "resource": "*", "effect": "deny"}`
and grants behind it; the last matching rule wins, and a role's rules stand behind the global ones. So
no `ask` reaches a worker pane -- not even a global `read: ask` of your own -- and a tool no rule grants
fails as a tool error, never as a dialog nobody answers. `external_directory` is denied for every role,
last. The policy plugin, `.opencode/plugins/lean-ctx-policy/index.js`, is the second net: it runs the
same Python hooks as Claude Code before every tool, and turns any `ask` that still arrives into a
`deny`. Without the plugin no dialog appears either; only the fine-grained policy and the observation
for lean-ctx are missing.

### Upgrading to opencode 2.1.3

Reinstall lean-herdr ([INSTALL.md](INSTALL.md#updating)), then in every project:

    lean-herdr workspace init --update

It rewrites `opencode.jsonc` in the v2 format and replaces opencode 1's single-file policy plugin by
`.opencode/plugins/lean-ctx-policy/index.js`; a copy you edited is reported and left alone. Once per machine:

    herdr integration install opencode
    herdr integration install claude
    wt config plugins opencode install

`lean-herdr workspace check` names an opencode older than 2.1.3, an outdated herdr integration and an
`opencode.jsonc` still in the v1 format.

## The work-order path

Orders live in an append-only, hash-chained event log under
`<lean-ctx data dir>/lean-herdr/<repo>/orders/`. Every process writes; no
registration, no MCP identity, no cleanup. The orchestrator drives it with

    lean-herdr dispatch order    --to <agent> [--step implement|review] [--after o-…] --message "…"
    lean-herdr dispatch order    --to <agent> --plan <slug> --step plan|plan-review|implement|review \
                                     [--plan-task N|branch] [--spec <path>] [--after o-…] --message "…"
    lean-herdr dispatch answer   --task-id o-… --message "…"
    lean-herdr dispatch add      --task-id o-… --message "…"
    lean-herdr dispatch cancel   --task-id o-… --message "…"
    lean-herdr dispatch remember --key lean-herdr/<branch> --message "…"

and the worker answers with

    lean-herdr report next | show | start | done | fail | ask

`dispatch add` hands something in for an order that is created, at work or waiting for an answer.
The addendum clarifies or supplements the order; it changes no state and answers no question. Before
the start the worker finds it with the order, in `report next` and in the brief. Afterwards every
answer of `report` carries the `addenda` the worker has not got yet, and `report done` ends nothing
while there is one: it answers `addenda_open` with the text, and the next `report done` goes through.
`dispatch add` also rings the worker of a begun order; `woken: false` with a `wake_note` means
nobody was rung, and the addendum counts all the same. In a plan the next round and the review
of the same work get the addenda of all rounds in their brief. Outside a plan there is no brief: an
order shows its own addenda and those of the order it follows (`--after`). The pre-review knows
those of all rounds either way. Only the orchestrator and you add to an order.

`report start` and `report done` stamp the worktree's `head` and `changes` (read from
`wt list --format=json`) into the event; a failing `wt` leaves `wt_error` instead, and the
report still succeeds. A plan run reads them:

    lean-herdr plan check <slug>          # the committed plan against the rules
    lean-herdr plan next <slug>           # the next step, one JSON line
    lean-herdr plan show <slug>           # every task with its state, rounds and orders
    lean-herdr plan adopt <slug> --spec <path>   # yours alone: approve a finished plan
    lean-herdr plan land <slug>           # merge, close, remove, push; --approve is yours alone
    lean-herdr release <branch> --title … # what a release to main would bring; --approve is yours alone
    lean-herdr plan brief --task o-…      # plain text: what a worker works from

The state of every order at once, a damaged one beside the others, is one JSON line. It writes
nothing:

    lean-herdr overview [--run <slug> | --task o-…]

`--run` shows the orders of one plan run, `--task` one order; without a hit the answer is the error
`run_not_found` or `task_not_found` with the value. Nobody can tell the run of a damaged order: with
`--run`, `damaged` names those.

Nothing removes an order. A non-terminal one left lying is the evidence
that a run broke off; `cancel` closes it. In a plan an order canceled before its worker started it
counts neither as a round nor as a reason to stop, and neither the run's spec nor its target comes
from it; one canceled later ends in an escalation.

An order outside a plan may carry `--step implement` or `--step review`: the log then names what
the worker does, and no plan counts it. `--plan-task` and `--spec` need `--plan`.

Every answer of a wait call carries `bound`: `true` when the opencode worker's session was bound
to its agent for the provider choice, `false` when that was tried and failed, `null` when there
was nothing to bind -- a claude worker, or no session file. A second wait on an order its worker
already started rings nobody, unless the newest event is the orchestrator's `dispatch answer`: the
bell would queue a second turn behind the running one.

A wait call ends itself. Without `--timeout-ms` two limits hold, and the one reached first answers
`no_reply` with a `reason`:

| `reason` | Limit | `[await]` in `config.toml` | Default |
|---|---|---|---|
| `silent` | minutes without a new event in the order, counted from the start of the call | `note_max_age_min` | 12 |
| `max_wait` | minutes the call lasts at most, 1 to 55 | `max_wait_min` | 55 |

Every new event starts the silence anew, a progress note (`lean-herdr report note`) included. One such
call in the background covers an order under Claude Code. With `--timeout-ms` the call lasts at most
that long, neither limit applies and the answer carries no `reason`: split a long wait into pieces
this way when the shell tool caps its timeout, as the orchestrator does under opencode.

`no_reply` tells how far the worker got: `last_note_age_min`, the text of that note as `last_note`
(one line, at most 300 characters) and what herdr says of its agent as `agent_status`; each is
`null` when there is nothing to say. When the note names something the worker waits for and its
agent works or is ready, the orchestrator waits again, at most three times in a row; otherwise it
escalates and names `reason`, `last_note_age_min`, `last_note` and `agent_status`, a missing one
as missing.

A task's commit message reaches the commit through `.lean-ctx/lean-herdr/.tmp-commit-hint`: the
builder writes it right before `wt step commit`, and `lean-herdr llm generate` takes it as the
subject line, writes only the body and deletes the file. Without an answer from the model the
hint alone is the message. A hint older than ten minutes is deleted unread -- it belongs to a
commit that never reached the generator.

The wait call for a builder takes `--prereview`. A small model then reads the
branch diff -- `wt step diff`: committed, staged, unstaged and untracked
against the merge base, exactly what `wt merge` would take -- and answers in
the same JSON line, beside `verdict`:

    {"ok": true, "state": "completed", "prereview": "reject",
     "prereview_note": "new logic in parse_row() with no test beside it"}

Only `reject` changes anything. `pass` and `skipped` are the same to the
orchestrator: the strong reviewer runs either way. Every failure of the
pre-review itself -- no `claude`, no key, timeout, an unresolvable worktree -- is
`skipped` with a reason, never a rejection.

An order of a plan gives the judge a sharper picture: a `plan` order is judged against the
spec and the plan rules; an `implement` order of a task against that
task's rendered phase, on the diff since the task's own `report start` head. By hand:
`lean-herdr llm prereview --base <sha>`, and `--plan` for the plan prompt.

Neither `--timeout-ms` nor `max_wait_min` covers the pre-review. The judgement
runs only where the wait ended in `completed` -- a run that hits its limit never
reaches it -- and it then carries timeouts of its own: 30 seconds for
`wt step diff`, 60 for the judgement. So a `completed` answer can take up to 90
seconds longer than the limit alone suggests, and a timed-out one exactly as
long as before. That is why `max_wait_min` stops at 55: `ctx_shell` ends a
background command after 60 minutes.

The judge may run on a model of its own. The two jobs are not the same one:
the commit generator formats a diffstat and is happy with the smallest model
there is, the judge reads code.

    # .lean-ctx/lean-herdr/config.toml -- the durable place
    [llm]
    provider = "claude"                 # both; or "openrouter"
    model = "haiku"                     # both
    prereview_model = ""                # the judge only; empty: share `model`
    prereview_effort = "low"            # the judge thinks harder than the formatter

    # or ad hoc, for one pane, without touching a file every repo reads
    export LEAN_HERDR_PREREVIEW_MODEL=<something stronger>

Precedence for the judge's model: `--model` on the CLI, then
`$LEAN_HERDR_PREREVIEW_MODEL`, then `[llm].prereview_model`, then
`$LEAN_HERDR_LLM_MODEL`, then `[llm].model`, then the same key in
`models.auto.toml` beside the config, then the built-in default: `haiku` with
`provider = "claude"`, where a name with a slash and `models.auto.toml` do not count.
For its effort: `--effort`, then `[llm].prereview_effort`, then the built-in
`low` — three levels, and no environment one for either mode's effort. It
deliberately does NOT fall back to `[llm].effort`: that one is the commit
generator's `minimal`, and inheriting it would make the judge as thoughtless
as the formatter. Raising only the shared `model` to raise the judge would
raise the commit generator's bill on every single commit.

The same judgement by hand, without creating an order:

    lean-herdr llm prereview -C <worktree> --order "<what it was supposed to do>"

Without `--base` it judges what the worktree changes against the target of its run, or against the
`work` branch of `[land.<repo>]` outside a run.

Exit 1 on a rejection, and on nothing else -- 0 on `pass` and on `skipped`,
including the `skipped` a failure of its own machinery produces. Leave
`--order` out and it declines to judge at all: an empty order would invite a
rejection on a branch nobody described.

## The board in the vault

On a machine that names a vault (see [Configuration](#configuration)) the tasks of a todo note are
the cards of a kanban board, and lean-herdr moves them along with the plan runs. A card is a task on
the top level of the note with an id. The vault's `config.toml` names the notes, one table per
repository, by the name of its directory:

    # <vault>/.lean-ctx/lean-herdr/config.toml
    [board.<repo>]
    todo = "Project/Todo.md"            # the board
    archive = "Project/Archive.md"      # where `board archive` puts what is done
    solo = "Project/Single orders.md"   # written whole by lean-herdr
    solo_archive = "Project/Archive/Single orders.md"   # optional; the finished ones of them
    tag = "#lh/<name>"                  # optional; without it `#lh`
    branch_tag = "#branch"              # optional; see The work branch
    type_tag = "#typ"                   # optional; `#typ/bug` on a card is its type
    types = ["bug", "feature", "deps", "docs", "chore", "research"]    # optional
    area_tag = "#teil"                  # optional; `#teil/<name>` is an area

The first three paths are required, and all of them lie in the vault. `solo_archive` is a note of its
own, none of another board either; without the key everything stands in `solo`. `tag` is `#lh` or exactly one level
below it, `#lh/<name>`: letters, digits, `-` and `_`, and not digits alone. The optional keys stand here
with their defaults. `types` are the types a card may have, and their order ranks the cards. No two of the
four tags may be the same or lie one below the other. Create the archive note before you
enter the table; it may be empty. While it is missing, every pass warns (`ids_unreadable`) and `board
add` refuses. A repository without a table has
no board, and that is no error. A run names its tasks in the frontmatter of its spec:
`tasks: [b-12, e-5]`. When it names none, or one the todo does not have, the answers about
that run say so (`no_tasks`, `unknown_task`): a write to one of its orders, `plan next` and `dispatch
close`. The tasks `board take` recorded for a run belong to it as well. A run that cannot be read is `run_unknown`: its cards keep their column and the lines below
them until it can be read, and `board show` and `board move` refuse such a task. That includes every
run a pass did not get to: it waits at most four seconds for git and lean-md, all runs together. An
order whose log is damaged is left out, and every pass says so (`order_damaged`).

The id field counts only at the end of the task's line, among its fields: nothing but other fields,
tags and a block link may follow it. A task line that names an id with other text behind it is no card
(`id_not_at_end`, with the line number), and neither is a line with two id fields (`ambiguous_id`).
The answers of a pass warn of both, and `board show` and `board move` refuse such a task. An id in
backticks or double quotes is only quoted and counts for neither; single quotes do not quote.

A card may name one type (`#typ/bug`), any number of areas (`#teil/<name>`) and a priority, the field
`[priority:: …]` of the Tasks plugin: `highest`, `high`, `medium`, `low` or `lowest`. Without the field it
is `normal`, between `medium` and `low`. All of them stand on the task's own line, and a code span only
quotes. Upper and lower case make no difference in these tags, as in Obsidian: `#Typ/Bug` is the type
`bug`, and `areas` stand in lower case in every answer. In a branch tag that goes for the part before the
name alone: git tells `Feat/x` from `feat/x`. A card without a type is fine. `board list` warns of a type that is not in `types`
(`unknown_type`), of another priority (`unknown_priority`) and of more than one (`ambiguous_type`,
`ambiguous_priority`); such a card counts as one without a type, or as `normal`. Areas are only read.
lean-herdr changes none of this on a card that is there, and the titles in its answers leave these tags
out, the branch tag too.

| Column | Mark | Asks for | Moved by |
|---|---|---|---|
| `open` | `[ ]` | nothing | you |
| `ready` | `[>]` | a done-when line below the task | you alone: it releases the task |
| `working` | `[/]` | nothing | lean-herdr, or you without a run |
| `prepush` | `[p]` | `plan next` answers `merge` | lean-herdr |
| `acceptance` | `[a]` | the run's target carries the plan, `origin/main` does not | lean-herdr |
| `done` | `[x]` | `origin/main` carries the plan; without a run nothing | lean-herdr, or you without a run |
| `dropped` | `[-]` | a line with the reason below the task | you |

`ready` is your release. It does not ask for the dependencies, so you can release a whole chain at once;
what a task still waits for stands behind its title. `board move <id> ready` is yours as well: an agent
gets `human_only`.

`lean_herdr/templates/notes/de.toml` holds the German words of all this: the titles of the columns,
which `board move` takes as well (`[columns]`), and how the done-when line and the line with the
reason start (`[todo]`).

A task with the line `[todo].by_hand` below it, as an item of its list, stays in `acceptance` after the
push, until you move it to `done`.

`origin/main` is read as this machine knows it, without the network. `main` is here the
branch `[land.<repo>]` names. Your push is the acceptance: the next pass moves the card to `done` and dates it. In a repository without an `origin/main` you move it
yourself.

A pass runs after each write into the order log, with `plan next`, `dispatch close` and `workspace
up`, and when a wait ends with `agent_gone`. A card you moved stays if its column asks for nothing
more. Otherwise it comes back, and a line below it says what is missing. The line goes once nothing is
missing any more. Behind the title of a task that
waits for others stands which ones, each with its column, and how many of all are done (`[waits]` in
`de.toml`): the first five in the order of `dependsOn`, the rest as a number. The pass keeps it current and takes it away with
the last open one; a task on `done` or `dropped` has none, and one with a doubled id keeps its line as it
is. A task in the todo of another project counts as well, with its column there; what moves there shows
here with this project's next pass. Archives are not asked whether a task is done. No answer shows it as part of a title, and your own text in parentheses stays. Below a task lean-herdr keeps
at most four lines of its own: the run, a question, a trouble and that reason. Every other line is
yours, and so are tasks without an id, subtasks and `ent-` tasks. It also sets the board's
`tag`, on `ent-` tasks too. A tag `#lh` or one below `#lh/` that stands there already is replaced in its
place, and several of them become one; every other tag is yours, and so is what a code span quotes. A
pass never writes the archive note, `board archive` alone does.

    lean-herdr board sync                               # one pass by hand
    lean-herdr board list [--column <column>] [--section "<heading>"] [--type <type>]
                          [--priority <priority>] [--ranked]
    lean-herdr board list --archive                     # the finished tasks as well
    lean-herdr board next                               # the released task a run takes next
    lean-herdr board take <id> [--with <id>…]           # begin a run with it
    lean-herdr board show <id>                          # column, run and history
    lean-herdr board move <id> <column> --reason "…"    # refused when something is missing
    lean-herdr board add --section "<heading>" --title "…" --done-when "…" [--prefix <letters>]
                         [--type <type>] [--priority <priority>]
    lean-herdr board archive [--dry-run]                # what is done goes into the archive note

`board archive` moves every task on `done`, with everything indented below it, out of the todo into the
archive note: under the heading of the same name, which it adds at the end if there is none, and
character for character. No other line of the two notes changes, in either of them. Dropped tasks, tasks without an id
and `ent-` tasks stay. `archived` names the tasks that went and their headings, `kept` those on `done` that
stay, each with its `reason`: `decision` (an `ent-` task), `duplicate_id`, `open_subtask` (a task below it
is not done), `other_text` (the archive has this id with another text: compare the two, and delete
one). It writes the archive first and the todo second. Killed in between, the next call takes out of the
todo what the archive already has; until then a pass leaves these tasks as they are and warns of
`duplicate_id`. While a note of the vault cannot be read (`ids_unreadable`), nothing moves. No answer
holds a text of a note. `--dry-run` answers the same and writes nothing. A dependency on an archived task
stays settled. The orchestrator calls it once before the first order of a new run, and goes on whatever it
answers.

`board list` changes nothing. `counts` has the number of tasks per column, `tasks` one entry per task in
the order of the todo: its heading (`section`), its run, the dependencies that are not done (`waits_for`),
the same with everything those wait for (`waits_for_all`), and every task that waits for this one
(`blocks_all`). The first two name tasks of other projects too, but not what those wait for. A run that cannot be read is `run_unknown: true` in place of `run`. `type`, `priority` and
`areas` are the card's own; `priority_effective` is the highest priority among it and all open tasks in
`blocks_all`, so what holds up an urgent task is urgent, too. `--column`, `--section`, `--type` and
`--priority` (the task's own) choose the entries and go together; counts, chains and ranks stay those of
the whole todo. `--ranked` puts first what comes next: by `priority_effective`, then by the order of
`types`, a task without a type last, then by how many open tasks stand in `blocks_all`, then by the order
of the todo. `--archive` adds `archived`, the id, title and date of the tasks in the archive note, and
goes with no other option.
Beside the warnings of a pass it tells of tasks that wait for each other (`dependency_cycle`, one shortest
cycle per group) and of a dependency on an id no note of the vault has (`unknown_dependency`). Such a
dependency is open: it stands in `waits_for`. While an archive cannot be
read it counts as done, because it may stand there. While the todo of another project cannot be read,
a dependency the own todo lacks counts as open, because it may stand open there, unless the project's own
archive has its id.

`board next` changes nothing either. It goes through the tasks on `ready` in the order of `--ranked`, and
`next` is the first one that can start: with its `text` as it stands below it, its `target`, and its
`spec` if there is one. That is the one note under `docs/specs/` that names the task in its `tasks` and has
the `status` of `[spec].approved` in `de.toml`, on the `work` branch or on one a released task names. All tasks of a spec run
together, however many: those `with` the first one. Without a spec `companions` are the tasks that may go
along, two at most: on `ready`, with the same target, no spec of their own, and next to the first one in the
chain or in one of its areas (`why`). `needs` names the other one a companion waits for.

To start, a dependency is solved once it is merged into the task's own target, so on `acceptance`. One with the
line `[todo].by_hand` counts on `done` alone. The words behind the title and `waits_for` in `board list` stay
until `done` all the same. `skipped` are the tasks on `ready` that cannot start, each with its `reason`:

| Reason | Meaning |
|---|---|
| `waits_for` | what it waits for is released or under way |
| `not_released` | something in the chain before it is open, dropped or nowhere to be found |
| `dependency_cycle` | the tasks wait for each other |
| `not_ready`, `unknown_task` | another task of its spec is not on `ready`, or in no note |
| `spec_unclear` | several approved specs name it |
| `branch_conflict`, `no_target_branch` | two targets in one run, or one that does not exist |
| `no_done_when`, `decision`, `duplicate_id` | the card itself cannot run |
| `run_open`, `run_unknown` | it has a run that is not merged, or one that cannot be read |

`running` are the runs that are not merged yet; `taken` says whether `board take` began them. Such a run goes
on first: until it is merged `next` is null, and `held` says why. It holds nothing up while it has a question or
a trouble, nor once you have moved all its cards back to `open` or to `dropped`.

`board take` begins a run with a released task and the companions you name; the tasks of its spec come
along by themselves. It judges by the rules of `board next` once more, under the lock of the vault, and
refuses with the same reasons, or with `too_many`, `not_a_companion`, `has_spec` and `not_in_spec` for a companion.
An agent gets `no_spec: <id>` for a task no approved spec names, and nothing is written; you may take it.
It takes any task that can start, not only the first one. What it writes is one order in the log, step `take`,
with the cards, their text as it stands, the `target` and the `slug` of the run: the id of the first task,
with `-2` behind it when a run had that name before. What you change in the todo afterwards does not reach
this run, and no second call gets one of its tasks. No worker starts: the run begins with its first order,
`dispatch order --plan <slug>`, and once a worker has begun that one, the next order ends the `take` order.
After `plan adopt` the approval counts as begun, so the first `implement` order ends it.
Until then `dispatch cancel` with the `task_id` of the answer gives the tasks back. They stand on `working` by
then, so move them yourself.

An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
next number that is free everywhere. A section without tasks, or with mixed letters, needs `--prefix`.
`--type` and `--priority` go onto the new card's line; an unknown value makes no card. `board add` also
refuses while one of those notes cannot be read (`ids_unreadable`). A pass warns of an id that is used
twice (`duplicate_id`) and says so below the task. Until you give one of the two another id, nobody moves
that task; lean-herdr never changes an id itself.

Orders without a plan stand in the note `solo`, all open ones and the last 20 finished. A failed one
stands in `dropped` like a canceled one, with the reason below it. That note comes whole from the log,
so a change by hand is overwritten.

With `solo_archive` the note `solo` shows the open and the failed orders alone, and all of these. Every
completed and every canceled order of the log stands in the other note then, the newest first. lean-herdr
writes that one whole, too, and creates it and its folders inside the vault. A note that does not begin with
lean-herdr's own first line is somebody else's and stays as it is: the pass warns (`solo_failed:
not_our_note`), and `solo` goes on showing what it shows without the key.

The board never holds up an order: whatever goes wrong becomes an entry in `warnings`, and the answer
stays what it was. A question and a failure also show a notice in Obsidian, if it answers within two
seconds. What the board remembers, `board.json` and `board-history.jsonl`, lies beside the order log
under `lean-herdr/<repo>/` in lean-ctx's data directory.

In Obsidian the plugin "Tasks Kanban" shows the board, on top of the Tasks plugin. Add `>`, `p` and
`a` as custom statuses there, and filter the board on the two notes and on the tag.
`tag includes #lh/<name>` shows one project, `tag includes #lh` every project of the vault, whatever
tag each one has: for a board of all of them, filter on the notes of all of them. The filter may
also match longer tags that begin the same, so a project name should not be the beginning of another
one's.

## Keeping the model current

With `[llm] provider = "openrouter"`, `[llm].model` can be kept current from OpenRouter's
catalogue: the cheapest model that can reason and clears the floors you set. With `claude`, the
default, `workspace up` fetches nothing here and `models.auto.toml` does not count.

    lean-herdr models list     # what would qualify, cheapest first
    lean-herdr models check    # the winner, and what runs today
    lean-herdr models apply    # write it

`apply` writes `.lean-ctx/lean-herdr/models.auto.toml`, which loses to
`[llm]` in `config.toml`: an explicit `model` there survives every check,
and `apply` rewrites a broken overlay. The file is machine-local, and so are
the temp files its writer and the template lock's writer leave after a hard
kill -- add both lines to `.gitignore`:

    .lean-ctx/lean-herdr/models.auto.toml
    .lean-ctx/lean-herdr/.tmp-*

With `[models].auto = true`, `lean-herdr workspace up` does the same by
itself, at most once every `max_age_h`, after the orchestrator is already
running and never blocking it. Without that key -- the default -- `up`
fetches nothing and writes nothing. A candidate must support both efforts
the two jobs resolve to, and a model with no
`benchmarks.artificial_analysis` block does not clear an index floor:
missing evidence is not a pass.

## Choosing the provider

Which OpenRouter provider serves a model is lean-herdr's call, not OpenRouter's -- for every
opencode role with an `openrouter/` model and, with `[llm] provider = "openrouter"`, for both
`[llm]` models. A project with neither asks OpenRouter nothing. lean-herdr fetches the model's
endpoints, prices the consumer's own recent requests at each of them -- a role's last
`mix_sessions` sessions in opencode.db, a default request where there are none -- and ranks:

1. filters: the consumer's must-have parameter (`tools` for a role, `reasoning` for `[llm]`)
   and a quantization out of `quantizations`;
2. thresholds, each off at 0: `min_uptime` (over 30 minutes and over a day),
   `min_throughput_p50`, `max_latency_p50_s` -- a threshold with nothing measured to compare
   is not met;
3. health: an endpoint under 95 % uptime -- the worse of the two windows -- is `degraded` and
   leaves the order while a healthier one is left; with none left, every endpoint stays.
   OpenRouter's `status` is no health measure here, only a tie-break;
4. the blended price of those requests in dollars per million tokens, with every price
   override that holds for a request (`min_prompt_tokens`, UTC hours and weekdays). Cache
   prices count, and they differ between providers more than prompt prices do;
5. the score: that price over the endpoint's tok/s to the power of the consumer's
   `speed_weight`. An endpoint without a throughput counts as the slowest one measured; with
   none measured, the price decides alone.

The best score leads `provider.order` (an equal score goes by OpenRouter's `status`, then by
tag), the rest follow, and `allow_fallbacks` stays on -- OpenRouter may still fall back to a
degraded endpoint. `speed_weight` is a table per consumer: a role's name, `llm` for both `[llm]`
models, `default` for every other role. Built in:

    [providers]
    speed_weight = { orchestrator = 1.0, default = 0.5, llm = 0.0 }

A key you set replaces that one value -- `speed_weight = { reviewer = 1.0 }` changes the
reviewer alone -- so `default` and `llm` are no names for a role of your own. Every step of the
orchestrator holds up the whole run; a worker's speed counts, and so does its price; a commit
message is short, and the price decides. At weight 0 the ranking is the price alone.

The leader changes when it fails a filter, a threshold or the health check; else, at weight
0, when a cheaper endpoint is at most `switch_tolerance` slower in tok/s and in latency, and
above 0 when an endpoint scores at least `switch_tolerance` better -- latency does not count
there, tok/s are in the score already. The places behind it and what `[providers]` adds to the
order are rewritten whenever they change. It is kept per role and model -- every
`builder` on that model shares it, whatever its branch or plan -- in `lean-herdr.db` under
lean-ctx's data directory, and written to `opencode/<role>.json` beside it, which the pane
gets as `OPENCODE_CONFIG`.

    lean-herdr providers list    # the ranking of every consumer of this project
    lean-herdr providers check   # would it switch, and which running pane still has the old order
    lean-herdr providers apply   # fetch and write now, whatever `auto` says

`apply` names per consumer what it did: `switched` -- a new leader or the first target order,
with `from` and `to` --, `reordered` -- the leader stayed, the places behind it or what
`[providers]` adds to the order --, `repriced` -- order and leader as before, but the leader's
predicted price moved by 1 % or more: the stored price follows, no file is written -- or
`unchanged`; every entry carries the `predicted_price` stored now. `dispatch` and
`workspace up` carry the same reason (`providers.refresh`, `providers_llm`).

With `[providers].auto = true`, a start through `dispatch` or `workspace up`, the reuse of a
pane, and `workspace up` for the `[llm]` models re-rank by themselves; a model's endpoints are
fetched at most every `max_age_min`. Without it -- the default -- nothing is fetched, and no
target order and no `<role>.json` is written by itself. `lean-herdr.db` appears all the same:
every start or reuse of an opencode pane on an `openrouter/` model creates it -- a start
records there which order the pane loaded -- and so does `lean-herdr providers`. Either way, a
reused opencode pane whose loaded order has another leader than its target order reloads it
over its own server before the `/clear`:
`POST /api/location/reload` (opencode 2.0.6 and later) rebuilds the server's locations, and
the TUI, the server and the pane stay. A pane without a server of ours (`no_server`) or on
another model (`model_changed`) loads the new order at its next start. A running pane keeps
the places behind its leader and the `[providers]` settings it loaded until its next start or
until the leader changes. `providers` in
`dispatch`'s answer says what happened (`refresh`, `reload`, `top`) and never changes `ok`.
`llm generate` and the pre-review at OpenRouter send the order of their model as `provider`.
Without an OpenRouter key nothing is ranked (`no_key`), and nothing fails. Only the operator runs
`lean-herdr providers`: no agent's allowlist names it.

## Checking the prediction

The ranking predicts what a consumer's requests will cost at each endpoint. lean-herdr also keeps what
happened, in the same `lean-herdr.db`, and lets it correct the endpoints that led:

- a price history per endpoint -- a new row only when a price, the discount or an override changes, so
  `discount_since` says since when the current discount holds; OpenRouter says neither when a discount
  started nor when it ends;
- every request of a bound worker session. However `dispatch --await` ends -- the order done, the
  timeout passed, the worker blocked -- it binds the session named in `<agent>.session` to the agent:
  the first session the start created, or the one the pane's server reported running
  (`/api/session/active`) after a typed `/clear`. The requests are read out of opencode.db -- never
  written -- with their tokens, the top the pane had loaded when the request began, and the cost
  predicted at the price of that moment. A request's tok/s estimate is its output over the span from
  its first reasoning (or its first streamed token) to the later of its last reasoning's end and its
  last tool call's start, or without a tool call to the request's end -- a tool's run never counts,
  and a request with neither start has none. `workspace up` and the keystroke bind the
  orchestrator's session the same way, one that runs already included (`bound` in their answer).
  Sessions nothing bound -- interactive opencode, an order that ended before its session was
  seen -- are not collected;
- every `llm generate` and pre-review request to OpenRouter, with who served it and what it cost,
  as OpenRouter answered;
- with `$OPENROUTER_MANAGEMENT_KEY` set, OpenRouter's `/activity` bill per day, model and endpoint
  (named by its tag, e.g. `deepinfra/fp8`), fetched at most once a UTC day.

A UTC day is **clean** for a model when `/activity` billed it, it lies wholly inside `history_days`,
every request that day ran under one top and carries a prediction, and every opencode session of the
model that day was bound. A clean day sets the bill against the predictions; every other day the `llm`
requests count alone. From `min_samples` observations on:

- `cost_factor` -- actual over predicted cost, held within `[1/cost_factor_cap, cost_factor_cap]` --
  multiplies the endpoint's blended price in the ranking, so falling back to dearer providers shows in
  the price of the top that caused it;
- the own tok/s median replaces OpenRouter's p50 in the throughput threshold, the score and the switch
  rule.

Only endpoints that led ever get corrections; every other one keeps OpenRouter's numbers.

`lean-herdr providers list` shows per endpoint `mix_price`, `effective_price`, `score`,
`cost_factor`, `n_cost`, `tps_openrouter`, `perf_requests`, `tps_own`, `n_tps`,
`fallback_share`, `discount`, `discount_since` and `unknown_override`, and per consumer
`speed_weight` -- the weight its scores were built with, 0 when no passing endpoint has a
throughput --, `activity` (`ok`, `no_management_key`, `activity_failed`) and `warnings`:
`cost_drift`, `tps_drift`, `fallback_share` and `discount_ended`, against `drift_warn` and
`fallback_warn`. `check` shows `score_target` and `score_candidate` beside `predicted_price`
and `price_now`: above weight 0, `would_switch` follows the score. `check` carries the same
warnings. Warnings change neither a ranking nor `ok`, and
never appear in `dispatch` or `workspace up`. Everything older than `history_days` is dropped -- but
the newest price per endpoint and a load row still open, an `llm` consumer's always and a pane's while
it has requests -- and so are password and session files untouched that long.

### Where the costs come from

- `llm generate` and the pre-review at OpenRouter: the real cost of every request, as it answers
  it (`usage.cost`). Asked through `claude` they run on your Claude login, and nothing is recorded.
- opencode roles, the orchestrator among them: an estimate per request, out of its tokens and
  the price of that moment. opencode.db keeps no generation id, so there is no per-request bill
  for them; `actual_cost` stays empty on their rows, and the real cost arrives only as a day's
  bill from `/activity`.
- `/activity` needs `$OPENROUTER_MANAGEMENT_KEY`, holds finished UTC days only -- today never
  has a row -- and is fetched at most once a day.

## What else ships here

- `lean_herdr/plugin/herdr-plugin.toml` — the Herdr plugin: it shows the
  lean-ctx context per pane and workspace, carries it across server restarts,
  and offers the one-keystroke orchestrator bootstrap. It ships inside the
  package, so code and manifest come out of one snapshot. Linking it is an
  install step: [INSTALL.md](INSTALL.md#the-herdr-plugins).
- `lean_herdr/obsidian/` — the Obsidian plugin `lean-herdr`. It needs the plugin
  Herdr Mission Control (`herdr-obs`, checked with 0.3.2) and works in the terminal
  of that one. Ctrl+Shift+V pastes a text once, without control characters, and
  bracketed where the program in the terminal asks for it. The path of a file
  becomes a link, over the end of a row and with spaces, too, and opens in a tab of
  Obsidian. A note opens as a note, at its line where one is given. One outside the
  vault opens in reading view, and you can switch it to editing; this needs Obsidian
  1.14.4. Obsidian treats it like a note of your own: its pictures load, and other
  plugins see its code blocks. A kind of file another plugin shows, such as Omni Viewer,
  goes to that one, unless the path names a line. Every other text file is shown as
  text, to read only.
  `lean-herdr obsidian install` copies the plugin into your vault, and the same call
  updates it. The command is yours: no agent may run it.
  [INSTALL.md](INSTALL.md#the-obsidian-plugin) says how to switch it on and how to
  remove it.
- `.opencode/plugins/lean-ctx-policy/index.js` — the policy adapter that runs the
  Claude-Code hooks inside opencode, so both agent runtimes obey the same
  tool discipline. It searches the project's own `.claude/hooks` first,
  then `~/.claude/hooks`; `$LEAN_HERDR_HOOKS_DIR`, when set, overrides
  both and searches only that one directory.
- `lean_herdr/templates/` -- everything `lean-herdr workspace init` writes
  into a project. The copies in this repository are copies of exactly
  these files, and `tests/test_templates.py` keeps them byte-identical.

- For plan runs: `.lean-ctx/lean-md/herdr-plan-template.lmd.md` and
  `.lean-ctx/lean-md/herdr-recipes.lmd.md` (the macros `route`, `lane`, `commit` and `gate`),
  `.lean-ctx/lean-md/lang/python.lmd.md` for the plan writer, and four briefs under
  `.lean-ctx/lean-herdr/briefs/`. lean-ctx's Python language server, `pylsp`, comes with the
  lean-herdr install and starts `ty server`.

## Setting up a project

In a repository that has never seen lean-herdr:

    lean-herdr workspace init

It writes twenty-two files -- the config, five role prompts, five claude role settings and
four briefs under `.lean-ctx/lean-herdr/`, the plan template, the recipes
and the Python pack under `.lean-ctx/lean-md/`, and `opencode.jsonc`, `.claude/settings.json`,
`.config/wt.toml` and `.opencode/plugins/lean-ctx-policy/index.js` where their
owners look for them. An existing file is skipped and named in the result;
`--force` overwrites. It needs a git repository and does not create one.

Called inside a linked worktree, it writes into that worktree and leaves the main checkout alone;
`root` in the answer names the folder. `--trust-claude`, `--link-plugin` and `--approve-hooks` act on
the machine for the whole repository: in a worktree they answer `linked_worktree` with the path of the
main checkout, and change nothing.

Several of them carry this project's own commands: `.config/wt.toml` runs them as the pre-merge
gate, `opencode.jsonc`, `.claude/settings.json` and `.lean-ctx/lean-herdr/claude/builder.json`
let the builder run the same two first and the task reviewer run them without writing, and the
plan template and the recipes bake them into every task's gate. Name them on the first run:

    lean-herdr workspace init --test "cargo test" --lint "cargo clippy"

Without the flags the gate is `uv run pytest` and `uv run ruff check`. A value
is a whole command of letters, digits, spaces and `._/=+,@-`; how far it opens
the builder's gate is your call.

A claude worker stops at Claude Code's folder-trust dialog unless Claude Code trusts the
repository root, and every worktree of the repository inherits that trust. Grant it once, as
you would by answering "Yes, I trust this folder" in the root:

    lean-herdr workspace init --trust-claude

It sets exactly one key, `projects.<root>.hasTrustDialogAccepted`, in `~/.claude.json`
(`$CLAUDE_CONFIG_DIR/.claude.json` when the variable is set), and reports `claude_trust`:
`written`, `already`, or `failed: …` as a warning. It never creates that file, and nothing
else in lean-herdr writes to it.

A claude worker also gets `--settings .lean-ctx/lean-herdr/claude/<role>.json`
beside `.claude/settings.json`. Claude Code merges the permission lists of
every source and a `deny` beats every `allow`. `.claude/settings.json` grants
every claude worker the lint command and the formatter in their reading forms
only -- the bare lint command and `uv run ruff format --check`; the writing
forms, the lint command with any flag (`--fix` included) and a bare
`uv run ruff format`, stand in `builder.json` alone. `builder.json` and
`plan-writer.json` deny `git push`, `wt merge` and `wt step push`;
`reviewer.json` and `plan-reviewer.json` take back the editors, `git add`,
`git commit`, `wt step commit` and lean-ctx's three write tools and deny the
same three -- the task reviewer keeps the reading lint and format forms and
runs the done-bar itself, `plan-reviewer.json` takes them back too;
`orchestrator.json` takes back the editors, lean-ctx's three write tools and
its `ctx_execute`, which runs arbitrary code, and denies `herdr agent`,
`herdr pane`, `git push` and `wt step push` -- the orchestrator sends no key into a worker's
pane, and it pushes through `lean-herdr plan land` alone. It grants the commands of its job:
`lean-herdr dispatch`, `lean-herdr plan next`, `show`, `check` and `land`, `lean-herdr release` (the
look alone: `--approve` is yours), `lean-herdr overview`,
`lean-herdr board list`, `next`, `take`, `show`, `move`, `add` and `archive`,
`herdr worktree list`, `herdr workspace report-metadata`, `wt`, `git status`,
`git log` and lean-ctx's other tools.

A deny rule covers Claude Code's own Bash tool. Every role file therefore also runs `lean-herdr guard`
before Bash, Monitor and the lean-ctx tools that start a shell, `ctx_call` included. It refuses, for
every role, `git push`, `wt step push`, `lean-herdr plan adopt`, `lean-herdr obsidian`,
`lean-herdr plan land --approve`, `lean-herdr release --approve`, `--no-verify`,
`git commit -n`, `--no-hooks`, setting `core.hooksPath` and `pre-commit uninstall`; for every role but the orchestrator
also `wt merge`, `lean-herdr plan land` and `lean-herdr release`. The orchestrator's `wt merge` has to name its target as a plain branch name,
and it is refused where that target is the main branch beside a `work` branch of its own, or where the
guard cannot read which branches these are.

The program that starts counts, behind `cd … &&`, `env` or `bash -c` too, and a message that mentions
one passes. A here-document whose end word is not quoted starts the `$(…)` and the backticks in its
text: quote the end word, `<<'EOF'`, and the text stays a text. A line that does not come apart is refused when it holds one of these words. The guard
stops mistakes and orders smuggled into a text; it is no wall. Indirect forms can pass, such as a shell
fed through a pipe, an alias or a command inside another tool, and a program that sets out to get
around it can. The hook lets a call through only on an answer of the guard: with a lean-herdr that is
missing, cannot start or is older than this hook, every such call is refused and the message says to
wait a minute. Reinstall when it stays that way. An opencode agent has its permissions and its prompt
alone.

Every role file also sets `"language": "English"`: a claude worker reads the operator's own
`~/.claude/settings.json` too, and what it writes lands in the order log and the commits. The
role prompts and briefs ask for English as well -- for opencode they are the only lever.

An opencode worker gets the same per role from its block in
`opencode.jsonc`. `dispatch` refuses a role whose prompt, opencode block or
claude file is missing, before it opens a worktree or a pane.

`init` records what it wrote in `.lean-ctx/lean-herdr/templates.lock.json` --
commit it, like the role prompts. With it, `lean-herdr workspace init --update`
rewrites only the files nobody edited since, and leaves a hand edit where it
is, naming it. `--force` and `--update` exclude each other. The lock's writer
needs the ignore line for its temp file:

    .lean-ctx/lean-herdr/.tmp-*

The `.config/wt.toml` it writes has the gate before a merge and no hook behind one. The repository of
lean-herdr itself has such a hook: it installs `dev` as the `lean-herdr` on the PATH after every merge into
it. That is an edit of its own there, so `--update` leaves it alone; `--force` would take it out. Older
templates carried the hook into every project. Where nobody edited `.config/wt.toml` since, the next
`--update` takes it out; from an edited file (`diverged`) delete the table `[post-merge]` by hand.

`init` also sets lean-md up in the project: `lean-md skill install --local` for
`lmd-writing-plans` and `lmd-brainstorm` writes the skill stubs under `.claude/skills/` and
lean-md's seeds under `.lean-ctx/lean-md/`. The result reports it as `lean_md`; without
lean-md on PATH the templates land all the same. `--update` runs the installation again,
and lean-md refreshes only the seeds nobody edited. `--lang python`, the default and so far
the only choice, names the language of the plan files.

Commit what `init` wrote, on the [work branch](#the-work-branch), before the first plan run: a worker renders its brief
in a worktree of `plan/<slug>`, which branches off the run's target.

`lean-herdr workspace check` answers, without starting or writing anything,
whether `up` and `dispatch` will run here and what gets quietly worse: the
config, each template's state, the install, the plugin link, the commit
generator and the ignore rules. Called in a linked worktree it reads the templates there, like `init`,
and names that worktree in `checkout`; everything else is read in the main checkout, as `up` and
`dispatch` do.

For plan runs it also names a lean-md without `outline --json`, a missing lean-md gateway
entry or skills directory, a missing `lmd-writing-plans` stub, and every file
`init` or lean-md wrote that is not committed.

In a uv tool venv it names a `pylsp` missing from PATH or resolving outside the install,
and a `ty` missing beside it. In any project it names a retired template still on disk
(`bin/pylsp`).

In a Python project -- one with `pyproject.toml` -- it names a `__pycache__/` git does not
ignore: every test run leaves bytecode in the worktree, and an untracked file stops
`wt merge --no-commit` and `wt remove`. `init` writes no ignore rule; the warning carries the
line to add. It also names every worker role without a `model`, for which `dispatch` builds
nothing, and -- as soon as a role runs on claude -- a root Claude Code does not trust
(`claude does not trust <root>`), with the `--trust-claude` line that grants it.

It names the Obsidian plugin in the vault when that is older than the one this lean-herdr ships.

`init` also spends one aborted opencode bootstrap in the project, up to eight
seconds. opencode's first bootstrap in a project that carries a project
plugin hangs -- and one of these files is such a plugin. The aborted
run is the cure: every start after it takes about three seconds. The
result reports it as `warmed` once the warm-up RAN -- not that it
succeeded: a project whose `opencode.jsonc` never named the orchestrator
agent exits at once and still reports `true`. It is `false` when there is
no `opencode` on PATH, when `[roles.orchestrator].kind` is not `opencode`,
or when the run itself could not start.

What it does NOT do is repair your machine. The three lean-ctx approvals,
the worktrunk hook approval and the Herdr plugin registration are reported
as `warnings` and stay yours to grant; [INSTALL.md](INSTALL.md) names each one.

### After an update

Run `lean-herdr workspace init --update` after every update of lean-herdr: it rewrites the files
nobody edited and names the rest. Since the done-bar change, `.claude/settings.json` grants every
claude worker the lint command and the formatter in their reading forms only; the writing forms
moved into `.lean-ctx/lean-herdr/claude/builder.json`. A role of your own whose claude file is a
copy of an older `builder.json` has to carry the two lines itself, `<lint>` being your lint
command:

    "allow": ["Bash(<lint>:*)", "Bash(uv run ruff format:*)"]

Without them its gate stops at a permission prompt nobody answers; `workspace check` names every
such role behind an `implement` work. The task reviewer now runs the done-bar in its reading forms
itself, on both runtimes; the plan reviewer runs none of it. For a cheaper model on mechanical
steps, see [A cheaper role for mechanical work](#a-cheaper-role-for-mechanical-work).

The provider choice weighs speed now: every project with `[providers].auto` or a `providers
apply` ranks by score -- the orchestrator at weight 1, every other role at 0.5, the `[llm]` models
at 0 -- and an endpoint under 95 % uptime leaves the order while a healthier one is left. Back to
the price alone:

    [providers]
    speed_weight = { orchestrator = 0.0, default = 0.0 }

`providers apply` answers `switched`, `reordered`, `repriced` or `unchanged`; `written` is gone,
so a script that reads its JSON reads the new reasons.

One workspace per run: after `workspace init --update` the orchestrator's prompt tears down with
`lean-herdr dispatch close --worktree <branch>` instead of `herdr workspace close`. Close the
project's old workspace and every branch workspace, then run `lean-herdr workspace up`: the
skeleton is only built in a workspace with exactly one pane, and a layout lean-herdr does not
recognise as its own runs `degraded`. `direction` and `ratio` in `config.toml` have no effect any
more; `workspace check` names every place they are set.

## Bootstrap

The orchestrator does not start itself. Once per Herdr server — the
duplicate check reads `herdr agent list`, which is server-wide, not per
workspace:

    lean-herdr workspace up

It reads `[workspace]` and `[roles.orchestrator]` from
`.lean-ctx/lean-herdr/config.toml` and from the vault, if this machine
names one, finds or creates the workspace for
this repository, splits a pane and starts the agent in it. Called twice it
answers `already_running` and changes nothing. The keystroke
"Start the orchestrator in this workspace" in a running Herdr runs the
same code — it only skips the find-or-create step, so the pane lands in
the workspace the key was pressed in.

On Claude Code the orchestrator starts like a worker: with its model,
`.lean-ctx/lean-herdr/roles/orchestrator.md` as the role prompt and
`.lean-ctx/lean-herdr/claude/orchestrator.json` as its settings. If one of the two files
is missing, `up` answers `no_agent_config` before it opens a pane.

`orch` is the trust anchor: `lean-herdr dispatch order`, `answer` and
`cancel` stamp that name as the sender from the constant
`ORCHESTRATOR_AGENT` — never from the pane name — and
`.lean-ctx/lean-herdr/roles/builder.md`,
`.lean-ctx/lean-herdr/roles/reviewer.md`,
`.lean-ctx/lean-herdr/roles/plan-writer.md` and
`.lean-ctx/lean-herdr/roles/plan-reviewer.md` carry the line
`ORCHESTRATOR = orch`. Start the pane under another name and the constant
still stamps `orch`: pass `--from <name>` on every `order`, `answer` and
`cancel` call, and set `ORCHESTRATOR = <name>` in all four role files. The
four must agree, or every order is refused.
`lean-herdr workspace check` names every worker prompt that trusts another name than `orch`,
with the `--from` its orders need, and every prompt without an `ORCHESTRATOR =` line.

That rename turns one test red:
`tests/test_roles.py::test_the_role_prompts_trust_the_name_dispatch_actually_stamps`
holds the `ORCHESTRATOR = …` line of all four role files against the constant
`dispatch.ORCHESTRATOR_AGENT`, and the rename moves only the role files.
Either rename the anchor itself — `ORCHESTRATOR_AGENT` in
`lean_herdr/settings.py`, which the constant is imported from — and then
the test is green again and no `--from` is needed at all; or keep
`--from` and accept that one red test for as long as the rename lasts. Do
not "fix" it by loosening the test: it is the only guard that the sender
the workers trust and the sender dispatch stamps are the same string.

Unlike the `ctx_task` path this replaced, the name is a claim, not a proof:
the log stamps what the writer passes. The rule catches a stray order, not a
determined one.

## Keys and private words

    lean-herdr scan [<from>..<to>]        # default: origin/main..HEAD

searches every added line of every single commit, every commit message and the name of every new or
renamed file: private key blocks, the
key formats of Anthropic, OpenRouter, OpenAI, GitHub, GitLab, AWS, Google and Slack, JWTs, passwords
in addresses, long values of letters and digits behind names like `password`, `secret`, `token` or
`api_key`, and the words of `[scan] private` in `~/.config/lean-herdr/config.toml`. An author's or
committer's address that `origin/main` does not know yet is a finding too. What a later commit takes
out again counts: it would be pushed all the same.

A finding names `commit`, `file`, `line` and `rule`, never the text it found; a private word appears
as `private:<its number in the list>`. A finding in a name has `(file name)` as its `file`, and a file
with such a name is `(name withheld)` in every other finding, and in what `plan land` and `release`
say about protected paths and an unclean checkout. Where they, `plan check` and `plan next` repeat the words
of git, `wt` or a hook (`push_failed`, `merge_failed`, `git_failed`, `check_broken`), `(withheld)` stands in
the place of a key or a private word. An example in a test is exempt from the key rules when its own
line carries the comment `lean-herdr: scan-ok`, and `exemptions` lists it. Private words know no
exemption. The exit code is 0 only when the search ran to its end and found nothing.

`lean-herdr scan --push` is the form for git's `pre-push`; [INSTALL.md](INSTALL.md#local-hooks-against-keys-and-private-words)
sets both hooks up.

## Configuration

`.lean-ctx/lean-herdr/config.toml` ships fully commented out: without an
edit the project behaves exactly as it does without the file.
Precedence is **CLI flag > vault > file > built-in default**, decided key by key;
`[default]` applies to every role, `[roles.<role>]` beats `[default]`.

The vault keeps runtime, model, effort and tool profile of every role in one place for all projects of
this machine. Two files:

    # ~/.config/lean-herdr/config.toml -- beside it only [scan], see Keys and private words
    vault = "/absolute/path/to/the/vault"

    # <vault>/.lean-ctx/lean-herdr/config.toml -- role tables, and the boards
    [roles.builder]
    kind  = "claude"
    model = "sonnet"

`[board.<repo>]` is described under [The board in the vault](#the-board-in-the-vault), `[land.<repo>]`
under [Landing a plan](#landing-a-plan). A role takes
`kind`, `model`, `effort`, `profile` and `shares_reviewed_model` from there; any other key is
`config_error`. So is a vault that is named but whose file is missing or broken, and
then nothing starts. While the vault cannot be read, `dispatch` answers `config_error`
for every call, `answer`, `cancel` and `--await` included; a worker `dispatch` has already
started can still `report`. Without `vault` only the repository's file counts.
`lean-herdr workspace check` names every key that stands in both files.

Seven sections: `[routing]` names the role behind each kind of work, `[default]` and
`[roles.<role>]` describe how a role's worker is built (kind, model, effort, profile, focus;
`direction` and `ratio` no longer have any effect), `[llm]` the commit generator and the
pre-review judge, and
`[workspace]` the pane `lean-herdr workspace up` opens for the
orchestrator — `label` alone, and that one optional. `[models]` decides
whether `workspace up` may keep `[llm].model` current from OpenRouter's
catalogue by itself; see [Keeping the model current](#keeping-the-model-current).
`[providers]` decides whether starts and `workspace up` may re-rank the OpenRouter endpoints by
themselves; see [Choosing the provider](#choosing-the-provider).

Who writes the commit messages and judges a diff, with which model, and how hard it thinks, is
configured per project in `.lean-ctx/lean-herdr/config.toml` under `[llm]` — the same file the role
settings live in. `provider` is `claude` or `openrouter`, and `claude` without the key: it starts
the program `claude` once per call, on your own login, with `haiku`. It gets the prompt on stdin
and nothing else: no tools, MCP servers, hooks, settings, `CLAUDE.md` or saved session. When it
fails, nobody asks OpenRouter instead. A model name with a slash is one of OpenRouter's and does
not count with `claude`, `models.auto.toml` neither, and an effort `claude` does not know
(`minimal`) is not sent. For the commit generator: `--model` beats
`$LEAN_HERDR_LLM_MODEL`, which beats `[llm].model`, which beats the same key
in `models.auto.toml` beside it, which beats the built-in; `--effort` beats
`[llm].effort`, which beats the built-in `minimal`. The pre-review judge has
keys of its own — see the work-order section. `models.auto.toml` is what
`lean-herdr models` writes, and it loses to every line an operator wrote by
hand. A broken `models.auto.toml` costs the overlay alone.

No provider is asked while nobody can tell which one you chose. That is so when `config.toml` cannot be
read (it is a link to nothing, a directory or no valid TOML), when it holds a wrong value or an unknown
key in `[llm]`, an unknown key at the top level, a `[land]` table, a `roles` that is no table or a wrong
`[routing]`, and when git does not answer or fails, so that nobody knows where the file is. A wrong value
anywhere else in it, inside `[roles.<role>]` or `[models]` for one, is not looked at here: the provider it
names is asked. The commit still happens without a provider: its message comes from the builder's subject
line or the file names, `llm prereview` answers `skipped`, and stderr says why. A missing file, one
without `[llm]` or `provider`, and a directory in no repository are no errors and mean `claude`.

Which model and which runtime each role gets is configured per role, in
`[roles.orchestrator]`, `[roles.builder]`, `[roles.reviewer]`, `[roles.plan-writer]` and `[roles.plan-reviewer]`:

    [roles.builder]
    kind  = "claude"
    model = "sonnet"

    [roles.reviewer]
    kind  = "opencode"
    model = "<a different one>"   # different blind spots is the point
    # shares_reviewed_model = true # confirm the same model on purpose

    [roles.plan-writer]
    kind  = "claude"
    model = "<a strong model>"

    [roles.plan-reviewer]
    kind  = "opencode"
    model = "<a different one>"

A suggested set, as of 2026-10-24: `openrouter/xiaomi/mimo-v2.6-flash` for the orchestrator,
`openrouter/xiaomi/mimo-v2.6-pro` for the plan reviewer, and the task reviewer on Claude Code with
`opus` -- a different model than the builder on `sonnet`. `xiaomi/mimo-v2.6-flash` stays the built-in
`[llm]` model for `provider = "openrouter"`. The template carries these lines commented out; no role
has a built-in model. The one-task probe of plan opencode-v2 is what turns "suggested" into "tested".

`effort` is how hard a role's runtime thinks: `low`, `medium`, `high`, `xhigh` or `max` under
`kind = "claude"`, handed over as `claude --effort`. Without the key the runtime's own default holds.
Another value is a `config_error` that names the allowed ones, and under `kind = "opencode"` any value
is `effort_unsupported`: nothing starts, instead of a worker that quietly thinks less, and the
error says whether the value comes from the role or from `[default]`. An `effort` in
`[default]` reaches the orchestrator as well, whose built-in runtime is opencode. `dispatch` answers
with the `effort` it read from the settings and with the `model` of the call: the one from `--model` when
it is set, else the one from the settings. `lean-herdr overview` prints the ones the
worker's agent was started with, which `report start` records. A reused worker keeps both.
`[llm].effort` is a different key with values of its own.

`shares_reviewed_model` belongs to the role behind `review` and silences the
warning for every role it reviews. The role behind `plan-review` is held to the role behind `plan` the same way. It used to be called
`shares_builder_model`; that name is an unknown key now, and a config
carrying it fails with `config_error:` until the line is renamed.

`--kind` and `--model` on a `dispatch` call beat the file; with neither,
`dispatch` refuses to build. A worker quietly running on its runtime's
default model costs real money and nobody sees it. The orchestrator is the
one exception, and only where it is started: an empty `model` means no
model at all for `lean-herdr workspace up` and for the keystroke -- no
`--model` for claude, no `model` in opencode's first session, which then
takes the server's default. That is what the keystroke has always done.
`dispatch orchestrator` is not a start and has no such exception — it
needs `--model` or a set `model`.

Which role does which kind of work is set in `[routing]`. Without the table
the four built-in works apply -- `implement` goes to `builder`, `review` to
`reviewer`, `plan` to `plan-writer`, `plan-review` to `plan-reviewer` -- and a work
of your own needs a line and a role:

    [routing]
    rename = "refactorer"

    [roles.refactorer]
    kind  = "opencode"
    model = "<a model>"

`lean-herdr dispatch --work rename` then builds the `refactorer` with
`.lean-ctx/lean-herdr/roles/refactorer.md`; an opencode role also needs its
block under `agent` in `opencode.jsonc`, a claude role its
`.lean-ctx/lean-herdr/claude/refactorer.json`. `integrate` is reserved and has no
built-in role yet: a call without a `[routing]` line for it is
`config_error: no role for work 'integrate'`. A plan's task may route to a work of the
project's own -- `implement-small = "builder-small"` sends small tasks to a cheaper
model. A work
is spelled `[a-z][a-z0-9-]*`, a role `[a-z][a-z0-9_-]*`.
`lean-herdr workspace check` names every work whose role lacks its prompt,
its runtime, its file or a sentence the worker cannot run without.

An unknown key, a wrong direction or a `name_template` without `{role}` and
`{branch}` are errors and are reported — never silently reset to the default.

### A cheaper role for mechanical work

The model belongs to the role. A reused worker keeps it -- `/clear` does not change it -- and
`--model` on `dispatch` counts only when the worker is built. A cheaper model for mechanical steps
(`uv init`, copying files) is therefore a role of its own behind a work of its own:

    [routing]
    setup = "lite"

    [roles.lite]
    kind  = "claude"
    model = "sonnet"

- `.lean-ctx/lean-herdr/roles/lite.md`: a copy of `roles/builder.md`, its order narrowed to the
  mechanical work;
- `.lean-ctx/lean-herdr/claude/lite.json`: a copy of `claude/builder.json`, the two gate
  lines of its `allow` included.

`lean-herdr dispatch --work setup --worktree <branch>` then builds `lite-<branch>`, and
`lean-herdr dispatch order --to lite-<branch> --step implement --message "…"` hands it the step.
Keep the role's name short: herdr takes 32 characters for `<role>-<branch>`, and a plan's branch
`plan/<slug>` alone spends up to 17 of them. `lean-herdr workspace check` names what such a role
lacks: an unset `kind` or `model`, a missing prompt or claude file, a sentence the worker cannot
run without, and a prompt that trusts another sender than `orch` -- then every order to it needs
`--from <name>`. Behind a work whose name starts with `implement` it also names a claude file
without the gate's writing forms.

The price: every role is an agent of its own, in a pane of its own. Two roles in the same worktree
see the same files, not the same conversation.

## License

[MIT](LICENSE)
