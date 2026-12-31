@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# Bug round after land-effort and kind-prio — lean-herdr plan

Spec: `docs/specs/2026-12-31-bug-runde-design.md`

## Goal

Known faults of the last two runs are gone before new features build on them. `workspace init` works in
the worktree it is called in. A brief gives the code of a plan back character by character, or there is
no brief. The board keeps a reason the human has not seen yet, reads tags whatever their case, and does
not send a card back for a dependency that has just moved to the archive. `plan land` and `release` say
what is true, bring nothing along that nobody checked, and end what broke off. No new commands, no new
keys.

## Architecture

- Task 1 (`e-15`, `d-12`): `adapters/bus.py` gets `checkout_root` beside `canonical_root`;
  `workspace/initcmd.py` writes there and refuses the three machine-wide flags in a linked worktree.
  The role prompt of `lite` gets its own name and its sentence.
- Task 2 (`e-18`, parts of `e-17`): the new `plan/rendering.py` is the one place that calls
  `lean-md render`. It swaps the lines of every code block for tokens, lets lean-md render, and puts
  them back; a marker of lean-md that is left is an error. `plan brief`, `plan check`, `plan next` and
  `plan adopt` go through it. `plan/target.py` tells `llm prereview` what a change is measured from.
- Task 3 (`c-16`): `board/columns.py`, `board/board.py`, `board/ranking.py`, `board/todo.py`.
- Task 4 (`e-17`): `plan/land.py`, `plan/landcopy.py`, `plan/release.py`, `safety/scan.py`,
  `plan/target.py`, the orchestrator's role prompt, README and INSTALL.

The code below was built and tested as a whole on the commit this branch starts from, each task on the
state the task before left. All of it stands here as diffs, new files too.

This run changes protected paths (`lean_herdr/templates/**`, `.lean-ctx/**`, `lean_herdr/plan/land.py`,
`landcopy.py`, `release.py`, `target.py`, `lean_herdr/safety/**`): `plan land` asks for the human's
approval before it lands it.

What the plan leaves out or decides, with the evidence, stands in the task it belongs to under
"Decisions".

@phase "constraints"
## Global Constraints

Safety, for every implementer and every reviewer:

- The target branch is `dev`. `main` is not touched. Nobody pushes to GitHub, nobody merges, nobody uses
  `--force`. The tests push only to a local repository in a temporary directory.
- No builder and no script skips a git hook: no `--no-verify`, no `SKIP=`, no other `core.hooksPath`.
- Nobody runs `lean-herdr workspace up` by hand.
- Nobody but lean-herdr itself writes into the Obsidian vault; workers do not open it, and nobody moves a
  card by hand. The tests write to a vault in a temporary directory only. Do not run
  `lean-herdr board …` to try something out: it works on the real todo.
- The installed `lean-herdr workspace init` still writes into the main checkout when it runs inside a
  worktree (card `e-15`, task 1 mends it). Until this run is merged, never call it: call
  `workspace_init(root=<worktree>, update=True)` from a scratch script instead, as task 4 shows. If a
  command changes the main checkout anyway, report it before you revert anything there.
- A test gate of the project Noo-Kugel can block test runs on this machine for up to an hour. Waiting for
  it is not being stuck: write a progress note that names the gate and repeat it every 10 minutes. Nobody
  bypasses the gate.
- The installed `lean-herdr plan brief` can put a comment of lean-md with the words `eval err` in the place
  of a line of code (card `e-18`, task 2 mends it), and lean-ctx blacks out example keys when it shows a
  text. So the plan file itself counts, never what the brief shows: take every line that looks like that,
  and every block of code, from `docs/lean-md/plans/bug-batch.lmd.md` in your worktree.

From the spec:

- Not part of this plan: the detours around the guard (`e-16`), dependencies between two projects
  (`c-17`), changes to lean-md.
- No new commands and no new keys in a settings file.
- The German words on a card stand in `lean_herdr/templates/notes/de.toml` and nowhere else. Everything
  else is English. This plan changes no German text.
- No file under `lean_herdr/` goes above 800 production lines, 600 is the target (blank, comment and
  docstring lines do not count). Measured with the code below:
  `plan/land.py` 574, `plan/plancmd.py` 470, `plan/plan.py` 380, `board/board.py` 380, `plan/release.py` 372.
  Nobody has to measure again unless the code differs from the one below.
- Every point has a test that fails without the change, except pure texts and points that only add a test.

How to work:

- Take the code over exactly, all of it; do not retype it. This script applies the diffs of one step out
  of this file. Save it as `take_over.py` in a directory outside the repository and call it in the root of
  your worktree: `python3 <dir>/take_over.py docs/lean-md/plans/bug-batch.lmd.md <task> <step>`.

      import re, subprocess, sys
      from pathlib import Path

      plan, task, step = sys.argv[1:]
      text = Path(plan).read_text(encoding="utf-8")
      body = text.split(f'\n@phase "task-{task}"\n')[1].split("\n@phase-end")[0]
      body = re.split(r"(?m)^### Step \d.*\n", body)[int(step)]
      for block in re.findall(r"(?m)^    diff --git .*\n(?:    .*\n)+", body):
          diff = "".join(line[4:] for line in block.splitlines(keepends=True))
          subprocess.run(["git", "apply", "-"], input=diff, text=True, check=True)
          print("changed", diff.split()[3][2:])

- By hand: every diff stands here indented by four spaces, take these four off every line. The lines
  around a change are the anchor, the line numbers are only a hint.
- If a block does not fit or a test contradicts it, do not work around it: fix an obvious slip and name it
  in your report, otherwise `lean-herdr report ask`.
- Do not touch `.lean-ctx/lean-md/`, `.lean-ctx/lean-herdr/briefs/` or `lean_herdr/templates/briefs/`:
  `plan check` refuses a branch that changes what it is checked with. Never edit
  `.lean-ctx/lean-herdr/roles/orchestrator.md` or `templates.lock.json` by hand.
- `uv run ty check` and `uv run ruff format --check` belong to the gate of every task, beside the commands
  its last lines name.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, ".lean-ctx/lean-herdr/roles/lite.md README.md lean_herdr/adapters/bus.py lean_herdr/workspace/initcmd.py tests/test_bus_canonical_root.py tests/test_initcmd.py tests/test_lite_role.py")
## Task 1: `workspace init` in a worktree, and the role prompt of `lite` (spec sections 2 and 6)

**Interfaces — Produces:** `lean_herdr.adapters.bus.checkout_root(cwd=None) -> Path`, the root of the
checkout `cwd` lies in: a linked worktree's own, else `canonical_root(cwd)`. Errors like
`canonical_root`.

Decisions:

- `workspace_init(root=…)` keeps its meaning: a `root` that is given is written into as it is.
- The refusal comes before anything is written and before the question for a terminal:
  `linked_worktree: --x belongs in the main checkout -- run it in <main>`.
- `lean-md skill install --local` already runs in `root`, so it follows without a change of its own.
- `lite.md` is this repository's own role prompt. No template and no lock entry belongs to it.

### Step 1 — tests

`tests/test_bus_canonical_root.py`:

    diff --git a/tests/test_bus_canonical_root.py b/tests/test_bus_canonical_root.py
    index 171d61a..beced11 100644
    --- a/tests/test_bus_canonical_root.py
    +++ b/tests/test_bus_canonical_root.py
    @@ -3,7 +3,7 @@ from pathlib import Path
     
     import pytest
     
    -from lean_herdr.adapters.bus import canonical_root
    +from lean_herdr.adapters.bus import canonical_root, checkout_root
     
     
     def _git(*args: str, cwd: Path) -> None:
    @@ -80,3 +80,17 @@ def test_no_repository_stays_a_plain_bus_error(tmp_path: Path):
         with pytest.raises(BusError) as caught:
             canonical_root(tmp_path)
         assert not isinstance(caught.value, GitUnusable)
    +
    +
    +def test_checkout_root_is_the_checkout_somebody_stands_in(repo_with_worktree):
    +    for root in repo_with_worktree:
    +        below = root / "a" / "b"
    +        below.mkdir(parents=True)
    +        assert checkout_root(root) == checkout_root(below) == root
    +
    +
    +def test_checkout_root_without_a_repo_raises(tmp_path: Path):
    +    from lean_herdr.adapters.bus import BusError
    +
    +    with pytest.raises(BusError):
    +        checkout_root(tmp_path)

