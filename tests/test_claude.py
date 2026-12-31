"""`[llm].provider = "claude"`: the program `claude` writes the commit messages and judges a diff.

A program of this file's own stands in for the real one; the conftest keeps that one out.
"""

import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from lean_herdr.adapters import claude, openrouter
from lean_herdr.llm import llm
from lean_herdr.settings import LlmSettings

PROMPT = "<diffstat>\n a.py | 1 +\n</diffstat>"
FILES = "Changes to a.py"
SUBJECT = "feat(shop): add the cart model"

#: Notes how it was called, then does what `answer.json` beside it says.
PROGRAM = """#!{python}
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
call = dict(argv=sys.argv[1:], stdin=sys.stdin.read(), cwd=os.getcwd(), files=os.listdir())
(here / "call.json").write_text(json.dumps(dict(call, env=dict(os.environ))))
answer = json.loads((here / "answer.json").read_text())
time.sleep(answer["sleep"])
sys.stdout.write(answer["out"])
sys.exit(answer["code"])
"""


class Program:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.path = home / "claude"
        self.path.write_text(PROGRAM.format(python=sys.executable), encoding="utf-8")
        self.path.chmod(0o755)
        self.says("ok")

    def prints(self, out: str, *, code: int = 0, sleep: float = 0.0) -> None:
        said = json.dumps({"out": out, "code": code, "sleep": sleep})
        (self.home / "answer.json").write_text(said, encoding="utf-8")

    def says(self, text: str, *, is_error: bool = False, code: int = 0) -> None:
        """The JSON claude 2.1.358 prints: `subtype` is `success` in an error as well."""
        shape = {"type": "result", "subtype": "success", "is_error": is_error, "result": text}
        self.prints(json.dumps(shape), code=code)

    @property
    def call(self) -> dict:
        return json.loads((self.home / "call.json").read_text(encoding="utf-8"))

    @property
    def was_called(self) -> bool:
        return (self.home / "call.json").exists()

    def option(self, name: str) -> str | None:
        """The value of an option of the last call, None without it."""
        given = (arg.partition("=") for arg in self.call["argv"])
        return next((value for key, _, value in given if key == name), None)


@pytest.fixture
def program(monkeypatch, tmp_path) -> Program:
    home = tmp_path / "bin"
    home.mkdir()
    one = Program(home)
    monkeypatch.setattr(claude, "PROGRAM", str(one.path))
    for name in (llm.MODEL_ENV, llm.PREREVIEW_MODEL_ENV):
        monkeypatch.delenv(name, raising=False)
    return one


def ask(**kw: Any) -> str | None:
    options: dict[str, Any] = {"model": "haiku", "timeout_s": 30.0, **kw}
    return claude.ask(PROMPT, **options)


def no_request(*_a, **_kw):
    raise AssertionError("with claude nothing may ask OpenRouter")


def options(kw: dict[str, Any]) -> dict[str, Any]:
    """A key is there: whoever asked OpenRouter could, and `no_request` says so."""
    env = {**kw.pop("env", {}), openrouter.KEY_ENV: "k", "PATH": "/usr/bin"}
    return {"settings": LlmSettings(), "request": no_request, "env": env, **kw}


def generate(prompt: str = PROMPT, **kw: Any) -> str:
    return llm.generate(prompt, **options(kw))


def judge(**kw: Any) -> tuple[str, str]:
    return llm.prereview("add a parser", "diff --git a/x b/x", **options(kw))


# -- the call ------------------------------------------------------------------


def test_the_prompt_goes_through_stdin_and_never_through_the_command_line(program):
    assert ask() == "ok"
    assert program.call["stdin"] == PROMPT
    assert not any("diffstat" in arg for arg in program.call["argv"])


def test_the_call_has_no_tool_no_setting_and_no_session(program):
    ask(system="You write git commit messages.")
    given = program.call["argv"]
    assert {
        "--print",
        "--tools=",
        "--strict-mcp-config",
        "--setting-sources=",
        "--safe-mode",
        "--disable-slash-commands",
        "--no-session-persistence",
    } <= set(given)
    assert "--mcp-config" not in " ".join(given)
    assert program.option("--system-prompt") == "You write git commit messages."


def test_the_call_runs_in_an_empty_directory_that_is_gone_afterwards(program):
    ask()
    assert program.call["files"] == []
    assert Path(program.call["cwd"]) != Path.cwd()
    assert not Path(program.call["cwd"]).exists()


def test_the_call_inherits_the_login_and_nothing_of_the_role(program):
    role = {
        "CLAUDECODE": "1",
        "CLAUDE_CODE_SESSION_ID": "s",
        "CLAUDE_CODE_EFFORT_LEVEL": "max",
        "ANTHROPIC_MODEL": "opus",
        "LEAN_HERDR_ROLE": "builder",
        "LEAN_CTX_TOOL_PROFILE": "standard",
        "HERDR_ENV": "1",
    }
    login = {
        "HOME": "/home/x",
        "PATH": "/usr/bin",
        "CLAUDE_CONFIG_DIR": "/home/x/.claude",
        "CLAUDE_CODE_OAUTH_TOKEN": "t",
        "CLAUDE_CODE_USE_BEDROCK": "1",
        "ANTHROPIC_API_KEY": "k",
    }
    ask(env=role | login)
    seen = program.call["env"]
    assert {name: seen.get(name) for name in login} == login
    assert not set(role) & set(seen)


