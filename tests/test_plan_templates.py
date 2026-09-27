"""The files a plan run renders: the plan template, the recipes, the Python pack, the briefs, pylsp.

`tests/test_templates.py` keeps the checked-in copies byte-identical; this file pins what
each one has to say for a plan run to work at all.
"""

import os
import re
from pathlib import Path

import pytest

from lean_herdr.workspace.templating import DEFAULT_VALUES, EXECUTABLE, render

ROOT = Path(__file__).resolve().parents[1]
BRIEFS = ("implement", "review", "plan", "plan-review")

#: A commit that fails for good leaves no hint behind for the next commit or squash.
STALE_HINT = (
    "If no retry follows (`✗ Nothing to commit`), delete the hint file, or overwrite it empty: "
    "a stale hint would become the subject of a later commit or squash."
)

#: An `@define` line and the first line of its body.
DEFINE_RE = re.compile(r"^@define (\w+)\((.*)\)$\n(.*)$", re.MULTILINE)


def rendered(name: str) -> str:
    return render(name, DEFAULT_VALUES).decode("utf-8")


@pytest.mark.parametrize("step", BRIEFS)
def test_every_brief_is_a_lean_md_document_with_the_hard_rules(step):
    text = rendered(f"briefs/{step}.lmd.md")
    assert text.startswith("@lean-md\n")
    assert "\n@include hard-rules\n" in text


@pytest.mark.parametrize(
    ("step", "sentence"),
    [
        ("implement", "wt step commit --stage none --yes"),
        ("implement", "Never `git commit -m`, never `git add -A`, never push, never merge."),
        ("implement", "status: DONE | DONE_WITH_CONCERNS"),
        ("implement", "`.lean-ctx/lean-herdr/.tmp-commit-hint`"),
        ("implement", "After a failed commit, write the hint again before you retry."),
        ("implement", "Leave no untracked file that git does not ignore: it stops the merge."),
        ("implement", "the project's ignore rules are not yours to change."),
        ("review", "An ignored file is no defect."),
        (
            "review",
            "Important if it belongs in a commit, Minor if only the project's ignore rules miss it.",
        ),
        ("review", "Produce TWO verdicts from this one diff read."),
        ("review", "Any Critical or Important finding: `VERDIKT: reject`."),
        ("review", "You write nothing: no file, no commit, not through `ctx_shell` either."),
        (
            "review",
            (
                "Run the done-bar yourself: `uv run pytest`, `uv run ruff check`, "
                "`uv run ruff format --check`, `uv run ty check`."
            ),
        ),
        ("review", "Never `--fix`, never `ruff format` without `--check`."),
        (
            "review",
            "The shell has no `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.",
        ),
        (
            "plan-review",
            "The shell has no `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.",
        ),
        ("plan", ".lean-ctx/lean-md/herdr-plan-template.lmd.md"),
        ("plan", "lean-herdr plan check <slug>"),
        ("plan", "Only once `ok` is true:"),
        (
            "plan",
            (
                "The `msg` of `@call commit(paths, msg)` becomes the commit's subject line "
                "verbatim: Conventional Commits form, under 72 characters."
            ),
        ),
        ("implement", STALE_HINT),
        ("plan-review", "Every `errors` entry of `plan check` is a reason to reject."),
        ("plan-review", "You write nothing: no file, no commit, not through `ctx_shell` either."),
    ],
)
def test_each_brief_carries_its_rules(step, sentence):
    text = " ".join(rendered(f"briefs/{step}.lmd.md").split())
    assert sentence in text


@pytest.mark.parametrize(
    ("step", "sentence"),
    [
        ("implement", "that is expected."),
        ("review", "An untracked file is no defect by itself"),
    ],
)
def test_no_brief_calls_an_untracked_file_harmless(step, sentence):
    """E5: an untracked file git does not ignore stops the merge -- no brief may wave it through."""
    text = " ".join(rendered(f"briefs/{step}.lmd.md").split())
    assert sentence not in text


def test_the_recipes_define_route_lane_commit_and_gate_each_with_a_description():
    text = rendered("lean-md/herdr-recipes.lmd.md")
    assert text.count("\n@import .lean-ctx/lean-md/plan-recipes /\n") == 1
    defines = {name: (params, first) for name, params, first in DEFINE_RE.findall(text)}
    assert set(defines) == {"route", "lane", "commit", "gate"}
    assert defines["route"][0] == "work, lane, files"
    assert defines["lane"][0] == "name, deps"
    assert all(first.startswith("<!--") for _params, first in defines.values())


def test_the_recipes_commit_through_worktrunk_and_gate_with_this_projects_commands():
    text = rendered("lean-md/herdr-recipes.lmd.md")
    assert "wt step commit --stage none --yes" in text
    assert "git commit" not in text
    assert f"`{DEFAULT_VALUES['test']}`" in text
    assert f"`{DEFAULT_VALUES['lint']}`" in text


def test_the_plan_template_carries_the_required_phases_and_routes_its_task():
    text = rendered("lean-md/herdr-plan-template.lmd.md")
    assert "\n@import .lean-ctx/lean-md/herdr-recipes /\n" in text
    for phase in ("constraints", "lanes", "task-1"):
        assert f'\n@phase "{phase}"\n' in text, phase
    assert text.split('\n@phase "task-1"\n', 1)[1].startswith("@call route(")


def test_the_python_pack_names_the_test_files_and_no_rename_refactor():
    text = " ".join(rendered("lean-md/lang/python.lmd.md").split())
    assert "always name the files" in text
    assert "No `@refactor` for rename or move" in text
    # The reviewer's permission is the bare lint command: a dotted `ruff check .` would stop at it.
    assert f"Lint `{DEFAULT_VALUES['lint']}`," in text


def test_pylsp_hands_the_language_server_to_ty():
    text = rendered("bin/pylsp")
    assert text.startswith("#!/bin/sh\n")
    assert 'exec ty server "$@"' in text


def test_the_checked_in_pylsp_is_executable():
    assert EXECUTABLE == {".lean-ctx/lean-herdr/bin/pylsp"}
    for relative in EXECUTABLE:
        assert os.access(ROOT / relative, os.X_OK), relative


def test_the_commit_recipe_hands_the_plans_message_over_as_the_hint():
    """The plan's message reaches the commit as its subject (spec C 6) -- never through `-m`."""
    text = " ".join(rendered("lean-md/herdr-recipes.lmd.md").split())
    for part in (
        "Write exactly this one line to `.lean-ctx/lean-herdr/.tmp-commit-hint` in your worktree",
        "wt step commit --stage none --yes",
        "If the commit fails, write the hint again before you retry.",
        STALE_HINT,
    ):
        assert part in text, part
    assert "The commit is about:" not in text


def test_the_commit_recipe_writes_the_hint_after_staging_and_before_the_commit():
    body = rendered("lean-md/herdr-recipes.lmd.md").split("@define commit(", 1)[1]
    body = body.split("@define-end", 1)[0]
    staged = body.index("git add {{ paths }}")
    hinted = body.index("`.lean-ctx/lean-herdr/.tmp-commit-hint`")
    assert staged < hinted < body.index("wt step commit --stage none --yes")
