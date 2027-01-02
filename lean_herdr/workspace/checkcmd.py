"""`lean-herdr workspace check` -- will `up` and `dispatch` run here, and what gets worse?

One JSON line, and nothing else happens: no start, no write, no fetch, no
warm-up. `errors` are what makes `up` or `dispatch` fail right now; `warnings`
are what still runs, only worse -- a gate worktrunk skips, commit messages out
of file names, a snapshot shadowed by a venv. Every line names the next step.

Every foreign command here only READS, bounded by CHECK_TIMEOUT_S, and a binary
that is not on the PATH gives no verdict rather than a guessed one. `init`
reports the same machine through the same producer -- `machine_report` is
imported there, never rebuilt (one producer per rule, M3). Granting a
machine-wide permission stays a gesture of the human at the keyboard: nothing
here runs `lean-ctx allow`, `wt config approvals add` or `herdr plugin link`.
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import lean_herdr
from lean_herdr.adapters.bus import BusError, GitUnusable, canonical_root, checkout_root
from lean_herdr.adapters.dialogs import claude_trusts
from lean_herdr.orders.orderlog import lean_ctx_config_dir
from lean_herdr.plan.landcfg import land_settings
from lean_herdr.settings import (
    OPENCODE_CONFIG,
    OPENCODE_V1,
    ORCHESTRATOR_AGENT,
    OVERLAY_PATH,
    SETTINGS_PATH,
    OverlayError,
    SettingsError,
    await_settings,
    claude_settings_path,
    llm_settings_layered,
    load_jsonc,
    model_warnings,
    models_settings,
    orchestrator_problem,
    project_settings,
    providers_settings,
    role_problem,
    role_prompt_path,
    settings_for,
    work_roles,
    workspace_settings,
)
from lean_herdr.workers.dispatch import LOG_COMMANDS, effort_problem
from lean_herdr.workspace.envcheck import (
    guard_warnings,
    llm_warnings,
    sandbox_warning,
    vault_warnings,
)
from lean_herdr.workspace.obsidian import plugin_warnings
from lean_herdr.workspace.templating import (
    LAYOUT,
    LOCK_PATH,
    RETIRED,
    LockError,
    blocked,
    digest,
    file_state,
    read_lock,
    render,
    resolve_values,
    state_warnings,
)
from lean_herdr.workspace.workspace import INIT_HINT

#: The binaries a lean-herdr project leans on, and what each one is for.
BINARIES = (
    ("herdr", "panes, agents and workspaces"),
    ("wt", "one worktree per branch, merge and cleanup"),
    ("lean-ctx", "agent bus, project memory, tool profiles"),
)

#: The tables `up` and `dispatch` read roles out of -- _config_errors adds every role [routing] names.
ROLES = ("default", "orchestrator", "builder", "reviewer")

#: What every worker prompt has to say, or its run breaks without a word: the
#: order is never accepted, or an event is written under another name.
#: tests/test_role_prohibitions.py and tests/test_roles.py pin them for the shipped
#: prompts; this reaches a prompt of the project's own. The sender it trusts is
#: TRUST_RE's: a project may name its own (spec C 5).
WORKER_SENTENCES = (
    "lean-herdr report start",
    "Never pass `--agent`.",
)

#: The sender a worker prompt trusts, read off its whitespace-joined text.
TRUST_RE = re.compile(r"ORCHESTRATOR = (\S+)")

#: The formatter's writing form. `.claude/settings.json` grants every claude worker the
#: reading forms alone (spec C 2); a claude role that implements carries this one itself.
FORMAT_GRANT = "Bash(uv run ruff format:*)"

#: What worktrunk's `commit.generation.command` has to start with. Flags behind
#: it are the operator's.
GENERATOR = ("lean-herdr", "llm", "generate")

#: The opencode lean-herdr is measured against (spec opencode-v2). Older ones get a line.
OPENCODE_MIN = (2, 1, 3)

#: `opencode --version` answers `opencode v2.1.3`.
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")

#: The runtimes a role may run on -- each has an integration of the same name in herdr.
RUNTIMES = ("claude", "opencode")

#: One line of `herdr integration status` (herdr 0.9.5):
#: `<name>[ (<note>)]: <state>[ (<detail>)] (<path>)` -- the detail starts with `v`.
_INTEGRATION = re.compile(
    r"(?P<name>[\w-]+)(?: \([^)]*\))?: (?P<state>current|outdated|not installed)(?: \((?P<detail>v[^)]*)\))?"
)

PLUGIN_ID = "lean.herdr"

#: `herdr plugin list` has no JSON; the plugin's line ends in `[local:<path>]`.
_LOCAL = re.compile(r"\[local:([^\]]+)\]")

#: `lean.herdr` as a whole name, never a piece of a longer plugin id.
_OWN = re.compile(rf"(?<![\w.-]){re.escape(PLUGIN_ID)}(?![\w.-])")

#: A read-only check must not hold up the whole call.
CHECK_TIMEOUT_S = 10.0

#: What an agent's `ctx_shell` has to be allowed to start (spec 0): the tools INSTALL.md
#: grants and the gate's programs. `_check_shell_allowlist` adds the first word of the
#: project's own test and lint commands.
SHELL_REQUIRED = ("herdr", "wt", "lean-herdr", "uv", "ruff", "ty", "pytest", "git")

#: `lean-ctx allow --list` names the file it enforces: `  Config: <path>`.
_CONFIG_LINE = re.compile(r"^\s*Config:\s*(\S.*?)\s*$", re.MULTILINE)

#: The skill stub a plan writer loads, and the one every lmd stub delegates to.
PLAN_SKILLS = (
    ".claude/skills/lmd-writing-plans/SKILL.md",
    ".claude/skills/lmd-rendering-skills/SKILL.md",
)

#: What a worker in a worktree of `plan/<slug>` needs from its target (plan spec, section 4):
#: every file init writes, the template lock, lean-md's lock, the hard-rules overlay
#: the briefs include, the seed the recipes import, and the skill stubs.
COMMITTED_FILES = (
    *sorted(LAYOUT.values()),
    LOCK_PATH.as_posix(),
    ".lean-ctx/lean-md.lock",
    ".lean-ctx/lean-md/hard-rules.ext.lmd.md",
    ".lean-ctx/lean-md/plan-recipes.lmd.md",
    *PLAN_SKILLS,
)


def _run(
    runner: Any, *cmd: str, cwd: Path | None = None, stdin: str | None = None
) -> subprocess.CompletedProcess[str] | None:
    """One read-only foreign command, run to its end. None when it cannot run at all.

    `errors="replace"`: a reply in bytes no codec takes still comes back, and
    the check reading it reports an unreadable answer -- a None here would be
    read as no verdict, i.e. green. ValueError is the belt for a runner that
    decodes strictly anyway.
    """
    if shutil.which(cmd[0]) is None:
        return None
    try:
        return runner(
            list(cmd),
            input=stdin,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=CHECK_TIMEOUT_S,
            cwd=None if cwd is None else str(cwd),
            check=False,
        )
    except OSError, subprocess.SubprocessError, ValueError:
        return None


def _read(runner: Any, *cmd: str, cwd: Path | None = None) -> str | None:
    """stdout AND stderr of `_run`. None when it cannot run at all.

    Both, because `wt` writes its warnings to stderr and a check that
    ignored them would report a green state over a complaint.
    """
    proc = _run(runner, *cmd, cwd=cwd)
    if proc is None:
        return None
    return (proc.stdout or "") + (proc.stderr or "")


def _lean_ctx_config(runner: Any, environ: Mapping[str, str]) -> Path:
    """The file lean-ctx enforces: the `Config:` line of `allow --list`, else its own resolution."""
    hit = _CONFIG_LINE.search(_read(runner, "lean-ctx", "allow", "--list") or "")
    return Path(hit.group(1)) if hit else lean_ctx_config_dir(environ) / "config.toml"


def _gate_programs(root: Path | None) -> tuple[str, ...]:
    """SHELL_REQUIRED, then the first word of this project's test and lint commands."""
    words: list[str] = []
    if root is not None:
        try:
            values = resolve_values(read_lock(root)["values"])
        except LockError:
            values = {}
        words = [value.split()[0] for value in values.values() if value.split()]
    return tuple(dict.fromkeys((*SHELL_REQUIRED, *words)))


