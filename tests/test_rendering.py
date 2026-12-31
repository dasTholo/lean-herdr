"""What a plan shows as code reaches the brief as it stands, and nothing lean-md failed on does."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from lean_herdr.plan.plan import plan_path
from lean_herdr.plan.plancmd import check_result, next_answer, next_result, plan_orders
from lean_herdr.plan.rendering import BriefError, render
from tests.doubles import Completed
from tests.test_plancmd import Repo, _call, _phase, order

#: The three spellings lean-md 0.2.4 loses in a fence, and what stands around such lines.
CODE = """\
```diff
     @cached
+    @property
+    def name(self):
+        return f"{{ self.first }} {last}"
```

~~~python
@dataclass
class Row:

    @property
    def cell(self): ...
~~~
"""
TASK = f'# Task 1\n@call route(implement, core, "a.py")\nrun {{{{ test_cmd }}}}\n\n{CODE}'
PLAN = f"""\
@lean-md
@phase "constraints"
Rules
@phase-end
@phase "lanes"
@call lane(core, "")
@phase-end
@phase "task-1"
{TASK}@phase-end
"""
ERROR = '<!-- lmd:{{{{ }}}} eval err: Variable identifier is not bound to anything by context: "{}". -->'
#: What stands in the place of `@read gone.py mode=…` when there is no such file, by mode.
NOTES = {
    "signatures": (
        "<!-- lmd:@read fallback=ctx_outline (ctx_read failed: file not found: gone.py) -->\n"
        "ERROR: Cannot read gone.py: No such file or directory (os error 2)"
    ),
    "anchored": (
        "<!-- lmd:@read unavailable: no session-free substitute for mode=anchored; cause: … -->\n"
        '>   Read it yourself: ctx_read(path="gone.py", mode="anchored")'
    ),
}


#: A macro of the plan with a fence in its body, and behind its call a macro the plan only quotes.
QUOTED_MACRO = """\
````md
@define other(b)
```py
@property
say("{{ b }}")
```
@define-end
````
"""
MACRO_PLAN = f"""\
@lean-md
consumer: ai

@define show(a)
```sh
run {{{{ a }}}}
```
@define-end

@phase "task-1"
@call show(zed)
{QUOTED_MACRO}@phase-end
"""
#: Directives in an indented block, which the plan only shows. "AT" is their sign: an indented one
#: in a diff of this file would be lost in turn by a lean-herdr that does not shield it.
INDENTED = """\
    ATdefine other(b)
    run it
    ATdefine-end

\tATphase-end
    ATif x
