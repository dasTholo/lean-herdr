"""The worker's order path is a CLI now, so it needs a shell permission.

Before this design the role prompts under .lean-ctx/lean-herdr/roles/ carried no shell
line at all: everything ran through ctx_task, an MCP tool. reviewer even
carries `"*": "deny"`. Without one pattern per subcommand the worker
cannot fetch its order, and the failure looks exactly like a crash -- the
orchestrator sees nothing and runs into `no_reply`.

The subcommand list is not repeated here: it is imported from the CLI that
owns it, so a seventh subcommand cannot ship without a permission beside
it. The builder's own gate -- the tests it is told to write and the commits
it is told to make -- is pinned right below it.
"""

import json
from pathlib import Path

import pytest

from lean_herdr.orders.report import SUBCOMMANDS
from lean_herdr.settings import load_jsonc
from lean_herdr.workspace.templating import LAYOUT, read_lock, render, resolve_values
from tests.opencode_rules import DENY_ALL, NO_EXTERNAL, allows, effect, keys, shell_patterns

ROOT = Path(__file__).resolve().parents[1]
WORKERS = ("builder", "reviewer", "plan-writer", "plan-reviewer")

#: lean-ctx's own write tools, under the names opencode gives an MCP tool --
#: measured against opencode 2.1.3 (plan opencode-v2, M1). `edit` denies
#: opencode's built-in editors only; these three pass it.
LEAN_CTX_PREFIX = "lean-ctx_"
LEAN_CTX_WRITERS = tuple(
    f"{LEAN_CTX_PREFIX}{tool}" for tool in ("ctx_patch", "ctx_edit", "ctx_refactor")
)

#: Every opencode role.
ROLES = ("orchestrator", *WORKERS)

#: Keys only the v1 format had.
V1_KEYS = {"agent", "permission", "prompt", "bash"}

#: The opencode agents that change no file.
NON_WRITING = ("orchestrator", "reviewer", "plan-reviewer")

#: The claude roles that ship a settings file `dispatch` hands over as `--settings`.
CLAUDE_ROLES = ("builder", "reviewer", "orchestrator", "plan-writer", "plan-reviewer")

#: The claude roles that change no file. Their `deny` outranks every `allow` from
#: every source, the shared `.claude/settings.json` included.
CLAUDE_NON_WRITING = ("reviewer", "plan-reviewer")

#: What writes, whatever `.claude/settings.json` says: Claude Code's own editors
#: and lean-ctx's three write tools.
CLAUDE_WRITERS = (
    "Edit",
    "Write",
    "NotebookEdit",
    "mcp__lean-ctx__ctx_patch",
    "mcp__lean-ctx__ctx_edit",
    "mcp__lean-ctx__ctx_refactor",
)

#: lean-ctx's tools under Claude Code's names. Every claude worker reaches them without a
#: prompt nobody answers -- `ctx_shell` above all, which runs every shell step (spec 0b).
LEAN_CTX_ALL = "mcp__lean-ctx__*"

#: What stays a human gesture, whatever a role may otherwise run (plan spec 5.3).
PUSH_AND_MERGE = ("Bash(git push:*)", "Bash(wt merge:*)", "Bash(wt step push:*)")

#: Approving a plan is the human's, or their planning session's.
ADOPT = "Bash(lean-herdr plan adopt:*)"
#: What lies below `.obsidian/` in the vault is the human's (spec terminal-plugin 6.6).
OBSIDIAN = "Bash(lean-herdr obsidian:*)"
#: What the orchestrator may run of herdr: find the worktree, set `esc=`.
ORCHESTRATOR_HERDR = (
    "herdr worktree list *",
    "herdr workspace report-metadata *",
)


def claude_rules(role: str, key: str, root: Path = ROOT) -> list[str]:
    """`permissions.<key>` of `.lean-ctx/lean-herdr/claude/<role>.json`; absent is empty."""
    data = json.loads((root / LAYOUT[f"claude/{role}.json"]).read_text(encoding="utf-8"))
    return data.get("permissions", {}).get(key, [])


#: Another project's gate. The permission files are rendered with these too, so
#: a render that shifted a line fails here even where this repo's copy passes.
FOREIGN = {"test": "cargo test", "lint": "cargo clippy"}


