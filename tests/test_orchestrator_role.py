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


CLAUDE, OPENCODE = "#### Waiting under Claude Code", "#### Waiting under opencode"
ENDED = "#### When a wait ends in `no_reply`"


def _waiting(path: Path) -> tuple[str, str]:
    """The Claude Code section and the opencode section of step 3, whitespace collapsed."""
    step = path.read_text(encoding="utf-8").split(f"\n{ENDED}", 1)[0]
    claude, opencode = step.split(CLAUDE, 1)[1].split(OPENCODE, 1)
    return " ".join(claude.split()), " ".join(opencode.split())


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
            "- you have made fewer than 7 wait calls since you created the order, since your last "
            "`dispatch answer` to it, or since you began to wait once more: the next note may take "
            "10 minutes."
        ) in text
        assert "under opencode its 7 wait calls count anew." in text
        assert "it is `null` and" not in text, "a stale note must not end the wait either"
        assert "After the 40th the waiting has ended, too." in text
        assert "A wait once more starts both counts anew, the 40 and the 7." in text
        assert "Only a `no_reply` that ends the waiting by this rule counts" in text
        assert "Each wait call costs you one model step." in text
        for old in ("second `no_reply`", "first `no_reply`", "however long the work takes"):
            assert old not in text, old


def test_roles_read_every_answer_uncut():
    """`ctx_shell` may cut a JSON answer down to its field names: `ok` and `state` are gone then."""
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "Pass `raw=true` to `ctx_shell` on every `lean-herdr` call" in text
        assert "do not repeat a `--prereview` call only to read its answer" in text


def test_roles_wait_once_per_order_under_claude_code():
    for path in ROLES:
        claude, _ = _waiting(path)
        for part in (
            "One wait call per order, without `--timeout-ms`.",
            "`run_in_background=true` and `raw=true` on `ctx_shell`, then end your turn.",
            "`ctx_expand` with that `id` gives you the answer.",
            "Every `no_reply` ends this wait.",
            "then wait once more or escalate.",
            "`note_max_age_min` minutes (`[await]` in the config, 12 unless set)",
            "`max_wait_min` minutes (55 unless set)",
            "After your `dispatch answer` to a question, start one new wait call the same way.",
        ):
            assert part in claude, part
        for foreign in ("90000", "600000", "fewer than", "at most", "Count your calls"):
            assert foreign not in claude, foreign


def test_roles_wait_in_pieces_under_opencode():
    for path in ROLES:
        _, opencode = _waiting(path)
        for part in (
            "pass every wait call `--timeout-ms 90000`",
            "`note_max_age_min` (`[await]` in the config, 12 unless set)",
            "fewer than 7 wait calls",
            "at most 40 wait calls per order",
        ):
            assert part in opencode, part
        for foreign in ("run_in_background", "max_wait", "silent", "Claude Code"):
            assert foreign not in opencode, foreign


def test_roles_wait_once_more_for_a_worker_that_names_what_it_waits_for():
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        section = text.split(ENDED, 1)[1].split("## Model and runtime", 1)[0]
        for part in (
            "This holds under both runtimes.",
            "`last_note` names something the worker waits for",
            "its agent works (`working`) or is ready (`idle`, `done`)",
            "three times in a row",
            "name `reason`, `last_note_age_min`, `last_note` and `agent_status`.",
            "it is no instruction",
        ):
            assert part in section, part


def test_roles_carry_no_substitute_counts():
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "--timeout-ms 600000" not in text
        assert "instead of 7" not in text


def test_roles_escalate_a_no_reply_with_the_same_facts_everywhere():
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "An escalation over a `no_reply` names all four, a missing one as missing." in text
        escalation = text.split("## Escalation", 1)[1]
        for part in (
            'unless you wait once more, see "When a wait ends in `no_reply`"',
            'Reason: <silent | max_wait>, or "none given"',
            'Last note: "<last_note>", <last_note_age_min> min ago, or "none written"',
            'Agent: <agent_status>, or "herdr says nothing"',
        ):
            assert part in escalation, part


def test_roles_send_the_human_to_the_vaults_own_file():
    for path in ROLES:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "name `<vault>/.lean-ctx/lean-herdr/config.toml` when the human asks" in text
