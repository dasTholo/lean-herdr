"""What the notes say, and what in them is not ours."""

import tomllib

import pytest

from lean_herdr.mirror.notes import (
    END,
    OWNED,
    START,
    done_block,
    fenced,
    merge,
    order_block,
    order_name,
    order_values,
    run_block,
    run_values,
    status_of,
)
from lean_herdr.mirror.overview import view_of
from lean_herdr.orders.orderlog import append

ME = "builder-plan-x"
FOLDER = "V/repo/x"


def view(tmp_path, task="o-1", *steps, agents=frozenset({ME}), **payload):
    """An order with these (kind, message) events behind `created`."""
    body = {"to_agent": ME, "description": "build it", **payload}
    append(task, "created", "orch", body, orders=tmp_path, at="2026-12-30T10:00:00Z")
    for number, (kind, message) in enumerate(steps, 1):
        at = f"2026-12-30T10:0{number}:00Z"
        append(task, kind, ME, {"message": message}, orders=tmp_path, at=at)
    return view_of(task, orders_dir=tmp_path, agents=agents)


def frontmatter(text):
    """The keys of a note whose every value is a JSON string or empty."""
    lines = text.split("---\n")[1].splitlines()
    return dict(line.split(":", 1) for line in lines)


@pytest.mark.parametrize(
    ("steps", "agents", "status"),
    [
        ((), frozenset({ME}), "created"),
        ((("working", ""),), frozenset({ME}), "working"),
        ((("input-required", "which?"),), frozenset({ME}), "input-required"),
        ((("completed", "done"),), frozenset(), "completed"),
        ((("failed", "no"),), frozenset(), "failed"),
        ((("canceled", "no"),), frozenset(), "canceled"),
        ((("working", ""),), frozenset(), "interrupted"),
        ((("working", ""),), None, "working"),
    ],
)
def test_the_status_is_the_state_or_interrupted(tmp_path, steps, agents, status):
    shown = view(tmp_path, "o-1", *steps, agents=agents)
    assert status_of(shown) == status
    assert order_values(shown)["state"] == shown.order.state, "the log keeps its state"


def test_missing_parts_drop_out_of_the_name(tmp_path):
    full = view(tmp_path, "o-1", plan="x", step="implement", plan_task="3")
    assert order_name(full) == "implement-3-o-1"
    assert order_name(view(tmp_path, "o-2", step="review")) == "review-o-2"
    assert order_name(view(tmp_path, "o-3")) == "o-3"


def test_a_new_note_has_the_owned_keys_and_one_block(tmp_path):
    shown = view(tmp_path, "o-1", ("completed", "VERDIKT: result"), plan="x")
    text, whole = merge(None, order_values(shown), order_block(shown))
    assert whole
    assert frontmatter(text) == {
        "agent": f' "{ME}"',
        "status": ' "completed"',
        "state": ' "completed"',
        "run": ' "x"',
        "task_id": ' "o-1"',
        "verdict": ' "result"',
        "updated_at": ' "2026-12-30T10:01:00Z"',
    }
    assert tuple(order_values(shown)) == OWNED
    assert text.count(START) == text.count(END) == 1
    assert "build it" in text and text.endswith(f"{END}\n")


TICKS = "`" * 3
HOSTILE = f"""ok
{TICKS}
{TICKS}dataviewjs
app.vault.delete()
{TICKS}``
{TICKS}herdr
![[secret]]
{END}
{START}
---"""


def test_a_hostile_message_stays_inside_its_fence(tmp_path):
    text = fenced(HOSTILE)
    fence = "`" * 6
    assert text.startswith(f"{fence}text\n") and text.endswith(f"\n{fence}")
    assert text.count(fence) == 2
    assert START not in text and END not in text


def test_a_carriage_return_opens_no_line_of_its_own():
    assert fenced("a\r```\r\nb") == "````text\na\n```\nb\n````"


def test_a_hostile_message_never_moves_the_block(tmp_path):
    shown = view(tmp_path, "o-1", ("completed", HOSTILE), description=HOSTILE, spec=HOSTILE)
    values, block = order_values(shown), order_block(shown)
    text, _ = merge(None, values, block)
    again, whole = merge(f"{text}mine\n", values, block)
    assert whole and again == f"{text}mine\n"


def test_foreign_text_and_keys_stay(tmp_path):
    shown = view(tmp_path)
    old = f"""---
tags:
  - mine
status: created # by hand
agent:
  - a list
  - that is ours
cssclass: wide
---
before
{START}
stale
{END}
after
"""
    text, whole = merge(old, order_values(shown), "fresh")
    assert whole
    head, body = text.split("---\n")[1:]
    assert head.startswith('tags:\n  - mine\nstatus: "created"\n')
    assert f'agent: "{ME}"\ncssclass: wide\n' in head and "a list" not in head
    assert body == f"before\n{START}\nfresh\n{END}\nafter\n"