def _check_shell_allowlist(
    root: Path | None, runner: Any, environ: Mapping[str, str]
) -> str | None:
    """A line when lean-ctx's shell allowlist lacks a program a worker's gate starts.

    Read out of the config itself: `lean-ctx allow --list` reduces the base list to a
    count. `shell_allowlist` plus `shell_allowlist_extra` is what an agent's `ctx_shell`
    may start, by first word. An empty `shell_allowlist` switches the gating off, so
    nothing is missing. Without the key -- or without a readable file -- the check
    says it cannot tell, never that a program is missing.
    """
    path = _lean_ctx_config(runner, environ)
    try:
        data: Any = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return f"{path} cannot be read: {exc} -- the shell allowlist is not checkable"
    base = data.get("shell_allowlist") if isinstance(data, dict) else None
    if not isinstance(base, list):
        return (
            f"{path} has no shell_allowlist -- not checkable whether an agent's "
            f"ctx_shell may start {', '.join(_gate_programs(root))}"
        )
    if not base:
        return None
    extra = data.get("shell_allowlist_extra")
    permitted = {str(name) for name in (*base, *(extra if isinstance(extra, list) else []))}
    missing = [name for name in _gate_programs(root) if name not in permitted]
    if not missing:
        return None
    grants = "; ".join(f"lean-ctx allow {name}" for name in missing)
    return (
        f"the shell allowlist in {path} lacks {', '.join(missing)} -- "
        f"an agent's ctx_shell cannot start them: {grants}"
    )


def _check_approvals(root: Path, runner: Any) -> str | None:
    """`wt config approvals list`. A line for anything but `approved`.

    An unreadable reply is reported as an unknown state, never as a green
    one: this check exists because `wt` skips unapproved hooks silently.
    """
    approvals = _read(runner, "wt", "config", "approvals", "list", "--format", "json", cwd=root)
    if approvals is None:
        return None
    # `_read` concatenates stdout AND stderr, so the reply may carry a
    # warning line ahead of the JSON -- parse from the first brace rather
    # than from the first byte.
    start = approvals.find("{")
    try:
        state = json.loads(approvals[start:])["state"] if start >= 0 else None
    except json.JSONDecodeError, KeyError, TypeError:
        state = None
    if state == "approved":
        return None
    return (
        f"worktrunk project hooks are not approved (state: {state!r}) -- "
        "wt skips them SILENTLY and reports success, so the pre-merge "
        "test gate would not run: wt config approvals add"
    )


