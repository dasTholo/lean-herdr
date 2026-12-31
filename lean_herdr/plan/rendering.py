"""A brief template or one phase of a plan, as lean-md renders it -- with its code left alone.

lean-md 0.2.4 evaluates `@name` and `{{ … }}` inside a code fence too, and runs the directives it
knows there. What it cannot evaluate it replaces by a comment, with exit 0: a builder would read
`<!-- lmd:{{ }} eval err: … -->` where the plan says `@property`. So the lines of every code block
are swapped for tokens before lean-md sees them, and put back afterwards -- except in the body of
a macro, where lean-md has parameters to fill in. So is a directive in an indented block: lean-md
leaves most of them alone there, but takes a `@define` out and ends the phase at a `@phase-end`,
without a word. What still comes out as an error of lean-md is one: no text leaves here with such a
marker in it.
"""

from __future__ import annotations

import re
import secrets
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

RENDER_TIMEOUT_S = 60.0

#: One `>` of a quote.
_QUOTE = r" {0,3}> ?"
#: A fence opens indented by at most three spaces, in a quote as well.
#: The text behind a backtick fence holds no backtick: "```x``` is" is a code span.
_FENCE = re.compile(rf"(?P<quote>(?:{_QUOTE})*) {{0,3}}(?P<mark>`{{3,}}(?!.*`)|~{{3,}})")
#: A directive in an indented block. It is quoted there: nobody indents one that far to run it.
_INDENTED = re.compile(r"(?: {4}| {0,3}\t)\s*@")
#: How lean-md begins the body of a macro.
_DEFINE = re.compile(r"\s*@define\s+[^\s(]+\s*\(")

#: How every comment of lean-md begins, and the line that ends an aborted phase. Text that quotes
#: one is swapped as well, so what the answer still holds of them is lean-md's own.
_QUOTED = re.compile(r'<!-- lmd|PHASE_ABORTED(?= ")')
#: Comments that are no error: a warning, and the notes on an `@read` or a `@search` lean-md cannot
#: serve. The rest of the phase is there, and the note tells the worker what is missing.
_HARMLESS = r": WARNING|:@read (?:fallback=|unavailable: )|:@search unavailable: "
_ERROR = re.compile(
    rf"<!-- lmd(?!{_HARMLESS})(?P<comment>.*?)(?:-->|$)|^(?P<abort>PHASE_ABORTED .*)$",
    re.MULTILINE,
)
_NAMED = re.compile(r'"([^"]+)"')


class BriefError(Exception):
    """Why no brief could be put together -- the one line `plan brief` prints on stderr."""


class Unavailable(BriefError):
    """lean-md gave no answer at all: that says nothing about the text."""


class _Shield:
    """Lines and quotes lean-md must not read, each behind a token it passes through.

    One line becomes one line, so a line number in lean-md's answer keeps its meaning.
    """

    def __init__(self, text: str) -> None:
        self._kept: list[str] = []
        self._name = f"lmd{secrets.token_hex(8)}n"
        lines = text.split("\n")
        for first, last in _blocks(lines):
            for at in range(first, last):
                lines[at] = self._token(lines[at]) if lines[at].strip() else lines[at]
        self.text = _QUOTED.sub(lambda hit: self._token(hit[0]), "\n".join(lines))

    def _token(self, text: str) -> str:
        self._kept.append(text)
        return f"{self._name}{len(self._kept) - 1}x"

    def __bool__(self) -> bool:
        return bool(self._kept)

    def restore(self, text: str) -> str:
        return re.sub(rf"{self._name}(\d+)x", lambda hit: self._kept[int(hit[1])], text)


def _fence_end(lines: list[str], first: int, opened: re.Match[str]) -> tuple[int, int] | None:
    """Where the code of a fence ends, and where the text goes on. None: nobody closes it.

    A quote that ends closes the fence in it, like Markdown does.
    """
    mark, depth = opened["mark"], opened["quote"].count(">")
    inside = re.compile(rf"(?:{_QUOTE}){{{depth}}}")
    closing = re.compile(rf" {{0,3}}{re.escape(mark[0])}{{{len(mark)},}}\s*")
    for at in range(first, len(lines)):
        quoted = inside.match(lines[at])
        if quoted is None:
            return at, at
        if closing.fullmatch(lines[at], quoted.end()):
            return at, at + 1
    return (len(lines), len(lines)) if depth else None