def gate_values(root: Path = ROOT) -> dict[str, str]:
    """The two commands the permission files under `root` were rendered with."""
    return FOREIGN if root != ROOT else resolve_values(read_lock(ROOT)["values"])


def reading_done_bar(values: dict[str, str]) -> tuple[tuple[str, str], ...]:
    """The done-bar in its reading forms (spec C 2): opencode's pattern beside claude's rule."""
    return (
        (f"{values['test']}*", f"Bash({values['test']}:*)"),
        ("uv run ty check*", "Bash(uv run ty check:*)"),
        (values["lint"], f"Bash({values['lint']})"),
        ("uv run ruff format --check*", "Bash(uv run ruff format --check:*)"),
    )


def writing_forms(values: dict[str, str]) -> tuple[str, str]:
    """What only the claude builder may run: the lint command with any flag, the bare formatter."""
    return (f"Bash({values['lint']}:*)", "Bash(uv run ruff format:*)")


#: The builder's own gate. .lean-ctx/lean-herdr/roles/builder.md prescribes TDD and commits via
#: `wt step commit --stage none`, and `bash: {"*": "deny"}` plus the report
#: patterns let it do neither -- an opencode builder would fail on its first
#: test run and again on its first commit. Exactly this list, nothing
#: wider: `wt step commit *`, not `wt *`, and not `wt step *`.
BUILDER_TOOLING = (
    "uv run tests/run_tests.py*",
    "uv run ruff check*",
    "git add*",
    "git commit*",
    "git diff*",
    "git status*",
    "wt step commit *",
)


def claude_key(command: str) -> str:
    return (
        "Bash(lean-herdr report next)"
        if command == "next"
        else f"Bash(lean-herdr report {command}:*)"
    )


def report_command(command: str) -> str:
    """A real call of the subcommand: `next` takes no flags, every other one a task."""
    return (
        "lean-herdr report next" if command == "next" else f"lean-herdr report {command} --task o-1"
    )


def samples(pattern: str) -> tuple[str, ...]:
    """Commands a pattern is there to let through: the bare one, then one with an argument.

    The last one alone is what a forbidden pattern must NOT let through -- the bare
    form of a wider pattern may well be allowed (`uv run ruff check` for the reviewer).
    """
    if not pattern.endswith("*"):
        return (pattern,)
    bare = pattern.rstrip("*").rstrip()
    return (bare, f"{bare} --probe")


def opencode(root: Path = ROOT) -> dict:
    """opencode.jsonc, parsed by the stripper lean_herdr/settings.py owns.

    Not a second one: that stripper already handles `//` inside string
    literals, and two of them would drift. It is total, so the assertion
    is what turns a broken repo file into a sentence instead of a KeyError.
    """
    cfg = load_jsonc(root / "opencode.jsonc")
    assert cfg.found, f"no opencode.jsonc at {root}"
    assert not cfg.error, cfg.error
    return cfg.data


def rules(role: str, root: Path = ROOT) -> list[dict]:
    """`agents.<role>.permissions` of opencode.jsonc under `root`."""
    return opencode(root)["agents"][role]["permissions"]


def may(role: str, command: str, root: Path = ROOT) -> bool:
    """Whether the role's shell gate lets `command` through -- evaluated, not looked up."""
    return allows(rules(role, root), "shell", command)


@pytest.fixture(scope="module")
def foreign_root(tmp_path_factory) -> Path:
    """opencode.jsonc and .claude/settings.json, rendered with FOREIGN."""
    root = tmp_path_factory.mktemp("foreign")
    for name in (
        "opencode.jsonc",
        "settings.json",
        "claude/builder.json",
        "claude/reviewer.json",
        "claude/orchestrator.json",
        "claude/plan-writer.json",
        "claude/plan-reviewer.json",
    ):
        target = root / LAYOUT[name]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(render(name, FOREIGN))
    return root


@pytest.fixture(params=["repo", "foreign"])
def gate_root(request, foreign_root) -> Path:
    return ROOT if request.param == "repo" else foreign_root


@pytest.mark.parametrize("role", WORKERS)
def test_every_worker_is_configured_at_all(role):
    assert role in opencode()["agents"], f"{role} has no opencode agent block"


@pytest.mark.parametrize("role", WORKERS)
def test_every_worker_may_run_every_report_subcommand(role):
    assert rules(role)[0] == DENY_ALL, "the default must stay deny"
    for command in SUBCOMMANDS:
        assert may(role, report_command(command)), f"{role} cannot run `{command}`"


