"""`lean-herdr scan [<from>..<to>]`: keys and private words in commits, before they are pushed.

Every added line of every single commit counts, every commit message and the name of every new
file: what a later commit takes out again would be pushed all the same. A finding names the
commit, the file, the line and the rule, NEVER the text it found: the answer lands in panes and in
the log. A file name that is a finding itself is withheld.

One JSON line on stdout. Exit 0 says "ran to the end, found nothing"; everything else is 1,
so the command works as a hook. `--push` is the form for git's `pre-push`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

from lean_herdr.adapters.bus import canonical_root
from lean_herdr.plan.landcfg import land_settings
from lean_herdr.settings import SettingsError, machine_settings_path, read_settings
from lean_herdr.workers.dispatch import AGENT_ENV, ROLE_ENV

GIT_TIMEOUT_S = 60.0
#: In the line of a file it exempts that line from the key rules, not from the private words.
MARKER = "lean-herdr: scan-ok"
ORIGIN_MAIN = "refs/remotes/origin/main"
HEADS = "refs/heads/"
MESSAGE = "(commit message)"
FILE_NAME = "(file name)"
#: In place of a file name some rule finds.
WITHHELD = "(name withheld)"
#: In place of what a rule finds in the output of a program.
MASK = "(withheld)"

_START = r"(?<![A-Za-z0-9_-])"
#: rule -> what it finds. The formats are the issuers' own prefixes.
KEY_RULES = {
    "private_key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    "anthropic_key": re.compile(_START + r"sk-ant-[A-Za-z0-9_-]{20,}"),
    "openrouter_key": re.compile(_START + r"sk-or-[A-Za-z0-9_-]{20,}"),
    "openai_key": re.compile(_START + r"sk-(?!ant-|or-)(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{20,}"),
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,}"),
    "gitlab_token": re.compile(_START + r"gl[a-z]{2,6}-[A-Za-z0-9_-]{20,}"),
    "aws_key": re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])"),
    "google_key": re.compile(
        r"AIza[A-Za-z0-9_-]{35}|GOCSPX-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{20,}"
    ),
    "slack_token": re.compile(
        r"xox[a-z]-[A-Za-z0-9-]{10,}|xapp-[A-Za-z0-9-]{10,}|hooks\.slack\.com/services/[\w/]{20,}"
    ),
    "jwt": re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    "url_password": re.compile(r"[A-Za-z][A-Za-z0-9+.-]{1,20}://[^\s/:@'\"]*:[^\s/@'\"${<]{3,}@"),
    "assigned_secret": re.compile(
        r"(?i:passw(?:or)?d|passphrase|secret|token|api[_-]?key)[\w-]{0,40}[\"'\]]{0,2}\s{0,4}"
        r"(?::\s{0,4}[\w.\[\]| ]{1,40}=|:=|=>|[:=])\s{0,4}[bruf]?[\"']?"
        r"(?=[A-Za-z0-9+/_.=~-]*\d)(?=[A-Za-z0-9+/_.=~-]*[A-Za-z])[A-Za-z0-9+/_.=~-]{16,}+(?!\()"
    ),
}

#: A whole private key. The rule for it finds the first line alone.
_KEY_BLOCK = re.compile(
    KEY_RULES["private_key"].pattern + r".*?(?:-----END [A-Z0-9 ]*-----|\Z)", re.DOTALL
)

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_HUNK = re.compile(rb"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
#: What git writes in quotes for a control character, a quote or a backslash in a name.
_ESCAPE = re.compile(rb"\\([0-7]{3}|.)", re.DOTALL)
_ESCAPED = dict(zip(b"abtnvfr", b"\a\b\t\n\v\f\r", strict=True))


class ScanError(RuntimeError):
    """The scan cannot run to its end. That counts as a finding, never as "nothing found"."""


@dataclass(frozen=True)
class Finding:
    commit: str
    file: str | None
    line: int | None
    rule: str

    def as_dict(self) -> dict[str, Any]:
        return {"commit": self.commit, "file": self.file, "line": self.line, "rule": self.rule}


@dataclass
class Scan:
    """What one range holds. `exemptions` are the lines the marker took out of a key rule."""

    commits: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    exemptions: list[Finding] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": not self.findings,
            "commits": len(self.commits),
            "findings": [f.as_dict() for f in self.findings],
            "exemptions": [f.as_dict() for f in self.exemptions],
        }


def _run(
    root: Path,
    *args: str,
    codes: tuple[int, ...] = (0,),
    stdin: bytes = b"",
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """One git command. Every exit code outside `codes` is a ScanError.

    It carries git's own words, and those of a hook, masked: every caller may answer with them.
    """
    cmd = ["git", "--no-replace-objects", "-c", "core.quotePath=false", *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=root,
            input=stdin,
            capture_output=True,
            env={**os.environ, **(env or {})},
            timeout=GIT_TIMEOUT_S if timeout is None else timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ScanError(f"git {args[0]}: {type(exc).__name__}") from exc
    if proc.returncode not in codes:
        said = (proc.stdout + proc.stderr if args[0] == "push" else proc.stderr).decode(
            "utf-8", "replace"
        )
        raise ScanError(f"git {args[0]} exited {proc.returncode}: {masked(said.strip())}")
    return proc


def git(
    root: Path,
    *args: str,
    stdin: bytes = b"",
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> bytes:
    """What one git command prints. `plan land` asks and pushes through this one, too."""
    return _run(root, *args, stdin=stdin, env=env, timeout=timeout).stdout


def commit_of(root: Path, name: str) -> str | None:
    """The full sha behind a name; None when there is none."""
    done = _run(
        root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}",
        codes=(0, 1, 128),
    )  # fmt: skip
    return done.stdout.decode("ascii").strip() if done.returncode == 0 else None


def is_ancestor(root: Path, old: str, new: str) -> bool:
    done = _run(root, "merge-base", "--is-ancestor", old, new, codes=(0, 1))
    return done.returncode == 0


def private_rules() -> dict[str, re.Pattern[str]]:
    """`[scan] private` of the machine's file, as rules that do not say the word they stand for."""
    path = machine_settings_path()
    table = read_settings(path).get("scan", {})
    words = table.get("private", []) if isinstance(table, dict) else None
    if words is None or set(table) - {"private"}:
        raise SettingsError(f"{path}: [scan] takes one key, private")
    if not isinstance(words, list) or not all(isinstance(w, str) and w.strip() for w in words):
        raise SettingsError(f"{path}: scan.private is not a list of words")
    return {
        f"private:{number}": re.compile(
            rf"(?<![^\W_]){re.escape(unicodedata.normalize('NFC', word.strip()))}(?![^\W_])",
            re.IGNORECASE,
        )
        for number, word in enumerate(words, 1)
    }