def _blocks(lines: list[str]) -> list[tuple[int, int]]:
    """The code between each pair of fences and every indented directive, as line ranges.

    A fence nobody closes is none, nor is one in the body of a macro. lean-md ends a body at the
    first `@define-end`, in a fence or not. A `@define` in code is only quoted, and stays there.
    """
    found: list[tuple[int, int]] = []
    at = 0
    while at < len(lines):
        if _INDENTED.match(lines[at]):
            found.append((at, at + 1))
            at += 1
            continue
        if _DEFINE.match(lines[at]):
            rest = range(at + 1, len(lines))
            ends = (n for n in rest if lines[n].lstrip().startswith("@define-end"))
            last = next(ends, None)
            if last is not None:
                at = last + 1
                continue
        opened = _FENCE.match(lines[at])
        at += 1
        ended = _fence_end(lines, at, opened) if opened else None
        if ended is not None:
            found.append((at, ended[0]))
            at = ended[1]
    return found


def _lean_md(cwd: Path, path: str | Path, phase: str | None, *, name: str, runner: Any) -> str:
    """What lean-md prints for `path`; `name` is what an error calls it."""
    cmd = ["lean-md", "render", str(path), *(["--phase", phase] if phase else []), "--consumer=ai"]
    try:
        proc = runner(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=RENDER_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise Unavailable(f"render_failed: {name}: {exc}".replace(str(path), name)) from exc
    if proc.returncode != 0:
        lines = (proc.stderr or "").strip().splitlines()
        why = lines[0].replace(str(path), name) if lines else f"exit {proc.returncode}"
        raise BriefError(f"render_failed: {name}: {why}")
    return (proc.stdout or "").strip()


def _render(
    cwd: Path, path: str | Path, phase: str | None, source: str | None, *, runner: Any
) -> str:
    """`source` None: the file at `path` below `cwd`, handed to lean-md as it is where it can be."""
    name = f"{path} --phase {phase}" if phase else str(path)
    given = source is not None
    if source is None:
        try:
            source = (cwd / path).read_text(encoding="utf-8")
        except OSError, ValueError:
            source = ""  # lean-md says itself what is wrong with the file.
    shield = _Shield(source)
    if given or shield:
        # Beside the worktree, never in it: imports resolve against `cwd`, not against the file.
        with tempfile.TemporaryDirectory(prefix="lean-herdr-render-") as folder:
            copy = Path(folder) / "source.lmd.md"
            copy.write_text(shield.text, encoding="utf-8")
            text = _lean_md(cwd, copy, phase, name=name, runner=runner)
    else:
        text = _lean_md(cwd, path, phase, name=name, runner=runner)
    error = _ERROR.search(text)
    if error is not None:
        said = " ".join((error["comment"] or error["abort"]).strip(": ").split())
        raise BriefError(f"render_failed: {name}: {shield.restore(said)}")
    return shield.restore(text)


def render(
    cwd: Path, path: str | Path, *, phase: str | None = None, runner: Any = subprocess.run
) -> str:
    """`lean-md render <path> [--phase <phase>] --consumer=ai` in `cwd`, stripped.

    `cwd` is the worker's worktree: imports and `@include` resolve against it, and a phase
    render writes to that worktree's lean-ctx session, which is wanted (spec section 6.5).
    BriefError `render_failed` when lean-md fails, prints nothing, or leaves an error in the text.
    """
    text = _render(cwd, path, phase, None, runner=runner)
    if not text:
        where = f"{path} --phase {phase}" if phase else str(path)
        raise BriefError(f"render_failed: {where}: lean-md printed nothing")
    return text


def faults(
    root: Path,
    path: str,
    text: str,
    phases: Sequence[tuple[str, int]],
    *,
    runner: Any = subprocess.run,
) -> list[tuple[str, int, str]]:
    """`(phase, line, message)` for every phase of `text` a brief could not be made of.

    `phases` are name and line of each, in document order. The line is the first one of the phase
    with the name lean-md complains about, or the phase's own. Unavailable when lean-md cannot run.
    """
    lines = _Shield(text).text.split("\n")
    found = []
    for at, (phase, first) in enumerate(phases):
        try:
            _render(root, path, phase, text, runner=runner)
        except Unavailable:
            raise
        except BriefError as exc:
            message = str(exc).removeprefix(f"render_failed: {path} --phase {phase}: ")
            behind = phases[at + 1][1] - 1 if at + 1 < len(phases) else len(lines)
            named = _NAMED.search(message)
            word = re.compile(rf"(?<!\w){re.escape(named[1])}(?!\w)") if named else None
            hits = (n for n in range(first, behind + 1) if word and word.search(lines[n - 1]))
            found.append((phase, next(hits, first), message))
    return found