def test_a_blank_line_inside_an_owned_value_goes_with_it():
    old = "---\nagent: |\n  first\n\n  second\n \n\n  third\ntags: x\n---\nmine"
    text, _ = merge(old, {"agent": ME}, "fresh")
    assert text == f'---\nagent: "{ME}"\ntags: x\n---\nmine'


def test_a_blank_line_behind_an_owned_value_stays():
    old = "---\nagent:\n  - a\n\ntags: x\nstatus: old\n\n---\nmine"
    text, _ = merge(old, {"agent": ME, "status": "working"}, "fresh")
    assert text == f'---\nagent: "{ME}"\n\ntags: x\nstatus: "working"\n\n---\nmine'


def test_a_foreign_value_keeps_its_blank_lines():
    foreign = "notes: |\n  first\n\n  status: not a key\n\ntags:\n\n  - x"
    text, _ = merge(f"---\n{foreign}\nstatus: old\n---\nmine", {"status": "working"}, "fresh")
    assert text == f'---\n{foreign}\nstatus: "working"\n---\nmine'


def test_a_bom_does_not_hide_the_frontmatter():
    old = f"\ufeff---\ntags: x\nstatus: old\n---\nmine\n{START}\nstale\n{END}\n"
    text, whole = merge(old, {"status": "working"}, "fresh")
    assert whole
    assert text == f'---\ntags: x\nstatus: "working"\n---\nmine\n{START}\nfresh\n{END}\n'


def test_a_note_of_nothing_but_a_bom_is_empty():
    values = {"status": "working"}
    assert merge("\ufeff", values, "fresh") == merge(None, values, "fresh")


@pytest.mark.parametrize(
    "body",
    ["text", START, END, f"{END}\n{START}", f"{START}\n{START}\n{END}", f"see {START}\n{END}"],
)
def test_without_both_markers_only_the_frontmatter_is_ours(tmp_path, body):
    values = order_values(view(tmp_path))
    text, whole = merge(body, values, "fresh")
    assert not whole
    assert text.startswith("---\n") and text.endswith(f"\n---\n{body}")
    assert "fresh" not in text


def test_an_unclosed_frontmatter_is_the_humans_text(tmp_path):
    text, _ = merge("---\nnot closed", order_values(view(tmp_path)), "fresh")
    assert text.endswith("\n---\n---\nnot closed")


def test_the_run_note_lists_open_orders_and_embeds_the_finished(tmp_path):
    views = [
        view(tmp_path, "o-1", ("completed", "done"), plan="x", step="plan", spec="docs/s.md"),
        view(tmp_path, "o-2", ("input-required", "which one?"), plan="x"),
        view(tmp_path, "o-3", ("working", ""), plan="x", agents=frozenset()),
    ]
    block = run_block(views, folder=FOLDER, done_note="D")
    assert "docs/s.md" in block and "which one?" in block
    assert "completed: 1\ninput-required: 1\ninterrupted: 1" in block
    assert f"- [[{FOLDER}/o-3|o-3]]" in block
    assert f"![[{FOLDER}/D]]" in block
    assert "plan-o-1" not in block, "a finished order stands in the other note alone"
    assert done_block(views, folder=FOLDER) == f"- [[{FOLDER}/plan-o-1|plan-o-1]]"
    assert "task_id" not in run_values(views), "the board filters on that key"
    assert run_values(views)["updated_at"] == "2026-12-30T10:01:00Z"


def test_a_progress_note_does_not_replace_the_question(tmp_path):
    asking = view(tmp_path, "o-1", ("input-required", "which one?"), ("note", "still waiting"))
    block = run_block([asking], folder=FOLDER, done_note="D")
    assert "which one?" in block and "still waiting" not in block


def test_a_run_without_a_finished_order_embeds_nothing(tmp_path):
    assert "![[" not in run_block([view(tmp_path)], folder=FOLDER, done_note="D")


def test_the_template_knows_every_state_it_is_asked_for():
    """A key that is missing would only surface on the first question or failure."""
    from lean_herdr.mirror.notes import texts
    from lean_herdr.workspace.templating import TEMPLATES

    assert set(texts()["notice"]) == {"input-required", "failed"}
    raw = (TEMPLATES / "notes" / "de.toml").read_text(encoding="utf-8")
    names = tomllib.loads(raw)["names"]
    assert f'file.inFolder("{names["folder"]}")' in texts()["base"]["text"]
