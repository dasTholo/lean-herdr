# CLAUDE.md

## Project Hard Rules

> lean-ctx tool-discipline (ctx_read/ctx_shell/ctx_search/ctx_tree mapping, read
> modes, CEP, dense output) is loaded globally via `~/.claude/CLAUDE.md`.


- **No Brief-/Report-Files**: ctx_session
- **File size — no `lean_herdr/` file above 800 *production* LOC** (600 is the target).
  Production LOC = physical lines minus blank, comment and docstring lines. Measure it,
  never `wc -l`: the two diverge widely in this tree, far enough that the largest file's
  physical count is already over 800 with the rule intact. No figure is quoted here on
  purpose — one ages with the next commit, and this file has carried two stale readings
  already. Measure before you decide anything on a number.
- **Tests**: `uv run tests/run_tests.py`. It runs karva first and repeats with pytest when karva
  is not green. Merges and pushes are checked with `uv run pytest`.

## Language

- Interaction and chat, and the specs under `docs/specs/`: **German**, with proper
  umlauts. Older files under `docs/` stay as they are, whatever they are written in.
- The German texts of the notes in the vault stand in
  `lean_herdr/templates/notes/de.toml` and nowhere else.
- Everything else: **English**. Plans, code, comments, docstrings, test names,
  `.lean-ctx/lean-herdr/roles/*.md` (agent prompts), `README.md` and `INSTALL.md`
  (operator docs), commit messages.

<!-- lean-ctx -->
## lean-ctx

lean-ctx is active — the MCP tools replace native equivalents.
Full rules: LEAN-CTX.md (open on demand — do not auto-load).
<!-- /lean-ctx -->
