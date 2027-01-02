"""The one network call in this tree -- and not one test reaches it.

`request` is injected for the model call; the spy sees the header and the
body as ARGUMENTS. Its predecessor had to read a curl config file off the
disk while curl would have been running, which was the only moment that
file still existed.

`SpyRunner` below it stays, and it is not a leftover: `wt_diff()` still
runs a real subprocess, so it still needs a `subprocess.run` double. Two
seams, two doubles -- that is the shape of the module now.
"""

import io
import json
import os
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

import pytest

from lean_herdr.adapters import bus, openrouter
from lean_herdr.llm import llm
from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH, LlmSettings, SettingsError
from tests.doubles import Completed

#: Every generate() call in here passes `settings=` explicitly. Without
#: it generate() calls file_settings(), which runs `git rev-parse` and
#: reads THIS repository's own .lean-ctx/lean-herdr/config.toml -- a unit test
#: that quietly depends on the checkout it runs in.
NO_FILE = LlmSettings(provider="openrouter")

DIFFSTAT_PROMPT = """<task>write a commit message</task>
<diffstat>
 lean_herdr/llm.py  | 42 ++++++++++
 tests/test_llm.py  | 18 +++++
 2 files changed, 60 insertions(+)
</diffstat>
<diff>...</diff>
"""


def answer(text: str) -> dict:
    return {"choices": [{"message": {"content": text}}]}


class SpyRunner:
    """Replaces subprocess.run -- and after the urllib move, only for `wt`.

    The model call has its own seam now (`SpyRequest`). What is left for
    this one is `wt_diff()`, which still starts a real subprocess: the
    argv it was handed, and the timeout it was given.
    """

    def __init__(self, reply=None, returncode=0, raises=None):
        self.calls: list[list[str]] = []
        self.timeouts: list[float | None] = []
        self.reply = reply
        self.returncode = returncode
        self.raises = raises

    def __call__(self, cmd, **kwargs):
        self.calls.append(list(cmd))
        self.timeouts.append(kwargs.get("timeout"))
        if self.raises is not None:
            raise self.raises
        out = "" if self.reply is None else json.dumps(self.reply)
        return Completed(returncode=self.returncode, stdout=out)


class SpyRequest:
    """Replaces openrouter.request and records what it was handed.

    Everything the old SpyRunner could only learn from a temp file --
    that the key is in the header and not in argv, that the body is the
    payload we built -- is a plain argument here.
    """

    def __init__(self, reply=None, raises=None):
        self.urls: list[str] = []
        self.methods: list[str] = []
        self.headers: list[dict] = []
        self.bodies: list[str | None] = []
        self.timeouts: list[float] = []
        self.reply = reply
        self.raises = raises

    def __call__(self, url, *, method="GET", headers=None, body=None, timeout_s):
        self.urls.append(url)
        self.methods.append(method)
        self.headers.append(dict(headers or {}))
        self.bodies.append(body)
        self.timeouts.append(timeout_s)
        if self.raises is not None:
            raise self.raises
        return None if self.reply is None else json.dumps(self.reply)

    def json_body(self, index: int = 0) -> dict:
        """The payload of one call, decoded. A call that sent none fails here, loud."""
        body = self.bodies[index]
        assert body is not None, f"call {index} sent no body"
        return json.loads(body)


#: What CPython raises when `text=True` meets a byte that is not UTF-8:
#: a ValueError, which is neither an OSError nor a SubprocessError. Built
#: by hand here so it can be injected; that a real subprocess raises
#: exactly this shape is measured in the test right below the class.
DECODE_ERROR = UnicodeDecodeError("utf-8", b"caf\xe9", 3, 4, "invalid continuation byte")


class DecodingRunner:
    """A `subprocess.run` double that decodes the way the real one does.

    `text=True` hands the child's bytes to a decoder, and the CALLER's
    `errors=` decides what a foreign byte costs: the default `strict`
    raises, `replace` yields `�`. Recording `errors` is the whole
    point of the double -- it is the keyword the production code has to
    send, and a `**kwargs`-swallowing double could not tell whether it did.
    """

    def __init__(self, raw: bytes, returncode: int = 0):
        self.raw = raw
        self.returncode = returncode
        self.errors: list[str | None] = []

    def __call__(self, cmd, **kwargs):
        self.errors.append(kwargs.get("errors"))
        return Completed(
            returncode=self.returncode,
            stdout=self.raw.decode("utf-8", kwargs.get("errors") or "strict"),
        )


class _Stdin:
    """A stdin double -- `monkeypatch.setattr(sys, "stdin", ...)`."""

    def __init__(self, text: str):
        self._text = text

    def read(self) -> str:
        return self._text


@pytest.fixture
def no_store(tmp_path):
    """An auth.json that does not exist -- the empty-machine case."""
    return tmp_path / "absent" / "auth.json"


def test_the_key_travels_in_a_header_and_never_in_a_file(no_store):
    """The promise the 0600 curl config used to make, kept without a file.

    The key goes into an Authorization header inside this process. It
    reaches neither argv nor the filesystem -- and the url, the one part
    of this call that a proxy or a log could see, does not carry it.
    """
    spy = SpyRequest(answer("feat(x): y"))
    llm.complete(
        "prompt",
        effort="minimal",
        request=spy,
        env={openrouter.KEY_ENV: "sk-secret-42"},
        auth_path=no_store,
    )
    assert spy.headers[0]["Authorization"] == "Bearer sk-secret-42"
    assert "sk-secret-42" not in spy.urls[0]
    assert spy.urls == [openrouter.ENDPOINT]
    assert spy.methods == ["POST"]