def test_the_permission_is_never_a_bare_wildcard(gate_root):
    """One binary means the gate is the ONLY separation left.

    Before this, `herdr-dispatch` and `herdr-report` were two programs,
    and the builder's allowlist separated them by simply never naming the
    first. Now a sloppy `lean-herdr *` hands the builder the orchestrator's
    own verb -- `order`, `answer`, `cancel` and `remember` included.
    """
    for role in WORKERS:
        patterns = shell_patterns(rules(role, gate_root))
        for wildcard in ("lean-herdr *", "lean-herdr*", "lean-herdr report *"):
            assert wildcard not in patterns, f"{role}: {wildcard} is too wide"
        assert not may(role, "lean-herdr dispatch order --work implement", gate_root), role
    for entry in claude_allow(gate_root):
        assert entry not in ("Bash(lean-herdr:*)", "Bash(lean-herdr)"), entry


def test_no_worker_gate_ever_names_the_dispatch_verb(gate_root):
    """The verb that belongs to the orchestrator, and to nobody else.

    `dispatch order` writes work orders and `dispatch answer` closes an
    input-required round trip. A worker holding either could hand itself
    an order under the sender the other workers trust.
    """
    for role in WORKERS:
        offenders = [p for p in shell_patterns(rules(role, gate_root)) if "dispatch" in p]
        assert not offenders, f"{role} may run the dispatch verb: {offenders}"
    offenders = [key for key in claude_allow(gate_root) if "dispatch" in key]
    assert not offenders, f".claude/settings.json: {offenders}"
    for role in WORKERS:
        offenders = [rule for rule in claude_rules(role, "allow", gate_root) if "dispatch" in rule]
        assert not offenders, f"claude/{role}.json: {offenders}"


def test_no_worker_may_touch_the_board(gate_root):
    """lean-herdr moves a run's cards itself; everything else about the todo goes through the
    orchestrator."""
    for role in WORKERS:
        commands = ("sync", "show b-1", "move b-1 done --reason x", "add --title x", "archive")
        commands += ("next", "take b-1")
        for command in commands:
            assert not may(role, f"lean-herdr board {command}", gate_root), f"{role}: {command}"
        named = [rule for rule in claude_rules(role, "allow", gate_root) if "board" in rule]
        assert not named, f"claude/{role}.json: {named}"
    assert not [rule for rule in claude_allow(gate_root) if "board" in rule]


def test_no_gate_names_an_operators_verb(gate_root):
    """The operator's alone: no agent ranks providers (spec 6.6)."""
    call = "lean-herdr providers"
    for role, block in opencode(gate_root)["agents"].items():
        named = [p for p in shell_patterns(block["permissions"]) if call in p]
        assert not named, f"{role} may run {call}: {named}"
    named = [rule for rule in claude_allow(gate_root) if call in rule]
    assert not named, f".claude/settings.json: {named}"
    for role in CLAUDE_ROLES:
        named = [rule for rule in claude_rules(role, "allow", gate_root) if call in rule]
        assert not named, f"claude/{role}.json: {named}"


def test_the_repo_ships_the_claude_permissions_too():
    """Without this file a fresh checkout on another machine is silent."""
    allow = claude_allow()
    for command in SUBCOMMANDS:
        assert claude_key(command) in allow, f"Claude Code cannot run `{command}`"


def claude_allow(root: Path = ROOT) -> list[str]:
    return json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))[
        "permissions"
    ]["allow"]


def test_no_permission_file_names_a_subcommand_the_cli_does_not_have():
    """The other direction, so the two lists cannot drift APART either.

    `report.SUBCOMMANDS` is the one truth now; before it the six words stood
    in four unbound copies and a seventh subcommand shipped green with no
    permission anywhere. This catches the reverse: an allow left standing
    for a subcommand that was renamed or removed.
    """
    expected = set(SUBCOMMANDS)
    for role in WORKERS:
        named = {
            key.removeprefix("lean-herdr report ").removesuffix(" *")
            for key in shell_patterns(rules(role))
            if key.startswith("lean-herdr report")
        }
        assert named == expected, f"{role}: {sorted(named ^ expected)}"
    named = {
        key.removeprefix("Bash(lean-herdr report ").removesuffix(":*)").removesuffix(")")
        for key in claude_allow()
        if key.startswith("Bash(lean-herdr report")
    }
    assert named == expected, f".claude/settings.json: {sorted(named ^ expected)}"