def _check_plugins(runner: Any) -> str | None:
    """`herdr plugin list`. A line when the listing carries a warning."""
    plugins = _read(runner, "herdr", "plugin", "list")
    if plugins is None or "warning:" not in plugins:
        return None
    return (
        "herdr plugin list carries a `warning:` line -- "
        "Herdr does not reject an unknown plugin event, it only warns"
    )


def _check_overlay_ignored(root: Path, runner: Any) -> str | None:
    """`[models].auto` is on and git does not ignore the overlay.

    `git check-ignore` is asked rather than `.gitignore` read, because the
    answer is git's and not ours: a rule can sit in a parent directory, in
    `.git/info/exclude` or in a global excludes file, and a text search
    would raise a false alarm on every one of them.

    Neither `init` nor `check` appends the line itself. A `.gitignore` belongs
    to the project, and lean-herdr writes only its own files -- the operator
    gets the exact line and decides.
    """
    proc = _run(runner, "git", "check-ignore", "-v", str(OVERLAY_PATH), cwd=root)
    if proc is None or proc.returncode != 1:
        # None: no git at all. 0: git named the rule that covers it. 1 is the
        # one "not ignored" -- with a warning on stderr as well, at times, so
        # the output decides nothing. Anything else (128, `fatal:`) is no verdict.
        return None
    return (
        f"[models].auto is on and git does not ignore {OVERLAY_PATH} -- "
        "it is machine-local and must not be shared. Add to .gitignore: "
        f"{OVERLAY_PATH}"
    )


#: The ignore line the temp files of the whole-file writers under
#: `.lean-ctx/lean-herdr/` need. Their names change on every run, so no
#: line naming one of them could ever cover the next.
TEMP_IGNORE = ".lean-ctx/lean-herdr/.tmp-*"

#: One name each writer could draw -- the overlay's and the lock's. `git
#: check-ignore` matches patterns and needs no file on disk, so a probe stands
#: for every name `mkstemp` picks, and a rule narrower than TEMP_IGNORE that
#: covers one writer's names shows up on the other writer's probe.
TEMP_PROBE = OVERLAY_PATH.parent / ".tmp-models.auto.toml.probe"
LOCK_TEMP_PROBE = LOCK_PATH.parent / ".tmp-templates.lock.json.probe"


def _check_temp_ignored(root: Path, runner: Any) -> str | None:
    """git does not ignore the writers' temp files. Asked always, never behind `auto`.

    One call per probe, never one shared with `_check_overlay_ignored` or with
    each other: a single `check-ignore` over several paths succeeds as soon as
    ONE of them is covered -- and a rule for one path would then pass for all.
    """
    for probe in (TEMP_PROBE, LOCK_TEMP_PROBE):
        proc = _run(runner, "git", "check-ignore", "-v", str(probe), cwd=root)
        if proc is not None and proc.returncode == 1:
            return (
                f"git does not ignore {TEMP_IGNORE} (probed with {probe}) -- a writer killed "
                "mid-run leaves a temp file there that would show up in git status. Add to "
                f".gitignore: {TEMP_IGNORE}"
            )
    return None


#: The ignore rule a Python project needs before a worker's test run leaves bytecode in its
#: worktree. `git check-ignore` matches patterns, so the probe needs no directory on disk (M4).
PYCACHE_IGNORE = "__pycache__/"
PYCACHE_PROBE = "__pycache__/lean-herdr.probe"


def _check_pycache_ignored(root: Path, runner: Any) -> str | None:
    """A Python project whose git does not ignore `__pycache__/`.

    Every test run in a worker's worktree leaves bytecode behind, and both
    `wt merge --no-commit` and `wt remove` stop at an untracked file. Asked
    only where `pyproject.toml` marks the root as a Python project, and judged
    by the exit code like `_check_temp_ignored`. The rule stays the operator's
    to add: `init` writes none.
    """
    if not (root / "pyproject.toml").is_file():
        return None
    proc = _run(runner, "git", "check-ignore", "-v", PYCACHE_PROBE, cwd=root)
    if proc is None or proc.returncode != 1:
        return None
    return (
        f"git does not ignore {PYCACHE_IGNORE} (probed with {PYCACHE_PROBE}) -- every test run "
        "leaves bytecode there, and untracked files stop `wt merge --no-commit` and `wt remove`. "
        f"Add to .gitignore: {PYCACHE_IGNORE}"
    )


