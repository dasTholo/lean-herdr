"""`lean-herdr guard`: the `PreToolUse` hook that keeps an agent off what is not its own.

    lean-herdr guard [orchestrator]        the tool call as JSON on stdin

It answers a refused command with `permissionDecision: deny` and any other without a decision:
it never allows, so the permissions of the role still decide. It always answers, though: the hook
in the role files refuses a call no guard answered to. What counts is the
program that starts, not a text that mentions it. A line that does not come apart is
refused when it holds one of the refused words.

This stops mistakes and orders smuggled into a text. It is no wall against a program that
sets out to get around it: a script it cannot see into runs.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterator
from typing import Any

from lean_herdr.safety.shellwords import Program, behind_options, programs

ORCHESTRATOR = "orchestrator"
_HOOKS_PATH = "core.hookspath"
_GIT_VALUED = "-C -c --git-dir --work-tree --namespace --config-env --attr-source"
_WT_VALUED = "-C --config --config-set"
_MERGE_VALUED = f"{_WT_VALUED} -b --branch --stage --format"
#: A plain branch name. `^`, `-`, `@` and a path name one, too, but not for whoever reads this.
_BRANCH = re.compile(r"[A-Za-z0-9_][\w./-]*")
#: `git commit`'s options with a value: the next word is text, whatever it looks like.
_COMMIT_VALUED = (
    "--message --file --author --date --fixup --squash --trailer --template --cleanup "
    "--reuse-message --reedit-message --pathspec-from-file"
)

PUSH = (
    "agents do not push. The orchestrator brings a finished plan to its target and to GitHub with "
    "`lean-herdr plan land <slug>`; every other role ends with `lean-herdr report done`."
)
HUMAN = "only the human runs it. Report what needs the approval, then wait."
HOOKS = "the hooks stay on. Run the command without that, and fix what the hook reports."
LANDING = "only the orchestrator merges. End your order with `lean-herdr report done`."
TARGET = (
    "name the branch it merges into: `wt -C <path> merge <target> …`, with the `target` that "
    "`lean-herdr dispatch` answered."
)
MAIN = "work reaches this branch only through `lean-herdr release`, which the human approves."
UNREADABLE = (
    "this line does not come apart, and it holds a refused word. Write it more simply: one "
    "command per call, and a long text in a file or in a quoted here-document."
)

_WORDS = (
    r"push|adopt|merge|--approve|--no-verify|--no-hooks|core\.hookspath|uninstall"
    r"|obsidian\b[^\n]*\binstall"
)
_COMMIT_N = r"|commit\b[^\n]*\s-[a-z]*n"


def _git(args: list[str]) -> str | None:
    at = behind_options(args, 0, _GIT_VALUED)
    if any(_HOOKS_PATH in arg.lower() for arg in args[:at]):
        return HOOKS
    command, rest = args[at : at + 1], args[at + 1 :]
    if command == ["push"]:
        return PUSH
    if command == ["config"]:
        return _git_config(rest)
    return HOOKS if command and _skips_hooks(command[0], rest) else None


def _git_config(args: list[str]) -> str | None:
    """Reading `core.hooksPath` is fine; a value behind it, or an option that writes, is not."""
    named = [at for at, arg in enumerate(args) if arg.lower() == _HOOKS_PATH]
    if not named or args[0] == "get" or any(arg.startswith("--get") for arg in args):
        return None
    writes = args[0] in ("set", "unset") or any(
        arg.startswith(("--unset", "--add", "--replace")) for arg in args
    )
    return HOOKS if writes or args[named[0] + 1 :] else None


def _skips_hooks(command: str, args: list[str]) -> bool:
    at = 0
    while at < len(args) and args[at] != "--":
        arg = args[at]
        at += 1
        if arg.startswith("--"):
            # git takes every prefix of an option that names no other one.
            if arg.startswith("--no-veri") and "--no-verify".startswith(arg):
                return True
            at += arg in _COMMIT_VALUED.split()
        elif arg.startswith("-") and command == "commit":
            for place, letter in enumerate(arg[1:], 2):
                if letter == "n":
                    return True
                if letter in "mFCct":  # the rest of the word is the value, or the next word
                    at += place == len(arg)
                if letter in "mFCctSu":
                    break
    return False


def _wt(args: list[str], role: str) -> str | None:
    # clap reads short options written as one word: `-yC <path>` is `-y -C <path>`.
    args = [re.sub(r"^-[vy]+(?=[Cb]$)", "-", arg) for arg in args]
    own = args[: args.index("--")] if "--" in args else args
    if "--no-hooks" in own or "--no-verify" in own:
        return HOOKS
    at = behind_options(args, 0, _WT_VALUED)
    if args[at : at + 1] == ["merge"]:
        return _wt_merge(args[at + 1 :]) if role == ORCHESTRATOR else LANDING
    if args[at : at + 1] == ["step"]:
        at = behind_options(args, at + 1, _WT_VALUED)
        return PUSH if args[at : at + 1] == ["push"] else None
    return None


def _wt_merge(args: list[str]) -> str | None:
    """The orchestrator's merge of a single order. Without a target `wt` takes the default branch."""
    at, target = 0, ""
    while at < len(args) and not target:
        at = behind_options(args, at, _MERGE_VALUED)
        target = args[at] if at < len(args) else ""
        at += 1
    if not _BRANCH.fullmatch(target):
        return TARGET
    # On the call: only this one command needs the vault, and the guard runs before every other.
    from lean_herdr.adapters.bus import canonical_root
    from lean_herdr.plan.landcfg import land_settings

    try:
        cfg = land_settings(canonical_root().name)
    except Exception as exc:  # noqa: BLE001 -- unknown branches are no permission
        return f"cannot tell the main branch of this repository: {exc}"
    name = target.removeprefix("refs/").removeprefix("heads/")
    return MAIN if name == cfg.main != cfg.work else None