def test_the_builder_may_run_the_gate_its_role_text_demands():
    """An agent told to do TDD has to be able to run a test.

    The opencode `builder` block shipped as `bash: {"*": "deny"}` plus the
    six report patterns -- so `uv run pytest` and `git commit` were both
    denied, and the role text prescribing them could not be followed at all.
    """
    assert rules("builder")[0] == DENY_ALL, "the fallback must stay deny"
    for pattern in BUILDER_TOOLING:
        for command in samples(pattern):
            assert may("builder", command), f"the builder cannot run `{command}`"


def test_the_builders_gate_is_not_a_blank_cheque(gate_root):
    """`nothing more` is half the operator's decision -- pin that half too."""
    for forbidden in (
        "git push*",
        "git *",
        "uv *",
        "uv run *",
        "rm*",
        "curl*",
        "wt *",
        "wt step *",
    ):
        assert not may("builder", samples(forbidden)[-1], gate_root), (
            f"{forbidden} widens the builder's gate"
        )


#: The gate's formatter and type check (plan C final review, F1): the builder
#: needs both to follow herdr-recipes' `gate()` and the Python pack's `ty check`.
GATE_FORMATTER_AND_TYPES = ("uv run ruff format*", "uv run ty check*")


def test_the_opencode_builder_may_run_the_formatter_and_ty_check():
    """The gate's first and third lines, both hard-coded by the Python pack.

    Without these the builder is stopped at `uv run ruff format` and
    `uv run ty check` exactly like it was at `uv run pytest` before F1.
    """
    for pattern in GATE_FORMATTER_AND_TYPES:
        for command in samples(pattern):
            assert may("builder", command), f"the builder cannot run `{command}`"


def test_the_opencode_reviewer_runs_the_done_bar_in_its_reading_forms(gate_root):
    """`--fix` and a bare `ruff format` write -- the task reviewer gets neither (spec C 2)."""
    values = gate_values(gate_root)
    for pattern, _rule in reading_done_bar(values):
        for command in samples(pattern):
            assert may("reviewer", command, gate_root), f"the reviewer cannot run `{command}`"
    for wider in (f"{values['lint']}*", "uv run ruff format*"):
        assert not may("reviewer", samples(wider)[-1], gate_root), (
            f"`{wider}` lets the reviewer write"
        )


def test_the_opencode_plan_reviewer_runs_no_gate_command(gate_root):
    """The plan reviewer judges a plan, not code: no test, lint, format or type check."""
    values = gate_values(gate_root)
    for pattern in (*(p for p, _rule in reading_done_bar(values)), *GATE_FORMATTER_AND_TYPES):
        assert not may("plan-reviewer", samples(pattern)[-1], gate_root), (
            f"the plan reviewer may run `{pattern}`"
        )


def test_the_shared_claude_list_holds_no_writing_form_of_lint_or_format(gate_root):
    """Every claude worker reads `.claude/settings.json`; only the builder may write (spec C 2)."""
    values = gate_values(gate_root)
    allow = claude_allow(gate_root)
    for rule in writing_forms(values):
        assert rule not in allow, f".claude/settings.json grants {rule}"
    for _pattern, rule in reading_done_bar(values):
        assert rule in allow, f".claude/settings.json does not grant {rule}"


def test_the_claude_builder_carries_the_writing_forms_itself(gate_root):
    rules = claude_rules("builder", "allow", gate_root)
    assert rules == [*writing_forms(gate_values(gate_root)), LEAN_CTX_ALL]


def test_both_runtimes_hand_the_task_reviewer_the_same_done_bar(gate_root):
    """opencode's reviewer block, and claude's shared list minus reviewer.json's denies (spec C, L1)."""
    values = gate_values(gate_root)
    allow = claude_allow(gate_root)
    denied = claude_rules("reviewer", "deny", gate_root)
    for pattern, rule in reading_done_bar(values):
        for command in samples(pattern):
            assert may("reviewer", command, gate_root), command
        assert rule in allow and rule not in denied, rule


