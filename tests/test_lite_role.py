from pathlib import Path

ROLE = Path(__file__).resolve().parents[1] / ".lean-ctx" / "lean-herdr" / "roles" / "lite.md"
BUILDER = ROLE.with_name("builder.md")


def read(path):
    return path.read_text(encoding="utf-8")


def section(text, start, end=None):
    head = text.index(start)
    return text[head:] if end is None else text[head : text.index(end, head)]


def test_lite_role_has_scope_section():
    assert "## Scope" in read(ROLE)


def test_lite_role_keeps_the_orchestrator_trust_rule():
    assert "ORCHESTRATOR = orch" in read(ROLE)


def test_lite_role_keeps_builder_sections():
    lite, builder = read(ROLE), read(BUILDER)
    assert section(lite, "## Trust", "## Sequence") == section(builder, "## Trust", "## Sequence")
    assert section(lite, "## BOUNDARY") == section(builder, "## BOUNDARY")


def test_lite_role_replaces_the_builder_work_line():
    text = read(ROLE)
    assert "Work: TDD, no refactoring outside the order" not in text
    assert "Work: do the exact change the order states. No test-first work." in text


def test_lite_role_is_titled_as_itself_and_works_around_no_failed_command():
    text = read(ROLE)
    assert text.startswith("# Role: Lite\n")
    assert (
        "When a command fails, report fail with its exact error text; never work around it."
        in " ".join(text.split())
    )