@pytest.mark.parametrize(("effort", "sent"), [("low", "low"), ("minimal", None), ("", None)])
def test_an_effort_claude_does_not_know_is_left_out(program, effort, sent):
    ask(effort=effort)
    assert program.option("--effort") == sent


@pytest.mark.parametrize(
    ("out", "code"),
    [
        ('{"is_error": true, "result": "Not logged in \\u00b7 Please run /login"}', 1),
        ('{"is_error": true, "result": "Not logged in"}', 0),
        ('{"is_error": false, "result": "half an answer"}', 1),
        ('{"result": "no word on whether it is an error"}', 0),
        ('{"is_error": false, "result": "  "}', 0),
        ('{"is_error": false, "result": null}', 0),
        ("[1]", 0),
        ("Error: something in plain text", 0),
        ("", 0),
    ],
)
def test_whatever_is_no_clean_answer_is_none(program, out, code):
    program.prints(out, code=code)
    assert ask() is None
    assert program.was_called


def test_a_missing_program_and_a_run_out_time_are_none(program, monkeypatch, tmp_path):
    program.prints("", sleep=30)
    assert ask(timeout_s=0.2) is None
    monkeypatch.setattr(claude, "PROGRAM", str(tmp_path / "absent"))
    assert ask() is None


# -- the two jobs ----------------------------------------------------------------


def test_the_commit_message_comes_from_haiku_and_not_from_openrouter(program):
    program.says("```\nfeat(x): y\n```")
    assert generate() == "feat(x): y"
    assert program.option("--model") == "haiku"
    assert program.option("--system-prompt") == llm.GENERATE_SYSTEM
    assert program.option("--effort") is None, "`minimal` is no level of claude"


def test_the_pre_review_comes_from_haiku_and_not_from_openrouter(program):
    program.says("PREREVIEW: reject\nno test")
    assert judge() == ("reject", "no test")
    assert "add a parser" in program.call["stdin"] and "diff --git" in program.call["stdin"]
    assert (program.option("--model"), program.option("--effort")) == ("haiku", "low")
    assert program.option("--system-prompt") == claude.SYSTEM


def test_a_name_with_a_slash_does_not_count_and_the_next_source_does(program):
    """The order of THE TWO CHAINS stays; only OpenRouter's names drop out of it."""

    def model(call, *, flag=None, env=None, **cfg):
        call(model=flag, env=env or {}, settings=LlmSettings(**cfg))
        return program.option("--model")

    env = {llm.MODEL_ENV: "sonnet"}
    assert model(generate, flag="opus", env=env, model="fable") == "opus"
    assert model(generate, flag="a/b", env=env, model="fable") == "sonnet"
    assert model(generate, env={llm.MODEL_ENV: "a/b"}, model="fable") == "fable"
    assert model(generate, env={llm.MODEL_ENV: "a/b"}, model="c/d") == "haiku"
    assert model(judge, model="sonnet", prereview_model="opus") == "opus"
    assert model(judge, model="sonnet", prereview_model="a/b") == "sonnet"


@pytest.mark.parametrize("text", ["Not logged in · Please run /login", "API Error: 404"])
def test_an_error_of_claude_never_becomes_the_commit_message(program, text):
    program.says(text, is_error=True, code=1)
    assert generate() == FILES
    assert generate(hint=SUBJECT) == SUBJECT
    assert judge() == ("skipped", "no_answer")


def test_without_the_program_nobody_else_is_asked(program, monkeypatch, tmp_path):
    """A diff goes to nobody the human has not chosen: `no_request` would raise."""
    monkeypatch.setattr(claude, "PROGRAM", str(tmp_path / "absent"))
    assert generate() == FILES
    assert judge() == ("skipped", "no_answer")


def test_a_prompt_over_the_cap_is_not_sent(program):
    assert generate("x" * (llm.MAX_PROMPT_BYTES + 1)) == "Changes to the working tree"
    assert not program.was_called


def test_a_hint_stays_the_subject_and_claude_writes_the_body(program):
    program.says("Adds Cart with its tests.")
    assert generate(hint=SUBJECT) == f"{SUBJECT}\n\nAdds Cart with its tests."


def test_a_hint_goes_through_stdin_and_is_in_no_argument(program):
    program.says("Adds Cart with its tests.")
    generate(hint=SUBJECT)
    assert SUBJECT in program.call["stdin"]
    assert PROMPT in program.call["stdin"]
    assert not any(SUBJECT in arg for arg in program.call["argv"])
    assert program.option("--system-prompt") == llm.GENERATE_SYSTEM


def test_with_claude_no_missing_key_is_mentioned(program, monkeypatch, capsys, tmp_path):
    program.says("feat(x): y")
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
    monkeypatch.delenv(openrouter.KEY_ENV, raising=False)
    monkeypatch.setattr(llm, "take_hint", lambda: None)
    monkeypatch.setattr(llm, "file_settings", LlmSettings)
    monkeypatch.setattr(sys, "stdin", io.StringIO(PROMPT))
    assert llm.main(["generate"]) == 0
    said = capsys.readouterr()
    assert (said.out, said.err) == ("feat(x): y\n", "")