def test_the_claude_builder_may_commit_through_worktrunk():
    """The same gate as the opencode builder, on the other harness.

    Without this line a Claude Code builder is stopped at its first
    commit by a permission prompt no one is sitting at.
    """
    assert "Bash(wt step commit:*)" in claude_allow()


#: The Claude harness spells the same grant differently, so the two files
#: cannot share one list. `git add` and `wt step commit` are the ones
#: `.lean-ctx/lean-herdr/roles/builder.md` makes mandatory -- `wt step commit
#: --stage none` commits the INDEX, so without `git add` the commit is empty.
#: The test command is the pre-merge gate's own; the lint command with its flags stands
#: in `claude/builder.json` alone since the shared list holds only reading forms (spec C 2).
#:
#: The two harnesses are still NOT at parity: opencode also grants the builder
#: `git commit*`, `git diff*` and `git status*`, which the Claude side does not
#: (operator decision, 2026-09-03). Nothing in
#: `.lean-ctx/lean-herdr/roles/builder.md` makes those mandatory -- `wt step
#: commit` replaces `git commit`, and the rest are conveniences -- so the
#: narrower gate stands.
CLAUDE_BUILDER_TOOLING = (
    "Bash(git add:*)",
    "Bash(uv run tests/run_tests.py:*)",
    "Bash(wt step commit:*)",
)


def test_the_claude_builder_may_do_what_its_role_text_prescribes():
    """Half a pair is worse than none: it fails one step later, silently.

    The branch that made `git add` load-bearing granted only the commit
    itself here, so a Claude builder reached its first `git add` and
    stopped at a permission prompt no one is sitting at -- which the
    orchestrator sees as `no_reply`, with nothing naming the cause.
    """
    allow = claude_allow()
    for pattern in CLAUDE_BUILDER_TOOLING:
        assert pattern in allow, f"the Claude builder cannot run `{pattern}`"
    rules = claude_rules("builder", "allow")
    assert "Bash(uv run ruff check:*)" in rules, "the Claude builder cannot run its lint gate"


def test_the_claude_builders_gate_is_not_a_blank_cheque(gate_root):
    """The other half of the operator's decision, pinned on this side too."""
    allow = claude_allow(gate_root)
    for forbidden in (
        "Bash(git:*)",
        "Bash(git push:*)",
        "Bash(uv:*)",
        "Bash(uv run:*)",
        "Bash(rm:*)",
        "Bash(curl:*)",
    ):
        assert forbidden not in allow, f"{forbidden} widens the builder's gate"


def test_claude_settings_allow_the_formatter_check_and_ty_check(gate_root):
    """`.claude/settings.json` grants every claude worker `ruff format --check` and `ty check` --
    both only read; the writing `ruff format` stands in `claude/builder.json` (spec C 2)."""
    allow = claude_allow(gate_root)
    assert "Bash(uv run ruff format --check:*)" in allow
    assert "Bash(uv run ty check:*)" in allow


def test_no_permission_file_hands_out_worktrunk_wholesale(gate_root):
    """`wt *` on a worker is the whole tool, merge and push included."""
    for entry in claude_allow(gate_root):
        assert entry not in ("Bash(wt:*)", "Bash(wt step:*)"), entry


def test_the_reviewer_still_may_not_write():
    assert effect(rules("reviewer"), "edit", "src/x.py") == "deny"


@pytest.mark.parametrize("role", NON_WRITING)
def test_a_role_that_writes_nothing_cannot_reach_lean_ctxs_write_tools(role, gate_root):
    """`edit: deny` stops opencode's own editor, not an MCP tool with a name of its own."""
    permissions = rules(role, gate_root)
    for tool in LEAN_CTX_WRITERS:
        assert effect(permissions, tool) == "deny", f"{role} may still call {tool}"
    assert allows(permissions, f"{LEAN_CTX_PREFIX}ctx_read"), (
        f"{role} lost lean-ctx's reading tools"
    )


def test_the_builder_keeps_lean_ctxs_write_tools(gate_root):
    """The block is for the roles that write nothing -- the builder writes."""
    for tool in LEAN_CTX_WRITERS:
        assert allows(rules("builder", gate_root), tool), tool


def test_every_worker_ships_a_claude_role_file():
    for role in WORKERS:
        assert f"claude/{role}.json" in LAYOUT, f"{role} has no claude settings template"