def test_the_body_carries_model_and_effort(no_store):
    """complete() resolves nothing -- it sends what it is handed."""
    spy = SpyRequest(answer("feat(x): y"))
    llm.complete(
        "prompt",
        effort="minimal",
        model="some/other-model",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    body = spy.json_body()
    assert body["model"] == "some/other-model"
    assert body["reasoning"] == {"effort": "minimal"}
    assert body["messages"] == [{"role": "user", "content": "prompt"}]


def test_the_precedence_runs_flag_environment_file_constant(no_store):
    """One test for the whole chain, so a reordering cannot hide."""
    cfg = LlmSettings(model="file/model", effort="medium", provider="openrouter")
    env = {openrouter.KEY_ENV: "k", llm.MODEL_ENV: "env/model"}

    def sent(**kw):
        spy = SpyRequest(answer("feat(x): y"))
        llm.generate(
            "prompt",
            request=spy,
            env=env,
            auth_path=no_store,
            settings=cfg,
            **kw,
        )
        return spy.json_body()

    assert sent(model="flag/model")["model"] == "flag/model"
    assert sent()["model"] == "env/model", "the environment beats the file"
    assert sent(effort="low")["reasoning"] == {"effort": "low"}
    assert sent()["reasoning"] == {"effort": "medium"}, "the file beats the constant"


def test_without_a_file_and_without_an_environment_the_constants_win(no_store):
    spy = SpyRequest(answer("feat(x): y"))
    llm.generate(
        "prompt",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    body = spy.json_body()
    assert body["model"] == llm.DEFAULT_MODEL
    assert body["reasoning"] == {"effort": llm.GENERATE_EFFORT}


def test_generate_asks_for_the_message_alone(no_store):
    """A prompt without instructions still asks for a commit message.

    worktrunk's rendered prompt says what to write; a bare diffstat did not, and the
    model answered with questions (acceptance of plan D, 2026-09-19). The system
    message stands ahead of every prompt; the user message stays the prompt, unchanged.
    """
    prompt = "<diffstat>\n notes.txt | 1 +\n</diffstat>"
    spy = SpyRequest(answer("feat(x): y"))
    llm.generate(
        prompt,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert spy.json_body()["messages"] == [
        {"role": "system", "content": llm.GENERATE_SYSTEM},
        {"role": "user", "content": prompt},
    ]


def test_the_first_non_empty_candidate_wins():
    assert llm._first(None, "", "third", fallback="f") == "third"
    assert llm._first(None, "", fallback="f") == "f"


def _write_config(root: Path, text: str) -> Path:
    """Put the config where SETTINGS_PATH says it lives, never at a literal.

    Spelling the path out here once cost a red suite when it moved out of
    `.config/`: `file_settings()` resolves SETTINGS_PATH, so a fixture that
    writes anywhere else tests the missing-file path under a name that
    promises the opposite.
    """
    path = root / SETTINGS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_a_broken_settings_file_costs_the_provider_not_the_commit(tmp_path, capsys):
    """The hard invariant, at the one place that could break it."""
    _write_config(tmp_path, "[llm]\nmodel = 5\n")
    assert llm.file_settings(tmp_path) == LlmSettings(provider="")
    assert "no provider is asked" in capsys.readouterr().err


def test_a_directory_that_is_no_repository_costs_the_defaults(tmp_path, capsys):
    assert llm.file_settings(cwd=tmp_path) == LlmSettings()
    assert "ignoring the settings file" in capsys.readouterr().err


def test_an_undecodable_repo_root_costs_the_provider_not_the_run(monkeypatch, capsys):
    """The last stretch of the same path F1 closed one layer further in.

    `canonical_root()` runs `git rev-parse` with `text=True` and no
    `errors=`, so a non-UTF-8 byte in the repository PATH decodes strictly
    and raises UnicodeDecodeError -- a ValueError, which neither OSError
    nor SubprocessError names. Uncaught it leaves `lean-herdr llm prereview`
    as a traceback and exit 1, and exit 1 is this CLI's word
    for "the model rejected".
    """

    def boom(*_a, **_kw):
        raise UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid start byte")

    monkeypatch.setattr(llm, "canonical_root", boom)
    assert llm.file_settings() == LlmSettings(provider="")
    assert "no provider is asked" in capsys.readouterr().err


def test_a_missing_file_is_the_normal_case_and_says_nothing(tmp_path, capsys):
    assert llm.file_settings(tmp_path) == LlmSettings()
    assert capsys.readouterr().err == "", "an absent file is not a complaint"


def _spy_both_providers(monkeypatch, root: Path) -> list[str]:
    """`root` is the project, and every request to either provider lands in the list."""
    asked: list[str] = []

    def claude_ask(*_a, **_kw):
        asked.append("claude")

    def openrouter_complete(*_a, **_kw):
        asked.append("openrouter")

    monkeypatch.setattr(llm, "canonical_root", lambda *_a, **_kw: root)
    monkeypatch.setattr(llm.claude, "ask", claude_ask)
    monkeypatch.setattr(llm, "complete", openrouter_complete)
    monkeypatch.setattr(llm, "take_hint", lambda: None)
    monkeypatch.setattr(llm, "api_key", lambda: "k")
    monkeypatch.setattr(sys, "stdin", io.StringIO(DIFFSTAT_PROMPT))
    return asked


@pytest.mark.parametrize(
    "text",
    [
        '[llm]\nprovider = "openrouter"\neffort = "lwo"\n',
        '[llm\nprovider = "openrouter"\n',
        None,
    ],
    ids=["typo-in-effort", "malformed-toml", "a-directory"],
)
def test_a_provider_nobody_can_read_gets_no_request(text, monkeypatch, tmp_path, capsys):
    if text is None:
        (tmp_path / SETTINGS_PATH).mkdir(parents=True)
    else:
        _write_config(tmp_path, text)
    asked = _spy_both_providers(monkeypatch, tmp_path)
    assert llm.main(["generate"]) == 0
    out, err = capsys.readouterr()
    assert asked == []
    assert out == "Changes to lean_herdr/llm.py, tests/test_llm.py\n"
    assert "no provider is asked" in err and str(SETTINGS_PATH) in err, err
    assert llm.prereview("the order", "+a line") == ("skipped", "settings_unreadable")
    assert asked == []


def test_a_config_that_links_to_nothing_gets_no_request(monkeypatch, tmp_path, capsys):
    """A missing file means claude. This one is there, and nobody can say what it held."""
    path = _write_config(tmp_path, "")
    path.unlink()
    path.symlink_to(tmp_path / "gone.toml")
    asked = _spy_both_providers(monkeypatch, tmp_path)
    assert llm.main(["generate"]) == 0
    out, err = capsys.readouterr()
    assert asked == [] and out == "Changes to lean_herdr/llm.py, tests/test_llm.py\n"
    assert "no provider is asked" in err and "a link to nothing" in err, err
    (tmp_path / "gone.toml").write_text('[llm]\nprovider = "openrouter"\n', encoding="utf-8")
    assert llm.file_settings(tmp_path) == NO_FILE, "a link to a file is as good as the file"


@pytest.mark.parametrize(
    ("kind", "expected"), [("GitUnusable", []), ("BusError", []), ("NoRepository", ["claude"])]
)
def test_only_a_git_that_finds_no_repository_means_claude(monkeypatch, capsys, kind, expected):
    def boom(*_a, **_kw):
        raise getattr(bus, kind)("fatal: what git says")

    asked = _spy_both_providers(monkeypatch, Path())
    monkeypatch.setattr(llm, "canonical_root", boom)
    assert llm.main(["generate"]) == 0
    out, err = capsys.readouterr()
    assert asked == expected and out == "Changes to lean_herdr/llm.py, tests/test_llm.py\n"
    assert "what git says" in err and ("no provider is asked" in err) is not bool(expected)


def test_a_missing_file_asks_claude(monkeypatch, tmp_path, capsys):
    asked = _spy_both_providers(monkeypatch, tmp_path)
    assert llm.main(["generate"]) == 0
    assert asked == ["claude"]


def test_a_broken_overlay_costs_the_defaults_not_the_commit(tmp_path, capsys):
    """The same hard invariant, now over TWO files.

    `models.auto.toml` is written by a machine, and a machine that writes
    nonsense must not be able to abort every commit in this repository.
    """
    _write_config(tmp_path, '[llm]\nprovider = "openrouter"\n')
    (tmp_path / OVERLAY_PATH).write_text("[llm]\nmodel = 5\n", encoding="utf-8")
    assert llm.file_settings(tmp_path) == NO_FILE
    assert "ignoring the overlay" in capsys.readouterr().err


def test_a_broken_overlay_costs_the_overlay_and_not_config_toml(tmp_path, capsys):
    """The machine's file is broken, the operator's is not -- the operator's still counts.

    One `try` around both files used to hand back the defaults here, and the
    commit ran on the built-in model although config.toml named another.
    """
    _write_config(tmp_path, '[llm]\nprovider = "openrouter"\nmodel = "by/hand"\neffort = "low"\n')
    (tmp_path / OVERLAY_PATH).write_text("[llm]\nmodel = 5\n", encoding="utf-8")
    assert llm.file_settings(tmp_path) == LlmSettings(
        model="by/hand", effort="low", provider="openrouter"
    )
    err = capsys.readouterr().err
    assert "ignoring the overlay" in err, err
    assert str(OVERLAY_PATH) in err, err


def test_the_overlay_is_read_under_config_toml(tmp_path):
    """Both files reach `generate()`: the overlay's `model`, under config.toml's lines.

    The proof is `model`, because `model` is the one key the overlay gives --
    config.toml here is silent on it and speaks on `prereview_model` instead.
    """
    _write_config(tmp_path, '[llm]\nprovider = "openrouter"\nprereview_model = "by/hand"\n')
    overlay = tmp_path / OVERLAY_PATH
    overlay.write_text('[llm]\nmodel = "auto/pick"\n', encoding="utf-8")
    got = llm.file_settings(tmp_path)
    assert got.model == "auto/pick"
    assert got.prereview_model == "by/hand"


def test_the_file_is_read_relative_to_the_repo_root(tmp_path):
    _write_config(tmp_path, '[llm]\nmodel = "from/file"\nprereview_effort = "medium"\n')
    got = llm.file_settings(tmp_path)
    assert got.model == "from/file"
    assert got.prereview_effort == "medium"
    assert got.effort == "", "an unset key stays the empty string"


def test_a_fenced_answer_loses_its_fence(no_store):
    spy = SpyRequest(answer("```\nfix(parser): add null check\n```"))
    got = llm.complete(
        "prompt",
        effort="minimal",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == "fix(parser): add null check"


def test_the_fallback_reads_the_files_out_of_the_diffstat():
    assert llm.fallback_message(DIFFSTAT_PROMPT) == (
        "Changes to lean_herdr/llm.py, tests/test_llm.py"
    )


def test_the_fallback_caps_the_file_list():
    stat = "\n".join(f" f{n}.py | 1 +" for n in range(6))
    prompt = f"<diffstat>\n{stat}\n</diffstat>"
    assert llm.fallback_message(prompt) == ("Changes to f0.py, f1.py, f2.py and 3 more")


def test_the_fallback_survives_a_prompt_with_no_diffstat():
    assert llm.fallback_message("nothing useful here") == ("Changes to the working tree")


@pytest.mark.parametrize(
    "spy",
    [
        SpyRequest(reply=None),
        SpyRequest(reply={"error": {"message": "rate limited"}}),
        SpyRequest(answer("   ")),
        SpyRequest(raises=urllib.error.URLError("no route")),
    ],
    ids=["transport-failed", "error-body", "empty-answer", "url-error"],
)
def test_generate_returns_the_fallback_for_every_failure(spy, no_store):
    got = llm.generate(
        DIFFSTAT_PROMPT,
        request=spy,
        settings=NO_FILE,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == "Changes to lean_herdr/llm.py, tests/test_llm.py"


def test_generate_without_a_key_never_calls_the_endpoint(no_store):
    spy = SpyRequest(answer("feat(x): y"))
    got = llm.generate(DIFFSTAT_PROMPT, request=spy, env={}, auth_path=no_store, settings=NO_FILE)
    assert spy.urls == []
    assert got.startswith("Changes to ")


def test_a_prompt_over_the_cap_is_never_sent(no_store):
    spy = SpyRequest(answer("feat(x): y"))
    huge = "x" * (llm.MAX_PROMPT_BYTES + 1)
    assert (
        llm.complete(
            huge,
            effort="minimal",
            request=spy,
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )
        is None
    )
    assert spy.urls == [], "a runaway diff must not cost money"


def test_a_key_that_would_inject_a_header_is_refused(no_store):
    """A newline in a header value is an injection, not a formatting slip.

    `http.client` refuses such a value itself -- with a ValueError, out of
    a function whose whole contract is `never raises`. The check therefore
    stays explicit and stays in front of the call.
    """
    spy = SpyRequest(answer("feat(x): y"))
    assert (
        llm.complete(
            "prompt",
            effort="minimal",
            request=spy,
            env={openrouter.KEY_ENV: 'k"\nX-Evil: 1'},
            auth_path=no_store,
        )
        is None
    )
    assert spy.urls == []


def test_generate_passes_the_measured_effort_by_default(no_store):
    spy = SpyRequest(answer("feat(x): y"))
    llm.generate(
        "prompt",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert spy.json_body()["reasoning"] == {"effort": "minimal"}


def test_generate_writes_the_message_and_exits_zero(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: None)
    store = tmp_path / "auth.json"
    store.write_text(json.dumps({"openrouter": {"key": "k"}}))
    monkeypatch.setattr(openrouter, "AUTH_PATH", store)
    # Empty, so the store is what decides -- on a machine that exports
    # $OPENROUTER_API_KEY the file would otherwise never be consulted.
    monkeypatch.setattr(llm.os, "environ", {})
    monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
    monkeypatch.setattr(llm, "file_settings", lambda: NO_FILE)
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: "feat(llm): add the generator")
    assert llm.main(["generate"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "feat(llm): add the generator\n"
    assert captured.err == "", "a key in the store means no missing-key notice"


def test_the_flags_reach_generate(monkeypatch, tmp_path):
    """The whole job of this CLI: three flags onto three keyword arguments, and the file."""
    monkeypatch.setattr(llm, "file_settings", lambda: NO_FILE)
    monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: None)
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(llm.os, "environ", {openrouter.KEY_ENV: "k"})
    monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
    seen: dict[str, object] = {}

    def spy(prompt, **kwargs):
        seen["prompt"] = prompt
        seen.update(kwargs)
        return "feat(x): y"

    monkeypatch.setattr(llm, "generate", spy)
    argv = ["generate", "--model", "vendor/m", "--effort", "high", "--timeout", "5"]
    assert llm.main(argv) == 0
    assert seen == {
        "prompt": DIFFSTAT_PROMPT,
        "model": "vendor/m",
        "effort": "high",
        "timeout_s": 5.0,
        "hint": None,
        "settings": NO_FILE,
    }


def test_the_absent_flags_stay_none_so_generate_owns_the_precedence(monkeypatch, tmp_path):
    """A constant passed from here would put the CLI's silence above the file."""
    monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: None)
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(llm.os, "environ", {openrouter.KEY_ENV: "k"})
    monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
    seen: dict[str, object] = {}
    monkeypatch.setattr(llm, "generate", lambda prompt, **kw: (seen.update(kw), "feat(x): y")[1])
    assert llm.main(["generate"]) == 0
    assert seen["model"] is None
    assert seen["effort"] is None
    assert seen["timeout_s"] == llm.GENERATE_TIMEOUT_S


def test_a_sub_second_timeout_survives_into_the_request(no_store):
    """The float goes through as it stands -- an int() would round it to zero.

    Under curl that made `max-time = 0`, which is curl for NO limit at all;
    urllib takes the float directly. Either way a timeout that rounds away
    is the unbounded call the generator may never impose on a commit.
    """
    spy = SpyRequest(answer("fix(x): y"))
    llm.complete(
        "prompt",
        effort="minimal",
        model="vendor/m",
        timeout_s=0.5,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert spy.timeouts == [0.5]


def test_a_timeout_that_is_not_positive_is_a_usage_error(capsys):
    """Loud, like every other typo in the operator's worktrunk config."""
    with pytest.raises(SystemExit) as excinfo:
        llm.build_parser().parse_args(["generate", "--timeout", "0"])
    assert excinfo.value.code == 2
    assert "must be greater than 0" in capsys.readouterr().err


def test_generate_exits_zero_even_when_everything_breaks(monkeypatch, capsys, tmp_path):
    """The contract worktrunk forces on us: text out, exit 0, always."""
    monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: None)
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))

    def boom(*_a, **_kw):
        raise RuntimeError("the network is on fire")

    monkeypatch.setattr(llm, "generate", boom)
    assert llm.main(["generate"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "Changes to lean_herdr/llm.py, tests/test_llm.py\n"
    assert "the network is on fire" in captured.err


def test_a_missing_key_says_so_on_stderr(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(llm, "file_settings", lambda: NO_FILE)
    monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: None)
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(llm.os, "environ", {})
    monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: "x")
    assert llm.main(["generate"]) == 0
    assert "falling back to the file names" in capsys.readouterr().err


def worktrees(*entries: dict) -> dict:
    return {"result": {"worktrees": list(entries)}}


def test_prereview_reads_only_the_first_line(no_store):
    """The reasoning may say `reject` as often as it likes."""
    spy = SpyRequest(
        answer(
            "PREREVIEW: pass\nI would reject this if the order had not asked "
            "for it. Nothing to reject."
        )
    )
    ruling, note = llm.prereview(
        "add a parser",
        "diff --git a/x b/x",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert ruling == "pass"
    assert note.startswith("I would reject this")


def test_a_verdict_further_down_does_not_count(no_store):
    spy = SpyRequest(answer("Looks fine to me.\nPREREVIEW: reject"))
    ruling, note = llm.prereview(
        "add a parser",
        "diff",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert ruling == "skipped"
    assert note == "unparsable_answer"


@pytest.mark.parametrize(
    ("diff", "spy", "reason"),
    [
        ("   ", SpyRequest(answer("PREREVIEW: reject")), "empty_diff"),
        (
            "x" * (llm.MAX_DIFF_BYTES + 1),
            SpyRequest(answer("PREREVIEW: reject")),
            "diff_too_large",
        ),
        ("diff", SpyRequest(reply=None), "no_answer"),
        ("diff", SpyRequest(answer("I have no opinion")), "unparsable_answer"),
        # Two raises on the injection seam, not inside the transport: whatever
        # a caller injects, this layer owes its callers `skipped` -- never a
        # rejection and never a traceback. The wait mode reported one as
        # `dispatch_crashed` on a task that had completed, and the manual CLI
        # as exit 1, the code that is supposed to mean the model rejected.
        # Both arms of `complete()`'s net are exercised here: URLError is an
        # OSError, and the decode error a ValueError that is NOT one.
        ("diff", SpyRequest(raises=urllib.error.URLError("no route")), "no_answer"),
        ("diff", SpyRequest(raises=DECODE_ERROR), "no_answer"),
    ],
    ids=[
        "empty",
        "too-large",
        "transport-failed",
        "unparsable",
        "url-error",
        "undecodable",
    ],
)
def test_prereview_never_rejects_when_its_own_machinery_fails(diff, spy, reason, no_store):
    ruling, note = llm.prereview(
        "an order",
        diff,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert ruling == "skipped", "the plumbing must never reject"
    assert note == reason


def test_a_missing_key_is_skipped_not_rejected(no_store):
    spy = SpyRequest(answer("PREREVIEW: reject"))
    ruling, note = llm.prereview(
        "an order",
        "diff",
        request=spy,
        env={},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert (ruling, note) == ("skipped", "no_answer")
    assert spy.urls == []


def judged(no_store, *, cfg=None, env=None, **kw):
    """One prereview call; returns the request body that was sent."""
    spy = SpyRequest(answer("PREREVIEW: pass"))
    llm.prereview(
        "an order",
        "diff",
        request=spy,
        auth_path=no_store,
        settings=cfg if cfg is not None else NO_FILE,
        env={openrouter.KEY_ENV: "k", **(env or {})},
        **kw,
    )
    return spy.json_body()


def test_the_judges_precedence_runs_all_six_levels(no_store):
    """Raising the judge must not raise the commit generator's bill."""
    cfg = LlmSettings(
        model="file/shared",
        prereview_model="file/judge",
        effort="minimal",
        prereview_effort="medium",
        provider="openrouter",
    )
    shared = LlmSettings(model="file/shared", provider="openrouter")
    both = {
        llm.MODEL_ENV: "env/shared",
        llm.PREREVIEW_MODEL_ENV: "env/judge",
    }
    assert judged(no_store, cfg=cfg, env=both, model="flag/m")["model"] == "flag/m"
    assert judged(no_store, cfg=cfg, env=both)["model"] == "env/judge"
    assert judged(no_store, cfg=cfg, env={llm.MODEL_ENV: "env/shared"})["model"] == "file/judge", (
        "its own file key beats the shared environment"
    )
    assert (
        judged(
            no_store,
            cfg=shared,
            env={llm.MODEL_ENV: "env/shared"},
        )["model"]
        == "env/shared"
    )
    assert judged(no_store, cfg=shared)["model"] == "file/shared", (
        "with nothing of its own the judge shares the model"
    )
    assert judged(no_store)["model"] == llm.DEFAULT_MODEL


def test_the_judge_gets_no_commit_instruction(no_store):
    """The commit generator's system message is not the judge's: its prompt carries its own."""
    assert [message["role"] for message in judged(no_store)["messages"]] == ["user"]


def test_the_judge_does_not_inherit_the_commit_generators_effort(no_store):
    """`[llm].effort` is the formatter's `minimal`. Inheriting it would
    make the judge as thoughtless as the formatter, silently."""
    cfg = LlmSettings(effort="minimal", provider="openrouter")
    own = LlmSettings(effort="minimal", prereview_effort="high", provider="openrouter")
    assert judged(no_store, cfg=cfg)["reasoning"] == {"effort": llm.PREREVIEW_EFFORT}
    assert judged(no_store, cfg=own)["reasoning"] == {"effort": "high"}
    assert judged(no_store, cfg=cfg, effort="low")["reasoning"] == {"effort": "low"}


def test_the_note_is_cut_at_the_cap(no_store):
    spy = SpyRequest(answer("PREREVIEW: reject\n" + "x" * 5000))
    _ruling, note = llm.prereview(
        "an order",
        "diff",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert len(note) == llm.NOTE_MAX_CHARS


def test_the_diff_comes_from_the_worktree_not_the_checkout():
    calls = []

    def runner(cmd, **_kw):
        calls.append(list(cmd))
        return Completed(stdout="diff --git a/x b/x")

    assert llm.wt_diff("/worktrees/feat-x", runner=runner) == "diff --git a/x b/x"
    assert calls == [["wt", "-C", "/worktrees/feat-x", "step", "diff"]]


def test_a_failing_wt_diff_is_none():
    assert llm.wt_diff("/x", runner=lambda *a, **k: Completed(returncode=1)) is None
    assert llm.wt_diff("/x", runner=SpyRunner(raises=OSError("no wt"))) is None


def test_an_unresolvable_worktree_is_skipped_not_rejected():
    """The invariant `_worker_root()` would have broken."""

    def runner(*_a, **_kw):
        raise AssertionError("nothing may run without a resolved path")

    assert llm.prereview_result(
        "an order",
        branch="feat/x",
        worktree_list=worktrees(),
        runner=runner,
    ) == {"prereview": "skipped", "prereview_note": "worktree_unresolved"}
    assert (
        llm.prereview_result(
            "an order",
            branch="feat/x",
            worktree_list=worktrees({"branch": "feat/x"}),
            runner=runner,
        )["prereview_note"]
        == "worktree_unresolved"
    )
    assert (
        llm.prereview_result(
            "an order",
            branch=None,
            worktree_list=worktrees(),
            runner=runner,
        )["prereview_note"]
        == "no_branch"
    )


def test_prereview_itself_refuses_to_judge_without_an_order(no_store):
    """`lean-herdr llm prereview` without --order reaches prereview() direct.

    prereview_result() has its own no_order guard, but the manual entry
    point does not go through it -- and argparse defaults --order to "".
    The guard belongs to whoever builds the prompt.
    """
    spy = SpyRequest(answer("PREREVIEW: reject\nnothing matches the order"))
    assert llm.prereview(
        "",
        "diff --git a/x b/x\n+print('debug')",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    ) == ("skipped", "no_order")
    assert spy.urls == [], "no model may be asked to judge against nothing"


def test_an_empty_order_is_skipped_not_rejected():
    """An order log whose first event is not `created` leaves description "".

    The prompt lists "changes the order does not cover" as a ground for
    rejection, so an empty <order> block invites exactly the false reject
    the whole module is built to avoid.
    """

    def runner(*_a, **_kw):
        raise AssertionError("nothing may run without an order to judge")

    assert llm.prereview_result(
        "",
        branch="feat/x",
        worktree_list=worktrees({"branch": "feat/x", "path": "/w"}),
        runner=runner,
    ) == {"prereview": "skipped", "prereview_note": "no_order"}


def test_wt_diff_carries_its_own_timeout():
    """A lost timeout here hangs the wait mode on a wedged `wt`."""
    spy = SpyRunner()
    llm.wt_diff("/x", runner=spy)
    assert spy.timeouts == [llm.DIFF_TIMEOUT_S]


def test_a_diff_that_never_arrives_is_skipped_not_rejected():
    """`wt step diff` failing is the machine's fault, never the branch's."""

    def runner(*_a, **_kw):
        return Completed(returncode=1)

    assert llm.prereview_result(
        "an order",
        branch="feat/x",
        worktree_list=worktrees({"branch": "feat/x", "path": "/w"}),
        runner=runner,
    ) == {"prereview": "skipped", "prereview_note": "diff_failed"}


def test_a_garbage_worktree_list_is_skipped_not_a_crash():
    assert (
        llm.prereview_result(
            "an order",
            branch="feat/x",
            worktree_list="not a dict",
            runner=lambda *a, **k: Completed(),
        )["prereview"]
        == "skipped"
    )


def test_the_resolved_path_is_the_one_the_diff_runs_in(no_store):
    """Two seams in one call: `runner` fetches the diff, `request` judges it."""
    seen = []

    def runner(cmd, **_kw):
        seen.append(list(cmd))
        return Completed(stdout="diff --git a/x b/x")

    got = llm.prereview_result(
        "an order",
        branch="feat/x",
        worktree_list=worktrees(
            {"branch": "other", "path": "/wrong"},
            {"branch": "feat/x", "path": "/right"},
        ),
        runner=runner,
        request=SpyRequest(answer("PREREVIEW: reject\nno test")),
        settings=NO_FILE,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == {"prereview": "reject", "prereview_note": "no test"}
    assert seen[0] == ["wt", "-C", "/right", "step", "diff"]


def test_the_cli_rejects_with_exit_one(monkeypatch, capsys):
    monkeypatch.setattr(llm, "wt_diff", lambda *a, **kw: "diff --git a/x b/x")
    monkeypatch.setattr(llm, "prereview", lambda *a, **kw: ("reject", "no test beside new logic"))
    assert llm.main(["prereview", "-C", "/worktrees/feat-x"]) == 1
    out = capsys.readouterr().out
    assert out == "reject\nno test beside new logic\n"


def test_the_cli_passes_and_skips_with_exit_zero(monkeypatch, capsys):
    monkeypatch.setattr(llm, "wt_diff", lambda *a, **kw: "diff")
    for ruling in ("pass", "skipped"):
        # `fixed=ruling` binds now, not at call time -- ruff B023.
        monkeypatch.setattr(llm, "prereview", lambda *a, fixed=ruling, **kw: (fixed, ""))
        assert llm.main(["prereview"]) == 0
        assert capsys.readouterr().out == f"{ruling}\n"


def test_a_failing_wt_diff_says_so_and_judges_nothing(monkeypatch, capsys):
    """One cause, one answer: the same `skipped` the --await path gives.

    Exit 1 then means exactly one thing -- the model rejected. A machine
    that could not fetch the diff has found nothing, and a withheld ruling
    is not a finding. The stderr line stays, for the human who typed the
    wrong `-C`.
    """
    monkeypatch.setattr(llm, "wt_diff", lambda *a, **kw: None)
    monkeypatch.setattr(
        llm,
        "prereview",
        lambda *a, **kw: pytest.fail("nothing may be judged without a diff"),
    )
    assert llm.main(["prereview", "-C", "/gone"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "skipped\ndiff_failed\n"
    assert "step diff` failed" in captured.err


def test_a_strict_decode_raises_a_value_error_no_handler_here_names():
    """Not a double -- the premise, measured on a real subprocess.

    `wt step diff` carries untracked files, so one latin-1 file lying in
    the tree puts a foreign byte on that stdout. Under `text=True` alone
    CPython raises UnicodeDecodeError, and that is a ValueError: it walks
    straight through `except (OSError, subprocess.SubprocessError)`.
    """
    cmd = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'a\\xe9b')"]
    with pytest.raises(ValueError) as excinfo:
        subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    raised = excinfo.value
    assert not isinstance(raised, OSError)
    assert not isinstance(raised, subprocess.SubprocessError)
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=30,
        check=False,
    )
    assert proc.stdout == "a�b", "errors=replace is what keeps the bytes coming"


def test_the_diff_is_fetched_with_a_lenient_decode():
    """A foreign byte in the branch may not cost the branch its ruling."""
    spy = DecodingRunner(b"diff --git a/x b/x\n+caf\xe9\n")
    assert llm.wt_diff("/w", runner=spy) == "diff --git a/x b/x\n+caf�\n"
    assert spy.errors == ["replace"]


def test_a_foreign_byte_in_the_diff_is_judged_and_not_crashed_on(no_store):
    """The finding end to end: a `�` in the prompt, and a real ruling out.

    Before this, the UnicodeDecodeError left `wt_diff()`, ran through
    `prereview_result()` into the wait mode's collecting `except`, and
    turned a task that had actually completed into `dispatch_crashed`.
    """
    spy = SpyRequest(answer("PREREVIEW: reject\nno test"))
    got = llm.prereview_result(
        "an order",
        branch="feat/x",
        worktree_list=worktrees({"branch": "feat/x", "path": "/w"}),
        runner=DecodingRunner(b"diff --git a/x b/x\n+caf\xe9\n"),
        request=spy,
        settings=NO_FILE,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == {"prereview": "reject", "prereview_note": "no test"}
    assert "caf�" in spy.json_body()["messages"][0]["content"]


def test_a_decode_error_the_replacement_missed_is_skipped_not_a_crash(no_store):
    """The belt beside the braces of `errors="replace"`.

    Whatever else this layer can raise, it owes its callers `skipped` --
    never a rejection and never a traceback. The wait mode would report
    the traceback as a crashed dispatch, the CLI as exit 1, and exit 1
    means one thing only: the model rejected the branch.
    """
    assert llm.wt_diff("/x", runner=SpyRunner(raises=DECODE_ERROR)) is None
    assert (
        llm.complete(
            "prompt",
            effort="minimal",
            request=SpyRequest(raises=DECODE_ERROR),
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )
        is None
    )


def test_the_flags_reach_prereview(monkeypatch):
    """The twin of `test_the_flags_reach_generate`, for the other mode.

    `--order` is the one whose loss is silent: prereview() answers an
    empty order with `skipped` / `no_order`, so every manual run would
    keep exiting 0 with a plausible word on stdout and judge nothing.
    """
    fetched: dict[str, object] = {}
    judged_with: dict[str, object] = {}

    def fake_wt_diff(path, **kwargs):
        fetched["path"] = path
        fetched.update(kwargs)
        return "diff --git a/x b/x"

    def fake_prereview(order, diff, **kwargs):
        judged_with["order"] = order
        judged_with["diff"] = diff
        judged_with.update(kwargs)
        return "pass", ""

    monkeypatch.setattr(llm, "wt_diff", fake_wt_diff)
    monkeypatch.setattr(llm, "prereview", fake_prereview)
    argv = [
        "prereview",
        "-C",
        "/worktrees/feat-x",
        "--order",
        "add a row parser",
        "--model",
        "vendor/m",
        "--effort",
        "high",
        "--timeout",
        "5",
    ]
    assert llm.main(argv) == 0
    assert fetched == {"path": "/worktrees/feat-x", "base": None, "timeout_s": 5.0}
    assert judged_with == {
        "order": "add a row parser",
        "diff": "diff --git a/x b/x",
        "plan": False,
        "model": "vendor/m",
        "effort": "high",
        "timeout_s": 5.0,
    }


def test_the_absent_prereview_flags_stay_none_and_the_defaults_differ(monkeypatch):
    """A constant passed from here would put the CLI's silence above the file.

    And the two defaults this mode falls back to are NOT one number:
    `wt step diff` gets 30 seconds, the model call 60.
    """
    fetched: dict[str, object] = {}
    judged_with: dict[str, object] = {}

    def fake_wt_diff(path, **kwargs):
        fetched["path"] = path
        fetched.update(kwargs)
        return "diff"

    def fake_prereview(order, _diff, **kwargs):
        judged_with["order"] = order
        judged_with.update(kwargs)
        return "pass", ""

    monkeypatch.setattr(llm, "wt_diff", fake_wt_diff)
    monkeypatch.setattr(llm, "prereview", fake_prereview)
    monkeypatch.setattr("lean_herdr.plan.target.of_checkout", lambda cwd: f"target of {cwd}")
    assert llm.main(["prereview"]) == 0
    assert fetched == {"path": ".", "base": "target of .", "timeout_s": llm.DIFF_TIMEOUT_S}
    assert judged_with["order"] == ""
    assert judged_with["model"] is None
    assert judged_with["effort"] is None
    assert judged_with["timeout_s"] == llm.PREREVIEW_TIMEOUT_S
    assert judged_with["plan"] is False


@pytest.mark.integration
def test_the_real_chain_answers_at_all(tmp_path):
    """The one test that reaches the network -- never in CI.

    Everything else in this file injects `request`. This one injects
    nothing and takes the real default, to prove the pieces fit together
    in the real world: a real key, a real socket, a real OpenRouter
    answer. It costs a fraction of a cent.
    """
    if openrouter.api_key() is None:
        pytest.skip("no OpenRouter key on this machine")
    got = llm.complete(
        "Answer with exactly the word: pong",
        effort=llm.GENERATE_EFFORT,
    )
    assert got is not None and "pong" in got.lower()


def test_a_base_diffs_since_that_commit():
    calls = []

    def runner(cmd, **_kw):
        calls.append(list(cmd))
        return Completed(stdout="diff --git a/x b/x")

    assert llm.wt_diff("/worktrees/plan-shop", base="abc123", runner=runner) == "diff --git a/x b/x"
    assert calls == [["wt", "-C", "/worktrees/plan-shop", "step", "diff", "abc123"]]


@pytest.mark.parametrize(
    ("plan", "present", "absent"),
    [
        (True, "expensive plan reviewer", "Judge ONLY the diff below"),
        (False, "Judge ONLY the diff below", "expensive plan reviewer"),
    ],
)
def test_plan_mode_picks_the_plan_prompt(no_store, plan, present, absent):
    spy = SpyRequest(answer("PREREVIEW: pass"))
    llm.prereview(
        "the spec",
        "diff --git a/p b/p",
        plan=plan,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    sent = json.dumps(spy.json_body())
    assert present in sent
    assert absent not in sent
    assert "the spec" in sent


def test_order_and_diff_count_together_against_the_cap(no_store):
    half = llm.MAX_DIFF_BYTES // 2 + 1
    spy = SpyRequest(answer("PREREVIEW: reject"))
    ruling, note = llm.prereview(
        "o" * half,
        "d" * half,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert (ruling, note) == ("skipped", "diff_too_large")
    assert spy.urls == []


def test_prereview_result_hands_base_and_prompt_on(no_store):
    seen = []

    def runner(cmd, **_kw):
        seen.append(list(cmd))
        return Completed(stdout="diff --git a/p b/p")

    spy = SpyRequest(answer("PREREVIEW: pass"))
    got = llm.prereview_result(
        "the spec",
        branch="plan/shop",
        worktree_list=worktrees({"branch": "plan/shop", "path": "/worktrees/plan-shop"}),
        base="abc123",
        plan=True,
        runner=runner,
        request=spy,
        settings=NO_FILE,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == {"prereview": "pass", "prereview_note": ""}
    assert seen == [["wt", "-C", "/worktrees/plan-shop", "step", "diff", "abc123"]]
    assert "expensive plan reviewer" in json.dumps(spy.json_body())


@pytest.mark.parametrize("base", ["--config=/x", "HEAD", "abc123"])
def test_the_cli_skips_a_base_that_is_no_commit_and_never_reaches_wt(monkeypatch, capsys, base):
    monkeypatch.setattr(llm, "wt_diff", lambda *a, **kw: pytest.fail("a bad base reached wt"))
    monkeypatch.setattr(llm, "prereview", lambda *a, **kw: pytest.fail("nothing may be judged"))
    assert llm.main(["prereview", f"--base={base}"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "skipped\nbad_base\n"
    assert "--base" in captured.err


def test_the_cli_judges_nothing_when_the_target_cannot_be_read(monkeypatch, capsys):
    """Measured from the default branch, the judge would reject foreign commits."""

    def broken(_cwd):
        raise SettingsError("land.repo.work: expected a name")

    monkeypatch.setattr("lean_herdr.plan.target.of_checkout", broken)
    monkeypatch.setattr(llm, "wt_diff", lambda *a, **kw: pytest.fail("no base, no diff"))
    assert llm.main(["prereview", "--order", "x"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "skipped\nno_base\n" and "land.repo.work" in captured.err


def test_the_cli_takes_base_and_plan(monkeypatch):
    fetched: dict[str, object] = {}
    judged_with: dict[str, object] = {}

    def fake_wt_diff(_path, **kwargs):
        fetched.update(kwargs)
        return "diff"

    def fake_prereview(_order, _diff, **kwargs):
        judged_with.update(kwargs)
        return "pass", ""

    monkeypatch.setattr(llm, "wt_diff", fake_wt_diff)
    monkeypatch.setattr(llm, "prereview", fake_prereview)
    assert llm.main(["prereview", "--base", "abc1234", "--plan", "--order", "the spec"]) == 0
    assert fetched["base"] == "abc1234"
    assert judged_with["plan"] is True


# -- the provider choice (plan C) ----------------------------------------------


def stored_order(consumer: str, model: str, provider: dict) -> None:
    from lean_herdr.providers import store

    con = store.connect()
    with store.transaction(con):
        store.upsert_consumer(
            con,
            {
                "consumer": consumer,
                "model": model,
                "top_tag": provider["order"][0],
                "provider_json": json.dumps(provider),
                "mix_json": "{}",
                "predicted_price": 0.1,
                "written_at": 1.0,
            },
        )
    con.close()


def test_the_request_carries_the_target_order_of_its_model(no_store):
    provider = {"order": ["novita/fp8"], "allow_fallbacks": True}
    stored_order("llm:some/model", "some/model", provider)
    spy = SpyRequest(answer("feat(x): y"))
    llm.complete(
        "prompt",
        effort="minimal",
        model="some/model",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert spy.json_body()["provider"] == provider


def test_a_row_of_another_model_is_not_sent(no_store):
    stored_order("llm:other/model", "other/model", {"order": ["x/fp8"], "allow_fallbacks": True})
    spy = SpyRequest(answer("feat(x): y"))
    llm.complete(
        "prompt",
        effort="minimal",
        model="some/model",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert "provider" not in spy.json_body()


def test_without_a_store_nothing_changes_and_nothing_is_created(no_store):
    from lean_herdr.providers import store

    spy = SpyRequest(answer("feat(x): y"))
    got = llm.complete(
        "prompt",
        effort="minimal",
        model="some/model",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == "feat(x): y"
    assert "provider" not in spy.json_body()
    assert not store.path().exists(), "the commit path never creates the store"


def test_a_broken_store_changes_nothing(no_store):
    from lean_herdr.providers import store

    store.path().parent.mkdir(parents=True, exist_ok=True)
    store.path().write_bytes(b"not a database at all " * 10)
    spy = SpyRequest(answer("feat(x): y"))
    got = llm.complete(
        "prompt",
        effort="minimal",
        model="some/model",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == "feat(x): y"
    assert "provider" not in spy.json_body()


def test_a_reader_that_raises_costs_the_field_and_nothing_else(no_store, monkeypatch):
    def boom(*_a, **_kw):
        raise RuntimeError("anything at all")

    monkeypatch.setattr("lean_herdr.providers.store.read_provider", boom)
    spy = SpyRequest(answer("feat(x): y"))
    got = llm.complete(
        "prompt",
        effort="minimal",
        model="some/model",
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )
    assert got == "feat(x): y" and "provider" not in spy.json_body()


# -- the recorded answer (plan D) ------------------------------------------------------

#: One chat answer as OpenRouter sends it (shape measured 2026-09-18, plan D task 1).
SERVED_2026_09_18 = {
    "id": "gen-1789700000-abc",
    "provider": "Google AI Studio",
    "model": "google/gemini-3.8-flash",
    "choices": [{"message": {"content": "feat(x): y"}}],
    "usage": {
        "prompt_tokens": 1200,
        "completion_tokens": 40,
        "total_tokens": 1240,
        "prompt_tokens_details": {"cached_tokens": 1000},
        "cost": 0.000123,
    },
}


def served(no_store, request) -> str | None:
    return llm.complete(
        "prompt",
        effort="minimal",
        model="google/gemini-3.8-flash",
        request=request,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
    )


def test_the_answer_is_recorded_as_one_llm_request(no_store):
    from lean_herdr.providers import store

    store.connect().close()
    assert served(no_store, SpyRequest(SERVED_2026_09_18)) == "feat(x): y"
    con = store.connect()
    rows = store.observations(con, "google/gemini-3.8-flash", since=0.0)
    con.close()
    assert [(r["source"], r["ref"], r["loader"]) for r in rows] == [
        ("llm", "gen-1789700000-abc", "llm:google/gemini-3.8-flash")
    ]
    row = rows[0]
    assert (row["provider_name"], row["input"], row["cache_read"], row["output"]) == (
        "Google AI Studio",
        200,
        1000,
        40,
    )
    assert row["actual_cost"] == pytest.approx(0.000123)
    assert (row["tag"], row["predicted_cost"], row["tps"]) == (None, None, None)


def test_an_empty_answer_is_none_and_still_recorded(no_store):
    """OpenRouter billed the request whatever its text: the cost counts, the commit gets None."""
    from lean_herdr.providers import store

    store.connect().close()
    empty = {**SERVED_2026_09_18, "choices": [{"message": {"content": ""}}]}
    assert served(no_store, SpyRequest(empty)) is None
    con = store.connect()
    [row] = store.observations(con, "google/gemini-3.8-flash", since=0.0)
    con.close()
    assert row["actual_cost"] == pytest.approx(0.000123)


def test_a_record_that_raises_changes_no_answer(no_store, monkeypatch):
    from lean_herdr.providers import store

    def boom(*_args, **_kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(store, "record_llm_request", boom)
    assert served(no_store, SpyRequest(SERVED_2026_09_18)) == "feat(x): y"


def test_without_a_store_the_record_creates_nothing(no_store):
    from lean_herdr.providers import store

    assert served(no_store, SpyRequest(SERVED_2026_09_18)) == "feat(x): y"
    assert not store.path().exists(), "the commit path never creates the store"


# -- the plan's commit message as a hint (spec C 6) ------------------------------------

SUBJECT = "feat(shop): add the cart model"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        timeout=30,
    )


def hint_file(top: Path, text: str, *, age_s: float = 0.0) -> Path:
    """The hint as a builder leaves it -- `age_s` seconds old."""
    path = top / llm.HINT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if age_s:
        stamp = time.time() - age_s
        os.utime(path, (stamp, stamp))
    return path


def hinted(no_store, reply=None, raises=None) -> tuple[str, SpyRequest]:
    spy = SpyRequest(reply, raises=raises)
    message = llm.generate(
        DIFFSTAT_PROMPT,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
        hint=SUBJECT,
    )
    return message, spy


def test_a_hint_is_the_subject_and_the_model_writes_the_body(no_store):
    message, spy = hinted(no_store, answer("Adds Cart with its tests."))
    assert message == f"{SUBJECT}\n\nAdds Cart with its tests."
    system = spy.json_body()["messages"][0]["content"]
    assert system == f"{llm.GENERATE_SYSTEM} {llm.HINT_SYSTEM.replace('{hint}', SUBJECT)}"


def test_a_hint_with_an_empty_answer_is_the_whole_message(no_store):
    message, _spy = hinted(no_store, answer(""))
    assert message == SUBJECT


def test_a_hint_survives_a_model_that_fails(no_store):
    message, _spy = hinted(no_store, raises=OSError("down"))
    assert message == SUBJECT


def test_a_subject_the_model_repeats_is_dropped_from_the_body(no_store):
    message, _spy = hinted(no_store, answer(f"{SUBJECT}\n\nAdds Cart with its tests."))
    assert message == f"{SUBJECT}\n\nAdds Cart with its tests."


def test_a_hint_with_braces_goes_into_the_system_message_as_it_stands(no_store):
    spy = SpyRequest(answer(""))
    llm.generate(
        DIFFSTAT_PROMPT,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
        hint="fix: keep {x} literal",
    )
    assert "`fix: keep {x} literal`" in spy.json_body()["messages"][0]["content"]


def test_without_a_hint_the_system_message_is_unchanged(no_store):
    spy = SpyRequest(answer("feat(x): y"))
    llm.generate(
        DIFFSTAT_PROMPT,
        request=spy,
        env={openrouter.KEY_ENV: "k"},
        auth_path=no_store,
        settings=NO_FILE,
    )
    assert spy.json_body()["messages"][0]["content"] == llm.GENERATE_SYSTEM


def test_take_hint_returns_the_first_line_and_deletes_the_file(tmp_path, capsys):
    git(tmp_path, "init", "-q")
    path = hint_file(tmp_path, f"\n  {SUBJECT}  \nsecond line\n")
    assert llm.take_hint(tmp_path) == SUBJECT
    assert not path.exists()
    assert capsys.readouterr().err == ""


def test_without_a_hint_file_take_hint_is_none_and_silent(tmp_path, capsys):
    git(tmp_path, "init", "-q")
    assert llm.take_hint(tmp_path) is None
    assert capsys.readouterr().err == ""


def test_each_worktree_reads_its_own_hint(tmp_path):
    """The worktree's own top, never the main checkout: parallel builders keep one file each."""
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q")
    git(main, "commit", "-q", "--allow-empty", "-m", "init")
    git(main, "worktree", "add", "-q", "-b", "feat-a", str(tmp_path / "a"))
    hint_file(main, "feat: the main checkout's")
    hint_file(tmp_path / "a", "feat: worktree a's")
    assert llm.take_hint(tmp_path / "a") == "feat: worktree a's"
    assert llm.take_hint(main) == "feat: the main checkout's"


def test_a_stale_hint_is_deleted_and_not_used(tmp_path, capsys):
    git(tmp_path, "init", "-q")
    path = hint_file(tmp_path, SUBJECT, age_s=llm.HINT_MAX_AGE_S + 60)
    assert llm.take_hint(tmp_path) is None
    assert not path.exists()
    assert "commit hint" in capsys.readouterr().err


def test_an_unreadable_hint_is_deleted_and_not_used(tmp_path, capsys):
    """Not UTF-8: the read fails, the file goes all the same -- no later commit trips on it."""
    git(tmp_path, "init", "-q")
    path = hint_file(tmp_path, "")
    path.write_bytes(b"feat: \xff\xfe broken\n")
    assert llm.take_hint(tmp_path) is None
    assert not path.exists()
    assert "commit hint" in capsys.readouterr().err


@pytest.mark.parametrize("error", [OSError("read-only"), ValueError("odd path")])
def test_a_hint_that_cannot_be_deleted_still_never_raises(tmp_path, monkeypatch, error):
    git(tmp_path, "init", "-q")
    hint_file(tmp_path, "").write_bytes(b"\xff")

    def refuse(*_a, **_kw):
        raise error

    monkeypatch.setattr(Path, "unlink", refuse)
    assert llm.take_hint(tmp_path) is None


def test_take_hint_outside_a_repository_is_none_and_says_why(tmp_path, capsys):
    assert llm.take_hint(tmp_path) is None
    assert "commit hint" in capsys.readouterr().err


def test_take_hint_without_git_is_none_and_says_why(tmp_path, capsys):
    def no_git(*_a, **_kw):
        raise FileNotFoundError("git")

    assert llm.take_hint(tmp_path, runner=no_git) is None
    assert "commit hint" in capsys.readouterr().err


def test_main_hands_the_hint_to_generate(monkeypatch, tmp_path):
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(llm.os, "environ", {openrouter.KEY_ENV: "k"})
    monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
    monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: SUBJECT)
    seen: dict[str, object] = {}
    monkeypatch.setattr(llm, "generate", lambda prompt, **kw: (seen.update(kw), "x")[1])
    assert llm.main(["generate"]) == 0
    assert seen["hint"] == SUBJECT


def test_a_breaking_generator_leaves_the_hint_as_the_message(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
    monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: SUBJECT)

    def boom(*_a, **_kw):
        raise RuntimeError("the network is on fire")

    monkeypatch.setattr(llm, "generate", boom)
    assert llm.main(["generate"]) == 0
    assert capsys.readouterr().out == f"{SUBJECT}\n"


def test_the_built_in_model_is_mimo_flash():
    """The floor of the generator's chain since plan B (spec B 10)."""
    assert llm.DEFAULT_MODEL == "xiaomi/mimo-v2.6-flash"
