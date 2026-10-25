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