@pytest.mark.parametrize("role", CLAUDE_NON_WRITING)
def test_a_claude_role_that_writes_nothing_is_denied_every_writing_grant(role):
    """The shared allowlist hands every claude worker `git add` and `wt step commit`.

    The four `plan` commands and `wt step diff` only read, and stay as well.

    Everything in it but the report path, the test command, `ty check` and skills
    has to be taken back here, together with the editors and lean-ctx's tools. The
    lint command and the formatter stand in it in their reading forms only -- the
    writing ones are `claude/builder.json`'s: the task reviewer keeps them, the plan
    reviewer has them taken back (spec C 2).
    """
    values = resolve_values(read_lock(ROOT)["values"])
    kept = {f"Bash({values['test']}:*)", "Bash(uv run ty check:*)"}
    if role == "reviewer":
        kept |= {f"Bash({values['lint']})", "Bash(uv run ruff format --check:*)"}
    shared = [
        rule
        for rule in claude_allow()
        if not rule.startswith("Bash(lean-herdr report")
        and rule not in kept
        and not rule.startswith("Skill")
        and not rule.startswith("Bash(lean-herdr plan ")
        and rule != "Bash(wt step diff:*)"
    ]
    deny = claude_rules(role, "deny")
    for rule in (*CLAUDE_WRITERS, *shared):
        assert rule in deny, f"claude/{role}.json does not deny {rule}"


@pytest.mark.parametrize("role", CLAUDE_ROLES)
def test_no_claude_role_takes_the_skill_tool_away(role):
    """Skills stay loadable for every claude role; which one a role loads is TP2's."""
    denied = claude_rules(role, "deny")
    offenders = [rule for rule in denied if rule == "Skill" or rule.startswith("Skill(")]
    assert not offenders, f"claude/{role}.json denies {offenders}"


def test_the_claude_orchestrator_writes_nothing(gate_root):
    """`claude/orchestrator.json`: the editors, lean-ctx's three write tools and its
    `ctx_execute`, which runs arbitrary code, denied -- unlike reviewer.json, Bash stays
    open but for `herdr agent` and `herdr pane`: the orchestrator's whole job is running
    `lean-herdr dispatch`/`report` through it.
    """
    denied = claude_rules("orchestrator", "deny", gate_root)
    for rule in (*CLAUDE_WRITERS, "mcp__lean-ctx__ctx_execute"):
        assert rule in denied, f"claude/orchestrator.json does not deny {rule}"


def test_the_claude_builder_blocks_push_merge_and_what_is_the_humans_alone(gate_root):
    assert claude_rules("builder", "deny", gate_root) == [*PUSH_AND_MERGE, OBSIDIAN, ADOPT]


@pytest.mark.parametrize("role", ROLES)
def test_no_role_may_install_the_obsidian_plugin(role, gate_root):
    assert OBSIDIAN in claude_rules(role, "deny", gate_root), f"claude/{role}.json"
    assert not [rule for rule in claude_allow(gate_root) if "obsidian" in rule]
    for call in ("install", "install --force"):
        assert not may(role, f"lean-herdr obsidian {call}", gate_root), role


@pytest.mark.parametrize("role", CLAUDE_ROLES)
def test_no_claude_role_may_approve_a_plan(role, gate_root):
    assert ADOPT in claude_rules(role, "deny", gate_root), f"claude/{role}.json"
    assert ADOPT not in claude_allow(gate_root)


def test_the_lite_role_may_not_do_what_is_the_humans_either():
    """This repository's own cheap role; `init` does not ship it."""
    path = ROOT / ".lean-ctx" / "lean-herdr" / "claude" / "lite.json"
    denied = json.loads(path.read_text(encoding="utf-8"))["permissions"]["deny"]
    assert {ADOPT, OBSIDIAN} <= set(denied)


@pytest.mark.parametrize("role", ROLES)
def test_every_opencode_role_names_the_approval_as_denied(role, gate_root):
    rule = {"action": "shell", "resource": "lean-herdr plan adopt *", "effect": "deny"}
    assert rule in rules(role, gate_root), role
    assert not may(role, "lean-herdr plan adopt shop --spec docs/specs/x.md", gate_root), role


