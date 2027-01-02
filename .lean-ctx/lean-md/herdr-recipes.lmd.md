# herdr-recipes — lean-herdr's macros for a plan that a lean-herdr run executes
#
# Imported by a plan via:  @import .lean-ctx/lean-md/herdr-recipes /
# It imports plan-recipes and overrides `commit` and `gate`: a worker commits through
# worktrunk, the plan's message as the subject, and its gate runs this project's own commands.
# `lean-herdr workspace init` writes this file. Each @define's FIRST body line is its
# description (`lean-md render … --signatures`).

@import .lean-ctx/lean-md/plan-recipes /

@define route(work, lane, files)
<!-- First line of every task: the work that dispatches it, its lane, and every file it touches -->
Route: work `{{ work }}` · lane `{{ lane }}` · files `{{ files }}`
@define-end

@define lane(name, deps)
<!-- One lane of the plan and the lanes it waits for (space-separated; "" for none) -->
- Lane `{{ name }}` — after: `{{ deps }}`
@define-end

@define commit(paths, msg)
<!-- Stage exactly these paths and commit through worktrunk; the plan's message is the subject -->
Run:
    git add {{ paths }}
Write exactly this one line to `.lean-ctx/lean-herdr/.tmp-commit-hint` in your worktree
(overwrite it if it exists) -- with your file-writing tool, or with `ctx_patch` and
`op=create` where the policy refuses it:
    {{ msg }}
Run:
    wt step commit --stage none --yes
If the commit fails, write the hint again before you retry. If no retry follows (`✗ Nothing to
commit`), delete the hint file, or overwrite it empty: a stale hint would become the subject of
a later commit or squash.
@define-end

@define gate(paths)
<!-- Pre-commit bar: format the paths, lint, the full test suite -->
1. Run: `uv run ruff format {{ paths }}`
2. Run: `uv run ruff check` — Expected: clean.
3. Run: `uv run tests/run_tests.py` — Expected: PASS.
@define-end