`tests/test_initcmd.py`:

    diff --git a/tests/test_initcmd.py b/tests/test_initcmd.py
    index 7020ce4..d8e58d8 100644
    --- a/tests/test_initcmd.py
    +++ b/tests/test_initcmd.py
    @@ -247,6 +247,72 @@ def test_a_git_that_cannot_answer_stops_init_without_asking_for_git_init(
         assert not (tmp_path / "opencode.jsonc").exists(), "it wrote before checking"
     
     
    +# -- in a linked worktree
    +
    +
    +@pytest.fixture
    +def linked(repo, tmp_path_factory):
    +    """A second worktree of `repo`; the main checkout holds one file of its own."""
    +    (repo / "seed.txt").write_text("seed\n", encoding="utf-8")
    +    path = tmp_path_factory.mktemp("linked") / "feat"
    +    who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
    +    for cmd in (
    +        ["add", "seed.txt"],
    +        [*who, "commit", "-q", "-m", "seed"],
    +        ["worktree", "add", "-q", "-b", "feat", str(path)],
    +    ):
    +        subprocess.run(["git", *cmd], cwd=repo, check=True, timeout=30)
    +    return path
    +
    +
    +def files_of(root):
    +    """Every file of a checkout with its content, without git's own."""
    +    found = (path for path in root.rglob("*") if path.is_file() and ".git" not in path.parts)
    +    return {str(path.relative_to(root)): path.read_bytes() for path in found}
    +
    +
    +@pytest.mark.parametrize("below", ["", "docs/a"])
    +def test_init_in_a_linked_worktree_writes_there_and_nowhere_else(monkeypatch, repo, linked, below):
    +    """The main checkout may stand on another branch, with work of its own in it."""
    +    monkeypatch.setattr("shutil.which", which_stub(True))
    +    before = files_of(repo)
    +    start = linked / below
    +    start.mkdir(parents=True, exist_ok=True)
    +    monkeypatch.chdir(start)
    +    modes: tuple[dict[str, Any], ...] = ({}, {"update": True}, {"force": True})
    +    for flags in modes:
    +        ran_in = []
    +
    +        def runner(cmd, seen=ran_in, **kwargs):
    +            if cmd[:3] == ["lean-md", "skill", "install"]:
    +                seen.append(kwargs["cwd"])
    +            return Completed(stdout="")
    +
    +        answer = workspace_init(runner=runner, **flags)
    +        assert answer["ok"] is True and answer["root"] == str(linked), answer
    +        assert ran_in == [str(linked)] * 2, "`lean-md skill install --local` lands there, too"
    +    assert files_of(linked).keys() == {"seed.txt", str(LOCK_PATH), *LAYOUT.values()}
    +    assert files_of(repo) == before
    +
    +
    +@pytest.mark.parametrize("flag", ["trust_claude", "link_plugin", "approve_hooks"])
    +def test_a_grant_for_the_machine_is_refused_in_a_linked_worktree(monkeypatch, repo, linked, flag):
    +    """Each of the three is given for the main checkout, and every worktree inherits it."""
    +    monkeypatch.setattr("shutil.which", which_stub(True))
    +    monkeypatch.setattr("lean_herdr.workspace.initcmd.trust_root", lambda _root: pytest.fail("ran"))
    +    monkeypatch.chdir(linked)
    +    before = files_of(repo), files_of(linked)
    +    proc = FakeProc(default="")
    +    grant: dict[str, Any] = {flag: True}
    +    answer = workspace_init(update=True, runner=proc, **grant)
    +    name = f"--{flag.replace('_', '-')}"
    +    assert answer == {
    +        "ok": False,
    +        "error": f"linked_worktree: {name} belongs in the main checkout -- run it in {repo}",
    +    }
    +    assert proc.calls == [] and (files_of(repo), files_of(linked)) == before
    +
    +
     def test_every_missing_precondition_becomes_one_line(monkeypatch, repo, tmp_path_factory):
         monkeypatch.setattr("shutil.which", which_stub(True))
         config = tmp_path_factory.mktemp("lean-ctx-no-key")

`tests/test_lite_role.py`:

    diff --git a/tests/test_lite_role.py b/tests/test_lite_role.py
    index d2deae6..403811b 100644
    --- a/tests/test_lite_role.py
    +++ b/tests/test_lite_role.py
    @@ -31,3 +31,12 @@ def test_lite_role_replaces_the_builder_work_line():
         text = read(ROLE)
         assert "Work: TDD, no refactoring outside the order" not in text
         assert "Work: do the exact change the order states. No test-first work." in text
    +
    +
    +def test_lite_role_is_titled_as_itself_and_works_around_no_failed_command():
    +    text = read(ROLE)
    +    assert text.startswith("# Role: Lite\n")
    +    assert (
    +        "When a command fails, report fail with its exact error text; never work around it."
    +        in " ".join(text.split())
    +    )

Run `uv run pytest --continue-on-collection-errors tests/test_bus_canonical_root.py tests/test_initcmd.py tests/test_lite_role.py`.
Expected: 6 failed, 1 error. `tests/test_bus_canonical_root.py` cannot be collected (`ImportError: cannot
import name 'checkout_root'`), and the new tests of the other two files fail.

### Step 2 — implementation

`.lean-ctx/lean-herdr/roles/lite.md`:

    diff --git a/.lean-ctx/lean-herdr/roles/lite.md b/.lean-ctx/lean-herdr/roles/lite.md
    index 8de8d87..1bda73e 100644
    --- a/.lean-ctx/lean-herdr/roles/lite.md
    +++ b/.lean-ctx/lean-herdr/roles/lite.md
    @@ -1,6 +1,6 @@
    -# Role: Builder
    +# Role: Lite
     
    -You write code. Your orders live in the order log, not in the prompt — the
    +You do small mechanical steps. Your orders live in the order log, not in the prompt — the
     prompt is only the doorbell.
     
     ## Scope
    @@ -18,6 +18,8 @@ order leaves a choice open, or asks for more than these steps, do not decide:
     and stop. Never guess. An order outside this scope is never answered with
     `report fail`: `fail` is for an error while executing.
     
    +When a command fails, report fail with its exact error text; never work around it.
    +
     For `setup` steps, commit only when the order asks for a commit. For `implement`
     steps, commit as Sequence 4 says.
     

`README.md`:

    diff --git a/README.md b/README.md
    index c058e17..cb2b9a6 100644
    --- a/README.md
    +++ b/README.md
    @@ -789,6 +789,11 @@ and the Python pack under `.lean-ctx/lean-md/`, and `opencode.jsonc`, `.claude/s
     owners look for them. An existing file is skipped and named in the result;
     `--force` overwrites. It needs a git repository and does not create one.
     
    +Called inside a linked worktree, it writes into that worktree and leaves the main checkout alone;
    +`root` in the answer names the folder. `--trust-claude`, `--link-plugin` and `--approve-hooks` act on
    +the machine for the whole repository: in a worktree they answer `linked_worktree` with the path of the
    +main checkout, and change nothing.
    +
     Several of them carry this project's own commands: `.config/wt.toml` runs them as the pre-merge
     gate, `opencode.jsonc`, `.claude/settings.json` and `.lean-ctx/lean-herdr/claude/builder.json`
     let the builder run the same two first and the task reviewer run them without writing, and the

`lean_herdr/adapters/bus.py`:

    diff --git a/lean_herdr/adapters/bus.py b/lean_herdr/adapters/bus.py
    index 09e1414..b12e7ca 100644
    --- a/lean_herdr/adapters/bus.py
    +++ b/lean_herdr/adapters/bus.py
    @@ -33,22 +33,11 @@ class GitUnusable(BusError):
         """
     
     
    -def canonical_root(cwd: str | Path | None = None) -> Path:
    -    """Repo root of a checkout, even from inside a linked worktree.
    -
    -    `git rev-parse --git-common-dir` points from any worktree at the `.git`
    -    of the main checkout; its parent directory is the root that
    -    lean-ctx canonicalizes a stdio server to anyway. Every
    -    `--project-root` value in the project comes from this function — never from
    -    $PWD, never from a worktree path (B12).
    -
    -    Raises BusError when git answers that this is no repository, and
    -    GitUnusable when git could not be asked at all. Every `main()` with a
    -    BusError rung reports both by name.
    -    """
    +def _rev_parse(option: str, cwd: str | Path | None) -> str:
    +    """The one line `git rev-parse <option>` prints; the errors of canonical_root()."""
         try:
             proc = subprocess.run(
    -            ["git", "rev-parse", "--git-common-dir"],
    +            ["git", "rev-parse", option],
                 cwd=str(cwd) if cwd is not None else None,
                 capture_output=True,
                 text=True,
    @@ -61,12 +50,44 @@ def canonical_root(cwd: str | Path | None = None) -> Path:
             # non-UTF-8 byte in the path is a ValueError nobody else names.
             raise GitUnusable(f"git_unusable: {exc}") from exc
         if proc.returncode != 0:
    -        raise BusError(f"git rev-parse --git-common-dir failed: {proc.stderr.strip()}")
    -    common = Path(proc.stdout.strip())
    +        raise BusError(f"git rev-parse {option} failed: {proc.stderr.strip()}")
    +    return proc.stdout.strip()
    +
    +
    +def _common_dir(cwd: str | Path | None) -> Path:
    +    """The `.git` every worktree of the repository shares."""
    +    common = Path(_rev_parse("--git-common-dir", cwd))
         if not common.is_absolute():
    -        base = Path(cwd) if cwd is not None else Path.cwd()
    -        common = base / common
    -    return common.resolve().parent
    +        common = (Path(cwd) if cwd is not None else Path.cwd()) / common
    +    return common.resolve()
    +
    +
    +def canonical_root(cwd: str | Path | None = None) -> Path:
    +    """Repo root of a checkout, even from inside a linked worktree.
    +
    +    `git rev-parse --git-common-dir` points from any worktree at the `.git`
    +    of the main checkout; its parent directory is the root that
    +    lean-ctx canonicalizes a stdio server to anyway. Every
    +    `--project-root` value in the project comes from this function — never from
    +    $PWD, never from a worktree path (B12).
    +
    +    Raises BusError when git answers that this is no repository, and
    +    GitUnusable when git could not be asked at all. Every `main()` with a
    +    BusError rung reports both by name.
    +    """
    +    return _common_dir(cwd).parent
    +
    +
    +def checkout_root(cwd: str | Path | None = None) -> Path:
    +    """Root of the checkout `cwd` lies in: a linked worktree's own, else canonical_root().
    +
    +    For a command that writes files of the branch it is called on. The errors are those of
    +    canonical_root().
    +    """
    +    common = _common_dir(cwd)
    +    if Path(_rev_parse("--absolute-git-dir", cwd)).resolve() == common:
    +        return common.parent
    +    return Path(_rev_parse("--show-toplevel", cwd)).resolve()
     
     
     REGISTRY_PATH = Path.home() / ".local" / "share" / "lean-ctx" / "agents" / "registry.json"

`lean_herdr/workspace/initcmd.py`:

    diff --git a/lean_herdr/workspace/initcmd.py b/lean_herdr/workspace/initcmd.py
    index 49875f2..b00bb8e 100644
    --- a/lean_herdr/workspace/initcmd.py
    +++ b/lean_herdr/workspace/initcmd.py
    @@ -1,5 +1,8 @@
     """`lean-herdr workspace init` -- write the templates, report the rest.
     
    +It writes into the checkout it is called in, a linked worktree included: the files belong to
    +the branch that stands there.
    +
     Two rules run through everything here.
     
     The first: an existing file is NEVER overwritten without --force -- or
    @@ -19,7 +22,8 @@ machine-wide grant `init` makes, and only on the flag (`dialogs.trust_root`,
     one key in claude's own state file). `--update --link-plugin` is the other such
     gesture: `herdr plugin unlink`, then `link`, only on the flag (`_relink_plugin`); so is
     `--update --approve-hooks`: `wt config approvals add` after a typed "y" in a terminal
    -(`_approve_hooks`). Two more exceptions, both inside the
    +(`_approve_hooks`). All three are given for the main checkout, so a linked worktree refuses
    +them. Two more exceptions, both inside the
     rule's intent. The warm-up
     (`_warm_opencode`) changes nothing on the machine, only opencode's own cache for
     this project, and it is aborted on purpose. `lean-md skill install`
    @@ -36,7 +40,7 @@ import sys
     from pathlib import Path
     from typing import Any
     
    -from lean_herdr.adapters.bus import BusError, GitUnusable, canonical_root
    +from lean_herdr.adapters.bus import BusError, GitUnusable, canonical_root, checkout_root
     from lean_herdr.adapters.dialogs import trust_root
     from lean_herdr.settings import (
         SettingsError,
    @@ -349,7 +353,11 @@ def workspace_init(
         approve_hooks: bool = False,
         runner: Any = subprocess.run,
     ) -> dict[str, Any]:
    -    """Write the templates into this project, and lock what landed. Never raises.
    +    """Write the templates into this checkout, and lock what landed. Never raises.
    +
    +    `root` in the answer is the folder written into: the linked worktree the call came from, or the
    +    main checkout. The three grants act on the machine for the whole repository, so in a linked
    +    worktree they answer `linked_worktree` with the main checkout's path, and nothing is written.
     
         No git repository: a hard stop with a named next step. `init` does not
         run `git init` itself -- that is a gesture belonging to the human.
    @@ -377,12 +385,6 @@ def workspace_init(
             return {"ok": False, "error": "usage_error: --link-plugin needs --update"}
         if approve_hooks and not update:
             return {"ok": False, "error": "usage_error: --approve-hooks needs --update"}
    -    # Before any file is written or any command runs: no human, no grant.
    -    if approve_hooks and not sys.stdin.isatty():
    -        return {
    -            "ok": False,
    -            "error": "--approve-hooks needs a terminal (no TTY) -- nothing changed",
    -        }
         if lang is not None and lang not in LANGS:
             return {
                 "ok": False,
    @@ -397,14 +399,38 @@ def workspace_init(
                         "._/=+,@- only, starting with a letter or digit, no trailing space"
                     ),
                 }
    +    asked = [
    +        flag
    +        for flag, given in (
    +            ("--trust-claude", trust_claude),
    +            ("--link-plugin", link_plugin),
    +            ("--approve-hooks", approve_hooks),
    +        )
    +        if given
    +    ]
         try:
    -        base = root if root is not None else canonical_root()
    +        base = root if root is not None else checkout_root()
    +        if asked and checkout_root(base) != (main := canonical_root(base)):
    +            return {
    +                "ok": False,
    +                "error": (
    +                    f"linked_worktree: {' and '.join(asked)} "
    +                    f"{'belongs' if len(asked) == 1 else 'belong'} in the main checkout "
    +                    f"-- run it in {main}"
    +                ),
    +            }
         except GitUnusable as exc:
             # BEFORE BusError, whose subclass it is: a git that cannot answer read
             # as `not_a_git_repo: run git init` sends the operator to the wrong repair.
             return {"ok": False, "error": f"init_stopped: {exc}"}
         except BusError:
             return {"ok": False, "error": "not_a_git_repo: run `git init` first"}
    +    # Before any file is written or any command runs: no human, no grant.
    +    if approve_hooks and not sys.stdin.isatty():
    +        return {
    +            "ok": False,
    +            "error": "--approve-hooks needs a terminal (no TTY) -- nothing changed",
    +        }
     
         # A symlink on the lock's way is the escape `_place` refuses for a template:
         # the lock is then neither read nor written, the values come from the flags

Run the same command again. Expected: PASS.

@call verify(.lean-ctx/lean-herdr/roles/lite.md README.md lean_herdr/adapters/bus.py lean_herdr/workspace/initcmd.py tests/test_bus_canonical_root.py tests/test_initcmd.py tests/test_lite_role.py)
@call gate(lean_herdr/adapters/bus.py lean_herdr/workspace/initcmd.py tests/test_bus_canonical_root.py tests/test_initcmd.py tests/test_lite_role.py)
@call commit(".lean-ctx/lean-herdr/roles/lite.md README.md lean_herdr/adapters/bus.py lean_herdr/workspace/initcmd.py tests/test_bus_canonical_root.py tests/test_initcmd.py tests/test_lite_role.py", "fix(init): write into the worktree init is called in")
@phase-end

@phase "task-2"
@call route(implement, core, "README.md lean_herdr/llm/llm.py lean_herdr/plan/adopt.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/rendering.py lean_herdr/plan/target.py tests/gitrepo.py tests/test_llm.py tests/test_plancmd.py tests/test_rendering.py tests/test_target.py")
## Task 2: a brief gives the plan back character by character (spec section 3)

**Interfaces — Produces:** in the new `lean_herdr/plan/rendering.py` `BriefError`, `Unavailable`,
`render(cwd, path, *, phase=None, runner=…) -> str` and
`faults(root, path, text, phases, *, runner=…) -> [(phase, line, message)]`; `plan.render_findings`,
`plan.load_plan(…, rendered=False)`, `plancmd.next_answer(…, rendered=False)`;
`target.of_checkout(cwd, *, runner=…) -> str | None`. `plancmd` still offers `BriefError` and `render`
under their names.

Measured on 2026-12-31 with lean-md 0.2.4, exit code 0 in every case:

- In a fence, `@name` at the start of a line or behind `+` and blanks is evaluated, and every `{{ … }}`.
  What cannot be evaluated becomes a comment.
- A block indented by four spaces arrives as it is. That is why this plan uses such blocks.
- A macro that fails ends the text with the line `PHASE_ABORTED "<phase>" at @call (line N): …`.
- Rendering takes up to half a second for each phase of a long plan.

Decisions:

- Point 1 of the spec is solved whole, by tokens. So the way out of point 4 is not needed, and the role
  prompt of the plan writer stays as it is.
- One line becomes one token, so line numbers in lean-md's messages keep their meaning. The copy that is
  rendered lies outside the worktree; imports resolve against the working directory.
- A plan may quote such a message: quotes are swapped as well, so only lean-md's own markers count.
  `<!-- lmd: WARNING … -->` is no error.
- Neither are the two notes on an `@read` lean-md cannot serve, `<!-- lmd:@read fallback=… -->` and
  `<!-- lmd:@read unavailable: … -->`. No line of the plan is lost there, and the note tells the worker
  what is missing. An earlier task may have moved the file, and `plan check` renders in the main checkout,
  where a file of the branch does not exist. Every other comment stays an error, and so does
  `PHASE_ABORTED`, also from an `@read` without a path.
- `plan check`, `plan next` and `plan adopt` render every phase. The board asks `next_answer` without
  `rendered`: it has four seconds for all runs.
- The brief template `briefs/implement.lmd.md` still says `wt step diff` alone. It may not change on this
  branch, so `plan brief` adds the section `## Your change`, which names the commit the order began on.
- `llm prereview` without `--base` withholds its ruling (`skipped`, `no_base`) when the target cannot be
  read. Measured from the default branch it would reject foreign commits.

### Step 1 — tests

`tests/gitrepo.py`:

    diff --git a/tests/gitrepo.py b/tests/gitrepo.py
    index c16a8c9..973104f 100644
    --- a/tests/gitrepo.py
    +++ b/tests/gitrepo.py
    @@ -70,7 +70,9 @@ class GitRepo:
             return head
     
         def __call__(self, cmd, **kwargs):
    -        """`subprocess.run` for the code under test: git is real, `lean-md outline` is not."""
    +        """`subprocess.run` for the code under test: git is real, lean-md is not."""
    +        if cmd[:2] == ["lean-md", "render"]:
    +            return Completed(stdout="rendered\n")
             if cmd[0] == "lean-md":
                 data = BROKEN if kwargs["input"] == "broken" else CLEAN
                 return Completed(stdout=json.dumps(data))

`tests/test_llm.py`:

    diff --git a/tests/test_llm.py b/tests/test_llm.py
    index c5f1ead..03feadd 100644
    --- a/tests/test_llm.py
    +++ b/tests/test_llm.py
    @@ -22,7 +22,7 @@ import pytest
     
     from lean_herdr.adapters import openrouter
     from lean_herdr.llm import llm
    -from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH, LlmSettings
    +from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH, LlmSettings, SettingsError
     from tests.doubles import Completed
     
     #: Every generate() call in here passes `settings=` explicitly. Without
    @@ -1059,8 +1059,9 @@ def test_the_absent_prereview_flags_stay_none_and_the_defaults_differ(monkeypatc
     
         monkeypatch.setattr(llm, "wt_diff", fake_wt_diff)
         monkeypatch.setattr(llm, "prereview", fake_prereview)
    +    monkeypatch.setattr("lean_herdr.plan.target.of_checkout", lambda cwd: f"target of {cwd}")
         assert llm.main(["prereview"]) == 0
    -    assert fetched == {"path": ".", "base": None, "timeout_s": llm.DIFF_TIMEOUT_S}
    +    assert fetched == {"path": ".", "base": "target of .", "timeout_s": llm.DIFF_TIMEOUT_S}
         assert judged_with["order"] == ""
         assert judged_with["model"] is None
         assert judged_with["effort"] is None
    @@ -1171,6 +1172,19 @@ def test_the_cli_skips_a_base_that_is_no_commit_and_never_reaches_wt(monkeypatch
         assert "--base" in captured.err
     
     
    +def test_the_cli_judges_nothing_when_the_target_cannot_be_read(monkeypatch, capsys):
    +    """Measured from the default branch, the judge would reject foreign commits."""
    +
    +    def broken(_cwd):
    +        raise SettingsError("land.repo.work: expected a name")
    +
    +    monkeypatch.setattr("lean_herdr.plan.target.of_checkout", broken)
    +    monkeypatch.setattr(llm, "wt_diff", lambda *a, **kw: pytest.fail("no base, no diff"))
    +    assert llm.main(["prereview", "--order", "x"]) == 0
    +    captured = capsys.readouterr()
    +    assert captured.out == "skipped\nno_base\n" and "land.repo.work" in captured.err
    +
    +
     def test_the_cli_takes_base_and_plan(monkeypatch):
         fetched: dict[str, object] = {}
         judged_with: dict[str, object] = {}

`tests/test_plancmd.py`:

    diff --git a/tests/test_plancmd.py b/tests/test_plancmd.py
    index b23135b..e7d408d 100644
    --- a/tests/test_plancmd.py
    +++ b/tests/test_plancmd.py
    @@ -439,14 +439,18 @@ def brief(orders, task_id, repo, *, data=None):
     
     
     def test_an_implement_brief_is_the_brief_the_task_and_the_order(tmp_path):
    -    order(tmp_path, "o-1", "implement", task="2")
    +    order(tmp_path, "o-1", "implement", task="2", start="aaa1111")
         repo = Repo()
         assert brief(tmp_path, "o-1", repo) == (
             "<.lean-ctx/lean-herdr/briefs/implement.lmd.md>\n\n"
             f"<{PLAN_FILE} --phase constraints>\n\n"
             f"<{PLAN_FILE} --phase task-2>\n\n"
    +        "## Your change\n\n"
    +        "`wt step diff aaa1111` shows what you changed since this order began. Use it wherever this "
    +        "brief says `wt step diff`: without a commit it shows the whole branch, and measures it from "
    +        "the default branch.\n\n"
             "## Order\n\n"
    -        "o-1  [created]  <- orch\n"
    +        "o-1  [working]  <- orch\n"
             "implement of plan shop"
         )
         assert {cwd for _cmd, cwd in repo.calls} == {"/wt/shop"}
    @@ -467,6 +471,7 @@ def test_a_branch_implement_brief_carries_the_constraints_and_the_findings_it_an
         assert "--phase task-" not in text
         assert "after: o-1 (builder-plan-shop, completed)" in text
         assert "app/main.py leaks a debug print" in text
    +    assert "`wt step diff main` shows what you changed" in text, "no start head on this order"
     
     
     def test_a_task_review_diffs_from_the_start_head_of_the_first_implement_round(tmp_path):
    @@ -555,9 +560,12 @@ def test_renders_run_in_the_worktree_and_the_plan_is_read_in_the_root(tmp_path):
         repo = Repo({f"plan/shop:{PLAN_FILE}": "clean"}, {"clean": CLEAN})
         brief(tmp_path, "o-1", repo)
         brief(tmp_path, "o-2", repo)
    -    renders = {cwd for cmd, cwd in repo.calls if cmd[:2] == ["lean-md", "render"]}
    +    renders = {(cwd, cmd[2]) for cmd, cwd in repo.calls if cmd[:2] == ["lean-md", "render"]}
         others = {cwd for cmd, cwd in repo.calls if cmd[:2] != ["lean-md", "render"]}
    -    assert renders == {"/wt/shop"}
    +    briefs = ".lean-ctx/lean-herdr/briefs"
    +    named = {PLAN_FILE, f"{briefs}/review.lmd.md", f"{briefs}/plan-review.lmd.md"}
    +    assert {path for cwd, path in renders if cwd == "/wt/shop"} == named
    +    assert {cwd for cwd, path in renders if path not in named} == {"/repo"}, "`plan check` alone"
         assert others == {"/repo"}
         kinds = {tuple(cmd[:2]) for cmd, _cwd in repo.calls}
         assert {("git", "show"), ("lean-md", "outline"), ("git", "rev-parse"), ("git", "diff")} <= kinds

`tests/test_rendering.py`:

    diff --git a/tests/test_rendering.py b/tests/test_rendering.py
    new file mode 100644
    index 0000000..8d5d730
    --- /dev/null
    +++ b/tests/test_rendering.py
    @@ -0,0 +1,265 @@
    +"""What a plan shows as code reaches the brief as it stands, and nothing lean-md failed on does."""
    +
    +import re
    +import shutil
    +import subprocess
    +from pathlib import Path
    +
    +import pytest
    +
    +from lean_herdr.plan.plan import plan_path
    +from lean_herdr.plan.plancmd import check_result, next_answer, next_result, plan_orders
    +from lean_herdr.plan.rendering import BriefError, render
    +from tests.doubles import Completed
    +from tests.test_plancmd import Repo, _call, _phase, order
    +
    +#: The three spellings lean-md 0.2.4 loses in a fence, and what stands around such lines.
    +CODE = """\
    +```diff
    +     @cached
    ++    @property
    ++    def name(self):
    ++        return f"{{ self.first }} {last}"
    +```
    +
    +~~~python
    +@dataclass
    +class Row:
    +
    +    @property
    +    def cell(self): ...
    +~~~
    +"""
    +TASK = f'# Task 1\n@call route(implement, core, "a.py")\nrun {{{{ test_cmd }}}}\n\n{CODE}'
    +PLAN = f"""\
    +@lean-md
    +@phase "constraints"
    +Rules
    +@phase-end
    +@phase "lanes"
    +@call lane(core, "")
    +@phase-end
    +@phase "task-1"
    +{TASK}@phase-end
    +"""
    +ERROR = '<!-- lmd:{{{{ }}}} eval err: Variable identifier is not bound to anything by context: "{}". -->'
    +#: What stands in the place of `@read gone.py mode=…` when there is no such file, by mode.
    +NOTES = {
    +    "signatures": (
    +        "<!-- lmd:@read fallback=ctx_outline (ctx_read failed: file not found: gone.py) -->\n"
    +        "ERROR: Cannot read gone.py: No such file or directory (os error 2)"
    +    ),
    +    "anchored": (
    +        "<!-- lmd:@read unavailable: no session-free substitute for mode=anchored; cause: … -->\n"
    +        '>   Read it yourself: ctx_read(path="gone.py", mode="anchored")'
    +    ),
    +}
    +
    +
    +#: The one variable the double knows.
    +KNOWN = {"test_cmd": "uv run pytest"}
    +
    +
    +class LeanMd:
    +    """lean-md 0.2.4 as far as a brief can see it: it evaluates fences too, and exits 0."""
    +
    +    def __init__(self):
    +        self.files = []
    +
    +    def __call__(self, cmd, **kwargs):
    +        assert cmd[:2] == ["lean-md", "render"] and cmd[-1] == "--consumer=ai"
    +        file = Path(kwargs["cwd"]) / cmd[2]
    +        self.files.append(file)
    +        text = file.read_text(encoding="utf-8")
    +        if "--phase" in cmd:
    +            wanted = re.search(
    +                rf'^@phase "{cmd[4]}"\n(.*?)^@phase-end$', text, re.MULTILINE | re.DOTALL
    +            )
    +            if wanted is None:
    +                return Completed(returncode=1, stderr=f'{file}: PhaseNotFound("{cmd[4]}")\n')
    +            text = wanted[1]
    +        text = re.sub(r"^@call (\w+)\(.*\)$", r"macro \1", text, flags=re.MULTILINE)
    +        text = re.sub(
    +            r"^@read \S+ mode=(\w+)$", lambda hit: NOTES[hit[1]], text, flags=re.MULTILINE
    +        )
    +        text = re.sub(
    +            r"^(?:([+-])\s+)?@(\w+)$", lambda hit: ERROR.format(hit[2]), text, flags=re.MULTILINE
    +        )
    +        text = re.sub(
    +            r"\{\{ ([\w.]+) \}\}",
    +            lambda hit: KNOWN.get(hit[1]) or ERROR.format(hit[1]),
    +            text,
    +        )
    +        return Completed(stdout=text)
    +
    +
    +def worktree(tmp_path, text):
    +    path = tmp_path / plan_path("shop")
    +    path.parent.mkdir(parents=True)
    +    path.write_text(text, encoding="utf-8")
    +    return tmp_path
    +
    +
    +def task_1(cwd, runner):
    +    return render(cwd, plan_path("shop"), phase="task-1", runner=runner)
    +
    +
    +def test_code_arrives_as_the_plan_shows_it_and_the_rest_is_still_evaluated(tmp_path):
    +    lean_md = LeanMd()
    +    text = task_1(worktree(tmp_path, PLAN), lean_md)
    +    assert text == f"# Task 1\nmacro route\nrun uv run pytest\n\n{CODE}".strip()
    +    (file,) = lean_md.files
    +    assert not file.exists() and not file.is_relative_to(tmp_path), (
    +        "no file is left in the worktree"
    +    )
    +
    +
    +def test_a_text_without_code_is_rendered_where_it_stands(tmp_path):
    +    lean_md = LeanMd()
    +    cwd = worktree(tmp_path, PLAN.replace(CODE, ""))
    +    task_1(cwd, lean_md)
    +    assert lean_md.files == [cwd / plan_path("shop")]
    +
    +
    +@pytest.mark.parametrize(
    +    ("line", "says"),
    +    [
    +        ("@cache", 'eval err: Variable identifier is not bound to anything by context: "cache".'),
    +        ("```python\n@cache", '"cache".'),
    +        ("PHASE_ABORT", 'PHASE_ABORTED "task-1" at @call (line 3): resolve: macro not found: x'),
    +    ],
    +    ids=["prose", "a-fence-nobody-closes", "aborted"],
    +)
    +def test_a_line_lean_md_lost_costs_the_brief(tmp_path, line, says):
    +    """A macro that fails ends the phase with a line on stdout, and exit 0 as well."""
    +
    +    def runner(cmd, **kwargs):
    +        done = LeanMd()(cmd, **kwargs)
    +        done.stdout = done.stdout.replace("PHASE_ABORT", says)
    +        return done
    +
    +    text = PLAN.replace(CODE, f"{line}\n")
    +    with pytest.raises(BriefError) as caught:
    +        task_1(worktree(tmp_path, text), runner)
    +    message = str(caught.value)
    +    assert message.startswith(f"render_failed: {plan_path('shop')} --phase task-1: ")
    +    assert message.endswith(says) and "-->" not in message
    +
    +
    +@pytest.mark.parametrize("quote", [ERROR.format("x"), "`<!-- lmd render error: x -->`"])
    +def test_a_quoted_error_is_text(tmp_path, quote):
    +    text = PLAN.replace(CODE, f"It says {quote} there.\n    {quote}\n")
    +    assert task_1(worktree(tmp_path, text), LeanMd()).count(quote) == 2
    +
    +
    +@pytest.mark.parametrize(("mode", "note"), NOTES.items(), ids=NOTES)
    +def test_a_file_that_is_gone_costs_no_brief(tmp_path, mode, note):
    +    """An earlier task may have moved it: the note says so, and the rest of the phase is there."""
    +    text = PLAN.replace(CODE, f"@read gone.py mode={mode}\nafter\n")
    +    cwd = worktree(tmp_path, text)
    +    assert task_1(cwd, LeanMd()).endswith(f"{note}\nafter")
    +    (cwd / plan_path("shop")).write_text(text.replace("after\n", "@cache\n"), encoding="utf-8")
    +    with pytest.raises(BriefError, match='eval err: .*"cache"'):
    +        task_1(cwd, LeanMd())
    +
    +
    +def test_a_failing_lean_md_names_the_plan_and_not_the_copy(tmp_path):
    +    cwd = worktree(tmp_path, PLAN)
    +    with pytest.raises(BriefError) as caught:
    +        render(cwd, plan_path("shop"), phase="task-9", runner=LeanMd())
    +    name = f"{plan_path('shop')} --phase task-9"
    +    assert str(caught.value) == f'render_failed: {name}: {name}: PhaseNotFound("task-9")'
    +
    +
    +# -- `plan check`
    +
    +
    +def plan_runner(text, lean_md, ref="plan/shop"):
    +    """git and lean-md for a plan that stands on its branch alone, not in the checkout."""
    +    lines = text.splitlines()
    +    calls = {"lanes": [_call("lane", 6, "core", "")]}
    +    calls["task-1"] = [_call("route", 10, "implement", "core", "a.py")]
    +    found = [(line[8:-1], n) for n, line in enumerate(lines, 1) if line.startswith('@phase "')]
    +    outline = {"phases": [_phase(name, name, n, *calls.get(name, [])) for name, n in found]}
    +    files = {f"{name}:{plan_path('shop')}": text for name in (ref, "plan/shop")}
    +    repo = Repo(files, {text: outline})
    +
    +    def runner(cmd, **kwargs):
    +        return (lean_md if cmd[:2] == ["lean-md", "render"] else repo)(cmd, **kwargs)
    +
    +    return runner
    +
    +
    +def check(tmp_path, text, lean_md=None):
    +    return check_result(tmp_path, "shop", {}, runner=plan_runner(text, lean_md or LeanMd()))
    +
    +
    +def test_check_renders_every_phase_and_a_good_plan_has_no_error(tmp_path):
    +    lean_md = LeanMd()
    +    assert check(tmp_path, PLAN, lean_md)["ok"] is True
    +    assert len(lean_md.files) == 3
    +
    +
    +def test_check_names_the_phase_and_the_line_of_every_loss(tmp_path):
    +    text = PLAN.replace("Rules\n", "Rules\n{{ gone }}\n").replace(CODE, f"{CODE}\n@dataclass\n")
    +    answer = check(tmp_path, text)
    +    lines = text.splitlines()
    +    assert answer["ok"] is False
    +    assert [(e["kind"], e["phase"], lines[e["line"] - 1]) for e in answer["errors"]] == [
    +        ("render_failed", "constraints", "{{ gone }}"),
    +        ("render_failed", "task-1", "@dataclass"),
    +    ]
    +    assert answer["errors"][1]["line"] > lines.index("@dataclass") + 1, "not the one in the code"
    +    assert answer["errors"][0]["message"].startswith("{{ }} eval err: ")
    +
    +
    +@pytest.mark.parametrize("mode", NOTES)
    +def test_check_takes_a_plan_whose_file_only_the_branch_has(tmp_path, mode):
    +    """It renders in the main checkout, the brief in the worktree of the run."""
    +    text = PLAN.replace("Rules\n", f"Rules\n@read gone.py mode={mode}\n")
    +    answer = check(tmp_path, text)
    +    assert answer["ok"] is True and answer["errors"] == []
    +
    +
    +def test_next_sends_a_plan_back_the_brief_would_lose_a_line_of_and_the_board_does_not_render(
    +    tmp_path,
    +):
    +    """A phase of a long plan takes lean-md up to half a second, all runs of the board have four."""
    +    log = tmp_path / "orders"
    +    order(log, "o-1", "plan", spec="docs/specs/x.md", done="eee1111")
    +    lean_md = LeanMd()
    +    runner = plan_runner(PLAN.replace("Rules\n", "@gone\n"), lean_md, ref="eee1111")
    +    answer = next_result(tmp_path, "shop", {}, orders_dir=log, runner=runner)
    +    assert (answer["step"], answer["round"]) == ("plan", 2) and lean_md.files
    +    lean_md.files.clear()
    +    orders = plan_orders("shop", orders_dir=log)
    +    assert next_answer(tmp_path, "shop", {}, orders, runner=runner)[0]["step"] == "plan-review"
    +    assert lean_md.files == []
    +
    +
    +def test_a_lean_md_that_cannot_run_is_no_error_of_the_plan(tmp_path):
    +    def broken(cmd, **kwargs):
    +        raise subprocess.TimeoutExpired(cmd, 1)
    +
    +    answer = check(tmp_path, PLAN, broken)
    +    assert answer["ok"] is False and answer["error"].startswith("config_error: lean-md render ")
    +
    +
    +@pytest.mark.integration
    +def test_the_real_lean_md_keeps_the_code(tmp_path):
    +    if shutil.which("lean-md") is None:
    +        pytest.skip("no lean-md on PATH")
    +    head = '@lean-md\nconsumer: ai\n\n@phase "task-1"\n'
    +    cwd = worktree(tmp_path, f"{head}# Task 1\n\n{CODE}@phase-end\n")
    +    assert CODE.strip() in task_1(cwd, subprocess.run)
    +
    +
    +@pytest.mark.integration
    +@pytest.mark.parametrize(("mode", "note"), NOTES.items(), ids=NOTES)
    +def test_the_real_lean_md_writes_these_notes(tmp_path, mode, note):
    +    if shutil.which("lean-md") is None:
    +        pytest.skip("no lean-md on PATH")
    +    head = '@lean-md\nconsumer: ai\n\n@phase "task-1"\n'
    +    text = f"{head}@read gone.py mode={mode}\n\nafter\n@phase-end\n"
    +    answer = task_1(worktree(tmp_path, text), subprocess.run)
    +    assert note.split("(")[0].split("mode=")[0] in answer and answer.endswith("after")

`tests/test_target.py`:

    diff --git a/tests/test_target.py b/tests/test_target.py
    index 520ecf8..2de72e8 100644
    --- a/tests/test_target.py
    +++ b/tests/test_target.py
    @@ -16,7 +16,7 @@ from lean_herdr.plan.adopt import adopt
     from lean_herdr.plan.landcfg import LandSettings, land_settings
     from lean_herdr.plan.plan import PlanError
     from lean_herdr.plan.plancmd import compose_brief, next_result, prereview_input
    -from lean_herdr.plan.target import for_worktree, of_run, plan_orders, resolve
    +from lean_herdr.plan.target import for_worktree, of_checkout, of_run, plan_orders, resolve
     from lean_herdr.settings import SettingsError, project_settings, settings_for
     from tests.doubles import Completed, write_vault
     from tests.gitrepo import SPEC, GitRepo
    @@ -264,6 +264,22 @@ def test_a_runs_branch_starts_from_its_target_and_a_single_one_as_ever(world):
         assert for_worktree(world.root, None, None) == ("dev", "@")
     
     
    +def test_a_checkout_is_measured_from_the_target_of_its_run(world, tmp_path):
    +    tree = tmp_path / "tree"
    +    world.repo.git("worktree", "add", "-q", str(tree), "plan/shop")
    +    assert of_checkout(tree) == "dev", "a run without an order goes to the work branch"
    +    world.repo.git("branch", "feat/big")
    +    world.cards("#branch/feat/big", "#branch/feat/big")
    +    world.order()
    +    assert of_checkout(tree) == of_checkout(tree / "docs") == "feat/big"
    +    assert of_checkout(world.root) == "dev", "no run, so the work branch"
    +
    +
    +def test_without_the_work_branch_nobody_named_one(world):
    +    world.repo.git("branch", "-D", "dev")
    +    assert of_checkout(world.root) is None
    +
    +
     def test_the_order_names_branch_target_and_worktree(world, tmp_path):
         tree = tmp_path / "tree"
         world.repo.git("worktree", "add", "-q", str(tree), "plan/shop")

Run `uv run pytest --continue-on-collection-errors tests/test_llm.py tests/test_plancmd.py tests/test_rendering.py tests/test_target.py`.
Expected: 5 failed, 2 errors. `tests/test_rendering.py` and `tests/test_target.py` cannot be collected
(`ModuleNotFoundError: No module named 'lean_herdr.plan.rendering'`, `ImportError: cannot import name
'of_checkout'`); three tests of `tests/test_plancmd.py` and two of `tests/test_llm.py` fail.

### Step 2 — implementation

`README.md`:

    diff --git a/README.md b/README.md
    index cb2b9a6..db7540c 100644
    --- a/README.md
    +++ b/README.md
    @@ -59,7 +59,8 @@ A spec becomes a plan, and the plan runs task by task, serially, on one branch `
     1. You tell the orchestrator: "Plan spec `docs/specs/<…>.md` as `<slug>` and run it".
     2. `plan`: the plan writer writes `docs/lean-md/plans/<slug>.lmd.md` from
        `.lean-ctx/lean-md/herdr-plan-template.lmd.md` and commits it, and `lean-herdr plan check <slug>`
    -   holds it to the rules. A small model pre-reviews it against the spec.
    +   holds it to the rules and renders every phase as a brief does: a line lean-md cannot evaluate is
    +   `render_failed`, with its phase and line. A small model pre-reviews the plan against the spec.
     3. `plan-review`: the plan reviewer rules on it.
     4. Per task: `implement` on the work its `route` names, then `review` of exactly that task's
        change -- `wt step diff` from the head the task started on.
    @@ -69,7 +70,8 @@ A spec becomes a plan, and the plan runs task by task, serially, on one branch `
     
     `lean-herdr plan next <slug>` names each step from the order log, so the orchestrator counts
     nothing. Two failed checks or two rejections in a row end in an escalation. Every worker
    -fetches its brief with `lean-herdr plan brief --task o-…`.
    +fetches its brief with `lean-herdr plan brief --task o-…`. What the plan shows in a code block stands
    +in the brief character by character; the text around it may use variables and `@call`.
     
     A plan you wrote yourself, or in a planning session of your own, needs neither step 2 nor step 3.
     Commit it on `plan/<slug>`, approve it, and tell the orchestrator "Run plan `<slug>`":
    @@ -458,6 +460,9 @@ The same judgement by hand, without creating an order:
     
         lean-herdr llm prereview -C <worktree> --order "<what it was supposed to do>"
     
    +Without `--base` it judges what the worktree changes against the target of its run, or against the
    +`work` branch of `[land.<repo>]` outside a run.
    +
     Exit 1 on a rejection, and on nothing else -- 0 on `pass` and on `skipped`,
     including the `skipped` a failure of its own machinery produces. Leave
     `--order` out and it declines to judge at all: an empty order would invite a

`lean_herdr/llm/llm.py`:

    diff --git a/lean_herdr/llm/llm.py b/lean_herdr/llm/llm.py
    index 4ced336..58c6084 100644
    --- a/lean_herdr/llm/llm.py
    +++ b/lean_herdr/llm/llm.py
    @@ -593,7 +593,7 @@ def wt_diff(
         the set `wt merge` would take. `git diff` alone would miss the
         committed part, `git diff main...` the untracked one.
     
    -    `base` diffs since that commit instead of since branching: in plan mode one task's
    +    `base`, a commit or a branch, takes the place of the default branch: in plan mode one task's
         changes, without the plan commit and the tasks before it.
     
         Untracked is also why the decode is lenient: a single latin-1 file
    @@ -751,6 +751,21 @@ def prereview_result(
         return {"prereview": ruling, "prereview_note": note}
     
     
    +def _own_target(path: str) -> str | None:
    +    """What the change at `path` is measured from when nobody names a base. None: ask `wt`.
    +
    +    A settings file or an order log nobody can read is an error of its own: the default branch
    +    would bring in foreign commits, and the judge would reject them.
    +    """
    +    # On the call: `generate` runs on every commit and needs none of it.
    +    from lean_herdr.plan.target import of_checkout
    +
    +    try:
    +        return of_checkout(Path(path))
    +    except BusError:
    +        return None  # `wt` says itself that this is no repository.
    +
    +
     def _positive_seconds(text: str) -> float:
         """A timeout has to bound something, and zero or less bounds nothing.
     
    @@ -786,7 +801,8 @@ def build_parser() -> argparse.ArgumentParser:
         p.add_argument(
             "--base",
             default=None,
    -        help="prereview: diff since this commit instead of since branching",
    +        help="prereview: diff since this commit instead of since the run's target, or the work "
    +        "branch of [land.<repo>] outside a run",
         )
         p.add_argument(
             "--plan",
    @@ -886,7 +902,13 @@ def main(argv: list[str] | None = None) -> int:
             skip = _skip("bad_base")
             sys.stdout.write(f"{skip['prereview']}\n{skip['prereview_note']}\n")
             return 0
    -    diff = wt_diff(args.path, base=args.base, timeout_s=args.timeout or DIFF_TIMEOUT_S)
    +    try:
    +        base = args.base or _own_target(args.path)
    +    except Exception as exc:  # noqa: BLE001 -- a withheld ruling, never a traceback
    +        print(f"lean-herdr llm: no base: {exc}", file=sys.stderr)
    +        sys.stdout.write("skipped\nno_base\n")
    +        return 0
    +    diff = wt_diff(args.path, base=base, timeout_s=args.timeout or DIFF_TIMEOUT_S)
         if diff is None:
             # `skipped`, exactly as prereview_result() answers the same cause
             # on the --await path: one failure, one ruling, whichever entry

`lean_herdr/plan/adopt.py`:

    diff --git a/lean_herdr/plan/adopt.py b/lean_herdr/plan/adopt.py
    index d4c244b..1b90d43 100644
    --- a/lean_herdr/plan/adopt.py
    +++ b/lean_herdr/plan/adopt.py
    @@ -103,7 +103,9 @@ def _adopt(
         if object_at(root, f"{head}:{path}", runner=runner) is None:
             return _refused("no_plan", f"{branch} carries no {path}")
         # The commit, not the branch: what was checked is what gets approved.
    -    plan = load_plan(root, slug, data, ref=head, merged=target.merged_in, runner=runner)
    +    plan = load_plan(
    +        root, slug, data, ref=head, merged=target.merged_in, rendered=True, runner=runner
    +    )
         if plan.errors:
             why = f"plan check finds {len(plan.errors)} errors in {path}"
             return _refused("check_failed", why, errors=[error.as_json() for error in plan.errors])

`lean_herdr/plan/plan.py`:

    diff --git a/lean_herdr/plan/plan.py b/lean_herdr/plan/plan.py
    index 3becc07..5f346a4 100644
    --- a/lean_herdr/plan/plan.py
    +++ b/lean_herdr/plan/plan.py
    @@ -15,6 +15,7 @@ from dataclasses import dataclass, field, replace
     from pathlib import Path
     from typing import Any
     
    +from lean_herdr.plan.rendering import Unavailable, faults
     from lean_herdr.settings import STAGES, SettingsError, role_for_work
     
     PLANS_DIR = "docs/lean-md/plans"
    @@ -446,6 +447,25 @@ def branch_findings(
         return errors
     
     
    +def render_findings(
    +    root: Path, slug: str, text: str, data: dict[str, Any], *, runner: Any = subprocess.run
    +) -> list[Finding]:
    +    """Every phase the way `plan brief` renders it: one lean-md fails on is an error here.
    +
    +    PlanError when lean-md cannot be asked.
    +    """
    +    phases = [
    +        (str(phase.get("name", "")), int(phase.get("line") or 1))
    +        for phase in data["phases"]
    +        if isinstance(phase, dict)
    +    ]
    +    try:
    +        found = faults(root, plan_path(slug), text, phases, runner=runner)
    +    except Unavailable as exc:
    +        raise PlanError(f"config_error: lean-md render unavailable: {exc}") from exc
    +    return [Finding("render_failed", message, line, phase) for phase, line, message in found]
    +
    +
     def load_plan(
         root: Path,
         slug: str,
    @@ -453,12 +473,20 @@ def load_plan(
         *,
         ref: str | None = None,
         merged: Sequence[str] = MAIN,
    +    rendered: bool = False,
         runner: Any = subprocess.run,
     ) -> Plan:
    -    """Read, outline and check one plan. Raises PlanError when it cannot be read at all."""
    +    """Read, outline and check one plan. Raises PlanError when it cannot be read at all.
    +
    +    `rendered` renders every phase, too. Only for a caller that answers whether the plan is good:
    +    it takes lean-md up to half a second for each phase of a long plan.
    +    """
         found, text = read_source(root, slug, ref=ref, merged=merged, runner=runner)
    -    plan = structure(slug, found, outline(root, text, runner=runner))
    +    outlined = outline(root, text, runner=runner)
    +    plan = structure(slug, found, outlined)
         errors, warnings = rule_findings(plan, data)
    +    if rendered:
    +        errors += render_findings(root, slug, text, outlined, runner=runner)
         errors += branch_findings(root, plan, merged=merged, runner=runner)
         ordered = sorted([*plan.errors, *errors], key=lambda finding: (finding.line, finding.kind))
         return replace(plan, errors=tuple(ordered), warnings=tuple(warnings))

`lean_herdr/plan/plancmd.py`:

    diff --git a/lean_herdr/plan/plancmd.py b/lean_herdr/plan/plancmd.py
    index a113993..99b186e 100644
    --- a/lean_herdr/plan/plancmd.py
    +++ b/lean_herdr/plan/plancmd.py
    @@ -42,6 +42,7 @@ from lean_herdr.plan.plan import (
         structure,
     )
     from lean_herdr.plan.planrun import next_step, task_summary
    +from lean_herdr.plan.rendering import BriefError, render
     from lean_herdr.plan.target import Target, of_run, plan_orders, read_spec
     from lean_herdr.settings import (
         STAGES,
    @@ -57,43 +58,6 @@ SUBCOMMANDS = ("check", "next", "show", "adopt", "land", "brief")
     #: One brief per step, rendered whole in the worker's worktree (spec section 4).
     BRIEFS_DIR = Path(".lean-ctx") / "lean-herdr" / "briefs"
     
    -RENDER_TIMEOUT_S = 60.0
    -
    -
    -class BriefError(Exception):
    -    """Why no brief could be put together -- the one line `plan brief` prints on stderr."""
    -
    -
    -def render(
    -    cwd: Path, path: str | Path, *, phase: str | None = None, runner: Any = subprocess.run
    -) -> str:
    -    """`lean-md render <path> [--phase <phase>] --consumer=ai` in `cwd`, stripped.
    -
    -    `cwd` is the worker's worktree: imports and `@include` resolve against it, and a phase
    -    render writes to that worktree's lean-ctx session, which is wanted (spec section 6.5).
    -    """
    -    where = f"{path} --phase {phase}" if phase else str(path)
    -    cmd = ["lean-md", "render", str(path), *(["--phase", phase] if phase else []), "--consumer=ai"]
    -    try:
    -        proc = runner(
    -            cmd,
    -            cwd=str(cwd),
    -            capture_output=True,
    -            text=True,
    -            errors="replace",
    -            timeout=RENDER_TIMEOUT_S,
    -            check=False,
    -        )
    -    except (OSError, subprocess.SubprocessError, ValueError) as exc:
    -        raise BriefError(f"render_failed: {where}: {exc}") from exc
    -    text = (proc.stdout or "").strip()
    -    if proc.returncode != 0 or not text:
    -        lines = (proc.stderr or "").strip().splitlines()
    -        raise BriefError(
    -            f"render_failed: {where}: {lines[0] if lines else f'exit {proc.returncode}'}"
    -        )
    -    return text
    -
     
     def _lines(cwd: Path, *args: str, runner: Any) -> list[str]:
         """The output lines of one git command in `cwd`; none when it fails."""
    @@ -141,6 +105,16 @@ def _diff_section(sha: str, note: str, *, cwd: Path, runner: Any) -> str:
         return "\n".join(lines)
     
     
    +def _own_change(order: Order, target: Target) -> str:
    +    """The diff an implement order is measured by: from the head `report start` stamped on it."""
    +    since = f"`wt step diff {order.start_head or target.branch}`"
    +    return (
    +        f"## Your change\n\n{since} shows what you changed since this order began. Use it wherever "
    +        "this brief says `wt step diff`: without a commit it shows the whole branch, and measures it "
    +        "from the default branch."
    +    )
    +
    +
     def _take_over(orders: list[Order], target: Target, *, root: Path, cwd: Path, runner: Any) -> str:
         """Put the spec into the worktree when the run's branch lacks it; empty: nothing to do.
     
    @@ -205,8 +179,10 @@ def compose_brief(
         if step == "implement" and task != "branch":
             parts.append(render(cwd, path, phase="constraints", runner=runner))
             parts.append(render(cwd, path, phase=f"task-{task}", runner=runner))
    +        parts.append(_own_change(order, target))
         elif step == "implement":
             parts.append(render(cwd, path, phase="constraints", runner=runner))
    +        parts.append(_own_change(order, target))
         elif step == "review" and task != "branch":
             parts.append(render(cwd, path, phase="constraints", runner=runner))
             parts.append(render(cwd, path, phase=f"task-{task}", runner=runner))
    @@ -301,7 +277,7 @@ def check_result(
     ) -> dict[str, Any]:
         """`plan check`: the committed plan against lean-md and spec section 3. Warnings never cost `ok`."""
         try:
    -        plan = load_plan(root, slug, data, merged=merged, runner=runner)
    +        plan = load_plan(root, slug, data, merged=merged, rendered=True, runner=runner)
         except PlanError as exc:
             return {"ok": False, "error": str(exc)}
         return {"ok": not plan.errors, "slug": slug, "ref": plan.ref, **_findings(plan)}
    @@ -314,6 +290,7 @@ def _checks(
         orders: list[Order],
         *,
         merged: Sequence[str],
    +    rendered: bool,
         runner: Any,
     ) -> dict[str, list[dict[str, Any]]]:
         """The errors of `plan check` at the head each completed plan order reported done on.
    @@ -336,7 +313,10 @@ def _checks(
                 checks[order.id] = []
                 continue
             try:
    -            plan = load_plan(root, slug, data, ref=order.done_head, merged=merged, runner=runner)
    +            plan = load_plan(
    +                root, slug, data,
    +                ref=order.done_head, merged=merged, rendered=rendered, runner=runner,
    +            )  # fmt: skip
             except PlanError as exc:
                 if not str(exc).startswith("no_plan:"):
                     raise
    @@ -352,11 +332,14 @@ def next_answer(
         data: dict[str, Any],
         orders: list[Order],
         *,
    +    rendered: bool = False,
         runner: Any = subprocess.run,
     ) -> tuple[dict[str, Any], Plan | None]:
         """What `plan next` answers for these orders, oldest first, and the plan it was read from.
     
    -    The board asks here too: a card and the orchestrator see the same state of a run.
    +    The board asks here too: a card and the orchestrator see the same state of a run. It leaves out
    +    `rendered`, the one check that takes seconds: lean-md needs up to half a second for a phase of a
    +    long plan. Until the next order, a card may then say plan review where the plan goes back.
         """
         target = of_run(orders, land_settings(root.name))
         head, merged = {"ok": True, "target": target.branch}, target.merged_in
    @@ -365,7 +348,7 @@ def next_answer(
         try:
             if any(read_at(root, ref, plan_path(slug), runner=runner) is not None for ref in carriers):
                 return {**head, **next_step(None, orders, checks={}, merged=True)}, None
    -        checks = _checks(root, slug, data, orders, merged=merged, runner=runner)
    +        checks = _checks(root, slug, data, orders, merged=merged, rendered=rendered, runner=runner)
             changed = plan_changed(root, slug, orders, runner=runner)
         except PlanError as exc:
             return {"ok": False, "error": str(exc)}, None
    @@ -394,7 +377,7 @@ def next_result(
         A merged run is done for the board. Here it is not while `plan land` has a step left.
         """
         orders = plan_orders(slug, orders_dir=orders_dir)
    -    answer = next_answer(root, slug, data, orders, runner=runner)[0]
    +    answer = next_answer(root, slug, data, orders, rendered=True, runner=runner)[0]
         if answer.get("done") and cfg is not None:
             # On the call: land imports this module.
             from lean_herdr.plan.land import pending

`lean_herdr/plan/rendering.py`:

    diff --git a/lean_herdr/plan/rendering.py b/lean_herdr/plan/rendering.py
    new file mode 100644
    index 0000000..44ad51a
    --- /dev/null
    +++ b/lean_herdr/plan/rendering.py
    @@ -0,0 +1,183 @@
    +"""A brief template or one phase of a plan, as lean-md renders it -- with its code left alone.
    +
    +lean-md 0.2.4 evaluates `@name` and `{{ … }}` inside a code fence too, and runs the directives it
    +knows there. What it cannot evaluate it replaces by a comment, with exit 0: a builder would read
    +`<!-- lmd:{{ }} eval err: … -->` where the plan says `@property`. So the lines of every code block
    +are swapped for tokens before lean-md sees them, and put back afterwards. What still comes out as
    +an error of lean-md is one: no text leaves here with such a marker in it.
    +"""
    +
    +from __future__ import annotations
    +
    +import re
    +import secrets
    +import subprocess
    +import tempfile
    +from collections.abc import Sequence
    +from pathlib import Path
    +from typing import Any
    +
    +RENDER_TIMEOUT_S = 60.0
    +
    +#: A fence opens indented by at most three spaces; deeper, lean-md leaves the lines alone.
    +#: The text behind a backtick fence holds no backtick: "```x``` is" is a code span.
    +_FENCE = re.compile(r" {0,3}(?P<mark>`{3,}(?!.*`)|~{3,})")
    +
    +#: How every comment of lean-md begins, and the line that ends an aborted phase. Text that quotes
    +#: one is swapped as well, so what the answer still holds of them is lean-md's own.
    +_QUOTED = re.compile(r'<!-- lmd|PHASE_ABORTED(?= ")')
    +#: Comments that are no error: a warning, and the two notes on an `@read` lean-md cannot serve. The
    +#: rest of the phase is there, and the note tells the worker what is missing.
    +_HARMLESS = r": WARNING|:@read (?:fallback=|unavailable: )"
    +_ERROR = re.compile(
    +    rf"<!-- lmd(?!{_HARMLESS})(?P<comment>.*?)(?:-->|$)|^(?P<abort>PHASE_ABORTED .*)$",
    +    re.MULTILINE,
    +)
    +_NAMED = re.compile(r'"([^"]+)"')
    +
    +
    +class BriefError(Exception):
    +    """Why no brief could be put together -- the one line `plan brief` prints on stderr."""
    +
    +
    +class Unavailable(BriefError):
    +    """lean-md gave no answer at all: that says nothing about the text."""
    +
    +
    +class _Shield:
    +    """Lines and quotes lean-md must not read, each behind a token it passes through.
    +
    +    One line becomes one line, so a line number in lean-md's answer keeps its meaning.
    +    """
    +
    +    def __init__(self, text: str) -> None:
    +        self._kept: list[str] = []
    +        self._name = f"lmd{secrets.token_hex(8)}n"
    +        lines = text.split("\n")
    +        for first, last in _blocks(lines):
    +            for at in range(first, last):
    +                lines[at] = self._token(lines[at]) if lines[at].strip() else lines[at]
    +        self.text = _QUOTED.sub(lambda hit: self._token(hit[0]), "\n".join(lines))
    +
    +    def _token(self, text: str) -> str:
    +        self._kept.append(text)
    +        return f"{self._name}{len(self._kept) - 1}x"
    +
    +    def __bool__(self) -> bool:
    +        return bool(self._kept)
    +
    +    def restore(self, text: str) -> str:
    +        return re.sub(rf"{self._name}(\d+)x", lambda hit: self._kept[int(hit[1])], text)
    +
    +
    +def _blocks(lines: list[str]) -> list[tuple[int, int]]:
    +    """The code between each pair of fences, as line ranges. A fence nobody closes is none."""
    +    found: list[tuple[int, int]] = []
    +    at = 0
    +    while at < len(lines):
    +        opened = _FENCE.match(lines[at])
    +        at += 1
    +        if opened is None:
    +            continue
    +        mark = opened["mark"]
    +        closing = re.compile(rf" {{0,3}}{re.escape(mark[0])}{{{len(mark)},}}\s*")
    +        end = next((n for n in range(at, len(lines)) if closing.fullmatch(lines[n])), None)
    +        if end is not None:
    +            found.append((at, end))
    +            at = end + 1
    +    return found
    +
    +
    +def _lean_md(cwd: Path, path: str | Path, phase: str | None, *, name: str, runner: Any) -> str:
    +    """What lean-md prints for `path`; `name` is what an error calls it."""
    +    cmd = ["lean-md", "render", str(path), *(["--phase", phase] if phase else []), "--consumer=ai"]
    +    try:
    +        proc = runner(
    +            cmd,
    +            cwd=str(cwd),
    +            capture_output=True,
    +            text=True,
    +            errors="replace",
    +            timeout=RENDER_TIMEOUT_S,
    +            check=False,
    +        )
    +    except (OSError, subprocess.SubprocessError, ValueError) as exc:
    +        raise Unavailable(f"render_failed: {name}: {exc}".replace(str(path), name)) from exc
    +    if proc.returncode != 0:
    +        lines = (proc.stderr or "").strip().splitlines()
    +        why = lines[0].replace(str(path), name) if lines else f"exit {proc.returncode}"
    +        raise BriefError(f"render_failed: {name}: {why}")
    +    return (proc.stdout or "").strip()
    +
    +
    +def _render(
    +    cwd: Path, path: str | Path, phase: str | None, source: str | None, *, runner: Any
    +) -> str:
    +    """`source` None: the file at `path` below `cwd`, handed to lean-md as it is where it can be."""
    +    name = f"{path} --phase {phase}" if phase else str(path)
    +    given = source is not None
    +    if source is None:
    +        try:
    +            source = (cwd / path).read_text(encoding="utf-8")
    +        except OSError, ValueError:
    +            source = ""  # lean-md says itself what is wrong with the file.
    +    shield = _Shield(source)
    +    if given or shield:
    +        # Beside the worktree, never in it: imports resolve against `cwd`, not against the file.
    +        with tempfile.TemporaryDirectory(prefix="lean-herdr-render-") as folder:
    +            copy = Path(folder) / "source.lmd.md"
    +            copy.write_text(shield.text, encoding="utf-8")
    +            text = _lean_md(cwd, copy, phase, name=name, runner=runner)
    +    else:
    +        text = _lean_md(cwd, path, phase, name=name, runner=runner)
    +    error = _ERROR.search(text)
    +    if error is not None:
    +        said = " ".join((error["comment"] or error["abort"]).strip(": ").split())
    +        raise BriefError(f"render_failed: {name}: {shield.restore(said)}")
    +    return shield.restore(text)
    +
    +
    +def render(
    +    cwd: Path, path: str | Path, *, phase: str | None = None, runner: Any = subprocess.run
    +) -> str:
    +    """`lean-md render <path> [--phase <phase>] --consumer=ai` in `cwd`, stripped.
    +
    +    `cwd` is the worker's worktree: imports and `@include` resolve against it, and a phase
    +    render writes to that worktree's lean-ctx session, which is wanted (spec section 6.5).
    +    BriefError `render_failed` when lean-md fails, prints nothing, or leaves an error in the text.
    +    """
    +    text = _render(cwd, path, phase, None, runner=runner)
    +    if not text:
    +        where = f"{path} --phase {phase}" if phase else str(path)
    +        raise BriefError(f"render_failed: {where}: lean-md printed nothing")
    +    return text
    +
    +
    +def faults(
    +    root: Path,
    +    path: str,
    +    text: str,
    +    phases: Sequence[tuple[str, int]],
    +    *,
    +    runner: Any = subprocess.run,
    +) -> list[tuple[str, int, str]]:
    +    """`(phase, line, message)` for every phase of `text` a brief could not be made of.
    +
    +    `phases` are name and line of each, in document order. The line is the first one of the phase
    +    with the name lean-md complains about, or the phase's own. Unavailable when lean-md cannot run.
    +    """
    +    lines = _Shield(text).text.split("\n")
    +    found = []
    +    for at, (phase, first) in enumerate(phases):
    +        try:
    +            _render(root, path, phase, text, runner=runner)
    +        except Unavailable:
    +            raise
    +        except BriefError as exc:
    +            message = str(exc).removeprefix(f"render_failed: {path} --phase {phase}: ")
    +            behind = phases[at + 1][1] - 1 if at + 1 < len(phases) else len(lines)
    +            named = _NAMED.search(message)
    +            word = re.compile(rf"(?<!\w){re.escape(named[1])}(?!\w)") if named else None
    +            hits = (n for n in range(first, behind + 1) if word and word.search(lines[n - 1]))
    +            found.append((phase, next(hits, first), message))
    +    return found

`lean_herdr/plan/target.py`:

    diff --git a/lean_herdr/plan/target.py b/lean_herdr/plan/target.py
    index c7bab2e..22577d5 100644
    --- a/lean_herdr/plan/target.py
    +++ b/lean_herdr/plan/target.py
    @@ -12,11 +12,12 @@ from dataclasses import dataclass
     from pathlib import Path
     from typing import Any
     
    +from lean_herdr.adapters.bus import canonical_root
     from lean_herdr.board.config import board_paths
     from lean_herdr.board.todo import Todo
     from lean_herdr.board.vaultfs import VaultError
     from lean_herdr.orders.orderlog import read_events, state_dir, task_ids
    -from lean_herdr.orders.orders import Order, fold
    +from lean_herdr.orders.orders import PLAN_SLUG_RE, Order, fold
     from lean_herdr.plan.landcfg import LandSettings, land_settings
     from lean_herdr.plan.plan import (
         PlanError,
    @@ -149,6 +150,23 @@ def for_worktree(
         return branch, branch
     
     
    +def of_checkout(cwd: Path, *, runner: Any = subprocess.run) -> str | None:
    +    """The branch the change in this checkout goes to: its run's target, else the work branch.
    +
    +    None: the repository has no such branch, so nobody named one.
    +    """
    +    root = canonical_root(cwd)
    +    cfg = land_settings(root.name)
    +    here = run_git(cwd, "branch", "--show-current", runner=runner)
    +    branch = here.stdout.strip() if here else ""
    +    slug = branch.removeprefix(plan_branch(""))
    +    of_a_run = PLAN_SLUG_RE.fullmatch(slug) and slug != branch
    +    orders = plan_orders(slug, orders_dir=state_dir(root)) if of_a_run else []
    +    target = of_run(orders, cfg).branch
    +    known = object_at(root, f"refs/heads/{target}", runner=runner)
    +    return target if known else None
    +
    +
     def place(order: Order, cwd: Path, *, runner: Any = subprocess.run) -> str:
         """One line for the worker: where it works, on what, and where that goes. Empty: unknown."""
         if order.target is None:

Run the same command again. Expected: PASS. Then the tests that ask the real lean-md:
`uv run pytest -m integration tests/test_rendering.py`. Expected: 3 passed.

@call verify(README.md lean_herdr/llm/llm.py lean_herdr/plan/adopt.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/rendering.py lean_herdr/plan/target.py tests/gitrepo.py tests/test_llm.py tests/test_plancmd.py tests/test_rendering.py tests/test_target.py)
@call gate(lean_herdr/llm/llm.py lean_herdr/plan/adopt.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/rendering.py lean_herdr/plan/target.py tests/gitrepo.py tests/test_llm.py tests/test_plancmd.py tests/test_rendering.py tests/test_target.py)
@call commit("README.md lean_herdr/llm/llm.py lean_herdr/plan/adopt.py lean_herdr/plan/plan.py lean_herdr/plan/plancmd.py lean_herdr/plan/rendering.py lean_herdr/plan/target.py tests/gitrepo.py tests/test_llm.py tests/test_plancmd.py tests/test_rendering.py tests/test_target.py", "fix(plan): keep the code of a plan verbatim in a brief")
@phase-end

@phase "task-3"
@call route(implement, core, "README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/runs.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_columns.py tests/test_plancmd.py tests/test_ranking.py tests/test_target.py")
## Task 3: the board (spec section 4)

**Interfaces — Produces:** `ranking.own_types(names, types) -> list[str]`, the names as the board's table
spells them, each once. `columns.tell(todo, memory, runs, changes, …)` takes the changes of the pass.

Decisions:

- Only a reason that was settled in the very pass that sent the card back stays until the card's next
  move. What a later pass settles takes the line away, as before; two tests from earlier runs hold that.
- The memory keeps its four keys, because `memory.load` refuses an entry with others and existing files
  must stay readable: `back` is then a list of the column and the reason.
- Areas are compared without case and stand in lower case in every answer: nobody configures them, so
  there is no spelling to go back to. A type comes back as `types` spells it. `types` with two names that
  differ in case alone is an error.
- The human's line is never rewritten: `#Typ/Bug` stays on the card.
- The other notes are read again only when an id is missing, so an ordinary pass costs nothing more.

### Step 1 — tests

`tests/test_board.py`:

    diff --git a/tests/test_board.py b/tests/test_board.py
    index d9ee308..21fd9c4 100644
    --- a/tests/test_board.py
    +++ b/tests/test_board.py
    @@ -9,7 +9,16 @@ import pytest
     from lean_herdr.board import board as module
     from lean_herdr.board import memory, vaultfs
     from lean_herdr.board.board import run_board
    -from lean_herdr.board.columns import ACCEPTANCE, DONE, DROPPED, OPEN, PREPUSH, WORKING, title
    +from lean_herdr.board.columns import (
    +    ACCEPTANCE,
    +    DONE,
    +    DROPPED,
    +    OPEN,
    +    PREPUSH,
    +    READY,
    +    WORKING,
    +    title,
    +)
     from lean_herdr.board.overview import AGENTS_TIMEOUT_S
     from lean_herdr.board.runs import RUNS_TIMEOUT_S
     from lean_herdr.board.texts import texts
    @@ -304,6 +313,43 @@ def test_a_command_takes_the_send_back_line_away(root, todo, say):
         assert line not in todo.read_text(encoding="utf-8")
     
     
    +def test_a_blocker_a_command_finishes_leaves_the_reason_of_the_same_pass(todo, say):
    +    done_when = f"\t- {WORDS['todo']['done_when']} it runs\n"
    +    waits = f"- [ ] Next  [id:: b-2]  [dependsOn:: b-1]\n{done_when}"
    +    todo.write_text(f"- [ ] First  [id:: b-1]\n{waits}", encoding="utf-8")
    +    say("sync")
    +    text = todo.read_text(encoding="utf-8")
    +    todo.write_text(text.replace("- [ ] Next", "- [>] Next"), encoding="utf-8")
    +    assert say("move", "b-1", "done", "--reason", "x")["ok"] is True
    +    lack = WORDS["missing"]["depends"].format(ids=f"b-1 ({title(OPEN)})")
    +    line = WORDS["line"]["back"].format(column=title(OPEN), missing=lack)
    +    assert cards(todo)["b-2"].mark == OPEN and line in todo.read_text(encoding="utf-8")
    +    assert say("move", "b-2", "ready", "--reason", "x")["ok"] is True
    +    assert line not in todo.read_text(encoding="utf-8")
    +
    +
    +def test_a_card_that_went_to_the_archive_meanwhile_holds_nobody_back(
    +    monkeypatch, tmp_path, root, todo
    +):
    +    """The other notes are read before the runs, and those take seconds."""
    +    done_when = f"\t- {WORDS['todo']['done_when']} it runs\n"
    +    gone, waits = "- [x] First  [id:: b-1]\n", f"  [id:: b-2]  [dependsOn:: b-1]\n{done_when}"
    +    todo.write_text(f"{gone}- [ ] Next{waits}", encoding="utf-8")
    +    run_board(root=root)
    +    real = module.read_runs
    +
    +    def slow(*args, **kwargs):
    +        todo.write_text(f"- [>] Next{waits}", encoding="utf-8")
    +        (tmp_path / "vault/Lean/Archive.md").write_text(gone, encoding="utf-8")
    +        return real(*args, **kwargs)
    +
    +    monkeypatch.setattr(module, "read_runs", slow)
    +    answer = run_board(root=root)
    +    assert answer is not None and answer["moved"] == [
    +        {"id": "b-2", "from": title(OPEN), "to": title(READY)}
    +    ]
    +
    +
     def test_show_names_the_run_and_writes_nothing(monkeypatch, root, todo, say):
         order(state_dir(root), "o-1", "plan", spec=SPEC)
         runner = git(**{f"main:{PLAN_FILE}": "clean"})

`tests/test_board_columns.py`:

    diff --git a/tests/test_board_columns.py b/tests/test_board_columns.py
    index 6ea2b3f..12f3ce8 100644
    --- a/tests/test_board_columns.py
    +++ b/tests/test_board_columns.py
    @@ -1,5 +1,7 @@
     """What a column asks, how a card follows its run, and what a move by hand meets."""
     
    +import json
    +
     import pytest
     
     from lean_herdr.board.columns import (
    @@ -176,6 +178,25 @@ def test_ready_asks_for_done_when_and_every_dependency():
         assert board.settle() == [("b-1", OPEN, READY, HAND)]
     
     
    +def test_the_reason_stays_when_the_blocker_is_done_in_the_same_pass():
    +    """Gone at once, it would leave a card that jumped back without a word."""
    +    done_when = f"{WORDS['todo']['done_when']} it runs"
    +    waits = card(OPEN, "b-1", done_when, fields="  [dependsOn:: a-1]")
    +    board = Board(waits + card(PREPUSH, "a-1"))
    +    board.settle({"a-1": run(PREPUSH)})
    +    board.drag(READY)
    +    board.settle({"a-1": run(DONE)})
    +    lack = WORDS["missing"]["depends"].format(ids=f"a-1 ({title(PREPUSH)})")
    +    assert (board.mark(), board.mark("a-1")) == (OPEN, DONE)
    +    assert back(OPEN, lack) in board.text
    +    board.memory = json.loads(json.dumps(board.memory))
    +    board.settle({"a-1": run(DONE)})
    +    assert back(OPEN, lack) in board.text, "until the card moves again"
    +    board.drag(READY)
    +    assert board.settle({"a-1": run(DONE)}) == [("b-1", OPEN, READY, HAND)]
    +    assert back(OPEN, lack) not in board.text
    +
    +
     def test_a_dependency_on_an_open_subtask_still_waits():
         """A subtask is no card, but its id is in the todo: not settled before its box is ticked."""
         parent = "- [ ] Parent #lh  [id:: a-1]\n\t- [ ] part  [id:: a-2]\n"

`tests/test_plancmd.py`:

    diff --git a/tests/test_plancmd.py b/tests/test_plancmd.py
    index e7d408d..468f1ab 100644
    --- a/tests/test_plancmd.py
    +++ b/tests/test_plancmd.py
    @@ -254,6 +254,23 @@ def test_next_starts_with_the_plan(tmp_path):
         }
     
     
    +def test_next_takes_a_git_that_fails_on_the_target_for_no_missing_plan(tmp_path):
    +    """Read as "not merged yet", a merged run would start over."""
    +    order(tmp_path, "o-1", "plan", spec="docs/specs/shop-design.md", done="eee1111", target="dev")
    +    repo = Repo({f"plan/shop:{PLAN_FILE}": "clean", f"dev:{PLAN_FILE}": "clean"}, {"clean": CLEAN})
    +
    +    def runner(cmd, **kwargs):
    +        if cmd == ["git", "show", f"dev:{PLAN_FILE}"]:
    +            return Completed(returncode=128, stderr="fatal: bad object")
    +        return repo(cmd, **kwargs)
    +
    +    answer = next_result(ROOT, SLUG, {}, orders_dir=tmp_path, runner=runner)
    +    assert answer == {
    +        "ok": False,
    +        "error": f"git_failed: cannot read {PLAN_FILE} on dev: fatal: bad object",
    +    }
    +
    +
     def test_next_is_done_once_main_carries_the_plan(tmp_path):
         order(tmp_path, "o-1", "plan", spec="docs/specs/shop-design.md", done="eee1111")
         repo = Repo({f"main:{PLAN_FILE}": "clean"}, {"clean": CLEAN})

`tests/test_ranking.py`:

    diff --git a/tests/test_ranking.py b/tests/test_ranking.py
    index 9281d53..e404453 100644
    --- a/tests/test_ranking.py
    +++ b/tests/test_ranking.py
    @@ -1,4 +1,5 @@
    -"""Type, priority and areas of a card: what is read, what is told, and which one comes next."""
    +"""Type, priority and areas of a card: how they are read, told, asked for and written, and which card
    +comes next."""
     
     import json
     
    @@ -32,6 +33,8 @@ def read(monkeypatch, tmp_path, line, table=TABLE):
             ("#teil/b t #teil/a/x #teil/b  [id:: c-6]", Traits(None, NORMAL, ("b", "a/x"))),
             ("see `#typ/bug #teil/a` x#typ/bug #typo/bug #typ  [id:: c-6]", Traits(None, NORMAL, ())),
             ("on `[priority:: high]` and [priority:: low] too  [id:: c-6]", Traits(None, NORMAL, ())),
    +        ("t #Typ/Bug #TEIL/Ui #teil/ui  [id:: c-6]", Traits("bug", NORMAL, ("ui",))),
    +        ("t #Typ/Bug #typ/bug  [id:: c-6]", Traits("bug", NORMAL, ())),
         ],
     )
     def test_a_card_names_its_traits_on_its_own_line(monkeypatch, tmp_path, line, traits):
    @@ -42,6 +45,7 @@ def test_a_card_names_its_traits_on_its_own_line(monkeypatch, tmp_path, line, tr
         ("line", "warning"),
         [
             ("t #typ/foo  [id:: c-6]", "unknown_type: c-6: #typ/foo"),
    +        ("t #Typ/Foo  [id:: c-6]", "unknown_type: c-6: #typ/Foo"),
             ("t #typ/bug #typ/docs  [id:: c-6]", "ambiguous_type: c-6: bug, docs"),
             ("t  [id:: c-6]  [priority:: urgent]", "unknown_priority: c-6: urgent"),
             ("t  [id:: c-6]  [priority:: normal]", "unknown_priority: c-6: normal"),
    @@ -58,11 +62,11 @@ def test_what_cannot_be_told_is_a_warning_and_counts_for_nothing(
     
     
     def test_the_table_names_the_tags_and_the_types(monkeypatch, tmp_path):
    -    table = f'{TABLE}type_tag = "#is"\ntypes = ["idea"]\narea_tag = "#in/part"\n'
    +    table = f'{TABLE}type_tag = "#is"\ntypes = ["Idea"]\narea_tag = "#in/part"\n'
         line = "t #is/idea #in/part/ui #typ/bug  [id:: c-6]"
    -    assert read(monkeypatch, tmp_path, line, table) == (Traits("idea", NORMAL, ("ui",)), [])
    +    assert read(monkeypatch, tmp_path, line, table) == (Traits("Idea", NORMAL, ("ui",)), [])
         paths = board_paths("repo")
    -    assert paths is not None and paths.types == ("idea",) != TYPES
    +    assert paths is not None and paths.types == ("Idea",) != TYPES
     
     
     @pytest.mark.parametrize(
    @@ -70,6 +74,7 @@ def test_the_table_names_the_tags_and_the_types(monkeypatch, tmp_path):
         [
             ("types = []", "types: []"),
             ('types = ["bug", "bug"]', "types: ['bug', 'bug']"),
    +        ('types = ["bug", "Bug"]', "types: ['bug', 'Bug']"),
             ('types = ["bug", 1]', "types: ['bug', 1]"),
             ('types = ["a/b"]', "types: ['a/b']"),
             ('types = "bug"', "types: 'bug'"),
    @@ -98,6 +103,14 @@ def test_no_answer_carries_a_tag_that_is_read_in_a_title(lean, say):  # noqa: F8
         assert answer["warnings"] == ["unknown_type: a-1: #typ/foo"]
     
     
    +def test_show_leaves_the_tags_out_whatever_their_case(lean, capsys):  # noqa: F811
    +    line = "- [ ] Fix #Typ/Bug now #teil/ui #own #Branch/dev #lh  [id:: a-1]\n"
    +    (lean / "Todo.md").write_text(line, encoding="utf-8")
    +    assert module.main(["show", "a-1"]) == 0
    +    assert json.loads(capsys.readouterr().out)["title"] == "Fix now #own"
    +    assert (lean / "Todo.md").read_text(encoding="utf-8") == line
    +
    +
     RANKED = """\
     - [ ] plain  [id:: a-1]
     - [ ] holds up #typ/docs  [id:: a-2]  [priority:: low]
    @@ -171,6 +184,7 @@ def test_a_circle_hands_its_highest_priority_round_and_ends(lean, say):  # noqa:
         ("argv", "found"),
         [
             (("--type", "bug"), ["a-4", "a-7"]),
    +        (("--type", "BUG"), ["a-4", "a-7"]),
             (("--priority", "normal"), ["a-1", "a-3", "a-7", "a-8", "a-9", "b-2"]),
             (("--priority", "highest", "--column", "open", "--type", "bug"), ["a-4"]),
             (("--priority", "low", "--ranked"), ["a-2"]),
    @@ -217,6 +231,8 @@ def add(capsys, title, *argv):
             ),
             ("New", ("--priority", "normal"), "New #lh  [id:: a-31]"),
             ("New #typ/docs", ("--type", "docs"), "New #typ/docs #lh  [id:: a-31]"),
    +        ("New #Typ/Docs", ("--type", "docs"), "New #Typ/Docs #lh  [id:: a-31]"),
    +        ("New", ("--type", "Bug"), "New #typ/bug #lh  [id:: a-31]"),
         ],
     )
     def test_add_writes_tags_before_the_fields(lean, say, capsys, title, argv, line):  # noqa: F811
    @@ -240,3 +256,7 @@ def test_add_with_a_wrong_value_makes_no_card(lean, capsys, title, argv, error):
         answer = add(capsys, title, *argv)
         assert answer["ok"] is False and answer["error"].startswith(error)
         assert "New" not in (lean / "Todo.md").read_text(encoding="utf-8")
    +    # The human mends the command first: a note nobody can read is told when nothing else is wrong.
    +    (lean / "Archive.md").unlink()
    +    assert add(capsys, title, *argv)["error"].startswith(error)
    +    assert add(capsys, "New")["error"].startswith("ids_unreadable: ")

`tests/test_target.py`:

    diff --git a/tests/test_target.py b/tests/test_target.py
    index 2de72e8..eea49ef 100644
    --- a/tests/test_target.py
    +++ b/tests/test_target.py
    @@ -109,6 +109,9 @@ def test_a_cards_branch_tags(monkeypatch, tmp_path):
             "- [ ] c #branch/p #branch/q  [id:: a-3]\n"
         )
         assert todo.branch_tags("#branch") == {"a-1": ("feat/x",), "a-2": ("y",), "a-3": ("p", "q")}
    +    assert Todo("- [ ] a #Branch/Feat/X  [id:: a-1]\n").branch_tags("#branch") == {
    +        "a-1": ("Feat/X",)
    +    }, "git tells Feat/X from feat/x"
         write_vault(monkeypatch, tmp_path, f'{VAULT}branch_tag = "#into"\n')
         paths = board_paths("repo")
         assert paths is not None and paths.branch_tag == "#into"

Run `uv run pytest tests/test_board.py tests/test_board_columns.py tests/test_plancmd.py tests/test_ranking.py tests/test_target.py`.
Expected: 12 failed, 211 passed, all twelve tests this step adds or changes. These pass already, because the spec asks for the test alone:
`test_add_with_a_wrong_value_makes_no_card` and
`test_next_takes_a_git_that_fails_on_the_target_for_no_missing_plan`.

### Step 2 — implementation

`README.md`:

    diff --git a/README.md b/README.md
    index db7540c..00daee8 100644
    --- a/README.md
    +++ b/README.md
    @@ -509,7 +509,9 @@ backticks or double quotes is only quoted and counts for neither; single quotes
     A card may name one type (`#typ/bug`), any number of areas (`#teil/<name>`) and a priority, the field
     `[priority:: …]` of the Tasks plugin: `highest`, `high`, `medium`, `low` or `lowest`. Without the field it
     is `normal`, between `medium` and `low`. All of them stand on the task's own line, and a code span only
    -quotes. A card without a type is fine. `board list` warns of a type that is not in `types`
    +quotes. Upper and lower case make no difference in these tags, as in Obsidian: `#Typ/Bug` is the type
    +`bug`, and `areas` stand in lower case in every answer. In a branch tag that goes for the part before the
    +name alone: git tells `Feat/x` from `feat/x`. A card without a type is fine. `board list` warns of a type that is not in `types`
     (`unknown_type`), of another priority (`unknown_priority`) and of more than one (`ambiguous_type`,
     `ambiguous_priority`); such a card counts as one without a type, or as `normal`. Areas are only read.
     lean-herdr changes none of this on a card that is there, and the titles in its answers leave these tags
    @@ -538,9 +540,11 @@ yourself.
     
     A pass runs after each write into the order log, with `plan next`, `dispatch close` and `workspace
     up`, and when a wait ends with `agent_gone`. A card you moved stays if its column asks for nothing
    -more. Otherwise it comes back, and a line below it says what is missing. Behind the title of a task that
    +more. Otherwise it comes back, and a line below it says what is missing. The line goes once nothing is
    +missing any more; if that happened in the pass that sent the card back, it stays until the card's next
    +move. Behind the title of a task that
     waits for others stands which ones, each with its column, and how many of all are done (`[waits]` in
    -`de.toml`): the first five by id, the rest as a number. The pass keeps it current and takes it away with
    +`de.toml`): the first five in the order of `dependsOn`, the rest as a number. The pass keeps it current and takes it away with
     the last open one; a task on `done` or `dropped` has none, and one with a doubled id keeps its line as it
     is. No answer shows it as part of a title, and your own text in parentheses stays. Below a task lean-herdr keeps
     at most four lines of its own: the run, a question, a trouble and that reason. Every other line is
    @@ -577,7 +581,7 @@ be read it counts as done, because it may stand there.
     An id belongs to one task in the whole vault, because the Tasks plugin knows no projects: the todos and
     archives of all `[board.…]` tables count. `board add` takes the letters from the section's tasks and the
     next number that is free everywhere. A section without tasks, or with mixed letters, needs `--prefix`.
    -`--type` and `--priority` go onto the new card's line; an unknown value makes no card. It
    +`--type` and `--priority` go onto the new card's line; an unknown value makes no card. `board add` also
     refuses while one of those notes cannot be read (`ids_unreadable`). A pass warns of an id that is used
     twice (`duplicate_id`) and says so below the task. Until you give one of the two another id, nobody moves
     that task; lean-herdr never changes an id itself.

`lean_herdr/board/board.py`:

    diff --git a/lean_herdr/board/board.py b/lean_herdr/board/board.py
    index e940283..5a562e2 100644
    --- a/lean_herdr/board/board.py
    +++ b/lean_herdr/board/board.py
    @@ -38,7 +38,7 @@ from lean_herdr.board.columns import (
     from lean_herdr.board.config import BoardPaths, board_paths
     from lean_herdr.board.ids import VaultIds, vault_ids
     from lean_herdr.board.overview import OrderView, all_views
    -from lean_herdr.board.ranking import NORMAL, PRIORITIES, refusal
    +from lean_herdr.board.ranking import NORMAL, PRIORITIES, own_types, refusal
     from lean_herdr.board.runs import Runs, read_runs
     from lean_herdr.board.solo import write_solo
     from lean_herdr.board.texts import clean, texts
    @@ -190,6 +190,10 @@ def update_todo(
             if old is None:
                 raise VaultError(f"todo_missing: {paths.todo}")
             state.todo = Todo(old, elsewhere=state.ids.elsewhere)
    +        if state.todo.cards.lost:
    +            # The other notes were read before the runs. A card may have gone to one since.
    +            state.ids = vault_ids(root.name, paths)
    +            state.todo = Todo(old, elsewhere=state.ids.elsewhere)
             state.memory = memory.load(home)
             state.doubled = state.ids.doubled(state.todo)
             unread = set(filter(state.runs.is_unknown, state.todo.cards))
    @@ -210,6 +214,7 @@ def update_todo(
                     state.todo,
                     state.memory,
                     state.runs.by_task,
    +                state.changes,
                     unknown=unread,
                     doubled=state.doubled,
                 )
    @@ -285,8 +290,8 @@ def move_card(task_id: str, column: str, reason: str) -> Act:
             if task_id.startswith(DECISION):
                 return {"ok": False, "error": f"decision: {task_id} is the human's to move"}
             card = state.todo.cards.get(task_id)
    -        if card is None and (refusal := _refusal(state.todo, task_id)):
    -            return {"ok": False, "error": refusal}
    +        if card is None and (why := _refusal(state.todo, task_id)):
    +            return {"ok": False, "error": why}
             if card is None or state.runs.is_unknown(task_id):
                 code = "unknown_task" if card is None else "run_unknown"
                 return {"ok": False, "error": f"{code}: {task_id}"}
    @@ -333,14 +338,14 @@ def add_card(
             paths = state.paths
             # The title may name a type itself: a card must not start with two.
             named = tag_names(name, paths.type_tag)
    -        kinds = list(dict.fromkeys([*named, *([kind] if kind is not None else [])]))
    +        kinds = own_types([*named, *([kind] if kind is not None else [])], paths.types)
             for one in kinds or [None]:
                 refused = refusal(one, priority, paths.types)
                 if refused is not None:
                     return {"ok": False, "error": refused}
             if len(kinds) > 1:
                 return {"ok": False, "error": f"ambiguous_type: {', '.join(kinds)}"}
    -        text = name if named or kind is None else f"{name} {paths.type_tag}/{kind}"
    +        text = name if named or kind is None else f"{name} {paths.type_tag}/{kinds[0]}"
             if state.ids.problems:
                 # An id in there could be given out twice.
                 return {"ok": False, "error": "; ".join(state.ids.problems)}
    @@ -369,8 +374,8 @@ def show_card(task_id: str, *, root: Path, runner: Any = subprocess.run) -> dict
         except OSError as exc:
             return {"ok": False, "error": f"todo_unreadable: {exc}"}
         card = todo.cards.get(task_id)
    -    if card is None and (refusal := _refusal(todo, task_id)):
    -        return {"ok": False, "error": refusal}
    +    if card is None and (why := _refusal(todo, task_id)):
    +        return {"ok": False, "error": why}
         if card is None or task_id in todo.duplicates:
             code = "unknown_task" if card is None else "duplicate_id"
             return {"ok": False, "error": f"{code}: {task_id}"}

`lean_herdr/board/columns.py`:

    diff --git a/lean_herdr/board/columns.py b/lean_herdr/board/columns.py
    index 2bec251..00ce1ba 100644
    --- a/lean_herdr/board/columns.py
    +++ b/lean_herdr/board/columns.py
    @@ -5,7 +5,7 @@ Pure: a todo, the memory of the last pass and the runs in, the changes out. No f
     
     from __future__ import annotations
     
    -from collections.abc import Collection, Mapping, Sequence
    +from collections.abc import Collection, Iterable, Mapping, Sequence
     from dataclasses import dataclass
     from typing import Any
     
    @@ -151,7 +151,11 @@ def move(todo: Todo, task_id: str, mark: str, *, today: str) -> None:
     
     def entry_of(mark: str | None) -> dict[str, Any]:
         """What the memory keeps of a card: its column, its run's last state, the lines we wrote
    -    below it, and the column it was sent back from. No column: nobody has judged it yet."""
    +    below it, and the column it was sent back from. No column: nobody has judged it yet.
    +
    +    `back` is a list of that column and the reason once the reason was settled in the very pass that
    +    sent the card back: the line then stays until the card moves again.
    +    """
         return {"mark": mark, "run": None, "lines": [], "back": None}
     
     
    @@ -201,9 +205,17 @@ def _retell(
     
     
     def _lines(
    -    todo: Todo, card: Card, entry: dict[str, Any], run: Run | None, others: Sequence[str]
    +    todo: Todo,
    +    card: Card,
    +    entry: dict[str, Any],
    +    run: Run | None,
    +    others: Sequence[str],
    +    sent_for: str | None,
     ) -> list[str]:
    -    """What we have to say below the card, at most these four lines (spec 5.3)."""
    +    """What we have to say below the card, at most these four lines (spec 5.3).
    +
    +    `sent_for`: why this very pass sent the card back, None when it did not.
    +    """
         words, lines = texts()["line"], []
         # One line of trouble for both kinds of it.
         troubles = [] if run is None or run.trouble is None else [run.trouble]
    @@ -215,12 +227,19 @@ def _lines(
                 lines.append(words["question"].format(text=run.question))
         if troubles:
             lines.append(words["trouble"].format(text="; ".join(troubles)))
    -    if entry["back"] is not None:
    +    if entry["back"] is None:
    +        return lines
    +    if isinstance(entry["back"], str):
             lack = missing(card, entry["back"], todo.cards, run)
    -        if lack is None:
    +        if lack is None and sent_for:
    +            entry["back"] = [entry["back"], sent_for]
    +        elif lack is None:
                 entry["back"] = None
    -        else:
    -            lines.append(words["back"].format(column=title(entry["mark"]), missing=lack))
    +    else:
    +        lack = None
    +    if entry["back"] is not None:
    +        why = lack or entry["back"][1]
    +        lines.append(words["back"].format(column=title(entry["mark"]), missing=why))
         return lines
     
     
    @@ -276,7 +295,7 @@ def settle(
                 continue
             entry = memory.setdefault(task_id, entry_of(None))
             changes += _moves(todo, todo.cards[task_id], entry, runs.get(task_id), today=today)
    -    tell(todo, memory, runs, unknown=unknown, doubled=doubled)
    +    tell(todo, memory, runs, changes, unknown=unknown, doubled=doubled)
         return changes
     
     
    @@ -284,15 +303,18 @@ def tell(
         todo: Todo,
         memory: dict[str, dict[str, Any]],
         runs: Mapping[str, Run],
    +    changes: Iterable[Change],
         *,
         unknown: Collection[str] = (),
         doubled: Mapping[str, Sequence[str]] | None = None,
     ) -> None:
         """Bring what lean-herdr says on and below every card up to date. Moves nothing.
     
    -    The arguments are those of `settle`, which ends with this. A command that moves a card
    -    afterwards calls it again.
    +    The arguments are those of `settle`, which ends with this, and the `changes` of this pass. A
    +    command that moves a card afterwards calls it again.
         """
    +    # Of a card still marked as sent back, the last change is the one that sent it.
    +    sent = {change.task: change.reason for change in changes}
         for task_id in list(todo.cards):
             decision = task_id.startswith(DECISION)
             others = (doubled or {}).get(task_id, ())
    @@ -301,7 +323,8 @@ def tell(
             else:
                 run = None if decision else runs.get(task_id)
                 entry = memory.setdefault(task_id, entry_of(None))
    -            lines = _lines(todo, todo.cards[task_id], entry, run, others)
    +            card = todo.cards[task_id]
    +            lines = _lines(todo, card, entry, run, others, sent.get(task_id))
                 todo.put_lines(task_id, entry["lines"], lines)
                 entry["lines"] = lines
                 if decision and not lines:

`lean_herdr/board/config.py`:

    diff --git a/lean_herdr/board/config.py b/lean_herdr/board/config.py
    index 712ca83..af061cf 100644
    --- a/lean_herdr/board/config.py
    +++ b/lean_herdr/board/config.py
    @@ -85,7 +85,7 @@ def _types(where: str, table: dict[str, Any]) -> tuple[str, ...]:
         named = isinstance(types, list) and all(
             isinstance(t, str) and _TYPE.fullmatch(t) for t in types
         )
    -    if not named or not types or len(set(types)) != len(types):
    +    if not named or not types or len({t.casefold() for t in types}) != len(types):
             raise SettingsError(f"{where}.types: {types!r} is no list of different names")
         return tuple(types)
     

`lean_herdr/board/listing.py`:

    diff --git a/lean_herdr/board/listing.py b/lean_herdr/board/listing.py
    index f549073..1fade85 100644
    --- a/lean_herdr/board/listing.py
    +++ b/lean_herdr/board/listing.py
    @@ -15,7 +15,7 @@ from lean_herdr.board.board import NO_BOARD, all_warnings, look, no_column, run_
     from lean_herdr.board.columns import COLUMNS, DONE, mark_of, title, waiting
     from lean_herdr.board.config import BoardPaths, board_paths
     from lean_herdr.board.overview import all_views
    -from lean_herdr.board.ranking import order_key, read_ranks, read_traits, refusal
    +from lean_herdr.board.ranking import order_key, own_types, read_ranks, read_traits, refusal
     from lean_herdr.board.todo import Todo, TodoError, task_ids
     from lean_herdr.board.vaultfs import VaultError
     from lean_herdr.orders.orderlog import state_dir
    @@ -137,6 +137,8 @@ def list_tasks(
         mark = None if column is None else mark_of(column)
         if column is not None and mark is None:
             return {"ok": False, "error": no_column(column)}
    +    if kind is not None:
    +        (kind,) = own_types([kind], paths.types)
         refused = refusal(kind, priority, paths.types)
         if refused is not None:
             return {"ok": False, "error": refused}

`lean_herdr/board/ranking.py`:

    diff --git a/lean_herdr/board/ranking.py b/lean_herdr/board/ranking.py
    index 6719323..4c283eb 100644
    --- a/lean_herdr/board/ranking.py
    +++ b/lean_herdr/board/ranking.py
    @@ -5,7 +5,7 @@ Pure and read-only: no card's type, priority or area is ever changed here.
     
     from __future__ import annotations
     
    -from collections.abc import Mapping, Sequence
    +from collections.abc import Iterable, Mapping, Sequence
     from dataclasses import dataclass
     
     from lean_herdr.board.columns import DONE, DROPPED
    @@ -23,6 +23,7 @@ class Traits:
         #: None: the card names no type, or none that can be told.
         type: str | None
         priority: str
    +    #: In lower case: two spellings are one area.
         areas: tuple[str, ...]
     
     
    @@ -36,6 +37,15 @@ def no_priority(name: str) -> str:
         return f"unknown_priority: {name!r} is none of {', '.join(PRIORITIES)}"
     
     
    +def own_types(names: Iterable[str], types: Sequence[str]) -> list[str]:
    +    """These types as the board's table spells them, each once. One it does not have stays as it is.
    +
    +    Obsidian ignores the case of a tag, so `#Typ/Bug` is the type `bug`.
    +    """
    +    own = {one.casefold(): one for one in types}
    +    return list({name.casefold(): own.get(name.casefold(), name) for name in names}.values())
    +
    +
     def refusal(kind: str | None, priority: str | None, types: Sequence[str]) -> str | None:
         """What is wrong with the type and the priority a command names. None: nothing."""
         if kind is not None and kind not in types:
    @@ -50,7 +60,7 @@ def read_traits(todo: Todo, paths: BoardPaths) -> tuple[dict[str, Traits], list[
         found: dict[str, Traits] = {}
         warnings: list[str] = []
         for card in todo.cards.values():
    -        kinds = todo.tag_names(card, paths.type_tag)
    +        kinds = own_types(todo.tag_names(card, paths.type_tag), paths.types)
             kind = kinds[0] if len(kinds) == 1 else None
             if len(kinds) > 1:
                 warnings.append(f"ambiguous_type: {card.id}: {', '.join(kinds)}")
    @@ -63,7 +73,8 @@ def read_traits(todo: Todo, paths: BoardPaths) -> tuple[dict[str, Traits], list[
             elif card.priorities and (priority == NORMAL or priority not in PRIORITIES):
                 warnings.append(f"unknown_priority: {card.id}: {priority}")
                 priority = NORMAL
    -        found[card.id] = Traits(kind, priority, todo.tag_names(card, paths.area_tag))
    +        areas = (area.casefold() for area in todo.tag_names(card, paths.area_tag))
    +        found[card.id] = Traits(kind, priority, tuple(dict.fromkeys(areas)))
         return found, warnings
     
     

`lean_herdr/board/runs.py`:

    diff --git a/lean_herdr/board/runs.py b/lean_herdr/board/runs.py
    index b8ef228..48ccbf3 100644
    --- a/lean_herdr/board/runs.py
    +++ b/lean_herdr/board/runs.py
    @@ -52,8 +52,9 @@ class Runs:
     class _Budget:
         """A runner that gives every call what is left of the `limit` they share.
     
    -    `expired` stays set from the first call that got no answer in time. The callers take such
    -    a call for a missing file or branch, so nothing they conclude after it counts.
    +    `expired` stays set from the first call that got no answer in time. Some callers take such a
    +    call for a missing file or branch, others for a git that failed: whatever they conclude after it
    +    does not count.
         """
     
         def __init__(self, runner: Any, limit: float, now: Callable[[], float]) -> None:

`lean_herdr/board/todo.py`:

    diff --git a/lean_herdr/board/todo.py b/lean_herdr/board/todo.py
    index 57f0165..c653fe6 100644
    --- a/lean_herdr/board/todo.py
    +++ b/lean_herdr/board/todo.py
    @@ -410,9 +410,12 @@ def untagged(text: str) -> str:
     
     @cache
     def _below(*prefixes: str) -> re.Pattern[str]:
    -    """A code span, which only quotes, or a tag `<prefix>/<name>` with the space before it."""
    +    """A code span, which only quotes, or a tag `<prefix>/<name>` with the space before it.
    +
    +    The case of the prefix does not count, as in Obsidian."""
         any_of = "|".join(map(re.escape, prefixes))
    -    return re.compile(rf"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)|\s*(?<!\S)(?:{any_of})/([\w/-]+)")
    +    span = r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)"
    +    return re.compile(rf"{span}|\s*(?<!\S)(?:{any_of})/([\w/-]+)", re.IGNORECASE)
     
     
     def tag_names(text: str, prefix: str) -> tuple[str, ...]:

Run the same command again. Expected: PASS.

@call verify(README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/runs.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_columns.py tests/test_plancmd.py tests/test_ranking.py tests/test_target.py)
@call gate(lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/runs.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_columns.py tests/test_plancmd.py tests/test_ranking.py tests/test_target.py)
@call commit("README.md lean_herdr/board/board.py lean_herdr/board/columns.py lean_herdr/board/config.py lean_herdr/board/listing.py lean_herdr/board/ranking.py lean_herdr/board/runs.py lean_herdr/board/todo.py tests/test_board.py tests/test_board_columns.py tests/test_plancmd.py tests/test_ranking.py tests/test_target.py", "fix(board): keep the reason, ignore case, look again")
@phase-end

@phase "task-4"
@call route(implement, core, ".lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/plan/land.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py lean_herdr/safety/scan.py lean_herdr/templates/roles/orchestrator.md tests/landworld.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plancmd.py tests/test_release.py tests/test_role_prohibitions.py tests/test_scan.py tests/test_target.py")
## Task 4: landing, release, scan and target (spec section 5)

**Interfaces — Consumes:** `write_vault` (`tests/doubles.py`), the scripted `wt` of `tests/landworld.py`.
**Produces:** `land.is_merged(root, slug, orders_dir, cfg=None) -> bool | None`,
`Landing.end`, `scan.new_names(root, commit, parents) -> list[str]`, `Release.end_broken_off() -> dict`.
`landcopy.rerun` raises RuntimeError when the copy gives no answer; `plancmd.main` makes the line of it.

Decisions:

- Point 1: `merged` stands in every answer of `plan land` about a run, `null` when git gives no answer. A
  run the human merged by hand counts as merged, too. When the command breaks off, by a crash, an error of
  the log or a copy that dies, `main()` asks for it afterwards. It is missing only where nobody can know
  the run: a slug or a flag the command does not take, no repository, an order log it cannot read.
- Point 2: before the merge the branch must stand on the checked commit, else `branch_moved`. For what
  reaches the target beside the run, the end of the landing is the line, not the kind of file:
  - What came while a landing was running, that is behind its check and before its order ended, needs the
    human's approval before a push, a document too, in every later run until origin has it. That holds
    with `push = false` and for a landing that failed as well. The push itself takes the commit it checked.
  - A document committed on the target behind that end is an ordinary commit and exempt, as before.
  - The log could not tell the two apart. So the event that ends a landing's order now carries `end`, the
    commit the target stood on. An order without it (merged with steps still open, or older than this
    change) counts as running until origin has the landing.
  - A landing killed before its merge could not write its end. The next `plan land`, of whatever run,
    writes it before its checks: the order ends as failed, and `end` is where that order's own target
    stands then. So a document committed between the kill and that call waits as well; one behind the call
    is exempt. A landing that merged stays open, its own run goes on with it.
  - `--approve` lifts it, as it lifts every other `unchecked_commits`.
  - One gap stays: a landing that stops at its rebase has no order yet, so a document of these seconds is
    an ordinary one for the next call.
- Point 3: an ordinary failure before `main` moves already ended the order as failed; a test now holds
  that. New: git may fail behind the move, then the release goes on; and a release that was killed is
  ended by the next call, also by one without `--approve`. `broken_off` names the orders.
- Point 5: the finding for a name has `(file name)` in place of the file. Any other finding in a file with
  such a name says `(name withheld)`. The marker `scan-ok` exempts no name.
- Point 7 is described wrongly in the spec: `plan next` answers `config_error` for a broken
  `[land.<repo>]` already, and `test_next_answers_a_broken_land_table_with_config_error` passes without a
  change. What did break off on such a table was the pre-review of a finished plan order:
  `prereview_input` promises never to raise and did. It now skips with the note `config_error`.
- Point 8: the orchestrator's permissions allow no `git branch`, so the deletion stays with the human and
  the prompt says so. The permissions do not change.
- One test each in `tests/test_dispatch.py` and `tests/test_dispatch_await.py` pretended that git finds no
  spec, which is `no_spec` now. They hand over a spec without cards instead and pass before and after.
- `lean_herdr/templates/**` changes in the role prompt alone.

### Step 1 — tests

`tests/landworld.py`:

    diff --git a/tests/landworld.py b/tests/landworld.py
    index d0d6a97..e1faadc 100644
    --- a/tests/landworld.py
    +++ b/tests/landworld.py
    @@ -19,7 +19,8 @@ BOTH = LandSettings(work="dev", merge=True, push=True)
     RESULT = "VERDIKT: result"
     
     #: What `wt` does as far as `plan land` can see it. `break-<verb>` beside it makes one fail,
    -#: `after-merge` stands for the project's post-merge hook.
    +#: `before-merge` for what happens between the last check and the merge, `after-merge` for the
    +#: project's post-merge hook.
     WT = """#!{python}
     import pathlib, subprocess, sys
     here = pathlib.Path(__file__).parent
    @@ -37,6 +38,8 @@ rows = git("worktree", "list", "--porcelain").splitlines()
     if verb == "rebase":
         git("rebase", args[2])
     elif verb == "merge":
    +    if (here / "before-merge").exists():
    +        subprocess.run(["sh", here / "before-merge"], check=True)
         tip = git("rev-parse", "HEAD").strip()
         git("merge", "--ff-only", tip, cwd=rows[0].split()[1])
         if (here / "after-merge").exists():

`tests/test_dispatch.py`:

    diff --git a/tests/test_dispatch.py b/tests/test_dispatch.py
    index bddc74b..786299d 100644
    --- a/tests/test_dispatch.py
    +++ b/tests/test_dispatch.py
    @@ -1681,8 +1681,8 @@ def test_an_agent_name_over_32_characters_is_refused_before_any_pane(monkeypatch
     def test_an_agent_name_of_exactly_32_characters_still_dispatches(monkeypatch, tmp_path, capsys):
         root = tmp_path / "repo"
         write_role_fixture(root, "builder")
    -    # No repository here: git finds no spec, and the target is the work branch.
    -    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: None)
    +    # No repository here: the spec names no card, and the target is the work branch.
    +    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: "# A spec\n")
         seen = _spy_dispatch(monkeypatch)
         result = _line(
             [

`tests/test_dispatch_await.py`:

    diff --git a/tests/test_dispatch_await.py b/tests/test_dispatch_await.py
    index 8637950..83e653f 100644
    --- a/tests/test_dispatch_await.py
    +++ b/tests/test_dispatch_await.py
    @@ -1019,8 +1019,8 @@ def test_main_routes_from_and_after_through_to_the_event(main_root, capsys):
     
     
     def test_main_routes_the_plan_fields_through_to_the_event(main_root, monkeypatch, capsys):
    -    # No repository here: git finds no spec, and the target is the work branch.
    -    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: None)
    +    # No repository here: the spec names no card, and the target is the work branch.
    +    monkeypatch.setattr("lean_herdr.plan.target.read_at", lambda *_a, **_kw: "# A spec\n")
         code = main(
             [
                 "order",

`tests/test_land.py`:

    diff --git a/tests/test_land.py b/tests/test_land.py
    index af52ed7..38afdcb 100644
    --- a/tests/test_land.py
    +++ b/tests/test_land.py
    @@ -11,12 +11,13 @@ from pathlib import Path
     
     import pytest
     
    +from lean_herdr.adapters.bus import BusError
     from lean_herdr.adapters.herdr import Herdr
     from lean_herdr.board import runs
     from lean_herdr.board.overview import all_views
    -from lean_herdr.orders.orderlog import append, read_events
    +from lean_herdr.orders.orderlog import OrderLogError, append, read_events
     from lean_herdr.plan import land as module
    -from lean_herdr.plan import landcopy
    +from lean_herdr.plan import landcopy, plancmd
     from lean_herdr.plan.adopt import HUMAN
     from lean_herdr.plan.land import PROTECTED, Lander, hook_problem, landings, matches
     from lean_herdr.plan.landcfg import LandSettings, land_settings
    @@ -541,7 +542,7 @@ def test_the_push_scans_the_target_once_more(world):
         world.land()
         (world.bin / "break-remove").unlink()
         world.on_target("docs/x.md", f"{KEY}\n")
    -    answer = world.land()
    +    answer = world.land(approve=world.tip())
         assert answer["error"].startswith("scan_findings: ") and answer["findings"]
     
     
    @@ -552,6 +553,204 @@ def test_two_landings_at_once_exclude_each_other(world):
         assert world.land()["ok"] is True
     
     
    +def test_a_branch_that_moves_behind_the_checks_is_not_merged(world, monkeypatch):
    +    real = Lander._rebase
    +
    +    def moving(lander):
    +        real(lander)
    +        world.work("docs/late.md", "x\n")
    +
    +    checked, before = world.tip(), world.tip("dev")
    +    with monkeypatch.context() as patch:
    +        patch.setattr(Lander, "_rebase", moving)
    +        answer = world.land()
    +    assert answer["error"].startswith("branch_moved: ") and checked in answer["error"]
    +    assert answer["merged"] is False and world.verbs() == [] and world.tip("dev") == before
    +    assert [one.state for one in landings(world.orders)] == ["failed"]
    +
    +
    +def test_a_document_that_slips_into_the_merge_waits_for_the_human(world):
    +    before = world.on_origin()
    +    (world.bin / "before-merge").write_text(
    +        f"cd '{world.worktree}' && mkdir -p docs && echo x > docs/late.md\n"
    +        "git add -A && git commit -q -m late\n"
    +    )
    +    for _ in range(2):
    +        answer = world.land()
    +        assert answer["error"].startswith("unchecked_commits: ") and world.on_origin() == before
    +        assert steps(answer) == ["merged", "closed", "removed"]
    +        assert answer["problems"][0]["commits"] == [world.tip("dev")] != [answer["tip"]]
    +    assert world.land(approve=answer["tip"])["ok"] is True
    +    assert world.on_origin() == world.tip("dev")
    +
    +
    +def test_the_next_run_does_not_take_such_a_document_along(world):
    +    given = {"to_agent": "plan-land", "plan": "other", "step": "land", "target": "dev"}
    +    merged = world.on_target("docs/other.md", "x\n")
    +    tip = {"tip": merged, "commits": [merged]}
    +    append("o-5", "created", "plan-land", {**given, **tip}, orders=world.orders)
    +    late = world.on_target("docs/late.md", "x\n")
    +    answer = world.land()
    +    assert codes(answer) == ["unchecked_commits"] and answer["problems"][0]["commits"] == [late]
    +    append("o-5", "completed", "plan-land", {"message": "landed"}, orders=world.orders)
    +    assert waiting(world) == [late], "it does not say where the target stood, so nobody can tell"
    +    world.to_origin("dev")
    +    world.on_target("docs/later.md", "x\n")
    +    assert world.land()["ok"] is True, "origin has that landing, so nothing waits any more"
    +
    +
    +def test_what_came_during_a_landing_killed_before_its_merge_waits(world):
    +    """The landing of another run: the next call ends it, and that is where the line is drawn."""
    +    given = {"to_agent": "plan-land", "plan": "other", "step": "land", "tip": world.tip()}
    +    for task_id, target in (("o-5", "dev"), ("o-6", "main")):
    +        onto = {"target": target, "base": world.tip(target)}
    +        append(task_id, "created", "plan-land", {**given, **onto}, orders=world.orders)
    +    assert world.tip("dev") == world.on_origin(), "origin has the base, but not the landing"
    +    late = world.on_target("docs/late.md", "x\n")
    +    answer = world.land()
    +    assert codes(answer) == ["unchecked_commits"] and answer["problems"][0]["commits"] == [late]
    +    ended = {one.id: (one.state, one.end) for one in landings(world.orders)}
    +    assert ended == {"o-5": ("failed", late), "o-6": ("failed", world.tip("main"))}
    +    world.on_target("docs/later.md", "x\n")
    +    assert waiting(world) == [late], "the landing had ended before the other one"
    +    assert codes(world.land()) == ["unchecked_commits"]
    +    assert world.land(approve=world.tip())["ok"] is True
    +
    +
    +def waiting(world):
    +    """What of the target a later run, `plan/other`, asks the human for."""
    +    world.git("branch", "-f", "plan/other", "dev")
    +    later = Lander(
    +        world.root, "other", BOTH, {}, orders_dir=world.orders, close=world.close, runner=world
    +    )
    +    return [commit for found in later._origin() for commit in found["commits"]]
    +
    +
    +def late_document(world, hook):
    +    """Someone commits a document on the target while `wt merge` runs."""
    +    (world.bin / hook).write_text(
    +        f"cd '{world.root}' && mkdir -p docs && echo x > docs/late.md\n"
    +        "git add -A && git commit -q -m late\n"
    +    )
    +
    +
    +def test_a_document_that_came_during_a_landing_waits_until_origin_has_it(world):
    +    late_document(world, "after-merge")
    +    assert world.land(MERGE_ONLY)["ok"] is True
    +    late = world.tip("dev")
    +    world.on_target("docs/spec.md", "x\n")
    +    assert waiting(world) == [late], "the landing had ended before the other one"
    +    answer = world.land()
    +    assert answer["error"].startswith("unchecked_commits: ") and answer["merged"] is True
    +    assert answer["problems"][0]["commits"] == [late]
    +    world.to_origin("dev")
    +    assert waiting(world) == []
    +
    +
    +def test_a_document_committed_behind_a_landing_goes_along(world):
    +    assert world.land(MERGE_ONLY)["ok"] is True
    +    world.on_target("docs/spec.md", "x\n")
    +    assert waiting(world) == []
    +    assert world.land()["ok"] is True and world.on_origin() == world.tip("dev")
    +
    +
    +def test_a_document_that_made_the_merge_fail_waits_as_well(world):
    +    late_document(world, "before-merge")
    +    assert world.land()["error"].startswith("merge_failed: ")
    +    late = world.tip("dev")
    +    (world.bin / "before-merge").unlink()
    +    world.on_target("docs/spec.md", "x\n")
    +    assert waiting(world) == [late]
    +    assert codes(world.land()) == ["unchecked_commits"]
    +    assert world.land(approve=world.tip())["ok"] is True
    +    assert world.on_origin() == world.tip("dev") and waiting(world) == []
    +
    +
    +def test_a_document_that_comes_during_the_push_stays_behind_and_waits(world, monkeypatch):
    +    real, late = Lander._hook, []
    +
    +    def hook(lander):
    +        if world.closed:
    +            late.append(world.on_target("docs/late.md", "x\n"))
    +        return real(lander)
    +
    +    monkeypatch.setattr(Lander, "_hook", hook)
    +    answer = world.land()
    +    assert answer["ok"] is True and world.on_origin() == answer["tip"] != world.tip("dev")
    +    assert waiting(world) == late and len(late) == 1
    +
    +
    +# -- `merged` in every answer
    +
    +
    +def test_every_answer_about_a_merged_run_says_so(world, monkeypatch, tmp_path, capsys):
    +    (world.bin / "break-remove").touch()
    +    world.land()
    +    loose = world.on_target("app/by_hand.py", "x\n")
    +    said = {
    +        "land_off": world.land(LandSettings()),
    +        "usage_error": world.land(approve="HEAD"),
    +        "approve_mismatch": world.land(approve=loose),
    +    }
    +    with monkeypatch.context() as patch:
    +        patch.setenv("LEAN_HERDR_ROLE", "orchestrator")
    +        said["human_only"] = world.land(approve=loose)
    +    with (world.orders.parent / "land.lock").open("a") as handle:
    +        fcntl.flock(handle, fcntl.LOCK_EX)
    +        said["land_running"] = world.land()
    +    monkeypatch.setattr(landcopy, "BIN", world.bin)
    +    monkeypatch.chdir(world.root)
    +    write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
    +    assert main(["land", "shop"]) == 0
    +    said["config_error"] = json.loads(capsys.readouterr().out)
    +    for code, answer in said.items():
    +        assert answer["ok"] is False and answer["error"].startswith(f"{code}: "), answer
    +        assert answer["merged"] is True, code
    +
    +
    +def test_a_run_the_human_merged_is_merged_as_well(world):
    +    world.git("merge", "-q", "--ff-only", "plan/shop")
    +    answer = world.land()
    +    assert answer["error"].startswith("land_refused: ") and answer["merged"] is True
    +
    +
    +def test_merged_is_unknown_when_git_does_not_answer(world, monkeypatch):
    +    def broken(*_args, **_kwargs):
    +        raise ScanError("git rev-parse: TimeoutExpired")
    +
    +    (world.bin / "break-remove").touch()
    +    world.land()
    +    monkeypatch.setattr(module, "commit_of", broken)
    +    assert world.land()["merged"] is None
    +
    +
    +@pytest.mark.parametrize(
    +    "error",
    +    [OrderLogError("log_unreadable: o-9"), BusError("git exited 1"), RuntimeError("boom")],
    +    ids=["log", "bus", "crash"],
    +)
    +def test_a_landing_that_breaks_off_says_merged_once_the_run_is_known(
    +    world, monkeypatch, capsys, error
    +):
    +    def broken(*_args, **_kwargs):
    +        raise error
    +
    +    def answer():
    +        assert main(["land", "shop"]) == 0
    +        said = json.loads(capsys.readouterr().out)
    +        assert said["ok"] is False and str(error) in said["error"]
    +        return said
    +
    +    (world.bin / "break-remove").touch()
    +    world.land()
    +    monkeypatch.setattr(landcopy, "BIN", world.bin)
    +    monkeypatch.chdir(world.root)
    +    monkeypatch.setattr(module, "land", broken)
    +    assert answer()["merged"] is True
    +    monkeypatch.setattr(plancmd, "canonical_root", broken)
    +    assert "merged" not in answer(), "no repository, so nobody knows the run"
    +
    +
     # -- `plan next` and the board
     
     
    @@ -708,6 +907,14 @@ def test_it_outlives_the_installation_under_the_real_wt(world, installed, tmp_pa
         """The same with worktrunk itself, whose hook runs in the background."""
         real = Path.home() / ".config/worktrunk"
         before = snapshot(real)
    +    try:
    +        lands_under_the_real_wt(world, installed, tmp_path, monkeypatch)
    +    finally:
    +        # A check that fails half-way is when it matters most.
    +        assert snapshot(real) == before, "nothing was written to the real config of wt"
    +
    +
    +def lands_under_the_real_wt(world, installed, tmp_path, monkeypatch):
         (world.bin / "wt").unlink()
         (tmp_path / "home").mkdir()
         monkeypatch.setenv("HOME", str(tmp_path / "home"))
    @@ -728,7 +935,6 @@ def test_it_outlives_the_installation_under_the_real_wt(world, installed, tmp_pa
         lands_without_its_installation(world, installed)
         pushed = world.origin / "refs/heads/dev"
         assert gone.stat().st_mtime_ns < pushed.stat().st_mtime_ns, "gone before the push"
    -    assert snapshot(real) == before, "nothing was written to the real config of wt"
     
     
     def test_nothing_of_the_copy_reaches_the_tests_the_merge_starts(world, installed):
    @@ -739,11 +945,22 @@ def test_nothing_of_the_copy_reaches_the_tests_the_merge_starts(world, installed
         assert "PYTHONPATH" not in seen.read_text() and "lean-herdr-land-" not in seen.read_text()
     
     
    -def test_a_copy_that_dies_is_still_one_json_line(monkeypatch, capsys):
    +def test_a_copy_that_dies_is_still_one_json_line(world, monkeypatch, capsys):
    +    monkeypatch.chdir(world.root)
         monkeypatch.setattr(landcopy, "_LAUNCHER", "raise SystemExit('no {copy!r}')")
         assert main(["land", "shop"]) == 0
         answer = json.loads(capsys.readouterr().out)
    -    assert answer["ok"] is False and answer["error"].startswith("plan_crashed: ")
    +    assert answer["ok"] is False and answer["error"].startswith("plan_crashed: plan land ended ")
    +    assert answer["merged"] is False
    +
    +
    +def test_a_copy_that_dies_behind_the_merge_says_merged(world, installed):
    +    """The installation is gone by then, so nothing of it can be imported any more."""
    +    (world.bin / "after-merge").write_text(f"rm -r '{installed}'\n")
    +    world.script(world.bin / "herdr", "#!/bin/sh\nkill -9 $PPID\n")
    +    answer = call(world, installed, "land", "shop")
    +    assert not installed.exists() and world.tip("dev") == world.tip()
    +    assert answer["error"].startswith("plan_crashed: ") and answer["merged"] is True
     
     
     @pytest.mark.parametrize(

`tests/test_plancmd.py`:

    diff --git a/tests/test_plancmd.py b/tests/test_plancmd.py
    index 468f1ab..4242ed8 100644
    --- a/tests/test_plancmd.py
    +++ b/tests/test_plancmd.py
    @@ -20,7 +20,7 @@ from lean_herdr.plan.plancmd import (
         prereview_input,
         show_result,
     )
    -from tests.doubles import Completed
    +from tests.doubles import Completed, write_vault
     
     ROOT = Path("/repo")
     SLUG = "shop"
    @@ -447,6 +447,16 @@ def test_a_broken_routing_table_is_a_config_error(cwd_repo, capsys):
         assert _line(capsys)["error"].startswith("config_error: routing.implement:")
     
     
    +def test_next_answers_a_broken_land_table_with_config_error(
    +    cwd_repo, capsys, monkeypatch, tmp_path
    +):
    +    write_vault(monkeypatch, tmp_path, f"[land.{tmp_path.name}]\npush = true\n")
    +    assert main(["next", "shop"]) == 0
    +    answer = _line(capsys)
    +    assert answer["ok"] is False and answer["error"].startswith("config_error: ")
    +    assert "push = true needs merge = true" in answer["error"]
    +
    +
     WT = Path("/wt/shop")
     
     

`tests/test_release.py`:

    diff --git a/tests/test_release.py b/tests/test_release.py
    index fd81338..c857c63 100644
    --- a/tests/test_release.py
    +++ b/tests/test_release.py
    @@ -265,6 +265,12 @@ def test_an_approval_is_for_this_commit_and_from_no_agent(world, monkeypatch):
     # -- an end after every step, then the same call again
     
     
    +def releases(world):
    +    """The state of every release order, newest first."""
    +    orders = [fold(read_events(one, orders=world.orders)) for one in task_ids(orders=world.orders)]
    +    return [one.state for one in orders if one.step == "release"]
    +
    +
     def test_a_main_that_moved_since_the_check_stays(world, monkeypatch):
         tip, real = world.tip("dev"), module._advance
     
    @@ -275,9 +281,40 @@ def test_a_main_that_moved_since_the_check_stays(world, monkeypatch):
         with monkeypatch.context() as patch:
             patch.setattr(module, "_advance", late)
             assert call(world, approve=tip)["error"].startswith("main_moved: ")
    +    assert releases(world) == ["failed"]
         assert world.tip("main") == world.tip("dev~1") and world.on_origin("main") != world.tip("main")
     
     
    +def test_a_git_that_fails_behind_the_move_of_main_ends_no_release(world, monkeypatch):
    +    real = module._advance
    +
    +    def late(root, branch, old, new):
    +        real(root, branch, old, new)
    +        if branch == "main":
    +            raise ScanError("git merge: TimeoutExpired")
    +
    +    monkeypatch.setattr(module, "_advance", late)
    +    assert call(world, approve=world.tip("dev"))["ok"] is True
    +    assert releases(world) == ["completed"]
    +
    +
    +def test_a_release_killed_before_main_moved_is_ended_by_the_next_call(world, monkeypatch):
    +    def killed(*_args):
    +        raise Killed
    +
    +    tip, old = world.tip("dev"), world.tip("dev~1")
    +    for approve, ok in ((None, True), (old, False), (tip, True)):
    +        with monkeypatch.context() as patch:
    +            patch.setattr(module, "_advance", killed)
    +            with pytest.raises(Killed):
    +                call(world, approve=tip)
    +        left = task_ids(orders=world.orders)[0]
    +        answer = call(world, approve=approve)
    +        assert (answer["ok"], answer["broken_off"]) == (ok, [left]), answer
    +    assert releases(world) == ["completed", "failed", "failed", "failed"]
    +    assert "broken_off" not in call(world, approve=tip)
    +
    +
     def test_a_failed_push_is_repeated_alone(world):
         tip = world.tip("dev")
         world.script(world.hook, HOOK.replace("exec", "echo the tests fail; exit 1; exec"))
    @@ -324,8 +361,25 @@ def test_a_conflict_on_the_way_back_is_reported_and_left_alone(world):
         world.git("switch", "-q", "dev")
         world.git("merge", "-q", "-X", "ours", "main")
         assert call(world, "feat/x", tip)["ok"] is True, "the human merged it"
    -    states = [fold(read_events(one, orders=world.orders)) for one in task_ids(orders=world.orders)]
    -    assert [one.state for one in states if one.step == "release"] == ["completed"]
    +    assert releases(world) == ["completed"]
    +
    +
    +def test_a_conflict_stays_in_the_answer_when_git_fails_after_it(world, monkeypatch):
    +    world.git("switch", "-q", "-c", "feat/x", "main")
    +    tip = world.on_target("app/1.py", "another shop\n")
    +    real = module._line
    +
    +    def broken(root, *args):
    +        if args[0] == "commit-tree" and args[-1].startswith("Merge branch"):
    +            raise ScanError("git commit-tree exited 128: fatal: no space left")
    +        return real(root, *args)
    +
    +    monkeypatch.setattr(module, "_line", broken)
    +    answer = call(world, "feat/x", tip)
    +    conflict, failed = answer["error"].split("; git_failed: ")
    +    assert conflict.startswith("merge_back_conflict: ") and conflict.endswith("app/1.py")
    +    assert failed == "feat/x: git commit-tree exited 128: fatal: no space left"
    +    assert (answer["pushed"], answer["merged_back"]) == (True, [])
     
     
     # -- the command

`tests/test_role_prohibitions.py`:

    diff --git a/tests/test_role_prohibitions.py b/tests/test_role_prohibitions.py
    index e7f698e..f862bda 100644
    --- a/tests/test_role_prohibitions.py
    +++ b/tests/test_role_prohibitions.py
    @@ -351,6 +351,30 @@ MANDATORY_SENTENCES = [
             "wt -C <repo_root> remove <branch> --yes",
             "A 3.4: the worktree goes only once its panes are closed",
         ),
    +    (
    +        "orchestrator.md",
    +        (
    +            "only the push is left: report that the human runs `lean-herdr plan land <slug>`, "
    +            "and stop."
    +        ),
    +        "e-7: no agent pushes the main branch, behind a merge neither",
    +    ),
    +    (
    +        "orchestrator.md",
    +        (
    +            "After a landing on any other branch than the default branch, `plan/<slug>` stays: "
    +            "`branch_removed` is `false`, and that is no failure."
    +        ),
    +        "e-17: `wt remove` deletes only what the default branch has",
    +    ),
    +    (
    +        "orchestrator.md",
    +        (
    +            "Name the command in your report, `git branch -d plan/<slug>`, which deletes only a "
    +            "fully merged branch. You never delete a branch yourself: that stays with the human."
    +        ),
    +        "e-17: the role's permissions do not cover the deletion",
    +    ),
         (
             "orchestrator.md",
             "`agent_blocked` means a dialog waits in a worker's pane",

`tests/test_scan.py`:

    diff --git a/tests/test_scan.py b/tests/test_scan.py
    index ab24b90..dec34ac 100644
    --- a/tests/test_scan.py
    +++ b/tests/test_scan.py
    @@ -228,6 +228,48 @@ def test_a_patch_cut_short_is_no_clean_patch():
             list(module._added(b"+++ b/a\n@@ -0,0 +1,2 @@\n+one\n"))
     
     
    +def test_the_name_of_a_new_file_is_searched_and_never_repeated(repo, scan):
    +    sha = repo.commit(f"docs/{KEY}.txt", f"{KEY}\n")
    +    answer, out = scan()
    +    assert answer["findings"] == [
    +        {"commit": sha, "file": "(file name)", "line": None, "rule": "anthropic_key"},
    +        {"commit": sha, "file": "(name withheld)", "line": 1, "rule": "anthropic_key"},
    +    ]
    +    assert BODY[:12] not in out
    +
    +
    +def test_a_private_word_in_a_name_counts_once_it_is_new(repo, scan, tmp_path):
    +    repo.commit("a.txt", "x\n")
    +    repo.commit("Zebra/old.txt", "x\n")
    +    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    +    (tmp_path / "machine.toml").write_text('[scan]\nprivate = ["zebra"]\n')
    +    repo.commit("Zebra/old.txt", "y\n")
    +    assert scan()[0]["ok"] is True, "origin knows the name"
    +    repo.git("mv", "a.txt", "my_zebra.txt")
    +    repo.git("commit", "-q", "-m", "rename")
    +    moved = repo.git("rev-parse", "HEAD")
    +    key = repo.commit("Zebra/old.txt", f"{KEY}\n")
    +    repo.git("rm", "-q", "my_zebra.txt")
    +    repo.git("commit", "-q", "-m", "gone")
    +    answer, out = scan()
    +    assert [(f["commit"], f["file"], f["rule"]) for f in answer["findings"]] == [
    +        (moved, "(file name)", "private:1"),
    +        (key, "(name withheld)", "anthropic_key"),
    +    ]
    +    assert "zebra" not in out.lower()
    +
    +
    +def test_a_merge_answers_only_for_names_none_of_its_parents_has(repo, scan):
    +    repo.git("switch", "-q", "-c", "side")
    +    side = repo.commit(f"{KEY}-side", "x\n")
    +    repo.git("switch", "-q", "main")
    +    repo.commit("main.txt", "x\n")
    +    repo.git("merge", "-q", "--no-ff", "--no-commit", "side")
    +    merge = repo.commit(f"{KEY}-evil", "x\n")
    +    found = [(f["commit"], f["file"]) for f in scan()[0]["findings"]]
    +    assert sorted(found) == sorted([(side, "(file name)"), (merge, "(file name)")])
    +
    +
     # -- --push
     
     
    @@ -284,6 +326,16 @@ def test_no_agent_pushes_the_main_branch_the_vault_names(repo, push, monkeypatch
         assert push(lines["dev"])["ok"] is True
     
     
    +def test_a_broken_table_holds_the_push_of_an_agent(repo, push, monkeypatch, tmp_path):
    +    """Nobody can tell which branch is the human's."""
    +    write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
    +    new = repo.commit("a.txt", "x\n")
    +    monkeypatch.setenv("LEAN_HERDR_ROLE", "x")
    +    answer = push(f"{new} {new} refs/heads/dev {repo.base}\n")
    +    assert answer["ok"] is False and answer["error"].startswith("scan_failed: ")
    +    assert "push = true needs merge = true" in answer["error"]
    +
    +
     def test_push_to_an_empty_remote_scans_every_commit(repo, push):
         repo.git("update-ref", "-d", "refs/remotes/origin/main")
         answer = push(f"refs/heads/main {repo.base} refs/heads/main {ZERO}\n")

`tests/test_target.py`:

    diff --git a/tests/test_target.py b/tests/test_target.py
    index eea49ef..366665a 100644
    --- a/tests/test_target.py
    +++ b/tests/test_target.py
    @@ -169,6 +169,19 @@ def test_a_spec_that_stands_on_the_feature_branch_alone_is_found(world):
         assert resolve(world.root, "docs/specs/big.md", runner=world.repo) == "feat/big"
     
     
    +def test_a_spec_no_branch_carries_starts_no_run(world):
    +    """Its cards name the target, so without it nobody knows where the run goes."""
    +    world.repo.git("branch", "feat/big")
    +    world.cards("#branch/feat/big")
    +    for start in (resolve, lambda root, spec, **kw: for_worktree(root, "plan/shop", spec, **kw)):
    +        with pytest.raises(PlanError) as caught:
    +            start(world.root, "docs/specs/none.md", runner=world.repo)
    +        assert str(caught.value) == "no_spec: no docs/specs/none.md on dev or feat/big"
    +    answer = world.order(spec="docs/specs/none.md")
    +    assert answer["ok"] is False and answer["error"].startswith("no_spec: ")
    +    assert plan_orders("shop", orders_dir=world.log) == []
    +
    +
     def test_a_todo_that_cannot_be_read_stops_the_run_and_quotes_nothing(world):
         (world.vault / "Todo.md").write_bytes(b"\xff secret")
         assert world.order()["error"] == "todo_unreadable: UnicodeDecodeError"
    @@ -333,6 +346,15 @@ def test_the_judge_of_a_plan_reads_the_diff_since_the_target(world):
         assert PLAN_FILE.endswith("shop.lmd.md")
     
     
    +def test_a_broken_table_costs_the_judge_and_not_the_finished_order(world, monkeypatch, tmp_path):
    +    order = fold(read_events(world.order()["task_id"], orders=world.log))
    +    write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
    +    chosen = prereview_input(
    +        order, root=world.root, branch=None, worktree_list={}, runner=world.repo
    +    )
    +    assert chosen.skip == "config_error"
    +
    +
     @pytest.mark.parametrize("ref", ["refs/heads/dev", "refs/remotes/origin/dev"])
     def test_a_run_is_done_once_its_target_carries_it_here_or_on_origin(tmp_path, ref):
         repo, log = GitRepo(tmp_path / "repo"), tmp_path / "orders"

Run `uv run pytest tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plancmd.py tests/test_release.py tests/test_role_prohibitions.py tests/test_scan.py tests/test_target.py`.
Expected: 25 failed, 591 passed, all twenty-five tests this step adds or changes. These pass already:
`test_a_document_committed_behind_a_landing_goes_along`, `test_a_broken_table_holds_the_push_of_an_agent`,
`test_next_answers_a_broken_land_table_with_config_error` and the sentence `only the push is left: …`.

### Step 2 — implementation

`INSTALL.md`:

    diff --git a/INSTALL.md b/INSTALL.md
    index b742800..fdaefe2 100644
    --- a/INSTALL.md
    +++ b/INSTALL.md
    @@ -11,7 +11,7 @@ Herdr installs no toolchains — these things must be present:
     
     | What | What for | Installation |
     |---|---|---|
    -| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with thirteen verbs (board, dispatch, guard, llm, models, overview, plan, plugin, providers, release, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@dev"` — a snapshot of `dev`, the work branch of this repository, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
    +| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with thirteen verbs (board, dispatch, guard, llm, models, overview, plan, plugin, providers, release, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@dev"` — a snapshot of `dev`, the work branch of this repository, see [Updating](#updating). In a fresh clone run `git switch dev` first, and name the clone's own path. A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
     | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
     | `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |
     | `lean-md` >= 0.2.4 | a plan's structure (`lean-herdr plan`), the briefs, the skills behind the lean-ctx gateway | by hand: the release asset under `~/.local/share/lean-ctx/addons/bin/lean-md/<version>/`, then `command` and `binary_sha256` of the `lean-md` gateway entry in `~/.config/lean-ctx/config.toml`, and a lean-ctx restart; `lean-md outline - --json` must answer |
    @@ -234,7 +234,8 @@ opencode pane with `opencode_no_server`. Keep it out of the profiles the panes i
     
     `lean-herdr` on the PATH is a snapshot, not this checkout. In this repository the hook in
     `.config/wt.toml` installs `dev` after every `wt merge` into it. Everywhere else nothing reinstalls
    -itself; take a snapshot of the branch you want on purpose:
    +itself; take a snapshot of the branch you want on purpose. A fresh clone has no local branch `dev` yet:
    +run `git switch dev` in it first, and name its own path here:
     
         uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@dev"
         lean-herdr workspace check

`README.md`:

    diff --git a/README.md b/README.md
    index 00daee8..0b4338a 100644
    --- a/README.md
    +++ b/README.md
    @@ -116,7 +116,8 @@ Without a word from you everything starts from `main` and is merged into `main`.
     Every run has one target: the branch it starts from and is merged into. It is `work`, unless the cards
     its spec names carry a tag `#branch/<name>`; the name may contain slashes. `branch_tag` in
     `[board.<repo>]` replaces `#branch`. A card with two such tags, or cards of one run with different
    -targets, are a `branch_conflict`; a branch that does not exist is `no_target_branch`. Neither run
    +targets, are a `branch_conflict`; a branch that does not exist is `no_target_branch`; a spec that stands
    +neither on `work` nor on a branch a tag names is `no_spec`. No such run
     starts, and lean-herdr never creates the target. No agent pushes `main`, nor the branch `main =` names.
     
     The run's first order records the target, and it holds to the end. A tag you change later moves
    @@ -157,7 +158,7 @@ the run's:
     | `protected_paths` | no commit changes a check, a right or a role prompt, and none exempts a line from the scan |
     | `hook_missing` | git's `pre-push` hook runs `lean-herdr scan --push` (with `push` alone) |
     | `remote_ahead` | the target contains `origin/<target>` after a fetch (with `push` alone) |
    -| `unchecked_commits` | every commit of the target that `origin/<target>` lacks came through `plan land`, or changes only `docs/**` and `*.md` outside the protected paths; without an `origin/<target>` the distance to `origin/<main>` counts (with `push` alone) |
    +| `unchecked_commits` | every commit of the target that `origin/<target>` lacks came through `plan land`, or changes only `docs/**` and `*.md` outside the protected paths and did not reach the target while a landing was running; without an `origin/<target>` the distance to `origin/<main>` counts (with `push` alone) |
     | `check_broken` | a check ran to its end |
     
     Protected are `.config/wt.toml`, `.pre-commit-config.yaml`, `pyproject.toml`, `.claude/**`,
    @@ -169,14 +170,21 @@ lifts `protected_paths` and `unchecked_commits`, for the branch standing on exac
     what lay on the target at that moment, and goes on with the landing. The order log keeps it.
     
     Then it merges with `wt merge`, whose gates run as always, closes the panes, removes the worktree,
    -scans every commit origin lacks once more and pushes the target. When a step fails after the merge, the
    +scans every commit origin lacks once more and pushes the target. Only what was checked lands: a branch
    +that moved since the checks stops the merge (`branch_moved`). What reaches the target while a landing
    +is running, one that fails included, holds every push (`unchecked_commits`), a document too, until you
    +approve it or origin has it. What you commit once the landing has ended is an ordinary commit. `merged`
    +stands in every answer about a run, an error included: `true` once the target has the run, `null` when
    +git cannot tell. Only a call that breaks off before it knows the run goes without it: a slug or a flag
    +it does not take, no repository, an order log it cannot read. When a step fails after the merge, the
     answer says which of `merged`, `closed`, `removed` and `pushed` are done. The same command goes on at
     the first open step and never merges twice; until then `plan next` answers `land`. The merge may
     reinstall lean-herdr itself, so the command works from a copy of its own package.
     
     `removed` means the worktree; the answer names the branch apart, as `branch`, with `branch_removed`.
     `plan land` deletes no branch itself. `wt remove` deletes one only once the repository's default branch
    -has its changes, so after a landing on `dev` the branch `plan/<slug>` stays until you delete it.
    +has its changes, so after a landing on `dev` the branch `plan/<slug>` stays until you delete it:
    +`git branch -d plan/<slug>` in a checkout of `dev`, which takes only a fully merged branch.
     
     ### Releasing to main
     
    @@ -210,7 +218,8 @@ alone. It is yours, for each release anew: an agent gets `human_only`, and no se
     while `main` stands where the checks saw it. Then the command pushes `main`, never with `--force`, and
     merges it back into `work` and into the feature's branch. A conflict there is a `merge_back_conflict`
     that names the files: that branch stays as it was, and you merge it. The same call goes on at the first
    -open step.
    +open step. A release that was killed before `main` moved is over: the next call, with `--approve` or
    +without, ends its order as failed and names it in `broken_off`.
     
     It pushes neither `work` nor the feature's branch, and it leaves the panes and the worktree of a run.
     Its answer names the two commands that end them in `cleanup`.
    @@ -1013,7 +1022,8 @@ determined one.
     
         lean-herdr scan [<from>..<to>]        # default: origin/main..HEAD
     
    -searches every added line of every single commit and every commit message: private key blocks, the
    +searches every added line of every single commit, every commit message and the name of every new or
    +renamed file: private key blocks, the
     key formats of Anthropic, OpenRouter, OpenAI, GitHub, GitLab, AWS, Google and Slack, JWTs, passwords
     in addresses, long values of letters and digits behind names like `password`, `secret`, `token` or
     `api_key`, and the words of `[scan] private` in `~/.config/lean-herdr/config.toml`. An author's or
    @@ -1021,7 +1031,8 @@ committer's address that `origin/main` does not know yet is a finding too. What
     out again counts: it would be pushed all the same.
     
     A finding names `commit`, `file`, `line` and `rule`, never the text it found; a private word appears
    -as `private:<its number in the list>`. An example in a test is exempt from the key rules when its own
    +as `private:<its number in the list>`. A finding in a name has `(file name)` as its `file`, and a file
    +with such a name is `(name withheld)` in every other finding. An example in a test is exempt from the key rules when its own
     line carries the comment `lean-herdr: scan-ok`, and `exemptions` lists it. Private words know no
     exemption. The exit code is 0 only when the search ran to its end and found nothing.
     
    @@ -1108,7 +1119,8 @@ Another value is a `config_error` that names the allowed ones, and under `kind =
     is `effort_unsupported`: nothing starts, instead of a worker that quietly thinks less, and the
     error says whether the value comes from the role or from `[default]`. An `effort` in
     `[default]` reaches the orchestrator as well, whose built-in runtime is opencode. `dispatch` answers
    -with the `model` and `effort` it read from the settings; `lean-herdr overview` prints the ones the
    +with the `effort` it read from the settings and with the `model` of the call: the one from `--model` when
    +it is set, else the one from the settings. `lean-herdr overview` prints the ones the
     worker's agent was started with, which `report start` records. A reused worker keeps both.
     `[llm].effort` is a different key with values of its own.
     

`lean_herdr/plan/land.py`:

    diff --git a/lean_herdr/plan/land.py b/lean_herdr/plan/land.py
    index 5b06162..70915db 100644
    --- a/lean_herdr/plan/land.py
    +++ b/lean_herdr/plan/land.py
    @@ -24,7 +24,14 @@ from lean_herdr.orders.orders import COMMIT_RE, LAND, RELEASE, Order, fold, mess
     from lean_herdr.plan import landcopy
     from lean_herdr.plan.adopt import HUMAN, for_an_agent
     from lean_herdr.plan.landcfg import LandSettings
    -from lean_herdr.plan.plan import one_line, plan_branch, plan_path, show
    +from lean_herdr.plan.plan import (
    +    PlanError,
    +    object_at,
    +    one_line,
    +    plan_branch,
    +    plan_path,
    +    show,
    +)
     from lean_herdr.plan.plancmd import next_answer
     from lean_herdr.plan.target import of_run, plan_orders
     from lean_herdr.safety.scan import (
    @@ -66,7 +73,8 @@ PROTECTED = (
         "lean_herdr/plan/target.py",
         "lean_herdr/safety/**",
     )
    -#: What may reach origin without a run, outside the protected paths.
    +#: What may reach origin without a run, outside the protected paths and not while a landing was
    +#: running.
     DOCS = ("docs/**", "**/*.md")
     
     _HOOK_LINE = re.compile(r"^[^#\n]*\blean-herdr scan --push\b", re.MULTILINE)
    @@ -96,6 +104,8 @@ class Landing:
         commits: tuple[str, ...]
         #: Up to this commit of the target the human vouched for what came through no landing.
         waived: str
    +    #: Where the target stood when the order ended. Empty: it is open, or older than this field.
    +    end: str
     
     
     def landings(orders_dir: str | Path) -> list[Landing]:
    @@ -116,6 +126,7 @@ def landings(orders_dir: str | Path) -> list[Landing]:
                         str(given.get("base")),
                         tuple(given.get("commits") or ()),
                         str(given.get("waived") or ""),
    +                    str(events[-1].payload.get("end") or ""),
                     )
                 )
         return found
    @@ -141,6 +152,20 @@ def _merged(root: Path, slug: str, orders_dir: str | Path) -> Landing | None:
         return None
     
     
    +def is_merged(
    +    root: Path, slug: str, orders_dir: str | Path, cfg: LandSettings | None = None
    +) -> bool | None:
    +    """Whether the run's target carries it, whoever merged it. None: git gave no answer."""
    +    try:
    +        if _merged(root, slug, orders_dir) is not None:
    +            return True
    +        target = of_run(plan_orders(slug, orders_dir=orders_dir), cfg or LandSettings()).branch
    +        plan = f"{HEADS}{target}:{plan_path(slug)}"
    +        return object_at(root, plan, runner=subprocess.run) is not None
    +    except ScanError, PlanError:
    +        return None
    +
    +
     def pending(root: Path, slug: str, cfg: LandSettings, orders_dir: str | Path) -> bool:
         """Whether a run `plan land` merged still has a step ahead of it.
     
    @@ -417,6 +442,25 @@ class Lander:
             why = hook_problem(self.root)
             return [problem("hook_missing", why)] if why else []
     
    +    def _during_landings(self, there: str) -> set[str]:
    +        """What came to the target while a landing was running, that is behind its checks.
    +
    +        Nobody saw it, so not even a document goes along. A landing that merged is counted from its
    +        merge, any other from where the target stood before, both until their order ended. An order
    +        that does not say where the target stood then counts as running until origin has the landing.
    +        """
    +        onto, found = HEADS + self.target, set()
    +        for one in landings(self.orders_dir):
    +            if one.approved or one.target != self.target:
    +                continue
    +            since = commit_of(self.root, one.tip) if one.state != "failed" else None
    +            if since is None or not is_ancestor(self.root, since, onto):
    +                since = commit_of(self.root, one.base)
    +            until = commit_of(self.root, one.end) if one.end else None
    +            if since and (until or not is_ancestor(self.root, since, there)):
    +                found |= set(_commits(self.root, since, until or onto))
    +        return found
    +
         def _origin(self, landing: Landing | None = None) -> list[dict[str, Any]]:
             """What a push of the target would take along beside this run."""
             fetch(self.root)
    @@ -444,13 +488,17 @@ class Lander:
             vouched += [main] if main else []
             for commit in vouched:
                 landed |= set(_commits(self.root, there, commit))
    +        unseen = self._during_landings(there)
             loose = [
                 commit
                 for commit in _commits(self.root, there, HEADS + self.target)
                 if commit not in landed
    -            and not all(
    -                matches(name, DOCS) and not matches(name, self.protected)
    -                for name in _names(self.root, commit)
    +            and (
    +                commit in unseen
    +                or not all(
    +                    matches(name, DOCS) and not matches(name, self.protected)
    +                    for name in _names(self.root, commit)
    +                )
                 )
             ]
             if not loose:
    @@ -514,11 +562,25 @@ class Lander:
             if self.scan.findings:
                 raise LandError("scan_findings", "the scan finds something in the rebased commits")
     
    -    def _merge(self) -> Landing:
    +    def _end(self, task_id: str, kind: str, message: str, target: str = "") -> None:
    +        """End a landing's order, and keep where its target stood then."""
    +        said = {"message": message, "end": commit_of(self.root, HEADS + (target or self.target))}
    +        append(task_id, kind, LANDER, said, orders=self.orders_dir)
    +
    +    def _end_broken_off(self) -> None:
    +        """End every landing that was killed before its merge, whatever run it belongs to.
    +
    +        Under the lock of `alone`: nobody is at work on one of them. One that merged stays open: its
    +        own run goes on with it.
    +        """
             for one in landings(self.orders_dir):
    -            if one.slug == self.slug and one.state == "created":
    -                gone = {"message": "broken off before the merge"}
    -                append(one.id, "failed", LANDER, gone, orders=self.orders_dir)
    +            if one.state != "created":
    +                continue
    +            tip, onto = commit_of(self.root, one.tip), commit_of(self.root, HEADS + one.target)
    +            if not (tip and onto and is_ancestor(self.root, tip, onto)):
    +                self._end(one.id, "failed", "broken off before the merge", one.target)
    +
    +    def _merge(self) -> Landing:
             approval = self.approval(self.tip)
             self._rebase()
             task_id = new_task_id()
    @@ -535,13 +597,18 @@ class Lander:
             }
             append(task_id, "created", LANDER, given, orders=self.orders_dir)
             path = worktree_of(self.root, self.branch)
    +        now = commit_of(self.root, HEADS + self.branch)
    +        if now != self.tip:
    +            moved = LandError("branch_moved", f"{self.branch} is on {now}, checked was {self.tip}")
    +            self._end(task_id, "failed", str(moved))
    +            raise moved
             # `--no-rebase`: exactly these commits, or none when the target moved again.
             _, failed = self._run(
                 "merge_failed", "wt", "-C", str(path), "merge", self.target, "--yes",
                 "--no-commit", "--no-remove", "--no-rebase",
             )  # fmt: skip
             if not is_ancestor(self.root, self.tip, HEADS + self.target):
    -            append(task_id, "failed", LANDER, {"message": str(failed)}, orders=self.orders_dir)
    +            self._end(task_id, "failed", str(failed))
                 raise failed
             return next(one for one in landings(self.orders_dir) if one.id == task_id)
     
    @@ -552,6 +619,8 @@ class Lander:
     
         def _push(self, landing: Landing) -> None:
             """The target to origin, in a plain step forward and with git's own hook."""
    +        # Before the checks: what comes to the target behind them is not pushed.
    +        new = commit_of(self.root, HEADS + self.target) or ""
             found = [*self._origin(landing), *self._hook()]
             there = commit_of(self.root, ORIGIN + self.target)
             if there and is_ancestor(self.root, landing.tip, there):
    @@ -562,7 +631,6 @@ class Lander:
                 raise LandError("needs_release", why, problems=[problem("needs_release", why)])
             if found:
                 raise LandError(found[0]["code"], found[0]["message"], problems=found)
    -        new = commit_of(self.root, HEADS + self.target) or ""
             scan = scan_range(self.root, new, *origin_tips(self.root))
             if scan.findings:
                 rest = [finding.as_dict() for finding in scan.findings]
    @@ -607,11 +675,12 @@ class Lander:
                 failed = {"ok": False, "error": f"git_failed: {one_line(str(exc))}", **rest, **done}
                 return {**failed, **self._branch_state()}
             if landing.state != "completed":
    -            said = {"message": "landed" + (" and pushed" if done["pushed"] else "")}
    -            append(landing.id, "completed", LANDER, said, orders=self.orders_dir)
    +            said = "landed" + (" and pushed" if done["pushed"] else "")
    +            self._end(landing.id, "completed", said)
             return {"ok": True, **rest, **done, **self._branch_state()}
     
         def land(self, approve: str | None = None) -> dict[str, Any]:
    +        self._end_broken_off()
             landing = _merged(self.root, self.slug, self.orders_dir)
             if approve is not None:
                 self.approve(approve, landing.tip if landing else self.tip)
    @@ -619,8 +688,7 @@ class Lander:
                 _ = self.tip  # no branch: nothing to check
                 found = self.problems()
                 if found:
    -                error = refusal(found, "land_refused")
    -                return {"ok": False, "error": error, "merged": False, "problems": found}
    +                return {"ok": False, "error": refusal(found, "land_refused"), "problems": found}
                 landing = self._merge()
             return self._finish(landing)
     
    @@ -643,23 +711,28 @@ def land(
         close: Callable[[str], dict[str, Any]] | None = None,
         runner: Any = subprocess.run,
     ) -> dict[str, Any]:
    -    """`plan land`: one landing at a time per repository."""
    +    """`plan land`: one landing at a time per repository. Every answer says `merged`."""
         if not cfg.merge:
    -        why = f"the vault's config.toml has no [land.{root.name}] with merge = true"
    -        return {"ok": False, "error": f"land_off: {why}", "merged": False}
    -    if approve is not None and not COMMIT_RE.fullmatch(approve):
    -        return {"ok": False, "error": f"usage_error: --approve {approve!r} is no commit id"}
    -    if approve is not None and for_an_agent():
    -        why = "--approve belongs to the human; report what needs the approval"
    -        return {"ok": False, "error": f"human_only: {why}", "merged": False}
    -    lander = Lander(
    -        root, slug, cfg, data,
    -        orders_dir=orders_dir, close=close or _close(root, data), runner=runner,
    -    )  # fmt: skip
    -    try:
    -        with alone(orders_dir):
    -            return lander.land(approve)
    -    except LandError as exc:
    -        return {"ok": False, "error": str(exc), "merged": False, **exc.rest}
    -    except ScanError as exc:
    -        return {"ok": False, "error": f"git_failed: {one_line(str(exc))}", "merged": False}
    +        why = f"land_off: the vault's config.toml has no [land.{root.name}] with merge = true"
    +    elif approve is not None and not COMMIT_RE.fullmatch(approve):
    +        why = f"usage_error: --approve {approve!r} is no commit id"
    +    elif approve is not None and for_an_agent():
    +        why = "human_only: --approve belongs to the human; report what needs the approval"
    +    else:
    +        why = ""
    +    answer: dict[str, Any] = {"ok": False, "error": why}
    +    if not why:
    +        lander = Lander(
    +            root, slug, cfg, data,
    +            orders_dir=orders_dir, close=close or _close(root, data), runner=runner,
    +        )  # fmt: skip
    +        try:
    +            with alone(orders_dir):
    +                answer = lander.land(approve)
    +        except LandError as exc:
    +            answer = {"ok": False, "error": str(exc), **exc.rest}
    +        except ScanError as exc:
    +            answer = {"ok": False, "error": f"git_failed: {one_line(str(exc))}"}
    +    if "merged" not in answer:
    +        answer["merged"] = is_merged(root, slug, orders_dir, cfg)
    +    return answer

`lean_herdr/plan/landcopy.py`:

    diff --git a/lean_herdr/plan/landcopy.py b/lean_herdr/plan/landcopy.py
    index b37eeca..8758cd3 100644
    --- a/lean_herdr/plan/landcopy.py
    +++ b/lean_herdr/plan/landcopy.py
    @@ -66,7 +66,7 @@ def copied(package: Path = PACKAGE) -> Generator[Path]:
     
     
     def rerun(argv: list[str]) -> int:
    -    """`lean-herdr plan <argv>` from a copy. Its one line becomes ours; no line is an error."""
    +    """`lean-herdr plan <argv>` from a copy. Its one line becomes ours; RuntimeError without one."""
         with copied() as command:
             done = subprocess.run(
                 [str(command), "plan", *argv],
    @@ -78,10 +78,9 @@ def rerun(argv: list[str]) -> int:
             )
         try:
             json.loads(done.stdout)
    -        line = done.stdout
         except ValueError:
             said = " ".join(done.stderr.split())[-2000:]
    -        error = f"plan_crashed: plan land ended with {done.returncode} and no answer: {said}"
    -        line = json.dumps({"ok": False, "error": error}, ensure_ascii=False) + "\n"
    -    sys.stdout.write(line)
    +        why = f"plan land ended with {done.returncode} and no answer: {said}"
    +        raise RuntimeError(why) from None
    +    sys.stdout.write(done.stdout)
         return 0

`lean_herdr/plan/plancmd.py`:

    diff --git a/lean_herdr/plan/plancmd.py b/lean_herdr/plan/plancmd.py
    index 99b186e..fc4366e 100644
    --- a/lean_herdr/plan/plancmd.py
    +++ b/lean_herdr/plan/plancmd.py
    @@ -14,7 +14,7 @@ import argparse
     import json
     import subprocess
     import sys
    -from collections.abc import Sequence
    +from collections.abc import Callable, Sequence
     from dataclasses import dataclass
     from pathlib import Path
     from typing import Any
    @@ -459,6 +459,24 @@ def _settings(root: Path) -> dict[str, Any]:
         return data
     
     
    +def _merged_of(slug: str) -> Callable[[], dict[str, Any]]:
    +    """What an answer of `plan land` that broke off can still say: `merged`, or nothing.
    +
    +    Nothing when the repository or its order log cannot be read: then nobody knows the run. The
    +    import comes first, because the merge may take the installed package away.
    +    """
    +    from lean_herdr.plan.land import is_merged
    +
    +    def ask() -> dict[str, Any]:
    +        try:
    +            root = canonical_root()
    +            return {"merged": is_merged(root, slug, state_dir(root))}
    +        except Exception:  # noqa: BLE001 -- the answer has its error already
    +            return {}
    +
    +    return ask
    +
    +
     def _run(args: argparse.Namespace) -> dict[str, Any]:
         root = canonical_root()
         data = _settings(root)
    @@ -494,13 +512,16 @@ def main(argv: list[str] | None = None) -> int:
         if arguments[:1] == ["brief"]:
             return brief_main(arguments)
         result: dict[str, Any]
    +    merged: Callable[[], dict[str, Any]] = dict
         try:
             args = build_parser().parse_args(arguments)
             if args.command == "brief":
                 raise UsageError("brief comes first: lean-herdr plan brief --task o-…")
             complaint = missing_flags(args)
    -        if args.command == "land" and not complaint and landcopy.BIN is None:
    -            return landcopy.rerun(arguments)
    +        if args.command == "land" and not complaint:
    +            merged = _merged_of(args.slug)
    +            if landcopy.BIN is None:
    +                return landcopy.rerun(arguments)
             result = {"ok": False, "error": f"usage_error: {complaint}"} if complaint else _run(args)
         except UsageError as exc:
             result = {"ok": False, "error": f"usage_error: {exc}"}
    @@ -510,6 +531,8 @@ def main(argv: list[str] | None = None) -> int:
             result = {"ok": False, "error": str(exc)}
         except Exception as exc:  # noqa: BLE001 -- never abort the caller
             result = {"ok": False, "error": f"plan_crashed: {exc}"}
    +    if "merged" not in result:
    +        result |= merged()
         sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
         return 0
     
    @@ -563,7 +586,10 @@ def prereview_input(
         if order.plan is None:
             return PrereviewInput(skip="no_plan_order")
         if order.step == "plan":
    -        refs = of_run([order], land_settings(root.name)).spec_in
    +        try:
    +            refs = of_run([order], land_settings(root.name)).spec_in
    +        except SettingsError:
    +            return PrereviewInput(skip="config_error")
             spec = read_spec(root, order.spec, refs, runner=runner) if order.spec else None
             if not spec:
                 return PrereviewInput(skip="spec_unreadable")

`lean_herdr/plan/release.py`:

    diff --git a/lean_herdr/plan/release.py b/lean_herdr/plan/release.py
    index 42e0be7..a97bfe7 100644
    --- a/lean_herdr/plan/release.py
    +++ b/lean_herdr/plan/release.py
    @@ -3,7 +3,9 @@
     It arrives there as one commit with the content of the branch and the old main branch as its only
     parent. Without `--approve` nothing changes: the answer names the commit, what it contains and
     every obstacle. With it the same checks run again, and then every step is asked for its trace in
    -git, so a second call goes on at the first open one. One JSON line with `ok`, exit always 0.
    +git, so a second call goes on at the first open one. A release that was killed before the main branch
    +moved is ended by the next call, with or without `--approve`: `broken_off` names its order. One JSON
    +line with `ok`, exit always 0.
     """
     
     from __future__ import annotations
    @@ -55,7 +57,7 @@ from lean_herdr.workers.dispatch import UsageError, _Parser
     
     @dataclass(frozen=True)
     class Released:
    -    """One `release` order whose commit the main branch carries."""
    +    """One `release` order."""
     
         id: str
         state: str
    @@ -117,9 +119,12 @@ class Release:
         def base(self) -> str:
             return self._tip(self.cfg.main)
     
    +    def _on(self, commit: str, tip: str | None) -> bool:
    +        return bool(tip and commit_of(self.root, commit) and is_ancestor(self.root, commit, tip))
    +
         @cached_property
    -    def released(self) -> list[Released]:
    -        """Every release the main branch carries, newest first."""
    +    def _orders(self) -> list[Released]:
    +        """Every release in the log, newest first."""
             found = []
             for task_id in task_ids(orders=self.orders_dir):
                 events = read_events(task_id, orders=self.orders_dir)
    @@ -127,11 +132,33 @@ class Release:
                 if given.get("step") != RELEASE:
                     continue
                 (commit,) = given["commits"]
    -            one = Released(task_id, fold(events).state, given["branch"], given["tip"], commit)
    -            if commit_of(self.root, commit) and is_ancestor(self.root, commit, self.base):
    -                found.append(one)
    +            state = fold(events).state
    +            found.append(Released(task_id, state, given["branch"], given["tip"], commit))
             return found
     
    +    @cached_property
    +    def released(self) -> list[Released]:
    +        """Every release the main branch carries, newest first."""
    +        return [one for one in self._orders if self._on(one.commit, self.base)]
    +
    +    def end_broken_off(self) -> dict[str, Any]:
    +        """End every release that was killed before the main branch moved, and name its order.
    +
    +        Under the lock of `alone`: nobody is at work on one of them.
    +        """
    +        there = commit_of(self.root, ORIGIN + self.cfg.main)
    +        gone = [
    +            one.id
    +            for one in self._orders
    +            if one.state == "created"
    +            and not self._on(one.commit, self.base)
    +            and not self._on(one.commit, there)
    +        ]
    +        for task_id in gone:
    +            why = {"message": f"broken off before {self.cfg.main} moved"}
    +            append(task_id, "failed", LANDER, why, orders=self.orders_dir)
    +        return {"broken_off": gone} if gone else {}
    +
         @cached_property
         def known(self) -> list[str]:
             """What earlier releases and the main branch hold. The rest is new."""
    @@ -251,8 +278,10 @@ class Release:
             try:
                 _advance(self.root, self.cfg.main, self.base, self.commit)
             except ScanError as exc:
    -            append(task_id, "failed", LANDER, {"message": str(exc)}, orders=self.orders_dir)
    -            raise LandError("main_moved", str(exc)) from exc
    +            # git may fail behind the move, a timeout for one: then the release goes on.
    +            if not self._on(self.commit, HEADS + self.cfg.main):
    +                append(task_id, "failed", LANDER, {"message": str(exc)}, orders=self.orders_dir)
    +                raise LandError("main_moved", str(exc)) from exc
             return Released(task_id, "created", self.branch, self.tip, self.commit)
     
         def _merge_back(self, one: Released, branch: str) -> None:
    @@ -309,6 +338,9 @@ class Release:
                         answer["merged_back"].append(branch)
                     except LandError as exc:
                         errors.append(str(exc))
    +                except ScanError as exc:
    +                    # Beside the conflict of another branch, not in its place.
    +                    errors.append(f"git_failed: {branch}: {one_line(str(exc))}")
             except LandError as exc:
                 return {"ok": False, "error": str(exc), **answer}
             except ScanError as exc:
    @@ -376,14 +408,17 @@ def release(
         if approve is not None and for_an_agent():
             why = "--approve belongs to the human; end with the answer without it"
             return {"ok": False, "error": f"human_only: {why}"}
    +    ended: dict[str, Any] = {}
         try:
             with alone(orders_dir):
                 one = Release(root, branch, title, cfg, data, orders_dir=orders_dir, runner=runner)
    -            return one.report() if approve is None else one.release(approve)
    +            ended = one.end_broken_off()
    +            answer = one.report() if approve is None else one.release(approve)
         except LandError as exc:
    -        return {"ok": False, "error": str(exc), "released": False, **exc.rest}
    +        answer = {"ok": False, "error": str(exc), "released": False, **exc.rest}
         except ScanError as exc:
    -        return {"ok": False, "error": f"git_failed: {one_line(str(exc))}", "released": False}
    +        answer = {"ok": False, "error": f"git_failed: {one_line(str(exc))}", "released": False}
    +    return {**answer, **ended}
     
     
     def build_parser() -> argparse.ArgumentParser:

`lean_herdr/plan/target.py`:

    diff --git a/lean_herdr/plan/target.py b/lean_herdr/plan/target.py
    index 22577d5..6048f83 100644
    --- a/lean_herdr/plan/target.py
    +++ b/lean_herdr/plan/target.py
    @@ -98,7 +98,9 @@ def resolve(root: Path, spec: str, *, runner: Any = subprocess.run) -> str:
             raise PlanError(f"todo_unreadable: {type(exc).__name__}") from exc
         refs = dict.fromkeys([work, *sorted({name for names in tags.values() for name in names})])
         text = read_spec(root, spec, refs, runner=runner, read=read_at)
    -    found = tagged(spec_tasks(text or ""), tags, work) or [work]
    +    if text is None:
    +        raise PlanError(f"no_spec: no {spec} on {' or '.join(refs)}")
    +    found = tagged(spec_tasks(text), tags, work) or [work]
         if len(found) > 1:
             raise PlanError(f"branch_conflict: the cards of {spec} name {', '.join(found)}")
         (branch,) = found

`lean_herdr/safety/scan.py`:

    diff --git a/lean_herdr/safety/scan.py b/lean_herdr/safety/scan.py
    index 2bd4df3..945c85a 100644
    --- a/lean_herdr/safety/scan.py
    +++ b/lean_herdr/safety/scan.py
    @@ -1,8 +1,9 @@
     """`lean-herdr scan [<from>..<to>]`: keys and private words in commits, before they are pushed.
     
    -Every added line of every single commit counts, and every commit message: what a later
    -commit takes out again would be pushed all the same. A finding names the commit, the file,
    -the line and the rule, NEVER the text it found: the answer lands in panes and in the log.
    +Every added line of every single commit counts, every commit message and the name of every new
    +file: what a later commit takes out again would be pushed all the same. A finding names the
    +commit, the file, the line and the rule, NEVER the text it found: the answer lands in panes and in
    +the log. A file name that is a finding itself is withheld.
     
     One JSON line on stdout. Exit 0 says "ran to the end, found nothing"; everything else is 1,
     so the command works as a hook. `--push` is the form for git's `pre-push`.
    @@ -33,6 +34,9 @@ MARKER = "lean-herdr: scan-ok"
     ORIGIN_MAIN = "refs/remotes/origin/main"
     HEADS = "refs/heads/"
     MESSAGE = "(commit message)"
    +FILE_NAME = "(file name)"
    +#: In place of a file name some rule finds.
    +WITHHELD = "(name withheld)"
     
     _START = r"(?<![A-Za-z0-9_-])"
     #: rule -> what it finds. The formats are the issuers' own prefixes.
    @@ -221,9 +225,25 @@ def added_lines(root: Path, commit: str, parents: Sequence[str]) -> list[tuple[s
         return sorted(set.intersection(*rest))
     
     
    +def new_names(root: Path, commit: str, parents: Sequence[str]) -> list[str]:
    +    """The files this commit adds or renames. Of a merge: those none of its parents has."""
    +
    +    def added(*commits: str) -> set[str]:
    +        out = git(
    +            root, "diff-tree", "-r", "-z", "--root", "--no-commit-id", "--name-only",
    +            "--no-renames", "--diff-filter=A", *commits,
    +        )  # fmt: skip
    +        return {_text(name) for name in out.split(b"\0") if name}
    +
    +    if not parents:
    +        return sorted(added(commit))
    +    return sorted(set.intersection(*(added(parent, commit) for parent in parents)))
    +
    +
     def scan_range(root: Path, tip: str, *known_tips: str) -> Scan:
         """Every commit `tip` has and none of `known_tips` has. An address none of them has is new."""
         rules = private_rules()
    +    every = {**KEY_RULES, **rules}
         known: set[str] = set()
         if known_tips:
             out = git(root, "log", "--format=%ae%n%ce", *known_tips)
    @@ -235,13 +255,17 @@ def scan_range(root: Path, tip: str, *known_tips: str) -> Scan:
                 root, "show", "-s", "--no-show-signature", "--encoding=UTF-8",
                 "--format=%P%x00%ae%x00%ce%x00%B", commit,
             )  # fmt: skip
    -        parents, author, committer, message = out.split(b"\0", 3)
    +        above, author, committer, message = out.split(b"\0", 3)
    +        parents = above.decode("ascii").split()
             mails = {mail.decode("utf-8", "replace").lower() for mail in (author, committer)}
             scan.findings += [Finding(commit, None, None, "author_email")] * bool(mails - known)
             for number, row in enumerate(message.split(b"\n"), 1):
    -            for rule in _hits(_text(row), {**KEY_RULES, **rules}):
    +            for rule in _hits(_text(row), every):
                     scan.findings.append(Finding(commit, MESSAGE, number, rule))
    -        for file, number, text in added_lines(root, commit, parents.decode("ascii").split()):
    +        for name in new_names(root, commit, parents):
    +            scan.findings += [Finding(commit, FILE_NAME, None, rule) for rule in _hits(name, every)]
    +        for name, number, text in added_lines(root, commit, parents):
    +            file = WITHHELD if _hits(name, every) else name
                 keys = scan.exemptions if MARKER in text else scan.findings
                 keys += [Finding(commit, file, number, rule) for rule in _hits(text, KEY_RULES)]
                 scan.findings += [Finding(commit, file, number, rule) for rule in _hits(text, rules)]

`lean_herdr/templates/roles/orchestrator.md`:

    diff --git a/lean_herdr/templates/roles/orchestrator.md b/lean_herdr/templates/roles/orchestrator.md
    index bb32f9b..a6c88dd 100644
    --- a/lean_herdr/templates/roles/orchestrator.md
    +++ b/lean_herdr/templates/roles/orchestrator.md
    @@ -31,8 +31,8 @@ carries `pane`, `agent_id`, `agent`, `role` and `target`.
     
     `target` is the branch the work is merged into. You take it from the answer of `dispatch` or of
     `plan next`; you never choose it and never read the todo for it. `--spec` goes with the first worker
    -of a plan alone: its cards name the target. `branch_conflict` and `no_target_branch` mean the plan
    -does not start: report them, and create no branch.
    +of a plan alone: its cards name the target. `branch_conflict`, `no_target_branch` and `no_spec` (no
    +branch carries the spec) mean the plan does not start: report them, and create no branch.
     
     ### 2. Create the order
     
    @@ -251,7 +251,9 @@ to `agent list`: nothing was closed, and the panes stand exactly as before.
     
     **If step 6 fails, the merge is done.** Report `wt`'s own error text; never
     remove with `--force`. The removal runs in the background -- do not check for
    -it.
    +it. It takes the branch along only when the default branch has its commits. After a merge into any
    +other `<target>` the branch stays, and deleting it is the human's: name `git branch -d <branch>` in
    +your report.
     
     **`-C <path>` is not optional, it is the safeguard.** `wt merge <X>` merges
     the CURRENT worktree INTO X. You stand in the main checkout: without `-C` you
    @@ -331,7 +333,10 @@ The merge and the push run the project's tests, so it takes minutes. Under Claud
     `run_in_background=true`, like a wait. Under opencode the tool may hand back a job instead of the
     answer: ask for that job with `background_action=status` and its `job_id` until it has ended.
     
    -- `ok: true`: back to step 1.
    +- `ok: true`: back to step 1. After a landing on any other branch than the default branch,
    +  `plan/<slug>` stays: `branch_removed` is `false`, and that is no failure. Name the command in your
    +  report, `git branch -d plan/<slug>`, which deletes only a fully merged branch. You never delete a
    +  branch yourself: that stays with the human.
     - `ok: false`: escalate with `error`, the codes in `problems`, and which of `merged`, `closed`,
       `removed` and `pushed` are true. Repair nothing: you commit nothing, close nothing, remove nothing,
       and you do not merge by hand. Once the human has settled it, the same command goes on at the first

### Step 3 — the checked-in copy of the role prompt

Save this as `copy_templates.py` in a directory outside the repository:

    import json, sys
    from pathlib import Path

    root = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(root))
    from lean_herdr.workspace.initcmd import workspace_init

    answer = workspace_init(root=root, update=True)
    print(json.dumps({key: answer.get(key) for key in ("ok", "error", "root", "written")}))

Run in the root of your worktree: `uv run python <dir>/copy_templates.py .` — Expected: `ok` is true,
`root` is your worktree, and `written` names `.lean-ctx/lean-herdr/roles/orchestrator.md` alone.

`git status --short` then shows that file, `.lean-ctx/lean-herdr/templates.lock.json` and the files of
steps 1 and 2, nothing else. Should a file below `.lean-ctx/lean-md/` or `.claude/` show up, do not commit
it: `lean-herdr report ask`. `git -C <main checkout> status --short` must look as it did before.

Run the command of step 1 again. Expected: PASS. Then the test with the real worktrunk, which pushes to a
repository in its temporary directory: `uv run pytest -m integration tests/test_land.py`. Expected: 1
passed. Name its result in your report.

@call verify(.lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/plan/land.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py lean_herdr/safety/scan.py lean_herdr/templates/roles/orchestrator.md tests/landworld.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plancmd.py tests/test_release.py tests/test_role_prohibitions.py tests/test_scan.py tests/test_target.py)
@call gate(lean_herdr/plan/land.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py lean_herdr/safety/scan.py tests/landworld.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plancmd.py tests/test_release.py tests/test_role_prohibitions.py tests/test_scan.py tests/test_target.py)
@call commit(".lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json INSTALL.md README.md lean_herdr/plan/land.py lean_herdr/plan/landcopy.py lean_herdr/plan/plancmd.py lean_herdr/plan/release.py lean_herdr/plan/target.py lean_herdr/safety/scan.py lean_herdr/templates/roles/orchestrator.md tests/landworld.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_land.py tests/test_plancmd.py tests/test_release.py tests/test_role_prohibitions.py tests/test_scan.py tests/test_target.py", "fix(land): land, release and scan what was checked")
@phase-end
