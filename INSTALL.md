# Installing lean-herdr

What a machine needs before `lean-herdr` does anything, how to keep the
installed snapshot current, and how to work on this repository. Using it --
setting up a project, the bootstrap, the work-order path -- is in
[README.md](README.md).

## Runtime dependencies

Herdr installs no toolchains — these things must be present:

| What | What for | Installation |
|---|---|---|
| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with fourteen verbs (board, dispatch, guard, llm, models, obsidian, overview, plan, plugin, providers, release, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@dev"` — a snapshot of `dev`, the work branch of this repository, see [Updating](#updating). In a fresh clone run `git switch dev` first, and name the clone's own path. A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
| `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
| `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |
| `lean-md` >= 0.2.4 | a plan's structure (`lean-herdr plan`), the briefs, the skills behind the lean-ctx gateway | by hand: the release asset under `~/.local/share/lean-ctx/addons/bin/lean-md/<version>/`, then `command` and `binary_sha256` of the `lean-md` gateway entry in `~/.config/lean-ctx/config.toml`, and a lean-ctx restart; `lean-md outline - --json` must answer |
| `uv` | development: test runner and dev dependencies | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| `python3` | runs the Claude-Code hooks of the policy adapter | your distribution |
| `worktrunk` (`wt`) >= 0.75.0 | one worktree per branch, merge, cleanup | `cargo install worktrunk` |
| Herdr plugin `devashish2203/herdr-worktrunk` | optional: `dispatch` needs it no longer -- lean-herdr runs no `herdr worktree open`, and `wt switch` opens no workspace (measured); it needs `fzf` and `jq` | `herdr plugin install devashish2203/herdr-worktrunk` |
| `opencode` >= 2.1.3 | roles that run on opencode, by default the orchestrator; every pane runs its own `opencode serve` (measured on 2.1.3); 1.x and 2.0.x are not supported | see the opencode project |
| Claude Code >= 2.1.358 | orchestrator, builder and every other role on claude; commit messages and pre-review, see [The commit generator](#the-commit-generator) | see the Claude Code project |

herdr ships an integration per agent runtime that reports `working`, `idle` and `blocked` for a pane --
`dispatch --await` and the blocked-dialog escalation build on it. Keep both current after every herdr
update:

    herdr integration install opencode
    herdr integration install claude

`lean-herdr workspace check` warns about an outdated integration, and about a missing one for a runtime
a role of the project runs on.

## Approvals

Three approvals in lean-ctx, without which an agent under shell gating can
steer neither Herdr nor worktrunk nor its own order path:

    lean-ctx allow herdr
    lean-ctx allow wt
    lean-ctx allow lean-herdr

`lean-herdr` needs its own line now. The gate normalises a command to its
basename before comparing, and until this change the CLIs lived inside the
project root, where a script is carried by its path rather than by the
allowlist. On the PATH that exemption is gone -- and it was never a
property worth relying on.

Plus one approval in worktrunk. Without it `wt` skips the project hooks from
`.config/wt.toml` **silently** and reports success — the pre-merge test gate
would then not run at all:

    wt config approvals list         # expectation: "state": "approved"
    wt config approvals add          # if "approval_required"
    wt config approvals add --yes    # the same without a terminal: an agent, CI

Without a terminal `wt config approvals add` refuses with `Cannot prompt for approval in
non-interactive environment`; `--yes` grants it there. Either way the approval covers the hooks
of this project's `.config/wt.toml` -- read them before you grant it.

`lean-herdr workspace init --update` brings the permissions for plan runs into
`opencode.jsonc` and `.claude/settings.json`: `lean-herdr plan brief | check | next | show`
and `wt step diff`, all of them reading only. A claude worker's role file denies
`git push`, `wt merge` and `wt step push`, and its `lean-herdr guard` hook refuses the same through
lean-ctx. The hook needs `lean-herdr` on the PATH; without it no shell command of that role runs.

## Local hooks against keys and private words

`lean-herdr scan` reads every added line of every commit that `origin/main` lacks, and the commit
messages. It ends with 1 on a finding and on every error, so it holds whatever calls it as a hook.
Words of your own stand outside every repository, because the list is private itself:

    # ~/.config/lean-herdr/config.toml, beside `vault`
    [scan]
    private = ["<a name>", "<a place>"]

Two hooks call it. Both stay on this machine; no repository can carry them for you.

Before every merge of this one project, in worktrunk's **user** config. The table's name is what
`wt config show` prints as the project's identifier:

    # ~/.config/worktrunk/config.toml
    [projects."<identifier>".pre-merge]
    scan = "lean-herdr scan"

Before every push, in the main checkout's `.git/hooks/`. `pre-commit install` owns the file
`pre-push` there, and runs an executable `pre-push.legacy` beside it first, with the same input. So
write `.git/hooks/pre-push.legacy` and make it executable:

    #!/bin/sh
    exec lean-herdr scan --push "$@"

In a clone without pre-commit the same two lines are `.git/hooks/pre-push` itself. `--push`
scans every commit `origin` has on no branch yet. It refuses a branch `plan/*`, a tag, a deletion and
an overwrite; started by an agent of lean-herdr it refuses `main`, too.

`lean-herdr plan land` pushes only while this hook is there (`hook_missing`).

Try both on a throwaway branch with an invented key, against an `origin` that is a bare repository
in a temporary directory.

## The commit generator

The commit generator lives in worktrunk's **user** config. This one file is
not optional bookkeeping: without `[commit.generation]` worktrunk writes
`Changes to a.txt` from the file names, and that is the message the
orchestrator's `wt step squash` then carries into the target branch.

    # ~/.config/worktrunk/config.toml
    [commit]
    stage = "none"          # shared by step commit, step squash AND merge

    [commit.generation]
    command = "lean-herdr llm generate"

`stage` sits under `[commit]`, not at the top level — a bare `stage = "none"`
is reported as *"User config has unknown field stage (will be ignored)"* and
does nothing (measured on worktrunk 0.76.0). Being user config, it is
machine-wide: `wt step commit`, `wt step squash` and `wt merge` stop staging
for you in **every** repository. The direction is the safe one — they commit
what you staged and never more — but it is a habit change everywhere, not
just here.

`lean-herdr` resolves on the PATH of every repository -- the installed
snapshot, never this checkout -- and a failing generation command is fatal,
not a silent fallback: it would break `wt step commit` and `wt merge` in all
your other projects. The generator is repo-agnostic: it only formats what
worktrunk hands it on stdin. `lean-herdr workspace check` says whether the
effective command is this one.

worktrunk also knows `[projects."<id>"]` blocks, and a `commit.generation.command` inside the one for
this repository counts: `lean-herdr workspace check` reads it before the machine-wide line, so the
generator can be scoped to one repository. A key with `*` is not evaluated. The machine-wide line works
everywhere and stays the recommendation.

The program `claude` writes the message, on your own login and with the model `haiku`. It
needs no key: whoever started `claude` once and logged in is done. lean-herdr starts it once
per message, without tools, MCP servers, hooks, settings, `CLAUDE.md` or a saved session, in an
empty temporary directory, and hands it the prompt on stdin. When it is missing, logged out or
too slow, commits fall back to the builder's subject line or to file names and nothing breaks;
OpenRouter is not asked instead. `lean-herdr workspace check` warns when it is missing.

The flags it is started with were measured on `claude` 2.1.358. An older `claude` may not know
them; commit texts and the pre-review then fall back: to the subject line or the file names, and
to `skipped`.

To ask OpenRouter instead, say so per project:

    # .lean-ctx/lean-herdr/config.toml
    [llm]
    provider = "openrouter"

Its key is read from `$OPENROUTER_API_KEY`, else from opencode's own store at
`~/.local/share/opencode/auth.json`. With neither, commits fall back the same way. They do so too
when `config.toml` cannot be read, when it is wrong in `[llm]`, `[routing]` or at the top level, and when
git does not answer or fails: then neither provider is asked. The README's
[Configuration](README.md#configuration) lists the cases.

    export OPENROUTER_API_KEY=<your key>

**The new attack surface, named:** the builder may now run a command that
sends the contents of its worktree to Anthropic or to OpenRouter. That was already
true of every agent in this project, but here without a model in between that
could refuse. In a repository with secrets in it, do not configure the
generator.

## The provider choice

`[providers]` matters to whoever uses OpenRouter: an opencode role on an `openrouter/` model, or
`[llm]` with `provider = "openrouter"`. It needs the key named above. Without one,
`lean-herdr providers` answers `no_key` and writes no target order and no `<role>.json`, and
`lean-herdr workspace check` names the missing key while `[providers].auto` is on and something
asks OpenRouter. A store written by a newer lean-herdr is named there too (`store_version`);
every reader then takes its fallback. The store itself, `lean-herdr.db`,
appears key or not and `auto` or not: `lean-herdr providers` creates it, and so does every
start or reuse of an opencode pane on an `openrouter/` model -- a start records in it which
order the pane loaded.

`$OPENROUTER_MANAGEMENT_KEY` is optional. With it, `lean-herdr providers list | check | apply` and
`workspace up` (while `[providers].auto` is on) fetch OpenRouter's `/activity` at most once a UTC day
to set the bill against the prediction. Without it the exact costs of `llm generate` and pre-review
requests count alone, and `providers list` and `check` -- not `apply`, not `workspace up` -- report
`no_management_key` in `activity`. The key is read from the environment only -- never from the
config, `auth.json` or a command line. Usage of the same OpenRouter account from another machine lands
in that bill as if it were this one's; an account used from here alone keeps the comparison honest.

Keep the management key out of the environment of every shell: it can create and revoke API keys,
and an `export` in the shell profile hands it to every Herdr pane and every agent in it. A `.env` in
the repository is no better -- the agents read the worktree, and nothing here reads `.env` anyway.
Put it in a file of its own instead, readable by you alone, outside every repository (zsh):

    install -d -m 700 ~/.config/lean-herdr
    ( umask 077; read -rs 'K?OpenRouter management key: ' \
        && print -r -- "$K" > ~/.config/lean-herdr/openrouter-management.key )

and let a shell function hand it to the two commands that fetch `/activity`, and to nothing else
(zsh and bash alike):

    lean-herdr() {
      case "$1" in
        workspace|providers)
          OPENROUTER_MANAGEMENT_KEY="$(<~/.config/lean-herdr/openrouter-management.key)" \
            command lean-herdr "$@" ;;
        *) command lean-herdr "$@" ;;
      esac
    }

An agent running as your user can still read that file; what the function keeps the key out of is the
environment of every pane and of every process started there.

`dispatch --await` never creates `lean-herdr.db`: whenever it ends for an opencode worker, it binds the
session named in `<agent>.session` there, so the order's requests can be read later -- if the database
exists, as it does once a pane started on an `openrouter/` model or `lean-herdr providers` ran. Without
it nothing is bound.

## The Herdr plugins

The lean-herdr plugin ships inside the package. Link the installed copy --
`lean-herdr workspace check` prints the exact path:

    herdr plugin link <tool-venv>/lib/python3.15/site-packages/lean_herdr/plugin

Then check — Herdr does not reject unknown plugin events, it only warns:

    herdr plugin list        # expectation: no line with `warning:`

## The Obsidian plugin

Optional. It repairs pasting in the terminal of the Obsidian plugin Herdr Mission Control
(`herdr-obs`, checked with 0.3.2) and turns the paths of files there into links. Install and enable
Herdr Mission Control first: without it this plugin does nothing. It runs on the desktop only.

The vault is the one `~/.config/lean-herdr/config.toml` names, and Obsidian has to have opened it once:

    vault = "/home/you/Vault"

Then, by hand -- the command refuses every agent of lean-herdr:

    lean-herdr obsidian install

It writes `main.js`, `manifest.json` and `installed.json`, the digests of those two, to
`.obsidian/plugins/lean-herdr/` in the vault and nothing else. Switch the plugin on in Obsidian:
Settings > Community plugins, turn on community plugins, then `lean-herdr`.

The same call updates it after an update of lean-herdr; `lean-herdr workspace check` says when the
one in the vault is older. Turn `lean-herdr` off and on again afterwards. If you edited one of the
files, nothing is written and the answer names it; `--force` overwrites it.

To remove it, uninstall `lean-herdr` under Settings > Community plugins, or turn it off there and
delete the folder `.obsidian/plugins/lean-herdr/`.

## Files outside the repository

lean-herdr keeps its state under lean-ctx's data directory -- `$LEAN_CTX_DATA_DIR`, else
`~/.local/share/lean-ctx` on an XDG install:

| Path | What | Mode |
|---|---|---|
| `lean-herdr/<repo>/orders/` | the order log of each repository | |
| `lean-herdr/opencode/<agent>.secret` | the server password of one opencode pane | directory 0700, file 0600 |
| `lean-herdr/opencode/<agent>.session` | the session id of that pane's running or last order, bound to the agent in `lean-herdr.db` when `dispatch --await` ends | file 0600 |
| `lean-herdr/lean-herdr.db` | endpoints, target orders per role and model, what each pane loaded, the price history, bound sessions, observed requests and `/activity` days | file 0600 |
| `lean-herdr/opencode/<role>.json` | the `OPENCODE_CONFIG` of each opencode role: `provider` blocks only | directory 0700, file 0600 |

Each collection of the provider choice -- `lean-herdr providers list | check | apply`, each re-rank
while `[providers].auto` is on, `workspace up` -- deletes the password and session files untouched for
`history_days`; a role's `.json` stays.

A pane whose password file is gone keeps working, only without its server: `/clear` and the
bell are typed as always, and after a timeout the order's error is read out of opencode's own
`opencode.db`.

opencode also reads the alias `OPENCODE_PASSWORD`, and prefers it over the per-pane
`OPENCODE_SERVER_PASSWORD` lean-herdr sets -- a shell profile that exports it breaks every
opencode pane with `opencode_no_server`. Keep it out of the profiles the panes inherit.

## Updating

`lean-herdr` on the PATH is a snapshot, not this checkout. In this repository the hook in
`.config/wt.toml` installs `dev` after every `wt merge` into it. Everywhere else nothing reinstalls
itself; take a snapshot of the branch you want on purpose. A fresh clone has no local branch `dev` yet:
run `git switch dev` in it first, and name its own path here:

    uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@dev"
    lean-herdr workspace check

`@main` in place of `@dev` installs the last released state, which may lack what these pages already
describe.

Then, in every project that uses it:

    lean-herdr workspace init --update

It also runs `lean-md skill install` again for `lmd-writing-plans` and `lmd-brainstorm`;
lean-md refreshes only the seeds nobody edited. Commit what it changed, on the project's work
branch (`main` unless `[land.<repo>]` names another, see the README).

A role of your own whose claude file copies an older `builder.json` needs its `hooks` block as well;
`workspace check` names every role without it. It also needs the lint command's and the
formatter's writing forms in its own `allow` now -- see "After an update" in the README. A cheaper
model for mechanical steps is a role of its own; the README's "A cheaper role for mechanical work"
walks through the config, the prompt and the claude file.

If that rewrote `.config/wt.toml`, the changed gate command needs a fresh
`wt config approvals add` (`--yes` without a terminal) -- until then worktrunk
skips it silently.

`workspace check` also names what shadows the snapshot: an activated venv
whose `bin/` comes first on the PATH -- this repository's own `.venv`
included -- and a `PYTHONPATH` that puts another `lean_herdr` ahead of the
installed one. A reinstall on a new Python minor version moves the package
path; `check` then prints the new `herdr plugin link` line.

## Development

    uv sync --dev
    pre-commit install   # once per clone, after `uv tool install pre-commit`
    uv run pytest -q
    uv run ruff check
    uv run ty check

`pre-commit install` sets up both hook stages of `.pre-commit-config.yaml`:
ruff, ruff format and ty on every commit that touches Python or
`pyproject.toml`, and pytest on every push.

`uv run tests/run_tests.py` runs the suite with [karva](https://github.com/MatthewMckee4/karva) in half
the time; pytest repeats what karva saw fail, and the whole suite when karva breaks off. It needs
cargo, because it builds karva from source once; without cargo it runs pytest. Merges and pushes are
checked with pytest alone.

`uv run lean-herdr …` runs this checkout; the bare `lean-herdr` is the
installed snapshot. `uv run lean-herdr workspace check` therefore warns that
there is no tool venv and that the install is editable -- correctly.

Tests with `-m integration` need real binaries and do not run in CI.
