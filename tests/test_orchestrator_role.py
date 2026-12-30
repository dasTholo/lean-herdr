from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = [
    ROOT / ".lean-ctx/lean-herdr/roles/orchestrator.md",
    ROOT / "lean_herdr/templates/roles/orchestrator.md",
]


def test_roles_name_mcp_shell_tool_and_wait_step():
    for path in ROLES:
        text = path.read_text(encoding="utf-8")
        assert "lean-ctx_ctx_shell" in text
        assert "ctx_expand" in text
        assert "lean-ctx_ctx_call" in text
        assert "name=ctx_expand" in text
        assert "90000" in text
        assert "no_reply" in text
        assert "last_note_age_min" in text
        assert "300000" not in text
        assert "max_cycles" not in text
        assert "Bash" not in text
        assert "the shell tool" not in text


def test_roles_copies_are_identical():
    first, second = (p.read_text(encoding="utf-8") for p in ROLES)
    assert first == second


def test_roles_name_each_tool_in_both_spellings():
    for path in ROLES:
        text = path.read_text(encoding="utf-8")
        for tool in ("ctx_shell", "ctx_call"):
            assert f"`mcp__lean-ctx__{tool}`" in text
            assert f"`lean-ctx_{tool}`" in text
        assert "`select:mcp__lean-ctx__ctx_shell,mcp__lean-ctx__ctx_call`" in text


def test_roles_limit_the_waits_themselves():
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "at most 40 wait calls per order" in text
        assert "steps: 60" not in text, "that limit is opencode's alone"


def test_roles_put_each_spelling_under_its_own_runtime():
    for path in ROLES:
        lines = path.read_text(encoding="utf-8").splitlines()
        head = lines.index("| Here | Claude Code | opencode |")
        assert lines[head + 2 : head + 4] == [
            "| `ctx_shell` | `mcp__lean-ctx__ctx_shell` | `lean-ctx_ctx_shell` |",
            "| `ctx_call` | `mcp__lean-ctx__ctx_call` | `lean-ctx_ctx_call` |",
        ]


def test_roles_have_one_rule_for_ending_a_wait():
    """Every 90 s piece that runs out answers `no_reply`: counting those ends a wait too early."""
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "`last_note_age_min` is below `note_max_age_min`" in text
        assert (
            "- you have made fewer than 7 wait calls since you created the order, or since your "
            "last `dispatch answer` to it: the next note may take 10 minutes."
        ) in text
        assert "Then step 3 again, and its 7 wait calls count anew." in text
        assert "it is `null` and" not in text, "a stale note must not end the wait either"
        assert "After the 40th, escalate with `no_reply`." in text
        assert "a `no_reply` that ends the waiting" in text
        assert "Each wait call costs you one model step." in text
        for old in ("second `no_reply`", "first `no_reply`", "however long the work takes"):
            assert old not in text, old


def test_roles_read_every_answer_uncut():
    """`ctx_shell` may cut a JSON answer down to its field names: `ok` and `state` are gone then."""
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "Pass `raw=true` to `ctx_shell` on every `lean-herdr` call" in text
        assert "do not repeat a `--prereview` call only to read its answer" in text


def test_roles_wait_in_the_background_under_claude_code_alone():
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "Under Claude Code pass every wait call `--timeout-ms 600000`" in text
        assert "`run_in_background=true` on `ctx_shell`, then end your turn" in text
        assert "fewer than 2 wait calls instead of 7, at most 6 instead of 40" in text
        assert "pass every wait call `--timeout-ms 90000`" in text, "opencode keeps its pieces"


def test_roles_send_the_human_to_the_vaults_own_file():
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "name `<vault>/.lean-ctx/lean-herdr/config.toml` when the human asks" in text