def _dig(data: Any, *keys: str) -> Any:
    """`data[k1][k2]...`, or None as soon as a level is not a dict."""
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _check_generator(root: Path | None, runner: Any) -> str | None:
    """worktrunk's effective `commit.generation.command`, user config before system.

    A command under `projects."<project.identifier>"` of the user config counts
    first; a key with `*` is not evaluated.

    `wt config show --format json` names both levels with `path`, `exists` and
    `config`. `_read` appends stderr, and wt writes its warnings there -- after
    the JSON -- so the object is decoded from the first brace and whatever
    follows it is ignored.
    """
    reply = _read(runner, "wt", "config", "show", "--format", "json", cwd=root)
    if reply is None:
        return None
    start = reply.find("{")
    try:
        shown = json.JSONDecoder().raw_decode(reply[start:])[0] if start >= 0 else None
    except json.JSONDecodeError:
        shown = None
    if not isinstance(shown, dict):
        return (
            "wt config show --format json gave no readable answer -- whether commits "
            "get their message from `lean-herdr llm generate` is unknown"
        )
    identifier = _dig(shown, "project", "identifier")
    scoped = (
        _dig(shown, "user", "config", "projects", identifier, "commit", "generation", "command")
        if isinstance(identifier, str) and identifier
        else None
    )
    candidates = [
        scoped,
        *(
            _dig(shown, level, "config", "commit", "generation", "command")
            for level in ("user", "system")
        ),
    ]
    command = next((found for found in candidates if isinstance(found, str) and found), "")
    if not command:
        project = identifier if isinstance(identifier, str) and identifier else "<identifier>"
        return (
            "worktrunk has no commit.generation.command -- commits fall back to file "
            "names. Add to ~/.config/worktrunk/config.toml: [commit.generation] "
            'command = "lean-herdr llm generate", or for this repository alone under '
            f'[projects."{project}".commit.generation]'
        )
    try:
        words = shlex.split(command)
    except ValueError:
        words = []
    if tuple(words[: len(GENERATOR)]) == GENERATOR:
        return None
    return (
        f"commit.generation.command is {command!r}, not `lean-herdr llm generate` -- "
        "the installed snapshot does not write the commit messages"
    )


def _check_opencode_version(runner: Any) -> str | None:
    """`opencode --version` below OPENCODE_MIN. No opencode, or no version in its answer: no line."""
    found = _VERSION.search(_read(runner, "opencode", "--version") or "")
    if found is None or tuple(int(part) for part in found.groups()) >= OPENCODE_MIN:
        return None
    return (
        f"opencode {found.group(0)} is older than 2.1.3, the version lean-herdr is measured against"
    )


def _check_integrations(runner: Any, data: dict[str, Any]) -> list[str]:
    """herdr's integration per runtime: outdated always named, missing where a role runs on it.

    `data` is config.toml already read and valid, `{}` otherwise. No herdr: no line.
    """
    states: dict[str, tuple[str, str]] = {}
    for line in (_read(runner, "herdr", "integration", "status") or "").splitlines():
        hit = _INTEGRATION.match(line.strip())
        if hit:
            states[hit["name"]] = (hit["state"], hit["detail"] or "")
    used = {settings_for(role, data).kind for role in (*ROLES, *work_roles(data).values())}
    lines: list[str] = []
    for name in RUNTIMES:
        state, detail = states.get(name, ("", ""))
        if state == "outdated":
            lines.append(
                f"herdr's {name} integration is outdated ({detail}) -- run: herdr integration install {name}"
            )
        elif state == "not installed" and name in used:
            lines.append(
                f"herdr's {name} integration is not installed -- run: herdr integration install {name}"
            )
    return lines


def _check_opencode_format(root: Path) -> str | None:
    """The project's opencode.jsonc still in opencode 1's shape. Absent or broken: other lines say so."""
    config = load_jsonc(root / OPENCODE_CONFIG)
    if (
        config.found
        and not config.error
        and isinstance(config.data, dict)
        and "agent" in config.data
    ):
        return OPENCODE_V1
    return None


def _direct_url() -> str | None:
    """`direct_url.json` of the installed distribution, or None."""
    try:
        return importlib.metadata.distribution("lean-herdr").read_text("direct_url.json")
    except importlib.metadata.PackageNotFoundError:
        return None