def _hits(text: str, rules: dict[str, re.Pattern[str]]) -> list[str]:
    return [name for name, rule in rules.items() if rule.search(text)]


def _text(raw: bytes) -> str:
    # Without the NULs a UTF-16 file reads like any other.
    return unicodedata.normalize("NFC", raw.replace(b"\0", b"").decode("utf-8", "replace"))


def shown(names: Iterable[str]) -> list[str]:
    """These file names for an answer: one that a rule finds is withheld."""
    every = {**KEY_RULES, **private_rules()}
    return [
        WITHHELD if _hits(unicodedata.normalize("NFC", name), every) else name for name in names
    ]


def masked(text: str) -> str:
    """The output of a program for an answer: `MASK` in the place of whatever a rule finds.

    Its colour codes go first. One ends in a letter, and most rules find nothing right behind one.
    Without a readable list of private words nobody can tell, so nothing of it is shown.
    """
    try:
        rules = [_KEY_BLOCK, *KEY_RULES.values(), *private_rules().values()]
    except SettingsError as exc:
        return f"{MASK}: {exc}"
    text = unicodedata.normalize("NFC", _ANSI.sub("", text))
    for rule in rules:
        text = rule.sub(MASK, text)
    return text


def _name(raw: bytes) -> str:
    """The file a `+++` line names."""

    def character(hit: re.Match[bytes]) -> bytes:
        code = hit[1]
        return bytes([int(code, 8) if len(code) == 3 else _ESCAPED.get(code[0], code[0])])

    # A tab ends a name with a space in it, quotes hold one with an escaped character.
    raw = raw.rstrip(b"\t")
    if raw.startswith(b'"') and raw.endswith(b'"'):
        raw = _ESCAPE.sub(character, raw[1:-1])
    return _text(raw).removeprefix("b/")


