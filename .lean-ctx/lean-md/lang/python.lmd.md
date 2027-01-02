# Python language pack (lean-herdr)

- The whole suite, at the end of a task: `uv run tests/run_tests.py`, without arguments.
- Single tests while you work: `uv run tests/run_tests.py -q <test files> -k <name>` — always name the
  files; a bare name is read as a path.
- Lint `uv run ruff check`, format `uv run ruff format <paths>`, types `uv run ty check`.

## Plan-content rule: how a task edits code

- Find references and definitions with `ctx_refactor` (`references`, `definition`): lean-ctx
  starts `pylsp`, which comes with the lean-herdr install and starts `ty server`.
- Replace a function body with `ctx_refactor action=replace_symbol_body` and `path` set.
- Everything else: `ctx_read mode=anchored`, then `ctx_patch`.
- No `@refactor` for rename or move: for Python those need a JetBrains backend, and a worker
  has none.
