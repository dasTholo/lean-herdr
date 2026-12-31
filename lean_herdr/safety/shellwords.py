"""Which programs a shell line starts, with their arguments.

Enough of the shell's grammar to tell a command from a text that only talks about it:
quotes, lists, pipes, redirections, here-documents, `$(…)`, `$((…))` and the usual wrappers.
The text of a here-document starts what its `$(…)` and backticks say, unless its end word is
quoted. No variables, no functions, no aliases. What does not come apart raises ValueError.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

_REDIRECTION = re.compile(r"&>>|&>|<<<|<<-|<<|<>|<&|>&|>>|>\||<|>")
_PLAIN_NAME = re.compile(r"\$\{\w+\}")
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
_SHELLS = frozenset(("bash", "sh", "zsh", "dash", "ksh"))
_KEYWORDS = "if then elif else while until do ! { exec command builtin"
#: Each wrapper with its options that take the next word as their value.
_WRAPPERS = {
    "env": "-u -C --unset --chdir",
    "time": "-o -f",
    "timeout": "-k -s --kill-after --signal",
    "nice": "-n --adjustment",
    "ionice": "-c -n -p",
    "nohup": "",
    "setsid": "",
    "stdbuf": "-i -o -e",
    "sudo": "-u -g -h -p -C -D -R -T",
    "xargs": "-a -d -E -I -L -n -P -s --arg-file --delimiter --max-args --max-procs --replace",
}
_UV_VALUED = (
    "--with --with-requirements --with-editable --extra --group --no-group --only-group "
    "-p --python --package --project --directory --env-file --from --index"
)
_MAX_DEPTH = 5


@dataclass
class Program:
    """One started program. `env` are the assignments in front of it."""

    argv: list[str]
    env: list[str] = field(default_factory=list)


@dataclass
class _Part:
    words: list[str] = field(default_factory=list)
    stdin: list[str] = field(default_factory=list)


class _Line:
    """One line cut into its parts, and into the lines that stand inside `$(…)` and backticks."""

    def __init__(self, line: str) -> None:
        self.line = line
        self.parts = [_Part()]
        self.inner: list[str] = []
        self.end = self._cut(0, nested=False)

    def _arithmetic(self, at: int) -> int | None:
        """The index behind the `$((…))` that starts at `at`: a calculation starts no program.

        None: it may be a `$( (…) … )`, or something in it may start one. The parentheses alone
        tell the two apart, as they do for the shell, so nothing that could hide one is let through.
        """
        depth, at = 0, at + 3
        while at < len(self.line):
            if name := _PLAIN_NAME.match(self.line, at):
                at = name.end()
                continue
            char = self.line[at]
            if char in "'\"\\`{};\n" or self.line.startswith("$(", at):
                return None
            if char == ")" and depth == 0:
                return at + 2 if self.line.startswith("))", at) else None
            depth += (char == "(") - (char == ")")
            at += 1
        return None

    def _substitution(self, at: int) -> int:
        """The index behind the `$(…)`, the `$((…))` or the backticks that start at `at`."""
        if self.line.startswith("$((", at) and (end := self._arithmetic(at)):
            return end
        if self.line[at] == "$":
            inner = _Line.__new__(_Line)
            inner.line, inner.parts, inner.inner = self.line, [_Part()], []
            end = inner._cut(at + 2, nested=True)
            self.inner.append(self.line[at + 2 : end - 1])
            return end
        start = at = at + 1
        while self.line[at : at + 1] != "`":
            if at >= len(self.line):
                raise ValueError("open backtick")
            at += 2 if self.line[at] == "\\" else 1
        self.inner.append(self.line[start:at])
        return at + 1

    def _double_quoted(self, at: int) -> tuple[str, int]:
        """The text from `at` to the closing double quote, and the index behind it."""
        text = ""
        while at < len(self.line):
            char = self.line[at]
            if char == '"':
                return text, at + 1
            if char == "\\":
                behind = self.line[at + 1 : at + 2]
                text += "" if behind == "\n" else behind if behind in '$`"\\' else char + behind
                at += 2
            elif char == "`" or self.line.startswith("$(", at):
                end = self._substitution(at)
                text += self.line[at:end]
                at = end
            else:
                text += char
                at += 1
        raise ValueError("open double quote")

    def _expanded(self, text: str) -> None:
        """Note what the shell starts while it reads `text`, a here-document with a bare end word."""
        body = _Line.__new__(_Line)
        body.line, body.parts, body.inner = text, [_Part()], self.inner
        at = 0
        while at < len(text):
            if text[at] == "`" or text.startswith("$(", at):
                at = body._substitution(at)
            else:
                at += 2 if text[at] == "\\" else 1

    def _heredocs(self, at: int, open_ones: list[tuple[_Part, str, bool, bool]]) -> int:
        """The index behind the here-documents that start at `at`."""
        for part, end_word, tabs, quoted in open_ones:
            rows: list[str] = []
            while True:
                if at >= len(self.line):
                    raise ValueError("open here-document")
                end = self.line.find("\n", at)
                end = len(self.line) if end < 0 else end
                row = self.line[at:end].lstrip("\t") if tabs else self.line[at:end]
                at = end + 1
                if row == end_word:
                    break
                rows.append(row)
            part.stdin.append("\n".join(rows))
            if not quoted:
                self._expanded(part.stdin[-1])
        open_ones.clear()
        return at

    def _cut(self, at: int, *, nested: bool) -> int:
        line, depth = self.line, 0
        text: str | None = None
        operator: str | None = None
        quoted = False  # a part of the word at hand is
        heredocs: list[tuple[_Part, str, bool, bool]] = []

        def end_word() -> None:
            nonlocal text, operator, quoted
            part = self.parts[-1]
            if text is None:
                return
            if operator is None:
                part.words.append(text)
            elif operator == "<<<":
                part.stdin.append(text)
            elif operator.startswith("<<"):
                heredocs.append((part, text, operator == "<<-", quoted))
            text = operator = None
            quoted = False

        while at < len(line):
            char = line[at]
            quoted = quoted or (char in "'\"\\" and not line.startswith("\\\n", at))
            if char in " \t":
                end_word()
                at += 1
            elif char == "\\":
                if line[at + 1 : at + 2] != "\n":
                    text = (text or "") + line[at + 1 : at + 2]
                at += 2
            elif char == "'":
                end = line.index("'", at + 1)
                text = (text or "") + line[at + 1 : end]
                at = end + 1
            elif char == '"':
                piece, at = self._double_quoted(at + 1)
                text = (text or "") + piece
            elif line.startswith(('$"', "$'"), at):
                if line[at + 1] == "'" and "\\" in line[at : line.index("'", at + 2)]:
                    raise ValueError("escapes in $'…'")
                at += 1  # the quote itself is read next
            elif char == "`" or line.startswith("$(", at):
                end = self._substitution(at)
                text = (text or "") + line[at:end]
                at = end
            elif char == "#" and text is None:
                end = line.find("\n", at)
                at = len(line) if end < 0 else end
            elif redirection := _REDIRECTION.match(line, at):
                if char != "&" and text is not None and text.isdigit():
                    text, quoted = None, False  # the `2` of `2>`
                end_word()
                operator = redirection[0]
                at = redirection.end()
            elif char in "&|;()\n":
                end_word()
                operator = None
                self.parts.append(_Part())
                at += 1
                if char == "(":
                    depth += 1
                elif char == ")":
                    if nested and depth == 0:
                        return at
                    depth -= 1
                elif char == "\n":
                    at = self._heredocs(at, heredocs)
            else:
                text = (text or "") + char
                at += 1
        if nested:
            raise ValueError("open $(")
        end_word()
        if heredocs:
            raise ValueError("open here-document")
        return at


def behind_options(args: list[str], at: int, valued: str, stop: str = "") -> int:
    """The index of the first word from `at` on that is no option, or an option of `stop`."""
    takes, ends = valued.split(), stop.split()
    while at < len(args) and args[at].startswith("-") and args[at] != "-":
        if args[at] == "--":
            return at + 1
        if args[at].partition("=")[0] in ends:
            return at
        at += 2 if args[at] in takes else 1
    return at


def _module(args: list[str], at: int) -> list[str] | None:
    """The module and its arguments when `-m` or `--module` stands at `at`."""
    option, equals, value = args[at].partition("=") if at < len(args) else ("", "", "")
    if option not in ("-m", "--module"):
        return None
    return ([value] if equals else []) + args[at + 1 :]


def _unwrapped(words: list[str]) -> Program:
    """The program that really starts, behind keywords, assignments and wrappers."""
    at = 0
    env: list[str] = []
    while at < len(words):
        name = os.path.basename(words[at])
        if _ASSIGNMENT.match(words[at]):
            env.append(words[at])
            at += 1
        elif words[at] in _KEYWORDS.split():
            at += 1
        elif name in _WRAPPERS:
            at = behind_options(words, at + 1, _WRAPPERS[name], stop="-S --split-string")
            if name == "timeout":
                at += 1  # the duration
        elif name in ("uv", "uvx"):
            at = behind_options(words, at + 1, _UV_VALUED)
            if name == "uv":
                if words[at : at + 2] == ["tool", "run"]:
                    at += 1
                elif words[at : at + 1] != ["run"]:
                    return Program(words[at - 1 :], env)
                at = behind_options(words, at + 1, _UV_VALUED, stop="-m --module")
            module = _module(words, at)
            if module is not None:
                return Program(module, env)
        elif re.fullmatch(r"python(3(\.\d+)?)?", name):
            at = behind_options(words, at + 1, "-X -W", stop="-m -c")
            module = _module(words, at)
            return Program(words[at:] if module is None else module, env)
        elif words[at].startswith(("-S", "--split-string")):
            joined = words[at].removeprefix("--split-string=").removeprefix("-S")
            rest = [joined] if joined not in ("", "--split-string") else []
            return Program(["eval", *rest, *words[at + 1 :]], env)
        else:
            return Program(words[at:], env)
    return Program([], env)


def _shell_text(args: list[str]) -> str | None:
    """The command behind the `-c` of a shell; None when there is none."""
    at = 0
    while at < len(args) and args[at].startswith(("-", "+")):
        if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", args[at]):
            return "".join(args[at + 1 : at + 2])
        # `-o pipefail`, `-euo pipefail`: the option's name is the next word.
        at += 2 if re.fullmatch(r"[-+][A-Za-z]*[oO]", args[at]) else 1
    return None


def _lines_in(program: Program, stdin: list[str]) -> list[str]:
    """The shell lines this program runs itself."""
    if not program.argv:
        return []
    name, args = os.path.basename(program.argv[0]), program.argv[1:]
    if name in _SHELLS or name == "lean-ctx":
        text = _shell_text(args)
        return stdin if text is None and name in _SHELLS else [text or ""]
    return [" ".join(args)] if name == "eval" else []


def _words_in(argv: list[str]) -> list[list[str]]:
    """The commands this program gets as separate words: `wt … -- git push`, `find -exec`."""
    if not argv:
        return []
    marks = {"wt": ("--",), "find": ("-exec", "-execdir", "-ok")}.get(os.path.basename(argv[0]), ())
    return [argv[at + 1 :] for at, word in enumerate(argv) if word in marks]


def programs(line: str, depth: int = 0) -> list[Program]:
    """Every program the line starts, those inside `bash -c`, `eval` and `$(…)` included."""
    if depth > _MAX_DEPTH:
        raise ValueError("nested too deep")
    cut = _Line(line)
    found: list[Program] = []
    deeper = list(cut.inner)
    for part in cut.parts:
        queue = [part.words]
        while queue:
            program = _unwrapped(queue.pop())
            found.append(program)
            deeper += _lines_in(program, part.stdin)
            queue += _words_in(program.argv)
    for text in deeper:
        found += programs(text, depth + 1)
    return found