@pytest.mark.parametrize(
    "command", ["lean-herdr plan land shop", "lean-herdr release dev --title x"]
)
def test_the_opencode_orchestrator_lands_and_looks_but_never_approves(command, gate_root):
    assert may("orchestrator", command, gate_root)
    assert not may("orchestrator", f"{command} --approve abc1234", gate_root)
    assert not may("orchestrator", f"{command} --approve=abc1234", gate_root)


@pytest.mark.parametrize("role", WORKERS)
def test_no_claude_worker_may_push_or_merge(role):
    denied = claude_rules(role, "deny")
    for rule in PUSH_AND_MERGE:
        assert rule in denied, f"claude/{role}.json does not deny {rule}"


def test_the_plan_writer_may_write_commit_and_check_its_plan(gate_root):
    assert allows(rules("plan-writer", gate_root), "edit", "docs/lean-md/plans/x.lmd.md")
    for pattern in (
        "lean-herdr plan brief *",
        "lean-herdr plan check *",
        "git add*",
        "wt step commit *",
    ):
        for command in samples(pattern):
            assert may("plan-writer", command, gate_root), f"the plan writer cannot run `{command}`"
    for forbidden in ("wt *", "git push*"):
        assert not may("plan-writer", samples(forbidden)[-1], gate_root), forbidden


def test_the_plan_reviewer_may_check_and_diff_but_not_commit(gate_root):
    for pattern in ("lean-herdr plan brief *", "lean-herdr plan check *", "wt step diff *"):
        for command in samples(pattern):
            assert may("plan-reviewer", command, gate_root), (
                f"the plan reviewer cannot run `{command}`"
            )
    for forbidden in ("git add*", "git commit*", "wt step commit *"):
        assert not may("plan-reviewer", samples(forbidden)[-1], gate_root), forbidden


@pytest.mark.parametrize("role", WORKERS)
def test_every_worker_may_fetch_its_brief(role, gate_root):
    assert may(role, "lean-herdr plan brief --task o-1", gate_root), (
        f"{role} cannot run `plan brief`"
    )


@pytest.mark.parametrize("role", ("builder", "reviewer", "plan-reviewer"))
def test_the_diff_is_open_to_whoever_writes_or_judges_a_task(role, gate_root):
    assert may(role, "wt step diff", gate_root), f"{role} cannot run a bare `wt step diff`"
    assert may(role, "wt step diff abc123", gate_root), f"{role} cannot run `wt step diff <sha>`"


def test_the_orchestrator_steers_a_plan_and_fetches_no_brief(gate_root):
    for pattern in (
        "lean-herdr plan next *",
        "lean-herdr plan show *",
        "lean-herdr plan check *",
        "lean-herdr overview *",
        "lean-herdr board list *",
        "lean-herdr board next *",
        "lean-herdr board take *",
        "lean-herdr board show *",
        "lean-herdr board move *",
        "lean-herdr board add *",
        "lean-herdr board archive *",
    ):
        for command in samples(pattern):
            assert may("orchestrator", command, gate_root), (
                f"the orchestrator cannot run `{command}`"
            )
    assert not may("orchestrator", "lean-herdr plan brief --task o-1", gate_root)


def test_claude_may_run_the_four_plan_commands_and_the_diff(gate_root):
    allow = claude_allow(gate_root)
    for rule in (
        "Bash(wt step diff:*)",
        "Bash(lean-herdr plan brief:*)",
        "Bash(lean-herdr plan check:*)",
        "Bash(lean-herdr plan next:*)",
        "Bash(lean-herdr plan show:*)",
    ):
        assert rule in allow, f".claude/settings.json does not allow {rule}"


def test_the_opencode_orchestrator_runs_exactly_two_herdr_subcommands(gate_root):
    """E3: no `herdr agent`, no `herdr pane` -- a keystroke into a worker's pane is not its to send."""
    herdr = [p for p in shell_patterns(rules("orchestrator", gate_root)) if p.startswith("herdr")]
    assert sorted(herdr) == sorted(ORCHESTRATOR_HERDR)
    for pattern in ORCHESTRATOR_HERDR:
        assert may("orchestrator", samples(pattern)[-1], gate_root), pattern
    for command in ("herdr agent list", "herdr pane send-keys p1 y"):
        assert not may("orchestrator", command, gate_root), command


def test_the_claude_orchestrator_is_denied_herdr_agent_and_pane(gate_root):
    denied = claude_rules("orchestrator", "deny", gate_root)
    for rule in ("Bash(herdr agent:*)", "Bash(herdr pane:*)"):
        assert rule in denied, f"claude/orchestrator.json does not deny {rule}"


