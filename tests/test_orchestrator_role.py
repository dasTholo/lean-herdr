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