def _added(diff: bytes) -> Iterator[tuple[str, int, str]]:
    """(file, line number, text) of every added line of a patch without context.

    The hunk header says how many lines belong to it, so an added line that itself reads
    `++ b/other` is content and never taken for a header.
    """
    file, number, old, new = "", 0, 0, 0
    for row in diff.split(b"\n"):
        if row.startswith(b"\\"):
            continue
        if old and row.startswith(b"-"):
            old -= 1
        elif new and row.startswith(b"+"):
            yield file, number, _text(row[1:])
            number, new = number + 1, new - 1
        elif old or new:
            raise ScanError("a patch that does not add up")
        elif row.startswith(b"+++ "):
            file = _name(row[4:])
        elif hunk := _HUNK.match(row):
            old, new = int(hunk[1] or 1), int(hunk[3] or 1)
            number = int(hunk[2])
    if old or new:
        raise ScanError("a patch that ends early")


def _patch(root: Path, *commits: str) -> list[tuple[str, int, str]]:
    out = git(
        root, "diff-tree", "-r", "-p", "--root", "--no-commit-id", "-U0", "--text", "--no-color",
        "--no-renames", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
        "--src-prefix=a/", "--dst-prefix=b/", *commits,
    )  # fmt: skip
    return list(_added(out))


def added_lines(root: Path, commit: str, parents: Sequence[str]) -> list[tuple[str, int, str]]:
    """What this commit adds. Of a merge: the lines that stand in none of its parents."""
    if len(parents) < 2:
        return _patch(root, *parents, commit)
    rest = [set(_patch(root, parent, commit)) for parent in parents]
    return sorted(set.intersection(*rest))


def new_names(root: Path, commit: str, parents: Sequence[str]) -> list[str]:
    """The files this commit adds or renames. Of a merge: those none of its parents has."""

    def added(*commits: str) -> set[str]:
        out = git(
            root, "diff-tree", "-r", "-z", "--root", "--no-commit-id", "--name-only",
            "--no-renames", "--diff-filter=A", *commits,
        )  # fmt: skip
        return {_text(name) for name in out.split(b"\0") if name}

    if not parents:
        return sorted(added(commit))
    return sorted(set.intersection(*(added(parent, commit) for parent in parents)))


def scan_range(root: Path, tip: str, *known_tips: str) -> Scan:
    """Every commit `tip` has and none of `known_tips` has. An address none of them has is new."""
    rules = private_rules()
    every = {**KEY_RULES, **rules}
    known: set[str] = set()
    if known_tips:
        out = git(root, "log", "--format=%ae%n%ce", *known_tips)
        known = set(out.decode("utf-8", "replace").lower().split("\n"))
    out = git(root, "rev-list", "--reverse", tip, *(f"^{base}" for base in known_tips))
    scan = Scan(commits=out.decode("ascii").split())
    for commit in scan.commits:
        out = git(
            root, "show", "-s", "--no-show-signature", "--encoding=UTF-8",
            "--format=%P%x00%ae%x00%ce%x00%B", commit,
        )  # fmt: skip
        above, author, committer, message = out.split(b"\0", 3)
        parents = above.decode("ascii").split()
        mails = {mail.decode("utf-8", "replace").lower() for mail in (author, committer)}
        scan.findings += [Finding(commit, None, None, "author_email")] * bool(mails - known)
        for number, row in enumerate(message.split(b"\n"), 1):
            for rule in _hits(_text(row), every):
                scan.findings.append(Finding(commit, MESSAGE, number, rule))
        for name in new_names(root, commit, parents):
            scan.findings += [Finding(commit, FILE_NAME, None, rule) for rule in _hits(name, every)]
        for name, number, text in added_lines(root, commit, parents):
            file = WITHHELD if _hits(name, every) else name
            keys = scan.exemptions if MARKER in text else scan.findings
            keys += [Finding(commit, file, number, rule) for rule in _hits(text, KEY_RULES)]
            scan.findings += [Finding(commit, file, number, rule) for rule in _hits(text, rules)]
    return scan