def install_report(
    *,
    prefix: Path | None = None,
    package: Path | None = None,
    which: Callable[[str], str | None] = shutil.which,
    direct_url: Callable[[], str | None] = _direct_url,
    environ: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Where this `lean-herdr` runs from, what shadows it, and whether its `pylsp` can start its `ty`. Pure reads.

    Every seam defaults to the running process; the tests hand in a prepared
    prefix. `resolve()` on both sides is not optional: `~/.local/bin/lean-herdr`
    is a symlink into the tool venv (measured), and without it every correct
    install would warn. `uv-receipt.toml` is a uv detail -- should it change,
    this says "no tool venv" wrongly, and only ever as a warning.
    """
    base = Path(sys.prefix if prefix is None else prefix).resolve()
    here = Path(lean_herdr.__file__ if package is None else package).resolve().parent
    env = os.environ if environ is None else environ
    found = which("lean-herdr")
    binary = Path(found).resolve() if found else None
    try:
        record = json.loads(direct_url() or "{}")
    except json.JSONDecodeError:
        record = {}
    tool = (base / "uv-receipt.toml").is_file()
    editable = bool(_dig(record, "dir_info", "editable"))
    install: dict[str, Any] = {
        "tool": tool,
        "editable": editable,
        "package": str(here),
        "binary": None if binary is None else str(binary),
        "plugin": None,
    }
    lines: list[str] = []
    if not tool:
        lines.append(
            f"{base} is no uv tool venv (no uv-receipt.toml) -- this lean-herdr is not "
            "the installed snapshot; see INSTALL.md, Updating"
        )
    if editable:
        lines.append(
            "lean-herdr is installed editable -- every project runs whatever branch the "
            "checkout has; reinstall the snapshot, see INSTALL.md, Updating"
        )
    if not here.is_relative_to(base):
        shadow = env.get("PYTHONPATH")
        cause = (
            f"PYTHONPATH={shadow} shadows the snapshot"
            if shadow
            else "a checkout or a venv on sys.path shadows the snapshot"
        )
        lines.append(f"lean_herdr is imported from {here}, outside {base} -- {cause}")
    if binary is None:
        lines.append("lean-herdr is not on PATH -- agents, hooks and worktrunk cannot run it")
    elif not binary.is_relative_to(base):
        lines.append(
            f"`lean-herdr` on PATH resolves to {binary}, outside {base} -- an activated "
            "venv comes first on PATH and shadows the snapshot"
        )
    if tool:
        # `pylsp` comes with this install and starts the `ty` beside it; `which` is asked for
        # it as for `lean-herdr`. In a development venv the line above already said enough.
        found_lsp = which("pylsp")
        lsp = Path(found_lsp).resolve() if found_lsp else None
        if lsp is None:
            lines.append(
                "pylsp is not on PATH -- lean-ctx has no Python language server; "
                "reinstall lean-herdr, see INSTALL.md"
            )
        elif not lsp.is_relative_to(base):
            lines.append(
                f"`pylsp` on PATH resolves to {lsp}, outside {base} -- "
                "another language server shadows lean-herdr's ty"
            )
        if not (base / "bin" / "ty").is_file():
            lines.append(
                f"ty is missing from {base / 'bin'} -- pylsp cannot start; reinstall lean-herdr"
            )
    return install, lines


def _linked_plugin(runner: Any, expected: Path) -> tuple[str | None, str | None]:
    """(the path Herdr links `lean.herdr` to, a warning). (None, None): no herdr.

    Only a `[local:...]` behind `lean.herdr` on the same line counts -- another
    plugin's path is not this one's -- and both sides are compared resolved:
    the same folder reached through a symlink is the same manifest.
    """
    listing = _read(runner, "herdr", "plugin", "list", "--plugin", PLUGIN_ID)
    if listing is None:
        return None, None
    linked = None
    for line in listing.splitlines():
        hit = _LOCAL.search(line)
        if hit and _OWN.search(line, 0, hit.start()):
            linked = hit.group(1)
            break
    if linked is not None and Path(linked).resolve() == expected.resolve():
        return linked, None
    return linked, (
        f"herdr links {PLUGIN_ID} to {linked or 'no local path'}, not to this snapshot's "
        f"manifest -- herdr plugin unlink {PLUGIN_ID}, then: herdr plugin link {expected}"
    )


def _check_temp_leftovers(root: Path) -> str | None:
    """Temp files a killed `models` or `init` run left in `.lean-ctx/lean-herdr/`.

    Not behind a symlink: no writer here ever leaves a file in a linked folder.
    """
    if blocked(root, OVERLAY_PATH.parent):
        return None
    folder = root / OVERLAY_PATH.parent
    left = sorted(path.name for path in folder.glob(".tmp-*"))
    if not left:
        return None
    return (
        f"{folder} holds temp files a killed writer left behind: {', '.join(left)} -- "
        "delete them once no `models` or `init` run is active"
    )


def machine_report(
    root: Path | None,
    *,
    data: dict[str, Any],
    overlay_auto: bool,
    runner: Any = subprocess.run,
) -> tuple[dict[str, Any], list[str]]:
    """The install facts and every machine warning -- the producer `init` and `check` share.

    `root=None` is a directory that is no repository: the checks that ask about
    a project -- approvals, ignore rules, leftovers -- have nothing to ask.
    `data` is config.toml already read and valid, `{}` otherwise.
    """
    found = [
        f"{binary} is not on PATH -- needed for {why}"
        for binary, why in BINARIES
        if shutil.which(binary) is None
    ]
    install, install_lines = install_report()
    found.extend(install_lines)
    install["plugin"], plugin_line = _linked_plugin(runner, Path(install["package"]) / "plugin")
    checks = [
        _check_shell_allowlist(root, runner, os.environ),
        _check_plugins(runner),
        plugin_line,
        _check_generator(root, runner),
        _check_opencode_version(runner),
    ]
    if root is not None:
        checks += [
            _check_approvals(root, runner),
            # Guarded by the config: without `[models].auto` no overlay is written.
            _check_overlay_ignored(root, runner) if overlay_auto else None,
            # NOT guarded: the template lock is written in every project.
            _check_temp_ignored(root, runner),
            # Only a Python project asks, and `init` still writes no rule (E5).
            _check_pycache_ignored(root, runner),
            _check_temp_leftovers(root),
            _check_opencode_format(root),
        ]
    found.extend(line for line in checks if line is not None)
    found.extend(_check_integrations(runner, data))
    found.extend(model_warnings(data))
    return install, found


def _config_errors(root: Path) -> tuple[list[str], dict[str, Any], bool]:
    """What stops `up` or `dispatch` here right now, plus the config the warnings read."""
    errors: list[str] = []
    data: dict[str, Any] = {}
    auto = False
    path = root / SETTINGS_PATH
    if not path.is_file():
        errors.append(f"not_initialised: {SETTINGS_PATH} is missing -- {INIT_HINT}")
    else:
        try:
            data = project_settings(root)
            land_settings(root.name)
            for role in dict.fromkeys((*ROLES, *work_roles(data).values())):
                cfg = settings_for(role, data)
                # Without a kind nothing is known yet: `--kind` names it on the call.
                problem = effort_problem(cfg.kind, cfg.effort, role, data) if cfg.kind else None
                if problem:
                    errors.append(problem)
            workspace_settings(data)
            await_settings(data)
            auto = models_settings(data).auto
            providers_settings(data)
            # Last: every table of config.toml is read by now, so an OverlayError
            # never hides one of them.
            llm_settings_layered(root, data)
        except OverlayError as exc:
            # config.toml itself is fine; `dispatch --await` refuses the overlay.
            errors.append(f"config_error: {exc}")
        except SettingsError as exc:
            errors.append(f"config_error: {exc}")
            data, auto = {}, False
    orchestrator = settings_for("orchestrator", data).kind
    problem = orchestrator_problem(root, orchestrator)
    if problem:
        errors.append(f"no_agent_config: {problem} -- {INIT_HINT}")
    return errors, data, auto


def _misrouted_role(work: str, role: str) -> str | None:
    """A line when `role` cannot become a worker at all -- `dispatch --work {work}` is refused
    for a log command, or for the orchestrator's own agent name.

    Both are legal `[routing]` lines: `_check_routing` only holds a role to `ROLE_RE`, and
    neither name is reserved there. `dispatch.main` refuses both outright now (`LOG_COMMANDS`
    take the positional slot INSTEAD of a role; `ORCHESTRATOR_AGENT` is the one agent every
    worker prompt trusts as the sender, and `dispatch()` reuses ANY running agent under the
    name it is given -- dispatch.py, `existing` -- so a build under it would send `/clear`
    to the orchestrator, not start a worker). This warning only gets there first, before an
    order is ever written for a work `--work` cannot dispatch anyway.
    """
    if role in LOG_COMMANDS:
        return f"routing.{work}: {role!r} is a log command, not a role -- `dispatch --work {work}` fails"
    if role == ORCHESTRATOR_AGENT:
        return (
            f"routing.{work}: role {role!r} is the orchestrator's own agent name -- "
            f"`dispatch --work {work}` would /clear the running orchestrator, not build a worker"
        )
    return None


def _lint_command(root: Path) -> str:
    """The lint command `init` rendered into this project -- the default without a readable lock."""
    try:
        return resolve_values(read_lock(root)["values"])["lint"]
    except LockError:
        return resolve_values({})["lint"]


def _gate_grant_warning(root: Path, role: str) -> str | None:
    """A line when a claude role behind `implement*` cannot run its own gate -- None otherwise.

    The writing forms of the lint command and the formatter stand in `claude/builder.json`
    alone (spec C 2). A role file copied from an older `builder.json` lacks them, and its gate
    runs into Claude Code's permission prompt with nobody at it (spec C 10). A missing or
    unreadable file is `role_problem`'s line, not this one.
    """
    grants = (f"Bash({_lint_command(root)}:*)", FORMAT_GRANT)
    try:
        data = json.loads(claude_settings_path(root, role).read_text(encoding="utf-8"))
    except OSError, ValueError, RecursionError:  # RecursionError: nested past the decoder
        return None
    permissions = data.get("permissions") if isinstance(data, dict) else None
    allowed = permissions.get("allow") if isinstance(permissions, dict) else None
    if isinstance(allowed, list) and all(grant in allowed for grant in grants):
        return None
    return (
        f"claude/{role}.json lacks {grants[0]} and {grants[1]} -- "
        "its gate stops at a permission prompt"
    )


def _role_warnings(root: Path, data: dict[str, Any]) -> list[str]:
    """What `dispatch --work <work>` would refuse, or run blind, for every work with a role.

    Warnings, never errors: `up` runs without any of it, and a work nobody
    dispatches costs nothing. `data` is config.toml already read and valid, `{}`
    otherwise -- the built-in works are checked either way. The artefact check is
    `role_problem`, the one `dispatch` refuses with (one producer per rule, M3).
    """
    lines: list[str] = []
    for work, role in sorted(work_roles(data).items()):
        misrouted = _misrouted_role(work, role)
        if misrouted:
            lines.append(misrouted)
            continue
        prompt = role_prompt_path(root, role)
        role_settings = settings_for(role, data)
        kind = role_settings.kind
        if not prompt.is_file():
            problem = role_problem(root, role, kind or "", prompt)
            lines.append(f"{problem} -- `dispatch --work {work}` fails")
            continue
        if not kind:
            # The normal case after `init`: workers have no built-in kind.
            lines.append(f"[roles.{role}].kind unset: `dispatch --work {work}` needs --kind")
        else:
            problem = role_problem(root, role, kind, prompt)
            if problem:
                lines.append(f"{problem} -- `dispatch --work {work}` fails")
        if role == "orchestrator":
            continue
        if not role_settings.model:
            # `dispatch` builds no worker without one (`usage_error: build mode needs
            # --model`); `[default].model` counts, settings_for lays it under the role.
            lines.append(f"[roles.{role}].model unset: `dispatch --work {work}` needs --model")
        if kind == "claude" and work.startswith("implement"):
            gate = _gate_grant_warning(root, role)
            if gate:
                lines.append(gate)
        try:
            text = " ".join(prompt.read_text(encoding="utf-8").split())
        except (OSError, UnicodeDecodeError) as exc:
            lines.append(f"{prompt} cannot be read: {exc}")
            continue
        missing = [sentence for sentence in WORKER_SENTENCES if sentence not in text]
        if missing:
            lines.append(
                f"{prompt} lacks {missing} -- a worker without them cannot take or answer an order"
            )
        trusted = TRUST_RE.search(text)
        if trusted is None:
            lines.append(
                f"{prompt} lacks ORCHESTRATOR = <name> -- a worker without it trusts no sender"
            )
        elif trusted.group(1) != ORCHESTRATOR_AGENT:
            name = trusted.group(1)
            lines.append(
                f"{role} trusts {name}, not {ORCHESTRATOR_AGENT}: every order to it needs --from {name}"
            )
    return lines


def _claude_trust_warnings(root: Path, data: dict[str, Any]) -> list[str]:
    """A role on claude in a repository whose root claude does not trust.

    A worktree inherits the root's trust (measured 2026-09-15), so without it
    every claude worker stops at the folder-trust dialog and `dispatch` answers
    `agent_blocked`; a claude orchestrator meets the same dialog in the root, and
    `workspace up` answers `agent_blocked`. The line names the worker case when a
    worker role runs on claude, the orchestrator case only when none does. Reads
    only; granting it is `init --trust-claude`. No state file, or one nobody can
    read: no verdict.
    """
    workers = set(work_roles(data).values()) - {"orchestrator"}
    if any(settings_for(role, data).kind == "claude" for role in workers):
        consequence = (
            "a claude worker stops at the folder-trust dialog in every worktree of this "
            "repository, and dispatch answers agent_blocked"
        )
    elif settings_for("orchestrator", data).kind == "claude":
        consequence = (
            "the claude orchestrator stops at the folder-trust dialog when workspace up "
            "starts it, and up answers agent_blocked"
        )
    else:
        return []
    if claude_trusts(root) is not False:
        return []
    return [
        (
            f"claude does not trust {root} -- {consequence}. "
            "Run: lean-herdr workspace init --trust-claude"
        )
    ]


def _layout_key_warnings(data: dict[str, Any]) -> list[str]:
    """`direction` and `ratio` wherever config.toml sets them: still valid, no longer read (A10).

    `dispatch` places every pane by the run's layout and `workspace up` builds it; a key
    that silently does nothing is what `check` exists to name.
    """
    roles = data.get("roles") or {}
    blocks = [("default", data.get("default"))]
    blocks += [(f"roles.{role}", block) for role, block in sorted(roles.items())]
    return [
        f"[{where}].{key} has no effect any more -- the run's layout places every pane "
        "(README: One workspace per run)"
        for where, block in blocks
        if isinstance(block, dict)
        for key in ("direction", "ratio")
        if key in block
    ]


def _retired_line(root: Path, relative: str, locked: str | None) -> str | None:
    """A retired template still on disk: `init --update` removes it, or the operator does."""
    target = root / relative
    if not (target.is_symlink() or target.exists()):
        return None
    try:
        untouched = not blocked(root, relative) and digest(target.read_bytes()) == locked
    except OSError:
        untouched = False
    if untouched:
        return f"{relative} is retired: lean-herdr workspace init --update removes it"
    return f"{relative} is retired and was edited or is unknown -- delete it by hand"


def _template_report(root: Path) -> tuple[dict[str, str], list[str]]:
    """Every template's state, and the lines it earns. A broken lock guesses nothing.

    Nor is a lock behind a symlink read -- `init` never writes it there -- and
    every state is then judged as if there were no lock.
    """
    lock: dict[str, dict[str, str]] = {"values": {}, "files": {}}
    lock_state: dict[str, str] = {}
    if blocked(root, LOCK_PATH):
        lock_state = {str(LOCK_PATH): "blocked"}
    else:
        try:
            lock = read_lock(root)
        except LockError as exc:
            return {}, [f"lock_malformed: {exc} -- fix or delete it; no template state is guessed"]
    values = resolve_values(lock["values"])
    templates: dict[str, str] = {}
    unreadable: list[str] = []
    for name, relative in LAYOUT.items():
        try:
            templates[relative] = file_state(
                root, relative, rendered=render(name, values), locked=lock["files"].get(relative)
            )
        except OSError as exc:
            unreadable.append(f"{relative} cannot be read: {exc}")
    retired = [
        _retired_line(root, relative, lock["files"].get(relative)) for relative in sorted(RETIRED)
    ]
    lines = state_warnings({**templates, **lock_state}) + unreadable
    return templates, lines + [line for line in retired if line is not None]


def _check_outline(runner: Any) -> str | None:
    """lean-md >= 0.2.4 answers an empty document with a JSON object that carries `phases`."""
    if shutil.which("lean-md") is None:
        return "lean-md is not on PATH -- plans need lean-md >= 0.2.4, see INSTALL.md"
    proc = _run(runner, "lean-md", "outline", "-", "--json", stdin="")
    if proc is None:
        return None
    try:
        data = json.loads(proc.stdout or "")
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict) and isinstance(data.get("phases"), list):
        return None
    return "lean-md on PATH knows no outline --json (needs >= 0.2.4) -- lean-herdr plan cannot read a plan"


def _check_gateway(environ: Mapping[str, str]) -> str | None:
    """The lean-ctx gateway entry `lean-md`, and the skills directory it hands the server.

    Found where lean-ctx finds it (lean_ctx_config_dir): XDG_CONFIG_HOME and a legacy install count.
    """
    path = lean_ctx_config_dir(environ) / "config.toml"
    try:
        data: Any = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return f"{path} cannot be read: {exc} -- no verdict on the lean-md gateway entry"
    gateway = data.get("gateway") if isinstance(data, dict) else None
    servers = gateway.get("servers") if isinstance(gateway, dict) else None
    entries = servers if isinstance(servers, list) else []
    entry = next((s for s in entries if isinstance(s, dict) and s.get("name") == "lean-md"), None)
    if entry is None:
        return (
            f"{path} has no gateway entry lean-md -- agents cannot render a skill (ctx_md_render)"
        )
    env = entry.get("env")
    skills = env.get("LEAN_MD_SKILLS_DIR") if isinstance(env, dict) else None
    if not isinstance(skills, str) or not Path(skills).is_dir():
        return (
            f"LEAN_MD_SKILLS_DIR of the lean-md gateway entry in {path} is no directory: {skills!r}"
        )
    return None


def _check_committed(root: Path, runner: Any) -> str | None:
    """Files init and lean-md wrote that git does not track: a plan branch off its target lacks them."""
    present = [path for path in COMMITTED_FILES if (root / path).is_file()]
    if not present:
        return None
    proc = _run(runner, "git", "ls-files", "--", *present, cwd=root)
    if proc is None or proc.returncode != 0:
        return None
    tracked = set(proc.stdout.splitlines())
    missing = [path for path in present if path not in tracked]
    if not missing:
        return None
    return (
        f"not committed: {', '.join(missing)} -- a worker's worktree of plan/<slug> "
        "branches off its target and lacks them; commit them there"
    )


def lean_md_warnings(
    root: Path, *, runner: Any = subprocess.run, environ: Mapping[str, str] | None = None
) -> list[str]:
    """What a plan run needs on this machine and in this repository (plan spec, section 8).

    Warnings only: a single task runs without any of it; `lean-herdr plan` and a worker's
    brief do not.
    """
    env = os.environ if environ is None else environ
    skill = (
        None
        if (root / PLAN_SKILLS[0]).is_file()
        else ".claude/skills/lmd-writing-plans is missing -- lean-herdr workspace init --update installs it"
    )
    checks = [
        _check_outline(runner),
        _check_gateway(env),
        skill,
        _check_committed(root, runner),
    ]
    return [line for line in checks if line is not None]


def _unrooted(error: str, runner: Any) -> dict[str, Any]:
    """The answer without a root: one error, and only what needs no project is asked."""
    install, warnings = machine_report(None, data={}, overlay_auto=False, runner=runner)
    return {
        "ok": False,
        "errors": [error],
        "warnings": warnings,
        "install": install,
        "templates": {},
    }


def workspace_check(*, root: Path | None = None, runner: Any = subprocess.run) -> dict[str, Any]:
    """Will `up` and `dispatch` run here, and where does it get quietly worse?

    Never raises; starts, writes and fetches nothing. `ok` is the absence of
    `errors`. Outside a repository the answer carries no `root`, and nothing
    that needs one is asked.

    `up` and `dispatch` read the main checkout, so that is what is checked. The templates are those
    of the checkout the call comes from, the one `init` writes to: `checkout` names a linked worktree.
    """
    try:
        base = root if root is not None else canonical_root()
        own = root if root is not None else checkout_root()
    except GitUnusable as exc:
        # BEFORE BusError, whose subclass it is: a git that is missing or hung
        # is not a directory outside a repository, and needs another repair.
        return _unrooted(f"{exc} -- check that git is installed and on PATH", runner)
    except BusError as exc:
        return _unrooted(f"{exc} -- run this inside a git repository", runner)
    # On the call (spec 1.3). It reads the store's file header and the key, nothing more.
    from lean_herdr.providers.hooks import check as providers_check

    errors, data, auto = _config_errors(base)
    install, warnings = machine_report(base, data=data, overlay_auto=auto, runner=runner)
    templates, template_lines = _template_report(own)
    sandbox = sandbox_warning(base)
    roles = ("orchestrator", *work_roles(data).values())
    kinds = {role: settings_for(role, data).kind for role in roles}
    return {
        "ok": not errors,
        "root": str(base),
        **({"checkout": str(own)} if own != base else {}),
        "errors": errors,
        "warnings": warnings
        + ([] if sandbox is None else [sandbox])
        + vault_warnings(base)
        + plugin_warnings()
        + guard_warnings(base, kinds)
        + llm_warnings(data)
        + _role_warnings(base, data)
        + _claude_trust_warnings(base, data)
        + _layout_key_warnings(data)
        + providers_check(base, data)
        + template_lines
        + lean_md_warnings(base, runner=runner),
        "install": install,
        "templates": templates,
    }