def _plan_command(args: list[str]) -> str:
    """The subcommand of `lean-herdr plan`: argparse takes options and their values before it, too."""
    at = 0
    while at < len(args) and args[at].startswith("-"):
        # Every option takes a value, and argparse takes each by a prefix: no list of names here.
        at += 1 if args[at] == "--" or "=" in args[at] else 2
    return args[at] if at < len(args) else ""


def _lean_herdr(args: list[str], role: str) -> str | None:
    verb = args[0] if args else ""  # the router takes no option before it
    command = _plan_command(args[1:]) if verb == "plan" else ""
    if command == "adopt" or verb == "obsidian":
        return HUMAN
    if verb != "release" and command != "land":
        return None
    names = [arg.partition("=")[0] for arg in args]
    if any(len(name) > 2 and "--approve".startswith(name) for name in names):
        return HUMAN
    return None if role == ORCHESTRATOR else LANDING


def refused(program: Program, role: str) -> str | None:
    """Why this role may not start this program. None: it may, as far as this hook goes."""
    if any(_HOOKS_PATH in value.lower() for value in program.env):
        return HOOKS
    if not program.argv:
        return None
    name, args = os.path.basename(program.argv[0]), program.argv[1:]
    if name == "git":
        return _git(args)
    if name == "wt":
        return _wt(args, role)
    if name in ("lean-herdr", "lean_herdr.cli"):
        return _lean_herdr(args, role)
    # `uvx pre-commit@4.0.1`: uv takes a version behind the name.
    if re.split(r"[^\w.-]", name)[0] in ("pre-commit", "pre_commit"):
        return HOOKS if "uninstall" in args else None
    return None


def refusal(line: str, role: str) -> str | None:
    """Why this line may not run."""
    try:
        return next(filter(None, (refused(program, role) for program in programs(line))), None)
    except ValueError:
        words = _WORDS + _COMMIT_N + ("" if role == ORCHESTRATOR else "|land|release")
        found = re.search(rf"(?<![\w-])(?:{words})(?![\w-])", line, re.IGNORECASE)
        return UNREADABLE if found else None


def _object(value: Any) -> dict[str, Any]:
    """A tool's arguments: an object, or one written as a JSON string."""
    value = json.loads(value) if isinstance(value, str) else value
    if not isinstance(value, dict):
        raise TypeError("no object")
    return value


def lines_of(tool: str, given: dict[str, Any]) -> Iterator[str]:
    """The shell lines of a tool call; none for a tool that starts no shell."""
    tool = tool.rpartition("__")[2]
    if tool == "ctx_call":
        yield from lines_of(str(given.get("name", "")), _object(given.get("arguments") or {}))
    elif tool in ("Bash", "Monitor", "ctx_shell", "shell"):
        yield str(given.get("command") or "")
        for name, value in _object(given.get("env") or {}).items():
            yield f"{name}='{value}'" if "'" not in str(value) else str(value)
    elif tool == "ctx_execute":
        items = given.get("items") or []
        items = json.loads(items) if isinstance(items, str) else items
        for entry in (given, *map(_object, items)):
            if entry.get("language", "shell") in ("shell", "bash", "sh", "zsh"):
                yield str(entry.get("code") or "")


def answer(event: str, role: str) -> str | None:
    """The reason to refuse this event. One that cannot be read is searched as a text."""
    try:
        call = _object(event)
        lines = list(lines_of(str(call["tool_name"]), _object(call["tool_input"])))
    except KeyError, TypeError, ValueError, RecursionError:
        # An open quote in front keeps it from coming apart, so the refused words decide.
        lines = ["'" + event.replace("'", " ")]
    return next(filter(None, (refusal(line, role) for line in lines)), None)


def main(argv: list[str]) -> int:
    reason = answer(sys.stdin.read(), argv[0] if argv else "")
    said = {"hookEventName": "PreToolUse"}
    if reason:
        said |= {
            "permissionDecision": "deny",
            "permissionDecisionReason": f"[lean-herdr guard] Refused: {reason}",
        }
    # The hook knows the guard by how this line begins.
    sys.stdout.write(json.dumps({"hookSpecificOutput": said}) + "\n")
    return 0