def _named_range(root: Path, text: str | None) -> Scan:
    base_name, dots, tip_name = (text or f"{ORIGIN_MAIN}..HEAD").partition("..")
    if not dots or not base_name or tip_name.startswith("."):
        raise ScanError(f"{text!r} is no range <from>..<to>")
    base, tip = commit_of(root, base_name), commit_of(root, tip_name or "HEAD")
    if base is None or tip is None:
        raise ScanError(f"no commit {base_name if base is None else tip_name}")
    return scan_range(root, tip, base)


def push_scan(root: Path, remote: str | None, lines: str) -> Scan:
    """What git tells a `pre-push` hook: `<local ref> <local sha> <remote ref> <remote sha>`."""
    if remote not in (None, "origin"):
        raise ScanError(f"push refused: only to origin, not to {remote}")
    # The main branch is the human's: `main`, and what the vault calls it.
    agent = os.environ.get(AGENT_ENV) or os.environ.get(ROLE_ENV)
    closed = {"main", land_settings(canonical_root(root).name).main} if agent else set()
    there = git(root, "for-each-ref", "--format=%(objectname)", "refs/remotes/origin/")
    total = Scan()
    for line in lines.splitlines():
        fields = line.split()
        if len(fields) != 4 or not (_SHA.fullmatch(fields[1]) and _SHA.fullmatch(fields[3])):
            raise ScanError("push refused: not the lines git hands a pre-push hook")
        _local_ref, new, target, old = fields
        branch = target.removeprefix(HEADS)
        if branch == target:
            raise ScanError(f"push refused: only branches, not {target}")
        if branch.startswith("plan/"):
            raise ScanError(f"push refused: {branch} is a run's own branch and stays here")
        if branch in closed:
            raise ScanError(f"push refused: no agent pushes {branch}")
        if not new.strip("0"):
            raise ScanError(f"push refused: it deletes {branch}")
        known = set(there.decode("ascii").split())
        if old.strip("0"):
            if commit_of(root, old) is None or not is_ancestor(root, old, new):
                raise ScanError(f"push refused: it overwrites commits of origin/{branch}")
            known.add(old)
        part = scan_range(root, new, *sorted(known))
        total.commits += part.commits
        total.findings += part.findings
        total.exemptions += part.exemptions
    return total


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ScanError(f"usage: {message}")


def main(argv: list[str]) -> int:
    parser = _Parser(prog="lean-herdr scan", description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--push", action="store_true", help="read git's pre-push data on stdin")
    parser.add_argument("names", nargs="*", help="<from>..<to>; with --push: remote and address")
    try:
        args = parser.parse_args(argv)
        if len(args.names) > (2 if args.push else 1):
            raise ScanError("usage: too many arguments")
        first = args.names[0] if args.names else None
        root = Path.cwd()
        found = push_scan(root, first, sys.stdin.read()) if args.push else _named_range(root, first)
        answer = found.as_dict()
    except (ScanError, SettingsError, OSError, ValueError) as exc:
        answer = {"ok": False, "error": f"scan_failed: {exc}"}
    sys.stdout.write(json.dumps(answer, ensure_ascii=False) + "\n")
    return 0 if answer["ok"] else 1