@pytest.mark.parametrize("role", ROLES)
def test_every_role_starts_denying_everything_and_ends_denying_other_directories(role, gate_root):
    permissions = rules(role, gate_root)
    assert permissions[0] == DENY_ALL, f"{role} does not start with `* * deny`"
    assert permissions[-1] == NO_EXTERNAL, f"{role} does not end with external_directory deny"
    assert effect(permissions, "external_directory", "/etc") == "deny"


@pytest.mark.parametrize("role", NON_WRITING)
def test_a_role_that_writes_nothing_may_not_edit(role, gate_root):
    assert effect(rules(role, gate_root), "edit", "src/x.py") == "deny", role


def test_only_the_orchestrator_reads_no_project_file(gate_root):
    for role in ROLES:
        for action in ("read", "glob", "grep"):
            expected = role != "orchestrator"
            assert allows(rules(role, gate_root), action, "src/x.py") is expected, (role, action)


@pytest.mark.parametrize("role", ROLES)
def test_every_role_reaches_lean_ctx_through_execute_and_no_opencode_tool(role, gate_root):
    """M1: an MCP tool is only reachable through `execute`. The `opencode_*` tools that
    `execute` also exposes stay behind `* * deny`: no role names them."""
    permissions = rules(role, gate_root)
    assert allows(permissions, "execute"), f"{role} sees no lean-ctx tool without `execute`"
    for tool in ("opencode_models", "opencode_session_rename"):
        assert effect(permissions, tool) == "deny", f"{role} may call {tool}"


def test_no_v1_key_and_no_ask_is_left(gate_root):
    """V1/V2: the template carries no v1 key, and no rule asks -- nobody sits at a worker pane."""
    config = opencode(gate_root)
    assert not V1_KEYS & set(keys(config)), sorted(V1_KEYS & set(keys(config)))
    for role in ROLES:
        effects = {rule["effect"] for rule in rules(role, gate_root)}
        assert effects <= {"allow", "deny"}, f"{role}: {effects}"


@pytest.mark.parametrize("role", WORKERS)
def test_every_claude_worker_may_call_lean_ctx_without_a_prompt(role, gate_root):
    assert LEAN_CTX_ALL in claude_rules(role, "allow", gate_root), f"claude/{role}.json"


#: opencode's grants for the orchestrator in Claude Code's spelling, plus lean-ctx's tools.
CLAUDE_ORCHESTRATOR_ALLOW = [
    "Bash(lean-herdr dispatch:*)",
    "Bash(lean-herdr plan next:*)",
    "Bash(lean-herdr plan show:*)",
    "Bash(lean-herdr plan check:*)",
    "Bash(lean-herdr plan land:*)",
    "Bash(lean-herdr release:*)",
    "Bash(lean-herdr overview:*)",
    "Bash(lean-herdr board list:*)",
    "Bash(lean-herdr board next:*)",
    "Bash(lean-herdr board take:*)",
    "Bash(lean-herdr board show:*)",
    "Bash(lean-herdr board move:*)",
    "Bash(lean-herdr board add:*)",
    "Bash(lean-herdr board archive:*)",
    "Bash(herdr worktree list:*)",
    "Bash(herdr workspace report-metadata:*)",
    "Bash(wt:*)",
    "Bash(git status:*)",
    "Bash(git log:*)",
    LEAN_CTX_ALL,
]


def test_the_claude_orchestrator_may_do_its_job_and_no_more(gate_root):
    assert claude_rules("orchestrator", "allow", gate_root) == CLAUDE_ORCHESTRATOR_ALLOW


def test_both_runtimes_grant_the_orchestrator_the_same_commands(gate_root):
    opencode_side = {
        pattern.rstrip("*").rstrip()
        for pattern in shell_patterns(rules("orchestrator", gate_root))
        if pattern != "*"
    }
    claude_side = {
        rule.removeprefix("Bash(").removesuffix(":*)")
        for rule in claude_rules("orchestrator", "allow", gate_root)
        if rule.startswith("Bash(")
    }
    assert claude_side == opencode_side


def test_the_claude_orchestrator_never_pushes(gate_root):
    assert "Bash(git push:*)" in claude_rules("orchestrator", "deny", gate_root)