the rest
""".replace("AT", "@")
#: Code in a quote, closed by its fence and by the end of the quote.
QUOTED_FENCES = """\
> ```py
> say("{{ b }}")
> ```
> run {{ test_cmd }}
>
> > ~~~
> > {{ c }}
> run {{ test_cmd }}
"""
SEARCH = (
    "<!-- lmd:@search unavailable: BACKEND_REQUIRED: backend exit 2: "
    "ERROR: path does not exist: gone -->"
)
_DEFINE = re.compile(
    r"^[ \t]*@define (\w+)\((\w+)\)\n(.*?)^[ \t]*@define-end\n", re.MULTILINE | re.DOTALL
)
#: The one variable the double knows.
KNOWN = {"test_cmd": "uv run pytest"}


class LeanMd:
    """lean-md 0.2.4 as far as a brief can see it: it evaluates fences too, and exits 0."""

    def __init__(self):
        self.files = []

    def __call__(self, cmd, **kwargs):
        assert cmd[:2] == ["lean-md", "render"] and cmd[-1] == "--consumer=ai"
        file = Path(kwargs["cwd"]) / cmd[2]
        self.files.append(file)
        text = file.read_text(encoding="utf-8")
        macros = {name: (param, body) for name, param, body in _DEFINE.findall(text)}

        def call(hit):
            if hit[1] not in macros:
                return f"macro {hit[1]}"
            param, body = macros[hit[1]]
            return body.replace(f"{{{{ {param} }}}}", hit[2]).rstrip("\n")

        if "--phase" in cmd:
            wanted = re.search(
                rf'^@phase "{cmd[4]}"\n(.*?)^[ \t]*@phase-end$', text, re.MULTILINE | re.DOTALL
            )
            if wanted is None:
                return Completed(returncode=1, stderr=f'{file}: PhaseNotFound("{cmd[4]}")\n')
            text = wanted[1]
        text = _DEFINE.sub("", text)
        text = re.sub(r"^@search .*$", SEARCH, text, flags=re.MULTILINE)
        text = re.sub(r"^@call (\w+)\((.*)\)$", call, text, flags=re.MULTILINE)
        text = re.sub(
            r"^@read \S+ mode=(\w+)$", lambda hit: NOTES[hit[1]], text, flags=re.MULTILINE
        )
        text = re.sub(
            r"^(?:([+-])\s+)?@(\w+)$", lambda hit: ERROR.format(hit[2]), text, flags=re.MULTILINE
        )
        text = re.sub(
            r"\{\{ ([\w.]+) \}\}",
            lambda hit: KNOWN.get(hit[1]) or ERROR.format(hit[1]),
            text,
        )
        return Completed(stdout=text)


def worktree(tmp_path, text):
    path = tmp_path / plan_path("shop")
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    return tmp_path


def task_1(cwd, runner):
    return render(cwd, plan_path("shop"), phase="task-1", runner=runner)


def test_code_arrives_as_the_plan_shows_it_and_the_rest_is_still_evaluated(tmp_path):
    lean_md = LeanMd()
    text = task_1(worktree(tmp_path, PLAN), lean_md)
    assert text == f"# Task 1\nmacro route\nrun uv run pytest\n\n{CODE}".strip()
    (file,) = lean_md.files
    assert not file.exists() and not file.is_relative_to(tmp_path), (
        "no file is left in the worktree"
    )


def test_a_text_without_code_is_rendered_where_it_stands(tmp_path):
    lean_md = LeanMd()
    cwd = worktree(tmp_path, PLAN.replace(CODE, ""))
    task_1(cwd, lean_md)
    assert lean_md.files == [cwd / plan_path("shop")]


def test_a_macro_of_the_plan_fills_its_fence_and_a_quoted_one_stays_as_it_is(tmp_path):
    text = task_1(worktree(tmp_path, MACRO_PLAN), LeanMd())
    assert text == f"```sh\nrun zed\n```\n{QUOTED_MACRO}".strip()


def test_an_indented_directive_is_shown_and_not_run(tmp_path):
    """lean-md takes such a macro out of the brief, and ends the phase at the other, in silence."""
    text = task_1(worktree(tmp_path, PLAN.replace(CODE, INDENTED)), LeanMd())
    assert text.endswith(f"run uv run pytest\n\n{INDENTED}".rstrip())


def test_code_in_a_quote_is_code(tmp_path):
    text = task_1(worktree(tmp_path, PLAN.replace(CODE, QUOTED_FENCES)), LeanMd())
    assert text.endswith(QUOTED_FENCES.replace("{{ test_cmd }}", "uv run pytest").strip())


def test_a_search_in_a_path_that_is_gone_costs_no_brief(tmp_path):
    text = PLAN.replace(CODE, "@search foo path=gone\nafter\n")
    assert task_1(worktree(tmp_path, text), LeanMd()).endswith(f"{SEARCH}\nafter")


@pytest.mark.parametrize(
    ("line", "says"),
    [
        ("@cache", 'eval err: Variable identifier is not bound to anything by context: "cache".'),
        ("```python\n@cache", '"cache".'),
        ("PHASE_ABORT", 'PHASE_ABORTED "task-1" at @call (line 3): resolve: macro not found: x'),
    ],
    ids=["prose", "a-fence-nobody-closes", "aborted"],
)
def test_a_line_lean_md_lost_costs_the_brief(tmp_path, line, says):
    """A macro that fails ends the phase with a line on stdout, and exit 0 as well."""

    def runner(cmd, **kwargs):
        done = LeanMd()(cmd, **kwargs)
        done.stdout = done.stdout.replace("PHASE_ABORT", says)
        return done

    text = PLAN.replace(CODE, f"{line}\n")
    with pytest.raises(BriefError) as caught:
        task_1(worktree(tmp_path, text), runner)
    message = str(caught.value)
    assert message.startswith(f"render_failed: {plan_path('shop')} --phase task-1: ")
    assert message.endswith(says) and "-->" not in message


@pytest.mark.parametrize("quote", [ERROR.format("x"), "`<!-- lmd render error: x -->`"])
def test_a_quoted_error_is_text(tmp_path, quote):
    text = PLAN.replace(CODE, f"It says {quote} there.\n    {quote}\n")
    assert task_1(worktree(tmp_path, text), LeanMd()).count(quote) == 2


@pytest.mark.parametrize(("mode", "note"), NOTES.items(), ids=NOTES)
def test_a_file_that_is_gone_costs_no_brief(tmp_path, mode, note):
    """An earlier task may have moved it: the note says so, and the rest of the phase is there."""
    text = PLAN.replace(CODE, f"@read gone.py mode={mode}\nafter\n")
    cwd = worktree(tmp_path, text)
    assert task_1(cwd, LeanMd()).endswith(f"{note}\nafter")
    (cwd / plan_path("shop")).write_text(text.replace("after\n", "@cache\n"), encoding="utf-8")
    with pytest.raises(BriefError, match='eval err: .*"cache"'):
        task_1(cwd, LeanMd())


def test_a_failing_lean_md_names_the_plan_and_not_the_copy(tmp_path):
    cwd = worktree(tmp_path, PLAN)
    with pytest.raises(BriefError) as caught:
        render(cwd, plan_path("shop"), phase="task-9", runner=LeanMd())
    name = f"{plan_path('shop')} --phase task-9"
    assert str(caught.value) == f'render_failed: {name}: {name}: PhaseNotFound("task-9")'


# -- `plan check`


def plan_runner(text, lean_md, ref="plan/shop"):
    """git and lean-md for a plan that stands on its branch alone, not in the checkout."""
    lines = text.splitlines()
    calls = {"lanes": [_call("lane", 6, "core", "")]}
    calls["task-1"] = [_call("route", 10, "implement", "core", "a.py")]
    found = [(line[8:-1], n) for n, line in enumerate(lines, 1) if line.startswith('@phase "')]
    outline = {"phases": [_phase(name, name, n, *calls.get(name, [])) for name, n in found]}
    files = {f"{name}:{plan_path('shop')}": text for name in (ref, "plan/shop")}
    repo = Repo(files, {text: outline})

    def runner(cmd, **kwargs):
        return (lean_md if cmd[:2] == ["lean-md", "render"] else repo)(cmd, **kwargs)

    return runner


def check(tmp_path, text, lean_md=None):
    return check_result(tmp_path, "shop", {}, runner=plan_runner(text, lean_md or LeanMd()))


def test_check_renders_every_phase_and_a_good_plan_has_no_error(tmp_path):
    lean_md = LeanMd()
    assert check(tmp_path, PLAN, lean_md)["ok"] is True
    assert len(lean_md.files) == 3


def test_check_names_the_phase_and_the_line_of_every_loss(tmp_path):
    text = PLAN.replace("Rules\n", "Rules\n{{ gone }}\n").replace(CODE, f"{CODE}\n@dataclass\n")
    answer = check(tmp_path, text)
    lines = text.splitlines()
    assert answer["ok"] is False
    assert [(e["kind"], e["phase"], lines[e["line"] - 1]) for e in answer["errors"]] == [
        ("render_failed", "constraints", "{{ gone }}"),
        ("render_failed", "task-1", "@dataclass"),
    ]
    assert answer["errors"][1]["line"] > lines.index("@dataclass") + 1, "not the one in the code"
    assert answer["errors"][0]["message"].startswith("{{ }} eval err: ")


@pytest.mark.parametrize("mode", NOTES)
def test_check_takes_a_plan_whose_file_only_the_branch_has(tmp_path, mode):
    """It renders in the main checkout, the brief in the worktree of the run."""
    text = PLAN.replace("Rules\n", f"Rules\n@read gone.py mode={mode}\n")
    answer = check(tmp_path, text)
    assert answer["ok"] is True and answer["errors"] == []


def test_next_sends_a_plan_back_the_brief_would_lose_a_line_of_and_the_board_does_not_render(
    tmp_path,
):
    """A phase of a long plan takes lean-md up to half a second, all runs of the board have four."""
    log = tmp_path / "orders"
    order(log, "o-1", "plan", spec="docs/specs/x.md", done="eee1111")
    lean_md = LeanMd()
    runner = plan_runner(PLAN.replace("Rules\n", "@gone\n"), lean_md, ref="eee1111")
    answer = next_result(tmp_path, "shop", {}, orders_dir=log, runner=runner)
    assert (answer["step"], answer["round"]) == ("plan", 2) and lean_md.files
    lean_md.files.clear()
    orders = plan_orders("shop", orders_dir=log)
    assert next_answer(tmp_path, "shop", {}, orders, runner=runner)[0]["step"] == "plan-review"
    assert lean_md.files == []


def test_a_lean_md_that_cannot_run_is_no_error_of_the_plan(tmp_path):
    def broken(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 1)

    answer = check(tmp_path, PLAN, broken)
    assert answer["ok"] is False and answer["error"].startswith("config_error: lean-md render ")


@pytest.mark.integration
def test_the_real_lean_md_keeps_the_code(tmp_path):
    if shutil.which("lean-md") is None:
        pytest.skip("no lean-md on PATH")
    head = '@lean-md\nconsumer: ai\n\n@phase "task-1"\n'
    cwd = worktree(tmp_path, f"{head}# Task 1\n\n{CODE}@phase-end\n")
    assert CODE.strip() in task_1(cwd, subprocess.run)


@pytest.mark.integration
def test_the_real_lean_md_fills_the_fence_of_a_macro(tmp_path):
    if shutil.which("lean-md") is None:
        pytest.skip("no lean-md on PATH")
    text = task_1(worktree(tmp_path, MACRO_PLAN), subprocess.run)
    assert "```sh\nrun zed\n```" in text and QUOTED_MACRO.strip() in text


@pytest.mark.integration
def test_the_real_lean_md_keeps_what_is_only_shown(tmp_path):
    if shutil.which("lean-md") is None:
        pytest.skip("no lean-md on PATH")
    head = '@lean-md\nconsumer: ai\n\n@phase "task-1"\n'
    shown = INDENTED.replace("run it", "run {{ b }}") + QUOTED_FENCES.replace("{{ test_cmd }}", "x")
    text = f"{head}{shown}@search foo path=gone\nafter\n@phase-end\n"
    answer = task_1(worktree(tmp_path, text), subprocess.run)
    assert answer.startswith(shown.rstrip()) and answer.endswith("after")
    assert SEARCH.split("BACKEND")[0] in answer


@pytest.mark.integration
@pytest.mark.parametrize(("mode", "note"), NOTES.items(), ids=NOTES)
def test_the_real_lean_md_writes_these_notes(tmp_path, mode, note):
    if shutil.which("lean-md") is None:
        pytest.skip("no lean-md on PATH")
    head = '@lean-md\nconsumer: ai\n\n@phase "task-1"\n'
    text = f"{head}@read gone.py mode={mode}\n\nafter\n@phase-end\n"
    answer = task_1(worktree(tmp_path, text), subprocess.run)
    assert note.split("(")[0].split("mode=")[0] in answer and answer.endswith("after")
